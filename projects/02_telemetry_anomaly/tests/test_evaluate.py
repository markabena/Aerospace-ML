import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import pandas as pd
from src import evaluate as ev


def flags_at(n, *ranges):
    """Boolean array of length n, True inside each inclusive (start, end)."""
    f = np.zeros(n, dtype=bool)
    for s, e in ranges:
        f[s:e + 1] = True
    return f


def counts(res):
    return (res["tp"], res["fp"], res["fn"])


print("=" * 64)
print("TEST 1: flags_to_sequences")
assert ev.flags_to_sequences(np.array([0, 1, 1, 0, 1], dtype=bool)) == [(1, 2), (4, 4)]
assert ev.flags_to_sequences(np.zeros(5, dtype=bool)) == []
assert ev.flags_to_sequences(np.ones(5, dtype=bool)) == [(0, 4)]
print("  PASS\n")

print("TEST 2: single-point overlap counts as a hit")
r = ev.event_counts(flags_at(100, (20, 20)), [(10, 20)])
assert counts(r) == (1, 0, 0), r
print("  PASS\n")

print("TEST 3: one prediction spanning two labels hits both")
r = ev.event_counts(flags_at(100, (15, 35)), [(10, 20), (30, 40)])
assert counts(r) == (2, 0, 0), r
print("  PASS\n")

print("TEST 4: two predictions inside one label count once")
r = ev.event_counts(flags_at(100, (12, 12), (30, 30)), [(10, 40)])
assert counts(r) == (1, 0, 0), r
print("  PASS\n")

print("TEST 5: prediction overlapping no label is FP, label is FN")
r = ev.event_counts(flags_at(100, (50, 55)), [(10, 20)])
assert counts(r) == (0, 1, 1), r
print("  PASS\n")

print("TEST 6: empty prediction")
r = ev.event_counts(np.zeros(100, dtype=bool), [(10, 20), (50, 60)])
assert counts(r) == (0, 0, 2), r
m = ev.prf(r["tp"], r["fp"], r["fn"])
assert m == {"precision": 0.0, "recall": 0.0, "f1": 0.0}, m
print("  PASS\n")

print("TEST 7: sequences at the array edges")
r = ev.event_counts(flags_at(100, (0, 0), (99, 99)), [(0, 5), (95, 99)])
assert r["tp"] == 2 and r["fp"] == 0 and r["fn"] == 0, r
print("  PASS\n")

print("TEST 8: flags shorter than label end raises ValueError")
for fn in (ev.event_counts, ev.pointwise_counts):
    try:
        fn(np.zeros(100, dtype=bool), [(90, 120)])
    except ValueError as e:
        assert "100" in str(e) and "121" in str(e), str(e)
    else:
        raise AssertionError("expected ValueError")
print("  PASS\n")

print("TEST 9: pointwise_counts")
r = ev.pointwise_counts(flags_at(100, (15, 24)), [(10, 19)])
assert counts(r) == (5, 5, 5), r
print("  PASS\n")

print("TEST 10: prf on a known case and zero denominators")
m = ev.prf(2, 1, 2)
assert abs(m["precision"] - 2 / 3) < 1e-12 and abs(m["recall"] - 0.5) < 1e-12
assert abs(m["f1"] - 2 * (2 / 3) * 0.5 / (2 / 3 + 0.5)) < 1e-12
assert ev.prf(0, 0, 0) == {"precision": 0.0, "recall": 0.0, "f1": 0.0}
print("  PASS\n")

print("TEST 11: score_channels sums per spacecraft and ALL")
df = pd.DataFrame({
    "chan_id": ["A-1", "A-2", "M-1"],
    "spacecraft": ["SMAP", "SMAP", "MSL"],
    "tp": [1, 1, 0], "fp": [0, 1, 0], "fn": [1, 0, 1],
})
out = ev.score_channels(df)
assert list(out["spacecraft"]) == ["SMAP", "MSL", "ALL"], out
allrow = out[out["spacecraft"] == "ALL"].iloc[0]
assert (allrow["tp"], allrow["fp"], allrow["fn"]) == (2, 1, 2)
assert abs(allrow["precision"] - 2 / 3) < 1e-12 and abs(allrow["recall"] - 0.5) < 1e-12
smap = out[out["spacecraft"] == "SMAP"].iloc[0]
assert (smap["tp"], smap["fp"], smap["fn"]) == (2, 1, 1)
print("  PASS\n")

print("TEST 12: score_channels keeps a row for an absent spacecraft")
out = ev.score_channels(df[df["spacecraft"] == "SMAP"])
msl = out[out["spacecraft"] == "MSL"].iloc[0]
assert (msl["tp"], msl["fp"], msl["fn"], msl["f1"]) == (0, 0, 0, 0.0)
assert list(out["spacecraft"]) == ["SMAP", "MSL", "ALL"]
print("  PASS\n")

print("TEST 13: n_test mismatch raises, match passes")
for fn in (ev.event_counts, ev.pointwise_counts):
    for bad in (750, 1200):  # scorable-part length and over-length
        try:
            fn(flags_at(bad, (500, 505)), [(500, 520)], n_test=1000)
        except ValueError as e:
            assert str(bad) in str(e) and "1000" in str(e), str(e)
        else:
            raise AssertionError("expected ValueError")
    fn(flags_at(1000, (500, 505)), [(500, 520)], n_test=1000)
