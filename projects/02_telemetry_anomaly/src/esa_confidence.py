"""
U4's event ranks and their uncertainty, for series of millions of points (P1 phase U5).

The meaning is U4's (``event_confidence``): an event's rank is the share of ordinary
stretches of the same channel and length whose mean signal is lower. Two things change,
both fixed in the U5 plan: a long series is sampled (20,000 stretches), and the 95%
intervals resample whole calendar weeks. numpy and pandas only.
"""

import numpy as np

from src import esa_adb, evaluate
from src.event_confidence import MIN_WINDOWS

N_WINDOWS = 20_000        # Fixed in the U5 plan.
N_BOOT = 2000             # Same.
DAY_NS = 86_400 * 10**9


def _exact_totals(x):
    """Running totals as integers. Float totals leave noise that breaks ties."""
    x = np.asarray(x, dtype=np.float64)
    size = np.abs(x).sum()
    scale = 2.0 ** np.floor(61 - np.log2(size)) if size > 0 else 1.0
    return np.concatenate(([0], np.cumsum(np.rint(x * scale).astype(np.int64))))


class Ranker:
    """Ranks for many events on one channel. ``ordinary`` marks the comparison points."""

    def __init__(self, signals, ordinary):
        self.totals = {k: _exact_totals(x) for k, x in signals.items()}
        self.blocked = np.concatenate(([0], np.cumsum(~np.asarray(ordinary, dtype=bool))))

    def _windows(self, length):
        """Starts of ordinary windows: all of them, or N_WINDOWS drawn at random (seed 0)."""
        rng = np.random.default_rng(0)
        n = len(self.blocked) - length
        if n > 4 * N_WINDOWS:
            found = []
            for _ in range(10):                       # quick unless ordinary windows are rare
                s = rng.integers(n, size=4 * N_WINDOWS)
                found.append(s[self.blocked[s + length] == self.blocked[s]])
                if sum(map(len, found)) >= N_WINDOWS:
                    return np.concatenate(found)[:N_WINDOWS]
        s = np.flatnonzero(self.blocked[length:] == self.blocked[:-length])
        return rng.choice(s, N_WINDOWS, replace=False) if len(s) > N_WINDOWS else s

    def rank(self, event):
        """({signal: rank}, number of windows) for one inclusive (start, end)."""
        s, length = int(event[0]), int(event[1] - event[0] + 1)
        w = self._windows(length)
        if len(w) < MIN_WINDOWS:
            return {k: float("nan") for k in self.totals}, len(w)
        out = {}
        for k, t in self.totals.items():
            other, own = t[w + length] - t[w], t[s + length] - t[s]
            out[k] = float(((other < own).sum() + 0.5 * (other == own).sum()) / len(w))
        return out, len(w)


def in_blocks(fn, x, window, block=200_000):
    """fn(x)[window:] for a causal ``fn`` that looks back ``window`` points, in little memory."""
    return np.concatenate([fn(x[a - window:a + block])[window:] for a in range(window, len(x), block)])


def match(flags, segments):
    """(runs, kind per run, touched per segment).

    kind: 0 touches no label (a false alarm), otherwise the category touched. With
    several, anomaly wins over rare event, and either wins over a gap.
    """
    runs = np.array(evaluate.flags_to_sequences(flags), dtype=np.int64).reshape(-1, 2)
    s, e = segments["start"].to_numpy(), segments["end"].to_numpy()
    first = np.searchsorted(runs[:, 1], s, "left")
    last = np.searchsorted(runs[:, 0], e, "right")
    kind = np.zeros(len(runs), dtype=int)
    cat = segments["category"].to_numpy()
    for c in (esa_adb.GAP, esa_adb.RARE_EVENT, esa_adb.ANOMALY):    # the most important last
        for i in np.flatnonzero(cat == c):
            kind[first[i]:last[i]] = c
    return runs, kind, last > first


def week_of(t_ns):
    """Calendar week number (Monday to Sunday). 1 January 1970 was a Thursday."""
    return (np.asarray(t_ns) // DAY_NS + 3) // 7


def draw_weeks(n_weeks, n_boot=N_BOOT, seed=0):
    """(n_boot, n_weeks): how often each week is drawn when all are drawn with replacement."""
    return np.random.default_rng(seed).multinomial(n_weeks, np.full(n_weeks, 1 / n_weeks), size=n_boot)


def ratio(top, bottom, weights):
    """Mean over seeds of (weighted top / weighted bottom). top, bottom: (seeds, weeks)."""
    with np.errstate(invalid="ignore", divide="ignore"):
        r = (weights @ np.asarray(top, float).T) / (weights @ np.asarray(bottom, float).T)
    ok = np.isfinite(r)
    return np.where(ok.any(axis=1), np.where(ok, r, 0).sum(axis=1) / np.maximum(ok.sum(axis=1), 1), np.nan)


def weekly_mean(df, column, weights):
    """Mean of ``column`` (averaged over seeds) under each row of week weights."""
    n = weights.shape[1]
    g = [d for _, d in df.groupby("seed")]
    return ratio([np.bincount(d["week"], d[column], n) for d in g],
                 [np.bincount(d["week"], minlength=n) for d in g], weights)


def weekly_auroc(pos, neg, column, weights):
    """AUROC of pos over neg (within seed, averaged over seeds) under each row of weights."""
    n = weights.shape[1]
    per_seed = []
    for seed in sorted(set(pos["seed"]) & set(neg["seed"])):
        p, q = pos[pos["seed"] == seed], neg[neg["seed"] == seed]
        x, wins = p[column].to_numpy(), np.zeros((n, n))
        for k, d in q.groupby("week"):
            y = np.sort(d[column].to_numpy())
            beats = (np.searchsorted(y, x, "left") + np.searchsorted(y, x, "right")) / 2
            wins[:, k] = np.bincount(p["week"], beats, n)
        pairs = (weights @ np.bincount(p["week"], minlength=n)) * (weights @ np.bincount(q["week"], minlength=n))
        with np.errstate(invalid="ignore", divide="ignore"):
            per_seed.append(((weights @ wins) * weights).sum(axis=1) / pairs)
    if not per_seed:
        return np.full(len(weights), np.nan)
    r = np.array(per_seed)
    ok = np.isfinite(r)
    return np.where(ok.any(axis=0), np.where(ok, r, 0).sum(axis=0) / np.maximum(ok.sum(axis=0), 1), np.nan)
