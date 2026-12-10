"""Checks for src/intervals.py (numpy only, runs in CI)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np

from src import intervals as iv

print("=" * 64)
print("TEST 1: z_for_level matches the textbook values")
for level, z in ((0.5, 0.6745), (0.8, 1.2816), (0.9, 1.6449), (0.95, 1.9600)):
    assert abs(iv.z_for_level(level) - z) < 1e-3, (level, iv.z_for_level(level))
for bad in (0.0, 1.0, -0.1, 1.5):
    try:
        iv.z_for_level(bad)
        raise AssertionError(f"level {bad} accepted")
    except ValueError:
        pass
print("  PASS\n")

print("TEST 2: a correctly specified Gaussian is calibrated")
rng = np.random.default_rng(0)
n = 200_000
mu = rng.normal(size=n)
sigma = rng.uniform(0.1, 2.0, n)
y = mu + sigma * rng.normal(size=n)
for level in iv.NOMINAL_LEVELS:
    cov, cnt = iv.coverage(y, mu, sigma, level)
    assert cnt == n and abs(cov - level) < 0.005, (level, cov)
assert iv.calibration_error(y, mu, sigma) < 0.005
print("  PASS\n")

print("TEST 3: overconfident sigma undercovers, underconfident overcovers")
cov_over, _ = iv.coverage(y, mu, sigma / 3, 0.9)
cov_under, _ = iv.coverage(y, mu, sigma * 3, 0.9)
assert cov_over < 0.6 and cov_under > 0.99, (cov_over, cov_under)
assert iv.calibration_error(y, mu, sigma / 3) > 0.2
print("  PASS\n")

print("TEST 4: interval ends are inclusive; zero sigma is floored, not divided by")
lo, hi = iv.gaussian_interval([0.0], [1.0], 0.9)
assert iv.covered([hi[0]], [0.0], [1.0], 0.9)[0] and iv.covered([lo[0]], [0.0], [1.0], 0.9)[0]
assert iv.covered([0.0], [0.0], [0.0], 0.5)[0]           # y == mu, sigma floored
assert not iv.covered([1.0], [0.0], [0.0], 0.95)[0]
print("  PASS\n")

print("TEST 5: masks, widths and empty selections")
cov, cnt = iv.coverage([0.0, 10.0], [0.0, 0.0], [1.0, 1.0], 0.9, mask=[True, False])
assert cov == 1.0 and cnt == 1
cov, cnt = iv.coverage([0.0], [0.0], [1.0], 0.9, mask=[False])
assert np.isnan(cov) and cnt == 0
assert np.isnan(iv.calibration_error([0.0], [0.0], [1.0], mask=[False]))
assert abs(iv.mean_width([1.0, 3.0], 0.9) - 2 * 1.6449 * 2.0) < 1e-3
assert np.isnan(iv.mean_width([1.0], 0.9, mask=[False]))
print("  PASS\n")

print("TEST 6: total_sigma and noise_sigma")
assert np.allclose(iv.total_sigma([3.0, 0.0], 4.0), [5.0, 4.0])
assert abs(iv.noise_sigma([1.0, -1.0], [0.0, 0.0]) - 1.0) < 1e-12
assert np.isnan(iv.noise_sigma([], []))
print("  PASS\n")

print("TEST 7: label_mask lines up with the scorable region")
m = iv.label_mask(20, [(3, 12), (18, 25)], offset=10)
assert m.shape == (10,)
assert np.flatnonzero(m).tolist() == [0, 1, 2, 8, 9], np.flatnonzero(m)
assert not iv.label_mask(20, [(0, 5)], offset=10).any()   # wholly in the prefix
assert iv.label_mask(5, [(0, 4)], offset=10).shape == (0,)
print("  PASS\n")

print("ALL INTERVAL TESTS PASSED")
