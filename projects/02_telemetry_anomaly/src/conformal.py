"""
Split-conformal prediction pieces (P1 phase U3). numpy and pandas only.

The idea (Vovk et al.; see Angelopoulos & Bates 2021,
https://arxiv.org/abs/2107.07511): keep some data the model was not fitted on,
look at how wrong the forecasts were there, and make the interval just wide
enough to have contained the right share of those errors. Nothing is assumed
about the shape of the errors. The one assumption is that the new errors
behave like the old ones ("exchangeable"). If the signal changes between
calibration and use, the guarantee is gone, and nothing here will say so.
"""

import math

import numpy as np
import pandas as pd

from src import config

# The published error smoothing: int(70 * 30 * 0.05) = 105.
SMOOTHING_SPAN = int(config.BATCH_SIZE * config.WINDOW_SIZE * config.SMOOTHING_PERC)


def conformal_quantile(scores, level):
    """The ceil((n + 1) * level)-th smallest calibration score.

    The "+ 1" counts the new point itself and is what makes the coverage
    guarantee hold for small n. With too few scores for the level the answer
    is infinity: an interval that covers everything, not a guess.
    """
    if not 0.0 < level < 1.0:
        raise ValueError(f"level must be strictly between 0 and 1, got {level}")
    scores = np.sort(np.asarray(scores, dtype=np.float64))
    if np.isnan(scores).any():
        raise ValueError("calibration scores contain NaN")
    # Rounded first: 10 * 0.9 must count as 9, whatever the float noise.
    k = math.ceil(round((len(scores) + 1) * level, 9))
    return float(scores[k - 1]) if k <= len(scores) else float("inf")


def smooth(errors, span=SMOOTHING_SPAN):
    """Causal EWMA of the errors, as in Telemanom but without its start fill."""
    return pd.Series(np.asarray(errors, dtype=np.float64)).ewm(span=span).mean().to_numpy()


def widen(flags, buffer=config.ERROR_BUFFER):
    """Flag ``buffer`` extra points on each side of every flagged point."""
    flags = np.asarray(flags, dtype=bool)
    out = np.zeros(len(flags), dtype=bool)
    for i in np.flatnonzero(flags):
        out[max(i - buffer, 0):i + buffer + 1] = True
    return out
