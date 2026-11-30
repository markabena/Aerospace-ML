"""Tests for src/compare_methods.py (pandas only, temp dirs, no real results)."""
import sys
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd

from src import compare_methods as cm

SC = ["SMAP", "MSL", "ALL"]
BASE_COLS = ["method", "spacecraft", "tp", "fp", "fn", "precision", "recall", "f1",
             "point_precision", "point_recall", "point_f1"]


def write_baseline(path, offset):
    rows = []
    for m_i, method in enumerate(["zscore", "iforest"]):
        for s_i, sc in enumerate(SC):
            v = offset + 0.1 * m_i + 0.01 * s_i
            rows.append([method, sc, 10 + s_i, 20 + s_i, 30 + s_i, v, v + 0.001, v + 0.002,
                         0.5, 0.5, v + 0.003])
    pd.DataFrame(rows, columns=BASE_COLS).to_csv(path, index=False)


def write_seeded(path, offset):
    rows = []
    for s_i, sc in enumerate(SC):
        for seed in (0, 1):
            rows.append([seed, sc, 50, 5 + seed, 6, 7, 0.5, 0.5, offset + 0.1 * s_i + seed, 0.2])
        rows.append(["mean", sc, 50, 5.5, 6.0, 7.0, 0.55, 0.55, offset + 0.1 * s_i + 0.5, 0.25])
        rows.append(["std", sc, 0, 0.7, 0.0, 0.0, 0.05, 0.05, 0.707, 0.03])
    pd.DataFrame(rows, columns=["seed", "spacecraft", "n_label_rows", "tp", "fp", "fn",
                                "precision", "recall", "f1", "point_f1"]).to_csv(path, index=False)


def make_inputs(d):
    d = Path(d)
    write_baseline(d / "t2_baselines_summary.csv", 0.1)
    write_baseline(d / "t3_dynamic_baselines_summary.csv", 0.4)
    write_seeded(d / "t3_lstm_summary.csv", 1.0)
    write_seeded(d / "t4_ae_summary.csv", 2.0)


print("TEST 1: 18 rows in order, columns, values")
with tempfile.TemporaryDirectory() as tmp:
    make_inputs(tmp)
    out = Path(tmp) / "out"
    table = cm.main(results_dir=tmp, out_dir=out)
    assert (out / "t4_comparison.csv").exists()
    assert list(table.columns) == cm.OUT_COLUMNS
    assert len(table) == 18
    got = list(zip(table["detector"], table["threshold"], table["spacecraft"]))
    want = [(d, t, s) for d, t in [(cm.ZSCORE, cm.FIXED), (cm.IFOREST, cm.FIXED),
                                   (cm.ZSCORE, cm.DYNAMIC), (cm.IFOREST, cm.DYNAMIC),
                                   (cm.LSTM, cm.DYNAMIC), (cm.AE, cm.DYNAMIC)] for s in SC]
    assert got == want, got
    # baselines
    z = table.iloc[0]
    assert z["n_seeds"] == 1 and pd.isna(z["f1_std"]) and pd.isna(z["precision_std"])
    assert abs(z["f1"] - 0.102) < 1e-9 and z["tp"] == 10
    iforest_dyn_msl = table.iloc[10]
    assert abs(iforest_dyn_msl["f1"] - (0.4 + 0.1 + 0.01 + 0.002)) < 1e-9
    # LSTM ALL (row index 14): mean and std rows
    lstm_all = table[(table.detector == cm.LSTM) & (table.spacecraft == "ALL")].iloc[0]
    assert abs(lstm_all["f1"] - (1.0 + 0.2 + 0.5)) < 1e-12
    assert abs(lstm_all["f1_std"] - 0.707) < 1e-12
    assert lstm_all["n_seeds"] == 2 and lstm_all["tp"] == 5.5 and lstm_all["fp"] == 6.0
    ae_smap = table[(table.detector == cm.AE) & (table.spacecraft == "SMAP")].iloc[0]
    assert abs(ae_smap["f1"] - 2.5) < 1e-12 and abs(ae_smap["point_f1_std"] - 0.03) < 1e-12
    back = pd.read_csv(out / "t4_comparison.csv")
    assert len(back) == 18

print("TEST 2: missing t4_ae_summary.csv raises FileNotFoundError naming it")
with tempfile.TemporaryDirectory() as tmp:
    make_inputs(tmp)
    (Path(tmp) / "t4_ae_summary.csv").unlink()
    try:
        cm.main(results_dir=tmp, out_dir=Path(tmp) / "out")
    except FileNotFoundError as e:
        assert "t4_ae_summary.csv" in str(e), e
    else:
        raise AssertionError("expected FileNotFoundError")

print("ALL COMPARE TESTS PASSED")
