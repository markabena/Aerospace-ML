"""Checks for src/esa_confidence.py against the U4 code it speeds up (runs in CI)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import pandas as pd

from src import baselines, esa_confidence as conf
from src import event_confidence as ec

rng = np.random.default_rng(0)

print("TEST 1: ranks equal U4's on short series, ties and flat parts included")
for _ in range(25):
    # Whole numbers: their float means are exact, so U4's code breaks no tie by rounding.
    x = np.round(np.abs(rng.normal(size=3000)) * 10.0 ** rng.integers(0, 6))
    x[500:1500] = rng.choice([0.0, 3.0])
    ordinary = np.ones(3000, bool)
    for a in rng.integers(0, 2900, 4):
        ordinary[a:a + 60] = False
    r = conf.Ranker({"x": x}, ordinary)
    for _ in range(4):
        s = int(rng.integers(0, 2700))
        ev = (s, s + int(rng.integers(0, 250)))
        got, n = r.rank(ev)
        want, n_want = ec.event_rank(x, ev, ordinary)
        assert n == n_want and abs(got["x"] - want) < 1e-12, (got, want, n, n_want)
# On other numbers a tie must stay a tie.
assert conf.Ranker({"x": np.full(3000, 0.3)}, np.ones(3000, bool)).rank((100, 205))[0]["x"] == 0.5
got, n = r.rank((0, 2990))
assert n == 0 and np.isnan(got["x"])
print("  PASS")

print("TEST 2: on a long series the rank from 20,000 random windows is close to the exact one")
x = np.abs(rng.normal(size=300_000))
ordinary = np.ones(len(x), bool)
ordinary[100_000:160_000] = False
r = conf.Ranker({"x": x, "minus": x.max() - x}, ordinary)
for ev in ((120_000, 120_009), (130_000, 130_300)):
    got, n = r.rank(ev)
    assert n == conf.N_WINDOWS and abs(got["x"] - ec.event_rank(x, ev, ordinary)[0]) < 0.015
    assert abs(got["x"] + got["minus"] - 1) < 1e-6         # both signals saw the same windows
assert r.rank(ev) == r.rank(ev)
print("  PASS")

print("TEST 3: in blocks, volatility and z-score equal the originals")
x = rng.normal(size=5000).cumsum()
assert np.array_equal(conf.in_blocks(ec.volatility, x, 50, block=700), ec.volatility(x)[50:])
assert np.allclose(conf.in_blocks(baselines.rolling_zscore, x, 250, block=999),
                   baselines.rolling_zscore(x)[250:], rtol=1e-12)
print("  PASS")

print("TEST 4: runs and labelled segments")
flags = np.zeros(100, bool)
for a, b in ((5, 8), (20, 30), (40, 41), (60, 70), (90, 99)):
    flags[a:b + 1] = True
seg = pd.DataFrame([("a", 1, 8, 9), ("a", 1, 50, 52), ("b", 2, 25, 65), ("c", 1, 80, 85), ("g", 3, 95, 96)],
                   columns=["ID", "category", "start", "end"])
runs, kind, hit = conf.match(flags, seg)
assert runs.tolist() == [[5, 8], [20, 30], [40, 41], [60, 70], [90, 99]]
assert kind.tolist() == [1, 2, 2, 2, 3] and hit.tolist() == [True, False, True, False, True]
flags[74] = True
assert conf.match(flags, seg)[1].tolist() == [1, 2, 2, 2, 0, 3]
runs, kind, hit = conf.match(np.zeros(100, bool), seg)
assert len(runs) == 0 and not hit.any()
print("  PASS")

print("TEST 5: calendar weeks start on Monday")
w = conf.week_of(pd.to_datetime(["2007-01-01", "2007-01-07 23:59", "2007-01-08"], format="mixed").as_unit("ns").asi8)
assert w[0] == w[1] == w[2] - 1
print("  PASS")

print("TEST 6: weekly statistics match a direct calculation, resample by resample")
n = 400
df = pd.DataFrame({"seed": rng.integers(0, 2, n), "week": rng.integers(0, 12, n),
                   "x": np.round(rng.random(n), 2), "pos": rng.random(n) < 0.4})
W = conf.draw_weeks(12, n_boot=30)
assert (W.sum(axis=1) == 12).all()
W = np.vstack([np.ones(12), W])


def direct(stat, w):
    big = pd.concat([df[df.week == k] for k in range(12) for _ in range(int(w[k]))])
    return np.mean([stat(g) for _, g in big.groupby("seed")])


m = conf.weekly_mean(df, "x", W)
a = conf.weekly_auroc(df[df.pos], df[~df.pos], "x", W)
for i in range(len(W)):
    assert abs(m[i] - direct(lambda g: g.x.mean(), W[i])) < 1e-12
    assert abs(a[i] - direct(lambda g: ec.auroc(g.x[g.pos], g.x[~g.pos]), W[i])) < 1e-12
assert np.isnan(conf.weekly_auroc(df[df.pos], df[:0], "x", W)).all()
print("  PASS")
print("\nALL ESA CONFIDENCE TESTS PASSED")
