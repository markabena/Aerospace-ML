"""End-to-end check of src/run_int8_sweep.py on a tiny made-up channel (needs torch).
Run from the project folder: python tests/test_run_int8_sweep.py"""
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd
import torch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import p1, run_fp32_sweep as engine, run_int8_sweep as sweep  # noqa: E402

N_COLS = 3


def make(root):
    rng = np.random.default_rng(0)
    for split, n in (("train", 700), ("test", 600)):
        (root / "raw" / split).mkdir(parents=True)
        for chan in ("X-1", "X-2"):
            np.save(root / "raw" / split / f"{chan}.npy", rng.uniform(-1, 1, (n, N_COLS)))
    (root / "raw" / "labeled_anomalies.csv").write_text(
        "chan_id,spacecraft,anomaly_sequences,class,num_values\n"
        'X-1,SMAP,"[[400, 420]]",[point],600\nX-2,MSL,"[[300, 310]]",[point],600\n')
    Forecaster = p1.load("lstm_forecaster")["lstm_forecaster"].Forecaster
    for seed in (0, 1):
        for chan in ("X-1", "X-2"):
            d = root / "weights" / f"seed{seed}" / chan
            d.mkdir(parents=True)
            torch.manual_seed(seed)
            torch.save(Forecaster(N_COLS).state_dict(), d / "model.pt")


def run(root, out):
    engine.N_PROBE, engine.N_VAL, engine.N_SAMPLES = 5, 6, 4       # small, so the test is quick
    return sweep.main(seeds=(0, 1), channels=["X-1", "X-2"], weight_bits=(0, 7), bias_bits=(3, 30), n_weight=2, n_bias=1,
                      n_dense=1, data_dir=root / "raw", weights_dir=root / "weights",
                      work_dir=root / out, results_dir=root / f"{out}_res", workers=1)


def test_sweep():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        make(root)
        df = run(root, "a")
        assert len(df) == 2 * 2 * (1 + 2 * (2 + 1) + 2 * 1)        # clean row + faults
        clean = df[df["mode"] == "clean"]
        assert len(clean) == 4 and (clean["outcome"] == "negligible").all()
        assert (clean["sigma_ratio"] == 1).all() and not clean["checksum_alarm"].any()
        assert not clean["weight_range_alarm"].any()
        faults = df[df["mode"] != "clean"]
        assert faults["checksum_alarm"].all()                    # trivial baseline sees all
        one = faults[faults["mode"] == "single"].iloc[0]
        assert one["value_before"] != one["value_after"] and one["n_flips"] == 1

        assert clean[["fp32_tp", "fp32_fp", "fp32_fn"]].notna().all().all()
        assert set(faults.loc[faults["kind"] == "bias", "bit"]) == {3, 30}
        w = faults[(faults["mode"] == "single") & (faults["kind"] == "weight")]
        assert w["value_after"].between(-128, 127).all()             # stored integers

        # A finished model is skipped, and a rerun from scratch gives the same numbers.
        stamp = {p: p.stat().st_mtime_ns for p in (root / "a").rglob("*.csv")}
        run(root, "a")
        assert stamp == {p: p.stat().st_mtime_ns for p in (root / "a").rglob("*.csv")}
        pd.testing.assert_frame_equal(df, run(root, "b"))
        assert (root / "a_res" / "f5_int8_faults.csv").exists()


if __name__ == "__main__":
    test_sweep()
    print("ALL SWEEP TESTS PASSED")
