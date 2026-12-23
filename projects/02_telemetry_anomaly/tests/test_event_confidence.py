"""Checks for src/event_confidence.py (numpy and pandas only, runs in CI)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import pandas as pd

from src import event_confidence as ec

print("TEST 1: rank is the share of ordinary same-length windows below the event")
x = np.zeros(200)
x[50:60] = 5.0
ordinary = np.ones(200, dtype=bool)
ordinary[50:60] = False
r, n = ec.event_rank(x, (50, 59), ordinary)
assert r == 0.5 + 0.5 and n == (50 - 9) + (140 - 9), (r, n)
assert ec.event_rank(-x, (50, 59), ordinary)[0] == 0.0
assert ec.event_rank(np.ones(200), (50, 59), ordinary)[0] == 0.5      # all tied
print("  PASS")

print("TEST 2: windows never include a labelled or flagged point; too few gives nan")
ordinary = np.zeros(200, dtype=bool)
ordinary[:30] = True
r, n = ec.event_rank(x, (50, 59), ordinary)
assert n == 21 and r == 1.0
ordinary[28:] = False
r, n = ec.event_rank(x, (50, 59), ordinary)
assert n == 19 and np.isnan(r)
print("  PASS")

print("TEST 3: noise events rank at 0.5 on average")
rng = np.random.default_rng(0)
ranks = []
for _ in range(400):
    y, o = rng.random(500), np.ones(500, dtype=bool)
    o[200:220] = False
    ranks.append(ec.event_rank(y, (200, 219), o)[0])
assert abs(np.mean(ranks) - 0.5) < 0.05
print("  PASS")

print("TEST 4: clip moves test indices to scorable ones and drops hidden events")
assert ec.clip((240, 260), 250, 100) == (0, 10)
assert ec.clip((10, 249), 250, 100) is None
assert ec.clip((340, 400), 250, 100) == (90, 99)
print("  PASS")

print("TEST 5: volatility is causal and flat on a flat signal")
a = rng.random(300)
b = a.copy()
b[200:] = 50
assert np.array_equal(ec.volatility(a)[:201], ec.volatility(b)[:201])
assert np.isfinite(ec.volatility(a)).all() and (ec.volatility(np.ones(300)) == 0).all()
print("  PASS")

print("TEST 6: auroc")
assert ec.auroc([3, 4], [1, 2]) == 1.0 and ec.auroc([1, 2], [3, 4]) == 0.0
assert ec.auroc([1, 1], [1, 1]) == 0.5 and np.isnan(ec.auroc([], [1]))
print("  PASS")

print("TEST 7: the bootstrap resamples whole channels, not events")
df = pd.DataFrame({"chan_id": ["A"] * 100 + ["B"], "rank": [1.0] * 100 + [0.0]})
lo, hi = ec.channel_bootstrap(df, lambda d: d["rank"].mean(), n=500, seed=0)
assert lo == 0.0 and hi == 1.0                      # some draws are all A, some all B
print("  PASS")

print("ALL EVENT CONFIDENCE TESTS PASSED")
