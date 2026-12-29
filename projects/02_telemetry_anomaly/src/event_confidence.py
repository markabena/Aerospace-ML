"""
Is the model less sure than usual during an event? (P1 phase U4). No torch.

Comparing raw uncertainty between events is misleading: channels have
different scales, and a long event averages out more noise than a short one.
So each event is compared only with ordinary stretches of its own channel that
have its own length. Its *rank* is the share of those stretches with a lower
mean signal: 0.5 is an ordinary moment, 1.0 is higher than all of them.
"""

import numpy as np
import pandas as pd

MIN_WINDOWS = 20          # Fixed in the U4 plan.
VOLATILITY_WINDOW = 50    # Same.


def clip(seq, offset, m):
    """Inclusive test-index pair -> inclusive scorable pair, or None if none is left."""
    s, e = max(seq[0] - offset, 0), min(seq[1] - offset, m - 1)
    return (int(s), int(e)) if s <= e else None


def event_rank(signal, event, ordinary):
    """(rank, number of comparison windows) for one inclusive (start, end) event.

    Compared with every window of the same length whose points are all in
    ``ordinary``. Ties count half. nan with fewer than MIN_WINDOWS windows.
    """
    signal = np.asarray(signal, dtype=np.float64)
    s, e = event
    length = e - s + 1
    # A sliding mean, not a running total: totals leave float noise that breaks ties.
    windows = np.lib.stride_tricks.sliding_window_view(signal, length)
    blocked = np.concatenate(([0], np.cumsum(~np.asarray(ordinary, dtype=bool))))
    starts = np.flatnonzero(blocked[length:] == blocked[:-length])
    if len(starts) < MIN_WINDOWS:
        return float("nan"), len(starts)
    means = np.concatenate([windows[c].mean(axis=1)
                            for c in np.array_split(starts, len(starts) // 2000 + 1)])
    own = windows[s].mean()
    return float(((means < own).sum() + 0.5 * (means == own).sum()) / len(means)), len(starts)


def volatility(values, window=VOLATILITY_WINDOW):
    """Standard deviation of the previous ``window`` values, current one excluded."""
    v = np.asarray(values, dtype=np.float64)
    out = np.zeros(len(v))
    for i in range(2, min(window, len(v))):          # start of the series: what there is
        out[i] = v[:i].std()
    if len(v) > window:                              # exact windows, so flat stays flat
        out[window:] = np.lib.stride_tricks.sliding_window_view(v, window)[:-1].std(axis=1)
    return out


def auroc(positive, negative):
    """P(a positive scores higher than a negative), ties half; nan if either is empty."""
    p, q = np.asarray(positive, dtype=float), np.asarray(negative, dtype=float)
    if len(p) == 0 or len(q) == 0:
        return float("nan")
    d = p[:, None] - q[None, :]
    return float((d > 0).mean() + 0.5 * (d == 0).mean())


def channel_bootstrap(df, stat, n=2000, seed=0):
    """95% interval of ``stat(df)`` when whole channels are drawn with replacement."""
    groups = [g for _, g in df.groupby("chan_id")]
    rng = np.random.default_rng(seed)
    vals = [stat(pd.concat([groups[i] for i in rng.integers(len(groups), size=len(groups))]))
            for _ in range(n)]
    return tuple(float(v) for v in np.nanpercentile(vals, [2.5, 97.5]))
