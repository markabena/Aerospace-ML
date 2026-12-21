"""
Tests for src/run_mc_dropout.py on the mock data (tests/make_mock_data.py).
Needs torch; CPU only and tiny (l_s=20, 2 epochs, 5 MC samples).
Writes only to a temp dir, never to results/ or data/processed/.
"""
import contextlib
import io
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import numpy as np
import pandas as pd

from src import intervals
from src import run_mc_dropout as run

MOCK = HERE / "mock_data"
subprocess.run([sys.executable, str(HERE / "make_mock_data.py")], check=True,
               capture_output=True)
LABELS = MOCK / "labeled_anomalies.csv"
L_S, N_PRED = 20, 10

with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    kw = dict(seeds=(0, 1), n_samples=5, device="cpu", epochs=2, data_dir=MOCK,
              labels_path=LABELS, out_dir=tmp / "results", processed_dir=tmp / "proc",
              l_s=L_S, n_pred=N_PRED)

    print("=" * 64)
    print("TEST 1: full run writes weights, arrays and all result files")
    cov, cov_summary, calib = run.main(**kw)
    for seed in (0, 1):
        for chan in ("A-1", "A-2", "M-1", "M-2"):
            d = tmp / "proc" / f"seed{seed}" / chan
            assert (d / "model.pt").exists() and (d / "mc.npz").exists(), d
    assert not (tmp / "proc" / "seed0" / "U-1").exists()       # no label row, not run
    for name in ("u2_mc_runs.csv", "u2_coverage_channels.csv", "u2_coverage_summary.csv",
                 "u2_calibration_summary.csv"):
        assert (tmp / "results" / name).exists(), name
    runs = pd.read_csv(tmp / "results" / "u2_mc_runs.csv")
    assert len(runs) == 8 and set(runs["chan_id"]) == {"A-1", "A-2", "M-1", "M-2"}
    print("  ok")

    print("=" * 64)
    print("TEST 2: saved arrays have the expected shapes and sigma >= 0")
    with np.load(tmp / "proc" / "seed0" / "A-1" / "mc.npz") as f:
        assert f["test_mu"].shape == (500 - L_S,) == f["test_sigma"].shape == f["test_y"].shape
        assert (f["test_sigma"] >= 0).all() and len(f["val_mu"]) > 0
    print("  ok")

    print("=" * 64)
    print("TEST 3: one coverage row per (seed, label row, sigma, level); M-2 counted twice")
    per = len(run.VARIANTS) * len(intervals.CALIBRATION_LEVELS)
    assert len(cov) == 2 * 5 * per, len(cov)
    assert (cov["k_normal"] <= cov["n_normal"]).all() and (cov["k_anom"] <= cov["n_anom"]).all()
    # Every scorable point is normal or anomalous, never both.
    assert ((cov["n_normal"] + cov["n_anom"]) == 500 - L_S).all()
    # A-1 label [300, 349] + [499, 499] -> 51 anomalous scorable points.
    a1 = cov[(cov["chan_id"] == "A-1")]
    assert (a1["n_anom"] == 51).all()
    # M-1's label [10, 40] is partly inside the unscorable prefix (20 points).
    assert (cov[cov["chan_id"] == "M-1"]["n_anom"] == 21).all()
    # Wider level -> at least as many points covered.
    for _, g in cov.groupby(["seed", "label_row", "sigma"]):
        k = g.sort_values("level")["k_normal"].to_numpy()
        assert (np.diff(k) >= 0).all()
    # Adding the noise term can only widen intervals.
    m = cov.pivot_table(index=["seed", "label_row", "level"], columns="sigma",
                        values="k_normal")
    assert (m["mc+noise"] >= m["mc"]).all()
    print("  ok")

    print("=" * 64)
    print("TEST 4: summaries have mean and std rows and values in range")
    assert {"0", "1", "mean", "std"} <= set(cov_summary["seed"].astype(str))
    assert set(cov_summary["level"]) == set(intervals.NOMINAL_LEVELS)
    assert set(calib["spacecraft"]) == {"SMAP", "MSL", "ALL"}
    vals = calib[calib["seed"].isin(["0", "1"])]
    assert vals["calibration_error_normal"].between(0, 1).all()
    assert vals["event_f1_det"].between(0, 1).all()
    print("  ok")

    print("=" * 64)
    print("TEST 5: a rerun skips finished channels; --summarise-only gives the same numbers")
    cov2, _, calib2 = run.main(**kw)
    assert len(pd.read_csv(tmp / "results" / "u2_mc_runs.csv")) == 8      # nothing retrained
    cov3, _, calib3 = run.main(**kw, summarise_only=True)
    pd.testing.assert_frame_equal(cov, cov3)
    pd.testing.assert_frame_equal(calib, calib3)
    print("  ok")

    print("=" * 64)
    print("TEST 6: --summarise-only with nothing saved fails loudly")
    try:
        run.main(**{**kw, "processed_dir": tmp / "empty"}, summarise_only=True)
        raise AssertionError("no error on empty processed dir")
    except FileNotFoundError:
        pass
    print("  ok")

    print("=" * 64)
    print("TEST 7: the trivial baseline is the dropout-off forecast +/- its validation RMSE")
    with np.load(tmp / "proc" / "seed0" / "A-1" / "mc.npz") as f:
        s = np.sqrt(np.mean((f["val_y"] - f["val_det"]) ** 2))
        anom = intervals.label_mask(500, [(300, 349), (499, 499)], L_S)
        k = int((np.abs(f["test_y"] - f["test_det"]) <= intervals.z_for_level(0.9) * s)[~anom].sum())
    row = cov[(cov["seed"] == 0) & (cov["chan_id"] == "A-1") & (cov["sigma"] == "noise")
              & (cov["level"] == 0.9)]
    assert int(row["k_normal"].iloc[0]) == k
    print("  ok")

    print("=" * 64)
    print("TEST 8: --max-hours stops cleanly, a partial run warns, and a rerun finishes it")
    kw8 = {**kw, "out_dir": tmp / "r8", "processed_dir": tmp / "p8"}
    run.main(**{**kw8, "seeds": (0,)}, channels=["A-1"])
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        run.main(**kw8, max_hours=0)
    assert "STOPPED" in buf.getvalue() and "INCOMPLETE RUN" in buf.getvalue()
    assert len(list((tmp / "p8").glob("seed*/*/mc.npz"))) == 1
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        cov8, _, _ = run.main(**kw8)
    assert "INCOMPLETE" not in buf.getvalue()
    pd.testing.assert_frame_equal(cov, cov8)
    print("  ok")

    print("=" * 64)
    print("TEST 9: the runs log is still written on a drive that refuses file locks")

    def no_lock(*_):
        raise OSError(95, "Operation not supported")

    with mock.patch.object(run.fcntl, "flock", no_lock):
        for chan in ("A-1", "A-2"):
            run._append_run(tmp / "nolock.csv", {"seed": 0, "chan_id": chan})
    assert list(pd.read_csv(tmp / "nolock.csv")["chan_id"]) == ["A-1", "A-2"]
    print("  ok")

print("ALL RUN MC DROPOUT TESTS PASSED")
