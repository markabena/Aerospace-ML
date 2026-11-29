import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src import data_loader as dl

MOCK = Path(__file__).resolve().parent / "mock_data"
LABELS = MOCK / "labeled_anomalies.csv"

print("=" * 60)
print("TEST 1: parse_sequences")
assert dl.parse_sequences("[[2149, 2349], [4536, 4844]]") == [(2149, 2349), (4536, 4844)]
assert dl.parse_sequences("[[5300, 5747]]") == [(5300, 5747)]
print("  PASS\n")

print("TEST 2: load_labels on mock data")
labels = dl.load_labels(LABELS)
assert len(labels) == 5
counts = labels["spacecraft"].value_counts().to_dict()
assert counts == {"SMAP": 2, "MSL": 3}, counts
for seqs in labels["sequences"]:
    assert isinstance(seqs, list)
    for s in seqs:
        assert isinstance(s, tuple) and len(s) == 2
        assert all(isinstance(v, int) for v in s)
assert list(labels["chan_id"]) == ["A-1", "A-2", "M-1", "M-2", "M-2"]
assert labels.loc[0, "classes"] == ["contextual", "point"]
assert int(labels.loc[0, "num_values"]) == 500
print("  PASS\n")

print("TEST 3: load_channel shapes and value range")
train, test = dl.load_channel("A-1", data_dir=MOCK)
assert train.ndim == 2 and test.ndim == 2
assert train.shape[1] == 5 and test.shape[1] == 5
assert train[:, 0].min() >= -1 and train[:, 0].max() <= 1
assert test[:, 0].min() >= -1 and test[:, 0].max() <= 1
print(f"  train {train.shape}, test {test.shape}. PASS\n")

print("TEST 4: overlapping_labels_kept")
a2 = labels[labels.chan_id == "A-2"].iloc[0]
assert a2["sequences"] == [(100, 200), (150, 250)]
print("  PASS\n")

print("TEST 5: missing channel raises FileNotFoundError")
try:
    dl.load_channel("Z-9", data_dir=MOCK)
    raise AssertionError("expected FileNotFoundError")
except FileNotFoundError as e:
    assert "README" in str(e)
print("  PASS\n")

print("TEST 6: channels()")
assert dl.channels("MSL", labels=labels) == ["M-1", "M-2", "M-2"]
assert dl.channels("SMAP", labels=labels) == ["A-1", "A-2"]
assert dl.channels(labels=labels) == ["A-1", "A-2", "M-1", "M-2", "M-2"]
print("  PASS\n")

print("ALL LOADER TESTS PASSED")
