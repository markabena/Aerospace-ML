import subprocess
import sys
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import pandas as pd

from src import data_loader as dl
from src import evaluate as ev
from src import run_baselines as rb

HERE = Path(__file__).resolve().parent
MOCK = HERE / "mock_data"
LABELS = MOCK / "labeled_anomalies.csv"
subprocess.run([sys.executable, str(HERE / "make_mock_data.py")], check=True,
               stdout=subprocess.DEVNULL)

print("=" * 64)
print("TEST 1: main on mock data (temp dir, never results/)")
with tempfile.TemporaryDirectory() as tmp:
    channels, summary = rb.main(data_dir=MOCK, labels_path=LABELS,
                                out_dir=tmp, make_plot=True)
    for name in ("t2_baselines_channels.csv", "t2_baselines_summary.csv",
                 "t2_example_scores.png"):
        assert (Path(tmp) / name).exists(), name
assert len(channels) == 10, len(channels)
assert set(channels["method"]) == {"zscore", "iforest"}
print("  PASS\n")

print("TEST 2: duplicate M-2 rows keep distinct label_row")
for m in ("zscore", "iforest"):
    sub = channels[(channels["method"] == m) & (channels["chan_id"] == "M-2")]
    assert len(sub) == 2 and sub["label_row"].nunique() == 2, sub
print("  PASS\n")

print("TEST 3: summary shape and ALL tp+fn equals label sequences")
labels = dl.load_labels(LABELS)
n_seq = int(labels["sequences"].map(len).sum())
for m in ("zscore", "iforest"):
    s = summary[summary["method"] == m]
    assert list(s["spacecraft"]) == ["SMAP", "MSL", "ALL"], s
    allrow = s[s["spacecraft"] == "ALL"].iloc[0]
    assert allrow["tp"] + allrow["fn"] == n_seq, (allrow["tp"], allrow["fn"], n_seq)
print("  PASS\n")

print("TEST 4: flags_from_scores")
f = rb.flags_from_scores(np.full(500, np.nan), 0.5, 500)
assert f.shape == (500,) and not f.any()
f = rb.flags_from_scores(np.arange(200, dtype=float), -1.0, 200)
assert f.shape == (200,) and not f.any()
f = rb.flags_from_scores(np.arange(500, dtype=float), 299.5, 500)
f2 = rb.flags_from_scores(np.where(np.arange(500) == 300, 9.0, 0.0), 0.5, 500)
assert np.flatnonzero(f2).tolist() == [300]
assert f.shape == (500,) and np.flatnonzero(f).tolist() == list(range(300, 500))
print("  PASS\n")

print("TEST 5: short_test_all_false")
f = rb.flags_from_scores(np.zeros(100), 0.5, 100)
assert len(f) == 100 and not f.any()
r = ev.event_counts(f, [(10, 20)], n_test=100)
assert (r["tp"], r["fp"], r["fn"]) == (0, 0, 1), r
print("  PASS\n")

print("TEST 6: unknown method raises ValueError")
try:
    rb.score_channel(np.zeros((400, 5)), np.zeros((500, 5)), "bogus")
    raise AssertionError("no error")
except ValueError:
    pass
print("  PASS\n")

print("TEST 7: score_channel returns finite threshold, test-length scores")
train, test = dl.load_channel("A-1", MOCK)
for m in ("zscore", "iforest"):
    sc, thr = rb.score_channel(train, test, m)
    assert sc.shape == (len(test),) and np.isfinite(thr)
print("  PASS\n")

print("TEST 8: scorable_test_scores length and slice")
train, test = dl.load_channel("A-1", MOCK)
for m in ("zscore", "iforest"):
    s = rb.scorable_test_scores(train, test, m)
    full = rb.score_channel(train, test, m)[0]
    assert len(s) == len(test) - 250, (len(s), len(test))
    assert np.array_equal(s, full[250:], equal_nan=True)
assert len(rb.scorable_test_scores(train, test[:100], "zscore")) == 0
print("  PASS\n")

print("ALL BASELINE TESTS PASSED")
