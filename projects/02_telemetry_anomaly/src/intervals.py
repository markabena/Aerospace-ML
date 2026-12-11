"""
Predictive intervals and their calibration (P1 phases U2-U4). numpy only.

The question U2 asks: when the forecaster says "the next value lies in this
90% interval", is it right 90% of the time? That is *coverage*. A model whose
90% intervals contain the truth only 60% of the time is overconfident; one
whose intervals contain it 99% of the time is underconfident (its intervals
are wider than they need to be).

Intervals here are Gaussian, centred on the MC-dropout mean ``mu`` with
standard deviation ``sigma``:  mu +/- z * sigma, where z is the standard
normal quantile for the level (z = 1.645 for 90%).

Two choices of sigma are compared in U2 (both fixed before any result):
* ``mc``: the spread of the MC-dropout samples alone (model uncertainty).
* ``mc+noise``: sqrt(sigma_mc^2 + sigma_noise^2), where sigma_noise^2 is the
  mean squared error of the MC mean on the channel's validation windows
  (the last 20% of TRAIN windows). This is the Zhu & Laptev (2017) recipe
  for adding the data noise that dropout cannot see.

No scipy: the normal quantile comes from the standard library.
"""

from statistics import NormalDist

import numpy as np

# Required by issue #6 and the project ladder.
NOMINAL_LEVELS = (0.5, 0.8, 0.9, 0.95)
# Finer grid for the calibration error: 0.05, 0.10, ..., 0.95.
CALIBRATION_LEVELS = tuple(round(0.05 * k, 2) for k in range(1, 20))
# A sigma of exactly 0 would make every interval a single point.
SIGMA_FLOOR = 1e-6


def z_for_level(level):
    """Two-sided standard normal quantile: z such that P(|Z| <= z) = level."""
    if not 0.0 < level < 1.0:
        raise ValueError(f"level must be strictly between 0 and 1, got {level}")
    return NormalDist().inv_cdf(0.5 + level / 2.0)


def gaussian_interval(mu, sigma, level):
    """(lo, hi) arrays for the central ``level`` interval of N(mu, sigma^2)."""
    mu = np.asarray(mu, dtype=np.float64)
    sigma = np.maximum(np.asarray(sigma, dtype=np.float64), SIGMA_FLOOR)
    z = z_for_level(level)
    return mu - z * sigma, mu + z * sigma


def total_sigma(sigma_mc, sigma_noise):
    """sqrt(sigma_mc^2 + sigma_noise^2): model plus data uncertainty."""
    return np.sqrt(np.asarray(sigma_mc, dtype=np.float64) ** 2 + float(sigma_noise) ** 2)


def noise_sigma(y_val, mu_val):
    """Root mean squared error of the MC mean on validation windows (nan if none)."""
    y_val = np.asarray(y_val, dtype=np.float64)
    mu_val = np.asarray(mu_val, dtype=np.float64)
    if len(y_val) == 0:
        return float("nan")
    return float(np.sqrt(np.mean((y_val - mu_val) ** 2)))


def covered(y, mu, sigma, level):
    """Bool array: does each interval contain its true value? (ends inclusive)"""
    lo, hi = gaussian_interval(mu, sigma, level)
    y = np.asarray(y, dtype=np.float64)
    return (y >= lo) & (y <= hi)


def coverage(y, mu, sigma, level, mask=None):
    """Fraction of points (inside ``mask`` if given) whose interval contains y.

    Returns (fraction, n_points); fraction is nan when there are no points.
    """
    c = covered(y, mu, sigma, level)
    if mask is not None:
        c = c[np.asarray(mask, dtype=bool)]
    n = int(c.size)
    return (float(c.mean()) if n else float("nan")), n


def mean_width(sigma, level, mask=None):
    """Mean interval width 2 * z * sigma over the masked points (nan if none)."""
    s = np.maximum(np.asarray(sigma, dtype=np.float64), SIGMA_FLOOR)
    if mask is not None:
        s = s[np.asarray(mask, dtype=bool)]
    return float(2.0 * z_for_level(level) * s.mean()) if s.size else float("nan")


def calibration_error(y, mu, sigma, mask=None, levels=CALIBRATION_LEVELS):
    """Mean |coverage - level| over ``levels`` (0 = perfectly calibrated).

    This is the regression calibration error of Kuleshov et al. (2018), on
    central intervals. nan if the mask selects no points.
    """
    gaps = []
    for level in levels:
        cov, n = coverage(y, mu, sigma, level, mask)
        if n == 0:
            return float("nan")
        gaps.append(abs(cov - level))
    return float(np.mean(gaps))


def label_mask(n_test, sequences, offset):
    """Bool mask over scorable points: True where the test index is inside a label.

    Scorable point i is test index ``offset + i`` (offset = SCORE_WINDOW).
    Labels are inclusive index pairs into the test array. Labels are used
    here ONLY to split the evaluation into normal and anomalous points; no
    interval is fitted on them.
    """
    m = max(n_test - offset, 0)
    out = np.zeros(m, dtype=bool)
    for s, e in sequences:
        lo, hi = max(s - offset, 0), min(e - offset, m - 1)
        if lo <= hi:
            out[lo:hi + 1] = True
    return out