print("  PASS\n")

print("TEST 14: pad_unscorable")
tail = flags_at(750, (10, 20), (749, 749))
padded = ev.pad_unscorable(tail, 1000)
assert len(padded) == 1000 and padded.dtype == bool
assert not padded[:250].any() and (padded[250:] == tail).all()
assert ev.pad_unscorable(np.zeros(7, dtype=bool), 10, window=3).shape == (10,)
print("  PASS\n")

print("TEST 15: pad_unscorable with the wrong length raises")
for bad in (1000, 749, 0):
    try:
        ev.pad_unscorable(np.zeros(bad, dtype=bool), 1000)
    except ValueError as e:
        assert str(bad) in str(e) and "750" in str(e), str(e)
    else:
        raise AssertionError("expected ValueError")
print("  PASS\n")

print("TEST 16: float flags raise TypeError; integer flags are accepted")
scores = np.zeros(100)
scores[15] = 0.7
for fn in (ev.event_counts, ev.pointwise_counts):
    try:
        fn(scores, [(10, 20)], n_test=100)
    except TypeError as e:
        assert "float" in str(e), str(e)
    else:
        raise AssertionError("expected TypeError")
for fn in (ev.flags_to_sequences, lambda f: ev.pad_unscorable(f, 100, window=10)):
    try:
        fn(np.zeros(90))
    except TypeError:
        pass
    else:
        raise AssertionError("expected TypeError")
ints = np.zeros(100, dtype=int)
ints[15] = 1
assert counts(ev.event_counts(ints, [(10, 20)], n_test=100)) == (1, 0, 0)
print("  PASS\n")

print("TEST 17: README worked example (n=1000)")
flags = flags_at(1000, (105, 108), (112, 115), (900, 910))
r = ev.event_counts(flags, [(100, 120), (500, 520)], n_test=1000)
assert counts(r) == (1, 1, 1), r
m = ev.prf(r["tp"], r["fp"], r["fn"])
assert m == {"precision": 0.5, "recall": 0.5, "f1": 0.5}, m
print("  PASS\n")

print("TEST 18: point_adjust_counts basics")
# one hit inside a 10-point label credits all 10
f = flags_at(100, (15, 15), (60, 60))
assert ev.point_adjust_counts(f, [(10, 19)], n_test=100) == {"tp": 10, "fp": 1, "fn": 0}
assert ev.pointwise_counts(f, [(10, 19)], n_test=100) == {"tp": 1, "fp": 1, "fn": 9}
# no flag touches the label: nothing changes
f = flags_at(100, (60, 60))
assert ev.point_adjust_counts(f, [(10, 19)], n_test=100) == {"tp": 0, "fp": 1, "fn": 10}
print("  PASS\n")

print("TEST 19: point_adjust_counts, touching and overlapping sequences")
f = flags_at(100, (12, 12))
assert ev.point_adjust_counts(f, [(10, 20), (21, 30)], n_test=100) == {"tp": 11, "fp": 0, "fn": 10}
assert ev.point_adjust_counts(f, [(10, 20), (15, 25)], n_test=100)["tp"] == 11
print("  PASS\n")

print("TEST 20: point_adjust_counts credits a sequence starting in the prefix")
f = flags_at(1000, (260, 260))
assert ev.point_adjust_counts(f, [(200, 400)], n_test=1000) == {"tp": 201, "fp": 0, "fn": 0}
print("  PASS\n")

print("TEST 21: point_adjust_counts validates like pointwise_counts")
for bad in (750, 1200):
    try:
        ev.point_adjust_counts(flags_at(bad, (500, 505)), [(500, 520)], n_test=1000)
    except ValueError as e:
        assert str(bad) in str(e) and "1000" in str(e), str(e)
    else:
        raise AssertionError("expected ValueError")
try:
    ev.point_adjust_counts(np.zeros(100, dtype=bool), [(90, 120)])
except ValueError:
    pass
else:
    raise AssertionError("expected ValueError")
try:
    ev.point_adjust_counts(np.zeros(100), [(10, 20)], n_test=100)
except TypeError:
    pass
else:
    raise AssertionError("expected TypeError")
print("  PASS\n")

print("TEST 22: point_adjust_counts with nothing flagged or nothing labelled")
z = np.zeros(100, dtype=bool)
assert ev.point_adjust_counts(z, [], n_test=100) == {"tp": 0, "fp": 0, "fn": 0}
assert ev.point_adjust_counts(z, [(10, 19), (50, 54)], n_test=100) == {"tp": 0, "fp": 0, "fn": 15}
f = flags_at(100, (5, 6))
assert ev.point_adjust_counts(f, [], n_test=100) == {"tp": 0, "fp": 2, "fn": 0}
inp = flags_at(100, (15, 15))
ev.point_adjust_counts(inp, [(10, 19)], n_test=100)
assert inp.sum() == 1  # the caller's flags are not modified
print("  PASS\n")

print("TEST 23: fbeta")
assert round(ev.fbeta(0.875, 0.8, 0.5), 3) == 0.859
m = ev.prf(2, 1, 2)
assert abs(ev.fbeta(m["precision"], m["recall"], 1) - m["f1"]) < 1e-12
assert ev.fbeta(0, 0, 0.5) == 0.0
print("  PASS\n")

print("=" * 64)
print("ALL EVALUATION TESTS PASSED")
