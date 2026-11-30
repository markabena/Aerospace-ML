"""
Tests for the strictly causal threshold (src/causal_threshold.py).

Synthetic numpy data only, so this script always runs (no torch, no real
dataset). The key test compares the fast version with the literal
definition: run the published dynamic_threshold on every prefix and keep
its verdict for the newest point.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import warnings
import numpy as np
from src.causal_threshold import causal_flags
from src.dynamic_threshold import dynamic_threshold

warnings.filterwarnings("ignore")  # near-constant windows warn in numpy, as published


def make_series(m, seed, bumps, dips=(), wiggle=0.5):
    """Noisy non-negative errors with bumps (big errors) and dips (quiet
    stretches), plus telemetry values."""
    rng = np.random.default_rng(seed)
    e = np.abs(rng.normal(0.05, 0.01, m))
    for s, w, h in bumps:
        e[s:s + w] = h
    for s, w in dips:
        e[s:s + w] = 0.001
    v = rng.normal(0, wiggle, m)
    return e, v


def brute_force(e, v):
    """The definition: the newest-point flag of the published threshold on
    each prefix."""
    return np.array([dynamic_threshold(e[:k + 1], v[:k + 1])["flags"][-1]
                     for k in range(len(e))])


def check_equal(name, e, v, ks=None, expect=()):
    fast = causal_flags(e, v)
    if ks is None:
        slow = brute_force(e, v)
    else:
        slow = np.array([dynamic_threshold(e[:k + 1], v[:k + 1])["flags"][-1]
                         for k in ks])
        fast = fast[ks]
    bad = np.flatnonzero(fast != slow)
    assert len(bad) == 0, (name, "first mismatches", (np.array(ks)[bad] if ks is not None else bad)[:10])
    # Where the bumps are designed to be detected, the brute-force flags
    # must not be empty (otherwise "equal" would only mean "both all False").
    if ks is None:
        for lo, hi in expect:
            assert slow[lo:hi].any(), (name, "no brute-force flags in", (lo, hi))
    print(f"  {name}: {len(slow)} prefixes equal, {int(slow.sum())} flagged")
    return fast


print("=" * 64)
print("TEST 1: equivalence with the brute-force definition")
print("=" * 64)
# Length 2,600: bumps and a dip, passes the 2,100 / 2,170 / 2,500 boundaries.
e1, v1 = make_series(2600, 1, [(700, 40, 0.6), (1500, 30, 0.45), (2300, 50, 0.7)],
                     dips=[(1100, 80)])
check_equal("len 2600", e1, v1, expect=[(700, 900), (1500, 1600), (2300, 2500)])
# Length 900: short-series regimes (< 1,800) and the start fill for L < 500.
e2, v2 = make_series(900, 2, [(300, 30, 0.5), (600, 40, 0.7)], dips=[(450, 60)])
check_equal("len 900", e2, v2, expect=[(300, 450), (600, 760)])
# Length 60 (below and above batch_size = 70).
e3, v3 = make_series(60, 3, [(40, 5, 0.6)])
check_equal("len 60", e3, v3)
# Scale checks bind: errors tiny compared with a wide value range, so the
# "scale of errors vs values" test decides.
e4, v4 = make_series(1200, 4, [(500, 30, 0.2), (900, 30, 0.12)], wiggle=40.0)
e4 = e4 * 0.01
check_equal("scale checks bind", e4, v4)
# Scale checks bind on one bump but not the other: a small bump (smoothed
# peak under 0.05) is blocked, a big one is flagged.
e4b, v4b = make_series(1500, 9, [(400, 40, 0.06), (1000, 40, 0.8)], wiggle=1.0)
e4b = e4b * 0.1
e4b[1000:1040] = 0.8
fast4b = check_equal("scale check blocks small bump only", e4b, v4b)
assert fast4b[1000:1100].any() and not fast4b[400:520].any()
# Constant stretch: zero-variance windows (all errors identical).
e5, v5 = make_series(900, 5, [(700, 30, 0.6)])
e5[:450] = 0.05
check_equal("constant start", e5, v5, expect=[(700, 860)])
e6, v6 = make_series(2400, 6, [(2200, 30, 0.6)])
e6[:] = 0.05
e6[2200:2230] = 0.6
check_equal("constant then bump", e6, v6, expect=[(2200, 2300)])
# Longer series, sampled: crosses 2,099/2,100/2,169/2,170 and several
# full windows, in both the l_s and 2*l_s ignore regimes.
e7, v7 = make_series(3300, 7, [(800, 40, 0.5), (2150, 40, 0.8), (2900, 40, 0.65)],
                     dips=[(1800, 80)])
boundary = list(range(0, 520, 7)) + [1799, 1800, 2098, 2099, 2100, 2101, 2168, 2169,
                                     2170, 2171, 2239, 2240, 2241, 2499, 2500, 2501]
rng = np.random.default_rng(70)
ks = sorted(set(boundary) | set(int(x) for x in rng.integers(520, 3300, 150)))
check_equal("len 3300 (sampled k incl. boundaries)", e7, v7, ks=ks)
print("  PASS\n")

print("=" * 64)
print("TEST 2: causality (changing the future never changes the past)")
print("=" * 64)
base_flags = causal_flags(e1, v1)
rng = np.random.default_rng(20)
for k in sorted(int(x) for x in rng.integers(0, 2600, 20)):
    e_alt, v_alt = e1.copy(), v1.copy()
    e_alt[k + 1:] = rng.uniform(0.5, 5.0, len(e_alt) - k - 1)
    v_alt[k + 1:] = rng.normal(0, 3.0, len(v_alt) - k - 1)
    alt = causal_flags(e_alt, v_alt)
    assert np.array_equal(alt[:k + 1], base_flags[:k + 1]), k
    # Same thing by truncation: running on the prefix only gives the same.
    cut = causal_flags(e1[:k + 1], v1[:k + 1])
    assert np.array_equal(cut, base_flags[:k + 1]), k
print("  PASS\n")

print("=" * 64)
print("TEST 3: output type, length, and short series")
print("=" * 64)
for e, v in [(e1, v1), (e2, v2), (e3, v3)]:
    out = causal_flags(e, v)
    assert out.dtype == bool and out.shape == (len(e),)
short = causal_flags(np.full(69, 0.5), np.zeros(69))
assert short.dtype == bool and short.shape == (69,) and not short.any()
assert not causal_flags(e3, v3)[:69].any()
empty = causal_flags(np.array([]), np.array([]))
assert empty.shape == (0,) and empty.dtype == bool
try:
    causal_flags(np.zeros(5), np.zeros(4))
    raise AssertionError("expected ValueError")
except ValueError:
    pass
print("  PASS\n")

print("=" * 64)
print("TEST 4: look-ahead removal never backdates a detection")
print("=" * 64)
e8, v8 = make_series(3000, 8, [(1400, 60, 0.7), (2400, 40, 0.8)])
pub = dynamic_threshold(e8, v8)
cau = causal_flags(e8, v8)
assert pub["sequences"], "published threshold should flag the bumps"
assert cau.any(), "causal threshold should still flag something"
for s, e in pub["sequences"]:
    # Causal flags inside a published sequence start no earlier than it.
    inside = np.flatnonzero(cau[max(0, s - 400):e + 1]) + max(0, s - 400)
    if len(inside):
        first_causal = inside[0]
        # Any causal flag before s would be a backdated detection of this
        # sequence; it must belong to a different (earlier) published one.
        assert first_causal >= s or any(s2 <= first_causal <= e2
                                        for s2, e2 in pub["sequences"]), (s, first_causal)
first_pub, first_cau = pub["sequences"][0][0], int(np.flatnonzero(cau)[0])
assert first_cau >= first_pub, (first_cau, first_pub)
print(f"  published starts at {first_pub}, causal starts at {first_cau}")
print("  PASS\n")

print("=" * 64)
print("ALL CAUSAL THRESHOLD TESTS PASSED")
