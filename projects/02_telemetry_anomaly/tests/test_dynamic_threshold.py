"""
Tests for the Telemanom dynamic threshold port (src/dynamic_threshold.py).

Synthetic numpy data only, so this script always runs (no torch, no real
dataset). Each test prints PASS; any failure stops the script.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import warnings
import numpy as np
import pandas as pd
from src import evaluate
from src.dynamic_threshold import consecutive_groups, dynamic_threshold

M = 5_000


def spike_series(seed=0):
    """Small noisy errors with one big block of error at 3,000..3,020."""
    rng = np.random.default_rng(seed)
    errors = np.abs(rng.normal(0, 0.01, M))
    errors[3000:3021] = 1.0
    values = rng.normal(0, 0.5, M)
    return errors, values


def check_shapes(res, m):
    """Every result must have the documented shape, and flags must be True
    exactly on the returned sequences (inclusive ranges)."""
    assert set(res) == {"flags", "sequences", "smoothed", "scores"}, res.keys()
    assert res["flags"].dtype == bool and res["flags"].shape == (m,)
    assert res["smoothed"].shape == (m,)
    expected = np.zeros(m, dtype=bool)
    for s, e in res["sequences"]:
        assert 0 <= s < e < m, (s, e)  # single points are dropped, so s < e
        expected[s:e + 1] = True
    assert np.array_equal(res["flags"], expected)
    assert evaluate.flags_to_sequences(res["flags"]) == res["sequences"]


print("=" * 64)
print("TEST 1: consecutive_groups matches more_itertools behaviour")
assert consecutive_groups([1, 2, 3, 7, 8, 10]) == [[1, 2, 3], [7, 8], [10]]
assert consecutive_groups([]) == []
assert consecutive_groups(np.array([4])) == [[4]]
print("  PASS\n")

print("TEST 2: spike_detected")
errors, values = spike_series()
res = dynamic_threshold(errors, values)
check_shapes(res, M)
assert any(s <= 3020 and e >= 3000 for s, e in res["sequences"]), res["sequences"]
assert res["flags"][3000]
assert len(res["scores"]) >= 1 and all(np.isfinite(res["scores"]))
print("  PASS\n")

print("TEST 3: quiet_series_no_flags")
rng = np.random.default_rng(1)
res = dynamic_threshold(np.abs(rng.normal(0, 0.01, M)), rng.normal(0, 0.5, M))
check_shapes(res, M)
assert res["sequences"] == [] and not res["flags"].any()
print("  PASS\n")

print("TEST 4: zero_variance_window_no_flags")
with warnings.catch_warnings():
    warnings.simplefilter("error")  # any RuntimeWarning (0/0, mean of empty) fails
    res = dynamic_threshold(np.zeros(M), np.random.default_rng(2).normal(0, 0.5, M))
check_shapes(res, M)
assert not res["flags"].any() and res["sequences"] == []
assert np.isfinite(res["smoothed"]).all()
# a constant (non-zero) error series has zero spread in every window too
with warnings.catch_warnings():
    warnings.simplefilter("error")
    res = dynamic_threshold(np.full(M, 0.3), np.zeros(M))
assert not res["flags"].any()
print("  PASS\n")

print("TEST 5: short_series_window_shrinks")
rng = np.random.default_rng(3)
e = np.abs(rng.normal(0, 0.01, 846))
e[500:505] = 1.0
res = dynamic_threshold(e, rng.normal(0, 0.5, 846))
check_shapes(res, 846)
rng = np.random.default_rng(4)
e = np.abs(rng.normal(0, 0.01, 50))
e[20:25] = 1.0
res = dynamic_threshold(e, rng.normal(0, 0.5, 50))
check_shapes(res, 50)
assert not res["flags"].any()
print("  PASS\n")

print("TEST 6: lookahead_bounded (brief's conservative offset 171)")
errors, values = spike_series()
k = 2500
base = dynamic_threshold(errors, values)["flags"]
changed = errors.copy()
changed[k + 171:] = np.abs(np.random.default_rng(99).normal(0, 0.01, M - k - 171))
assert np.array_equal(dynamic_threshold(changed, values)["flags"][:k + 1], base[:k + 1])
print("  PASS\n")

print("TEST 7: lookahead_bounded at the derived bound (k + BATCH_SIZE + 1)")
# Harder version: anomalies right around k, and tails swapped for a series
# with a big spike just past the bound. Flags at <= k may depend on errors
# up to k + 70 (see module docstring) but never on errors at >= k + 71.
for seed, k in [(10, 2300), (11, 2777), (12, 3333), (13, 4100), (14, 2101)]:
    rng = np.random.default_rng(seed)
    errors = np.abs(rng.normal(0, 0.01, M))
    errors[k - 40:k - 30] = 0.8
    errors[k - 3:k + 1] = 0.6
    values = rng.normal(0, 0.5, M)
    base = dynamic_threshold(errors, values)["flags"]
    for tail in (np.ones(M - k - 71), np.zeros(M - k - 71),
                 np.abs(rng.normal(0, 0.3, M - k - 71))):
        changed = errors.copy()
        changed[k + 71:] = tail
        got = dynamic_threshold(changed, values)["flags"]
        assert np.array_equal(got[:k + 1], base[:k + 1]), (seed, k)
print("  PASS\n")

print("TEST 8: smoothing_matches_pandas")
errors, values = spike_series()
res = dynamic_threshold(errors, values)
ref = pd.Series(errors).ewm(span=105).mean().to_numpy()  # int(70*30*0.05) = 105
assert np.allclose(res["smoothed"][250:], ref[250:], rtol=0, atol=1e-12)
# start-of-series fill: first l_s points are the mean of the first 2*l_s
assert np.allclose(res["smoothed"][:250], ref[:500].mean())
print("  PASS\n")

print("TEST 9: inputs of different length raise ValueError")
try:
    dynamic_threshold(np.zeros(100), np.zeros(99))
except ValueError:
    pass
else:
    raise AssertionError("expected ValueError")
print("  PASS\n")

print("TEST 10: golden_sequences_frozen")
# Regression guard. The expected values were produced ONCE by this port
# (which reproduces the authors' 2018 run on 76/82 rows, every mismatch
# explained) and hard-coded. Each series exercises a different part of
# the algorithm, so a small slip anywhere (buffer width, >= vs >, the
# inverse pass, the p pruning rule, single-point dropping) changes them.


def golden_series():
    out = {}
    # a stretch of near-zero error: only the inverted-error pass sees it
    rng = np.random.default_rng(101)
    e = np.abs(rng.normal(0.3, 0.03, 5000))
    e[3300:3420] = 0.0
    e[1200:1215] = 0.9
    out["drop_inverse"] = (e, rng.normal(0, 0.5, 5000))
    # several spikes of similar height: the p = 13% pruning rule decides
    rng = np.random.default_rng(202)
    e = np.abs(rng.normal(0, 0.02, 6000))
    for s, h in [(2600, 0.80), (2900, 0.85), (3600, 0.82), (4300, 1.2), (5200, 0.95)]:
        e[s:s + 12] = h
    out["similar_spikes_prune"] = (e, rng.normal(0, 0.5, 6000))
    # shorter than one window: window shrinks, num_to_ignore = 0
    rng = np.random.default_rng(303)
    e = np.abs(rng.normal(0, 0.02, 900))
    e[400:410] = 0.7
    e[700:704] = 0.5
    out["short_series"] = (e, rng.normal(0, 0.5, 900))
    # an early spike (first window, num_to_ignore) and later ones
    rng = np.random.default_rng(404)
    e = np.abs(rng.normal(0, 0.02, 4000))
    e[520:530] = 0.8
    e[2500:2503] = 0.6
    e[3300:3340] = 0.4
    out["early_and_mid"] = (e, rng.normal(0, 0.5, 4000))
    # random spikes; seed 4 depends on the pruning loop's reset on a large
    # gap, seed 91 on a single-point group (from a window edge) being dropped
    for seed in (4, 91):
        rng = np.random.default_rng(seed)
        m = int(rng.integers(3000, 6000))
        e = np.abs(rng.normal(0, 0.02, m))
        for _ in range(int(rng.integers(2, 8))):
            s = int(rng.integers(300, m - 20))
            e[s:s + int(rng.integers(1, 40))] = rng.uniform(0.2, 1.2)
        out[f"random_spikes_{seed}"] = (e, rng.normal(0, 0.5, m))
    return out


GOLDEN = {
    "drop_inverse": ([(1104, 1374), (3290, 3499)], 481),
    "similar_spikes_prune": ([(2590, 2752), (2870, 3053), (3570, 3741),
                              (4270, 4426), (5180, 5319)], 816),
    "short_series": ([(305, 537)], 233),
    "early_and_mid": ([(500, 668), (3290, 3429)], 309),
    "random_spikes_4": ([(566, 813), (1793, 2044), (2660, 2729)], 570),
    "random_spikes_91": ([(4340, 4479), (5040, 5109)], 210),
}
for name, (e, v) in golden_series().items():
    res = dynamic_threshold(e, v)
    check_shapes(res, len(e))
    want_seqs, want_n = GOLDEN[name]
    assert res["sequences"] == want_seqs, (name, res["sequences"])
    assert int(res["flags"].sum()) == want_n, (name, int(res["flags"].sum()))
print("  PASS\n")

print("=" * 64)
print("ALL DYNAMIC THRESHOLD TESTS PASSED")
