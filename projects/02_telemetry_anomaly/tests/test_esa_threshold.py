"""Checks for src/esa_threshold.py: identical flags to the published port (runs in CI)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np

from src import esa_threshold as fast
from src.dynamic_threshold import dynamic_threshold


def series(rng, n):
    """Errors with bursts, flat parts and level changes, plus a matching signal."""
    e = np.abs(rng.normal(size=n)) * rng.choice([0.002, 0.05, 1.0])
    for a in rng.integers(0, n, int(rng.integers(0, n // 900 + 2))):
        e[a:a + int(rng.integers(1, 200))] += rng.choice([0.01, 0.3, 8.0])
    if rng.random() < 0.4:
        a = int(rng.integers(0, n))
        e[a:a + 3000] = rng.choice([0.0, 0.2])
    return e, np.sin(np.arange(n) / 40) * rng.choice([0.0, 0.1, 1.0]) + rng.normal(size=n) * 0.01


print("TEST 1: same flags as dynamic_threshold on 60 random series, three floors")
rng, flagged, runs = np.random.default_rng(0), 0, 0
np.seterr(all="ignore")
import warnings
warnings.simplefilter("ignore")
for i in range(60):
    n = int(rng.choice([60, 900, 2100, 2169, 2170, 2239, 2240, 5000, 9001]))
    e, v = series(rng, n)
    for floor, k in ((0.05, 1.0), (0.007, 0.05 / 0.007), (None, 1e9)):
        want = dynamic_threshold(e * k, v * k)["flags"]
        got = fast.flags(e, v, floor)
        assert np.array_equal(got, want), (i, n, floor, np.flatnonzero(got != want)[:5])
        flagged, runs = flagged + int(want.any()), runs + 1
assert 40 < flagged < runs, (flagged, runs)          # both outcomes must occur
print(f"  PASS ({flagged} of {runs} series had flags)")

print("TEST 2: the floor decides whether small errors count")
e, v = np.abs(rng.normal(size=9000)) * 0.001, rng.normal(size=9000) * 0.02
e[6000:6060] += 0.012
assert not fast.flags(e, v, 0.05).any()
assert fast.flags(e, v, None)[6000:6060].any()
print("  PASS")

print("TEST 3: quiet windows are skipped, so a long series is quick")
e = np.abs(np.sin(np.arange(700_000) / 9.0)) * 0.1
import time
t = time.time()
assert not fast.flags(e, e, 0.007)[3000:].any()
assert len(fast._windows_to_check(fast.smooth(e), 9970)) < 60 and time.time() - t < 20
print("  PASS")
print("\nALL ESA THRESHOLD TESTS PASSED")
