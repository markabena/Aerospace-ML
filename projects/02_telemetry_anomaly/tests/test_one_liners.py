"""Checks for the Wu & Keogh one-liner rules and their runner (numpy + pandas only)."""
import subprocess
import sys
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np

from src import config
from src import data_loader as dl
from src import one_liners as ol
from src import run_one_liners as ro

HERE = Path(__file__).resolve().parent
MOCK = HERE / "mock_data"
LABELS = MOCK / "labeled_anomalies.csv"
subprocess.run([sys.executable, str(HERE / "make_mock_data.py")], check=True,
               stdout=subprocess.DEVNULL)

print("=" * 64)
print("TEST 1: identical_run_length")
assert ol.identical_run_length([1, 1, 2, 2, 2, 3]).tolist() == [1, 2, 1, 2, 3, 1]
assert ol.identical_run_length([]).tolist() == []
assert ol.identical_run_length([5.0]).tolist() == [1]
assert ol.identical_run_length([np.nan, np.nan, 1.0]).tolist() == [1, 1, 1]
assert ol.identical_run_length([0.0, 0.0, 0.0, 0.0]).tolist() == [1, 2, 3, 4]
print("  PASS\n")

print("TEST 2: frozen3 flags the third identical value onwards, nothing else")
f = ol.frozen3([0.1, 0.2, 0.2, 0.2, 0.2, 0.3, 0.3])
assert np.flatnonzero(f).tolist() == [3, 4], f
assert not ol.frozen3([0.0, 1.0, 0.0, 1.0]).any()
print("  PASS\n")

print("TEST 3: frozen_train uses the longest train run as the bar")
train = [0.0, 0.0, 0.0, 1.0, 2.0]          # longest run 3
assert ol.max_train_run(train) == 3
f = ol.frozen_train(train, [5.0, 5.0, 5.0, 5.0, 6.0])
assert np.flatnonzero(f).tolist() == [3], f
assert not ol.frozen_train(np.zeros(50), np.zeros(40)).any()   # constant train: never flags
print("  PASS\n")

print("TEST 4: jump_train uses the largest train step as the bar")
train = [0.0, 0.1, 0.3, 0.2]               # largest step 0.2
assert np.isclose(ol.max_train_step(train), 0.2)
f = ol.jump_train(train, [0.0, 0.1, 0.6, 0.6, 0.4])
assert np.flatnonzero(f).tolist() == [2], f   # step 0.5; the 0.2 step at 4 is not above the bar
assert not ol.jump_train(train, [9.0])[0]       # index 0 never flagged
assert ol.max_train_step([1.0]) == 0.0
print("  PASS\n")

print("TEST 5: causality: changing the future never changes past flags")
rng = np.random.default_rng(0)
tr = np.round(rng.normal(size=300), 1)
te = np.round(rng.normal(size=300), 1)
te2 = te.copy()
te2[200:] = 7.0
for m in ol.METHODS:
    a, b = ol.flags(m, tr, te), ol.flags(m, tr, te2)
    assert (a[:200] == b[:200]).all(), m
print("  PASS\n")

print("TEST 6: either == frozen_train OR jump_train; unknown method raises")
assert (ol.flags("either", tr, te) == (ol.frozen_train(tr, te) | ol.jump_train(tr, te))).all()
try:
    ol.flags("magic", tr, te)
    raise AssertionError("unknown method accepted")
except ValueError:
    pass
print("  PASS\n")

print("TEST 7: blank_prefix leaves the input alone and blanks SCORE_WINDOW points")
x = np.ones(config.SCORE_WINDOW + 5, dtype=bool)
y = ro.blank_prefix(x)
assert x.all() and not y[:config.SCORE_WINDOW].any() and y[config.SCORE_WINDOW:].all()
print("  PASS\n")

print("TEST 8: main on mock data (temp dir, never results/)")
with tempfile.TemporaryDirectory() as tmp:
    channels, summary = ro.main(data_dir=MOCK, labels_path=LABELS, out_dir=tmp)
    for name in ("b1_one_liners_channels.csv", "b1_one_liners_summary.csv"):
        assert (Path(tmp) / name).exists(), name
labels = dl.load_labels(LABELS)
assert len(channels) == len(labels) * len(ol.METHODS), len(channels)
sub = channels[(channels["chan_id"] == "M-2") & (channels["method"] == "either")]
assert sub["label_row"].nunique() == 2
n_seq = int(labels["sequences"].map(len).sum())
for m in ol.METHODS:
    s = summary[summary["method"] == m]
    assert list(s["spacecraft"]) == ["SMAP", "MSL", "ALL"], s
    allrow = s[s["spacecraft"] == "ALL"].iloc[0]
    assert allrow["tp"] + allrow["fn"] == n_seq
    assert 0.0 <= allrow["f0_5"] <= 1.0
print("  PASS\n")

print("TEST 9: an injected freeze and an injected jump are caught as events")
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    for split in ("train", "test"):
        (root / split).mkdir()
    rng = np.random.default_rng(1)
    train_arr = np.zeros((400, 2)); train_arr[:, 0] = rng.normal(0, 0.1, 400)
    test_arr = np.zeros((600, 2)); test_arr[:, 0] = rng.normal(0, 0.1, 600)
    test_arr[300:340, 0] = 0.25            # frozen for 40 points
    test_arr[500, 0] = 50.0                # huge jump
    np.save(root / "train" / "X-1.npy", train_arr)
    np.save(root / "test" / "X-1.npy", test_arr)
    (root / "labels.csv").write_text(
        'chan_id,spacecraft,anomaly_sequences,class,num_values\n'
        'X-1,SMAP,"[[300, 339], [500, 500]]","[contextual, point]",600\n')
    ch, _ = ro.main(data_dir=root, labels_path=root / "labels.csv", out_dir=root / "out")
    fz = ch[ch["method"] == "frozen_train"].iloc[0]
    jp = ch[ch["method"] == "jump_train"].iloc[0]
    ei = ch[ch["method"] == "either"].iloc[0]
    assert fz["tp"] >= 1 and jp["tp"] >= 1, (fz, jp)
    assert ei["tp"] == 2 and ei["fn"] == 0, ei
print("  PASS\n")

print("ALL ONE-LINER TESTS PASSED")
