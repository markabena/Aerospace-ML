"""
What happened after a fault, and which cheap check would have noticed (P2 F2-F4).

All thresholds were fixed in the plan before any run:
docs/superpowers/plans/2026-12-23-bitflip-f1-f4-fp32.md
"""

import zlib

import numpy as np

SHIFT_LIMIT = 0.05        # P1's threshold never flags an error of 0.05 or less.
FORECAST_LIMIT = 1.1      # Telemetry is scaled to [-1, 1]; 10% margin.
SIGMA_SHARE = 0.05        # Share of windows allowed above the sigma limit.
SIGMA_RATIO = 1.5         # Mean sigma must grow (or shrink) by this factor to count.


def checksum(state):
    """CRC-32 over the raw bytes of every tensor, in name order."""
    crc = 0
    for name in sorted(state):
        crc = zlib.crc32(np.ascontiguousarray(state[name]).tobytes(), crc)
    return crc


def weight_limits(state):
    """{tensor: (min, max)} of the clean weights."""
    return {k: (v.min(), v.max()) for k, v in state.items()}


def weight_range_alarm(state, limits):
    """True if any weight is outside its tensor's clean range (NaN fails both tests)."""
    return any(not ((v >= limits[k][0]) & (v <= limits[k][1])).all() for k, v in state.items())


def forecast_range_alarm(pred, limit=FORECAST_LIMIT):
    """True if any forecast is not finite or beyond +/- limit."""
    return bool(not (np.abs(pred) <= limit).all())


def sigma_alarm(sigma, limit, share=SIGMA_SHARE):
    """True if more than ``share`` of the windows have sigma above ``limit`` or undefined."""
    return bool(np.mean(~(np.asarray(sigma) <= limit)) > share)


def sigma_change(ratio):
    """Class of the ratio mean(faulty sigma) / mean(clean sigma)."""
    if not np.isfinite(ratio):
        return "nonfinite"
    if ratio >= SIGMA_RATIO:
        return "rises"
    return "falls" if ratio <= 1 / SIGMA_RATIO else "flat"


def outcome(pred, clean_pred, events, clean_events):
    """loud / detection_changed / forecast_shifted / negligible, in that order of precedence."""
    if not np.isfinite(pred).all():
        return "loud"
    if any(events[k] != clean_events[k] for k in ("tp", "fp", "fn")):
        return "detection_changed"
    if np.abs(pred - clean_pred).max() >= SHIFT_LIMIT:
        return "forecast_shifted"
    return "negligible"


def greco_sdc(flags, clean_flags, truth):
    """Greco et al. 2025's rate: share of points the clean detector classified
    correctly that the faulty detector gets wrong."""
    right = np.asarray(clean_flags) == truth
    return float(np.mean(np.asarray(flags)[right] != truth[right]))
