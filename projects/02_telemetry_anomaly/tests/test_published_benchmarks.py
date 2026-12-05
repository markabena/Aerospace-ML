"""
Checks on results/t5_published_benchmarks.csv, the hand-entered table of
published SMAP/MSL results used in the T5 write-up.

The numbers themselves were copied by hand from each paper's own table (see
the `verified_from` column), so a script cannot prove them right. What it can
check is that the table is well formed:

* every row links to the paper on arXiv;
* every row says whether point-adjust was used, and which spacecraft;
* every number is a fraction between 0 and 1 (or blank: Kim et al. give F1
  only, no precision or recall);
* where WE computed F1 from the paper's precision and recall (Hundman et al.
  report F0.5 only), the F1 really is 2PR / (P + R).

We do NOT check the reported F0.5 against P and R: Hundman et al.'s printed
F0.5 does not follow from their printed P and R, and the table keeps the
paper's values exactly as printed.

Run from projects/02_telemetry_anomaly:  python tests/test_published_benchmarks.py
"""
import math
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import config  # noqa: E402

PATH = config.RESULTS_DIR / "t5_published_benchmarks.csv"
COLUMNS = ["source", "method", "spacecraft", "precision", "recall", "f1", "f1_how",
           "f05_reported", "point_adjust", "scoring", "threshold_rule", "data_setup",
           "table", "link", "verified_from"]
SOURCES = {"Hundman et al. 2018 (KDD)", "Xu et al. 2022 (ICLR), Anomaly Transformer",
           "Kim et al. 2022 (AAAI)"}

t = pd.read_csv(PATH)

print("TEST 1: columns and sources")
assert list(t.columns) == COLUMNS, list(t.columns)
assert set(t["source"]) == SOURCES, set(t["source"])
assert len(t) > 0
print("PASS")

print("TEST 2: links, point_adjust, spacecraft")
assert t["link"].str.startswith("https://arxiv.org/abs/").all()
assert set(t["point_adjust"]) <= {"yes", "no"}
assert set(t["spacecraft"]) <= {"SMAP", "MSL", "ALL"}
assert set(t["f1_how"]) <= {"reported", "computed from P and R"}
assert t["verified_from"].notna().all() and t["table"].notna().all()
print("PASS")

print("TEST 3: numbers are fractions in [0, 1] or blank")
for col in ("precision", "recall", "f1", "f05_reported"):
    vals = pd.to_numeric(t[col], errors="raise").dropna()
    assert ((vals >= 0) & (vals <= 1)).all(), col
assert t["f1"].notna().all()
print("PASS")

print("TEST 4: computed F1 equals 2PR/(P+R)")
comp = t[t["f1_how"] == "computed from P and R"]
assert len(comp) > 0
for _, r in comp.iterrows():
    p, rec = float(r["precision"]), float(r["recall"])
    assert math.isclose(r["f1"], 2 * p * rec / (p + rec), abs_tol=1e-6), r.to_dict()
print("PASS")

print("ALL PUBLISHED BENCHMARK TESTS PASSED")
