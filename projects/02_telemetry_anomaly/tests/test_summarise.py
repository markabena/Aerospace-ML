import sys
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd

from src import summarise_data as sd

MOCK = Path(__file__).resolve().parent / "mock_data"
LABELS = MOCK / "labeled_anomalies.csv"

print("=" * 60)
print("TEST 1: mock run flags (output goes to a temp dir, not results/)")
with tempfile.TemporaryDirectory() as tmp:
    summary, table = sd.main(data_dir=MOCK, labels_path=LABELS,
                             out_dir=tmp, make_plot=True)
    assert (Path(tmp) / "t1_channels.csv").exists()
    assert (Path(tmp) / "t1_data_summary.csv").exists()
    assert (Path(tmp) / "t1_examples.png").exists()
    assert (Path(tmp) / "t1_file_label_check.csv").exists()
    check = pd.read_csv(Path(tmp) / "t1_file_label_check.csv", keep_default_na=False)
flags = dict(zip(table["chan_id"], table["flags"]))
assert "overlapping_labels" in flags["A-2"].split(";"), flags
assert "prefix_only_event" in flags["M-1"].split(";"), flags
assert flags["A-1"] == "", flags
assert len(table) == 5
print("  PASS\n")

print("TEST 2: summary counts")
all_row = summary[summary["spacecraft"] == "ALL"].iloc[0]
assert list(summary["spacecraft"]) == ["SMAP", "MSL", "ALL"]
assert all_row["channels"] == 5 and all_row["anomaly_sequences"] == 7
assert all_row["distinct_channels"] == 4
assert all_row["events_in_prefix"] == 2 and all_row["flagged_channels"] == 3
print("  PASS\n")

print("TEST 2b: duplicated id gets duplicate + cross-row overlap flags")
m2 = table[table["chan_id"] == "M-2"]
assert len(m2) == 2
for fl in m2["flags"]:
    assert {"duplicate_chan_id", "overlapping_labels"} <= set(fl.split(";")), fl
msl = summary[summary["spacecraft"] == "MSL"].iloc[0]
assert msl["distinct_channels"] < msl["channels"], msl
assert msl["channels"] == 3 and msl["distinct_channels"] == 2
assert msl["flagged_channels"] == 2  # M-1 and M-2 (distinct)
print("  PASS\n")

print("TEST 2c: file/label check reports the unlabelled channel U-1")
assert list(check.columns) == ["chan_id", "in_train", "in_test", "in_labels", "note"]
u1 = check[check["chan_id"] == "U-1"].iloc[0]
assert u1["in_train"] and u1["in_test"] and not u1["in_labels"], u1
assert "no labels" in u1["note"], u1["note"]
assert list(check.loc[check["note"] != "", "chan_id"]) == ["U-1"], check
assert len(check) == 5 and check["in_labels"].sum() == 4
assert "U-1" not in set(table["chan_id"])  # table still has label rows only
print("  PASS\n")

print("TEST 3: shape_flags conditions")
f = sd.shape_flags([(10, 40), (300, 600)], 400, 500, 5, 6, 480)
assert set(f) == {"width_mismatch", "num_values_mismatch",
                  "label_out_of_range", "prefix_only_event"}, f
assert "duplicate_chan_id" in sd.shape_flags([(300, 310)], 400, 500, 5, 5, 500, True)
assert sd.shape_flags([(300, 310)], 400, 500, 5, 5, 500) == []
print("  PASS\n")

print("=" * 60)
print("ALL SUMMARY TESTS PASSED")
