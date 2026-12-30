"""
The published dynamic threshold for series of millions of points (P1 phase U5).

Same flags as ``dynamic_threshold`` (it uses the same window class), but faster:
* windows that cannot produce a flag are skipped. The lowest cut-off the method
  can pick is mean + 2.5 SD, and after the first window only the newest 70 points
  can be flagged, by an error at most 100 points away. So a window whose last 170
  errors all stay below that cut-off, in both directions, flags nothing. Nor does
  one whose largest error is under the method's floor;
* each window sees only the earlier flags that fall inside it. The published code
  passes all of them, and slows down as they add up.

``floor`` is the published "smoothed errors below 0.05 are never anomalous". It is
the method's only number that depends on the data's scale, so another floor f is
the same as multiplying errors and values by 0.05 / f. The ESA authors use 0.007
("Telemanom-ESA-Pruned") or no floor ("Telemanom-ESA"), see arXiv:2406.17826.
"""

import warnings

import numpy as np

from src import config
from src.conformal import smooth
from src.dynamic_threshold import _ErrorWindow, dynamic_threshold

PUBLISHED_FLOOR = 0.05
FLOORS = {"pruned": 0.007, "no floor": None}      # fixed in the U5 plan
NO_FLOOR_SCALE = 1e9
LENGTH = config.BATCH_SIZE * config.WINDOW_SIZE   # 2,100 errors per window
STEP = config.BATCH_SIZE
TAIL = STEP + config.ERROR_BUFFER


def _windows_to_check(e_s, n_windows, chunk=2000):
    """Indices of the windows that could flag something (the first and last always)."""
    view = np.lib.stride_tricks.sliding_window_view(e_s, LENGTH)[::STEP][:n_windows]
    keep = [0, n_windows]
    for a in range(1, n_windows, chunk):
        w = view[a:a + chunk]
        mean, tail = w.mean(axis=1), w[:, -TAIL:]
        high, low = tail.max(axis=1), tail.min(axis=1)
        reach = 2.5 * w.std(axis=1) * (1 - 1e-6) - 1e-9 * np.abs(mean)   # slack for rounding
        quiet = (high - mean < reach) & (mean - low < reach)
        keep += (a + np.flatnonzero(~quiet & (w.max(axis=1) > PUBLISHED_FLOOR))).tolist()
    return sorted(set(keep))


def flags(errors, values, floor=PUBLISHED_FLOOR):
    """Bool flags for one channel's non-negative errors and telemetry values."""
    k = NO_FLOOR_SCALE if floor is None else PUBLISHED_FLOOR / floor
    errors = np.asarray(errors, dtype=np.float64) * k
    values = np.asarray(values, dtype=np.float64) * k
    m = len(errors)
    if len(values) != m:
        raise ValueError(f"len(errors) != len(values): {m}, {len(values)}")
    with warnings.catch_warnings(), np.errstate(all="ignore"):
        warnings.simplefilter("ignore", RuntimeWarning)       # flat windows, as published
        if m < LENGTH + STEP:
            return dynamic_threshold(errors, values)["flags"]
        return _long_series(errors, values, m)


def _long_series(errors, values, m):
    e_s = smooth(errors).copy()                   # pandas hands out read-only arrays
    e_s[:config.L_S] = np.mean(e_s[:config.L_S * 2])
    n_windows = (m - LENGTH) // STEP
    found = np.array([], dtype=int)               # flags that a later window can still see
    out = np.zeros(m, dtype=bool)
    for i in _windows_to_check(e_s, n_windows):
        a = i * STEP
        b = m if i == n_windows else a + LENGTH
        found = found[found >= a]
        w = _ErrorWindow(e_s, values, a, b, i, m, config.L_S, STEP, config.ERROR_BUFFER, config.P)
        if w.mean_e_s == 0 or w.sd_e_s == 0:
            continue
        w.find_epsilon()
        w.find_epsilon(inverse=True)
        w.compare_to_epsilon(found)
        w.compare_to_epsilon(found, inverse=True)
        if len(w.i_anom) == 0 and len(w.i_anom_inv) == 0:
            continue
        w.prune_anoms()
        w.prune_anoms(inverse=True)
        new = np.unique(np.append(w.i_anom, w.i_anom_inv)).astype(int) + a
        found = np.append(found, new)
        out[new] = True
    lone = out.copy()                             # published: a run of one point is dropped
    lone[1:] &= ~out[:-1]
    lone[:-1] &= ~out[1:]
    return out & ~lone
