import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import warnings
import numpy as np
from src import baselines as bl

warnings.simplefilter("error")  # any sklearn/numpy warning fails the test

W = 250
rng = np.random.default_rng(0)

print("=" * 64)
print("TEST 1: zscore_shape_and_prefix")
s = bl.rolling_zscore(rng.normal(size=600))
assert s.shape == (600,)
assert np.isnan(s[:W]).all() and np.isfinite(s[W:]).all()
print("  PASS\n")

print("TEST 2: zscore_detects_spike")
x = rng.normal(0, 0.01, 600)
x[400] += 1.0
assert int(np.argmax(np.nan_to_num(bl.rolling_zscore(x), nan=-1))) == 400
# exclusive window scores ~100 here; an inclusive window would give ~16
assert bl.rolling_zscore(x)[400] > 50
print("  PASS\n")

print("TEST 3: zscore_causal")
x = rng.normal(size=600)
y = x.copy()
y[450:] += 10.0
a, b = bl.rolling_zscore(x), bl.rolling_zscore(y)
assert np.array_equal(a[:450], b[:450], equal_nan=True)
print("  PASS\n")

print("TEST 4: std_floor_finite")
x = np.zeros(600)
x[400:] = 1.0
s = bl.rolling_zscore(x)
assert np.isfinite(s[W:]).all()
print("  PASS\n")

print("TEST 5: constant_train_no_nan")
s = bl.rolling_zscore(np.full(600, -1.0))
assert np.isfinite(s[W:]).all() and (s[W:] == 0.0).all()
assert bl.fixed_threshold(s) == 0.0
print("  PASS\n")

print("TEST 6: iforest_features_shape")
arr = rng.normal(size=(300, 5))
f = bl.iforest_features(arr)
assert f.shape == (300, 8)
assert np.isnan(f[:9]).all() and np.isfinite(f[9]).all()
for t in (9, 10, 150):
    assert f[t, 3] == arr[t, 0] - arr[t - 1, 0]
assert np.array_equal(f[9:, 4:], arr[9:, 1:])
print("  PASS\n")

print("TEST 7: iforest_causal")
train = rng.normal(0, 0.05, (400, 3))
test = rng.normal(0, 0.05, (400, 3))
test2 = test.copy()
test2[200:, 0] += 3.0
_, a = bl.iforest_scores(train, test)
_, b = bl.iforest_scores(train, test2)
assert len(a) == 400
assert np.array_equal(a[:200], b[:200], equal_nan=True)
print("  PASS\n")

print("TEST 8: iforest_outlier_scores_higher")
train = rng.normal(0, 0.05, (500, 2))
test = rng.normal(0, 0.05, (500, 2))
test[300, 0] = 5.0
_, s = bl.iforest_scores(train, test)
assert s[300] > np.nanquantile(s, 0.99)
print("  PASS\n")

print("TEST 9: threshold_train_only")
train = rng.normal(0, 0.05, (500, 2))
tr1, _ = bl.iforest_scores(train, rng.normal(size=(400, 2)))
tr2, _ = bl.iforest_scores(train, rng.normal(5, 1, (700, 2)))
assert np.array_equal(tr1, tr2, equal_nan=True)
assert bl.fixed_threshold(tr1) == np.nanquantile(tr1, 0.999)
print("  PASS\n")

print("TEST: floored_fraction")
assert bl.floored_fraction(np.full(600, -1.0)) == 1.0
assert bl.floored_fraction(rng.normal(size=600)) == 0.0
assert np.isnan(bl.floored_fraction(np.zeros(100)))
print("  PASS\n")

print("ALL BASELINE TESTS PASSED")
