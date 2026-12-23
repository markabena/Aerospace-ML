"""Checks for src/conformal.py (numpy and pandas only, runs in CI)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np

from src import conformal as cf

print("TEST 1: the quantile is the ceil((n+1)*level)-th smallest score")
scores = np.arange(1, 10)[::-1]                      # 9 scores: 1..9, unsorted
assert cf.conformal_quantile(scores, 0.5) == 5       # ceil(5.0) = 5
assert cf.conformal_quantile(scores, 0.55) == 6      # ceil(5.5) = 6
assert cf.conformal_quantile(scores, 0.9) == 9       # exactly 9, not pushed to 10 by float noise
print("  PASS")

print("TEST 2: too few scores for the level gives an infinite interval, never a wrong one")
assert cf.conformal_quantile(scores, 0.95) == np.inf
assert cf.conformal_quantile([], 0.5) == np.inf
print("  PASS")

print("TEST 3: a bad level or a NaN score is refused")
for bad in (lambda: cf.conformal_quantile(scores, 1.0), lambda: cf.conformal_quantile(scores, 0.0),
            lambda: cf.conformal_quantile([1.0, np.nan], 0.5)):
    try:
        bad()
    except ValueError:
        continue
    raise AssertionError("accepted")
print("  PASS")

print("TEST 4: exchangeable, very non-Gaussian errors are covered at the nominal level")
rng = np.random.default_rng(0)
for level in (0.5, 0.9, 0.95):
    hits = [np.mean(np.abs(rng.standard_cauchy(200))
                    <= cf.conformal_quantile(np.abs(rng.standard_cauchy(99)), level))
            for _ in range(2000)]
    assert abs(np.mean(hits) - level) < 0.01, (level, np.mean(hits))
print("  PASS")

print("TEST 5: a level shift between calibration and test breaks coverage")
q = cf.conformal_quantile(np.abs(rng.normal(size=999)), 0.9)
assert np.mean(np.abs(rng.normal(size=999) + 5) <= q) < 0.01
print("  PASS")

print("TEST 6: smoothing is causal and matches a hand-computed EWMA")
s = cf.smooth([1.0, 0.0, 0.0], span=3)               # alpha 0.5, weights 1, .5, .25
assert np.allclose(s, [1.0, 1 / 3, 1 / 7]), s
a = rng.random(300)
b = a.copy()
b[200:] = 99
assert np.array_equal(cf.smooth(a)[:200], cf.smooth(b)[:200])
assert cf.smooth([]).shape == (0,)
print("  PASS")

print("TEST 7: widen adds the buffer on both sides and stops at the ends")
f = np.zeros(10, dtype=bool)
f[[1, 7]] = True
assert np.flatnonzero(cf.widen(f, 2)).tolist() == [0, 1, 2, 3, 5, 6, 7, 8, 9]
assert not cf.widen(np.zeros(5, dtype=bool), 2).any() and cf.widen(f, 0).tolist() == f.tolist()
print("  PASS")

print("ALL CONFORMAL TESTS PASSED")
