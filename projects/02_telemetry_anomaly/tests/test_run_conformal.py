"""
Tests for src/run_conformal.py on small made-up mc.npz files (no torch, no data).
Writes only to a temp dir.
"""
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import numpy as np
import pandas as pd

from src import run_conformal as run
from src import run_mc_dropout as u2

L_S, N = 250, 3000
LABELS = pd.DataFrame({"chan_id": ["A-1", "M-1"], "spacecraft": ["SMAP", "MSL"],
                       "sequences": [[(1500, 1600)], [(2000, 2100)]]})


def arrays(seed, shift):
    """Forecast 0 with N(0, 0.1) errors; test values move by ``shift``; anomaly +5."""
    rng = np.random.default_rng(seed)
    y, yv = rng.normal(0, 0.1, N) + shift, rng.normal(0, 0.1, 999)
    y[1500 - L_S:1601 - L_S] += 5
    return dict(test_y=y, test_det=np.zeros(N), test_mu=np.zeros(N), test_sigma=np.full(N, 0.2),
                val_y=yv, val_det=np.zeros(999), val_mu=np.zeros(999), val_sigma=np.full(999, 0.2))


with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    root, out = tmp / "proc", tmp / "results"
    out.mkdir()
    u2_rows = []
    for seed in (0, 1, 2):
        for row, lab in LABELS.iterrows():
            d = arrays(seed, 0.0 if row == 0 else 3.0)      # M-1 changes level
            u2._save_npz_atomic(root / f"seed{seed}" / lab["chan_id"] / "mc.npz", **d)
            u2_rows += u2.coverage_rows(d, lab, row, seed)[0]
    pd.DataFrame(u2_rows).to_csv(out / "u2_coverage_channels.csv", index=False)
    kw = dict(seeds=(0, 1, 2), labels=LABELS, root=root, out_dir=out)

    print("TEST 1: a stable channel is covered near 90%, a shifted one near 0%")
    res = run.main(**kw)
    cov = res["coverage"]
    c90 = cov[cov["level"] == 0.9].assign(c=lambda d: d["k_normal"] / d["n_normal"])
    for v in run.VARIANTS:
        c = c90[c90["sigma"] == v].groupby("chan_id")["c"].mean()
        assert abs(c["A-1"] - 0.9) < 0.03 and c["M-1"] < 0.01, (v, c)
    print("  PASS")

    print("TEST 2: the control on held-out validation points is near nominal on both channels")
    ctl = res["control"]
    c = ctl[ctl["level"] == 0.9].groupby("chan_id")["coverage"].mean()
    assert (abs(c - 0.9) < 0.04).all(), c
    print("  PASS")

    print("TEST 3: detection finds the anomaly once and the counts add up")
    det = res["detection"]
    s = det[(det["detector"] == "cp-smooth") & (det["chan_id"] == "A-1")]
    assert (s["tp"] == 1).all() and (s["fn"] == 0).all()
    assert ((det["tp"] + det["fn"]) == 1).all()
    a1 = det[(det["detector"] == "cp-raw") & (det["chan_id"] == "A-1")]
    assert (abs(a1["k_flag_normal"] / a1["n_normal"] - 0.01) < 0.01).all()
    assert set(det["detector"]) == {"cp-raw", "cp-smooth", "dynamic"}
    print("  PASS")

    print("TEST 4: all result files are written, with mean and std over seeds")
    for name in ("u3_coverage_channels.csv", "u3_coverage_summary.csv", "u3_calibration_summary.csv",
                 "u3_channel_failures.csv", "u3_control.csv", "u3_detection_channels.csv",
                 "u3_detection_summary.csv", "u3_calibration.png"):
        assert (out / name).exists(), name
    calib = pd.read_csv(out / "u3_calibration_summary.csv")
    assert {"mean", "std"} <= set(calib["seed"]) and set(run.VARIANTS) | {"noise"} <= set(calib["sigma"])
    print("  PASS")

    print("TEST 4b: the shift table separates the stable channel from the moved one")
    sh = pd.read_csv(out / "u3_shift.csv").set_index("chan_id")
    assert (sh["n_cal"] == 999).all() and len(sh) == 6
    assert (sh.loc["A-1", "share_outside_val_range"] < 0.05).all()
    assert (sh.loc["M-1", "share_outside_val_range"] == 1).all()
    assert (sh.loc["M-1", "median_error_test"] > 20 * sh.loc["M-1", "median_error_val"]).all()
    print("  PASS")

    print("TEST 5: arrays that do not match U2's committed counts stop the run")
    bad = pd.DataFrame(u2_rows)
    bad.loc[3, "k_normal"] += 1
    bad.to_csv(out / "u2_coverage_channels.csv", index=False)
    try:
        run.main(**kw)
    except ValueError as e:
        assert "U2" in str(e)
    else:
        raise AssertionError("mismatch accepted")
    print("  PASS")

    print("TEST 6: a missing channel stops the run")
    (root / "seed1" / "A-1" / "mc.npz").unlink()
    try:
        run.main(**kw)
    except FileNotFoundError:
        pass
    else:
        raise AssertionError("partial input accepted")
    print("  PASS")

print("ALL RUN CONFORMAL TESTS PASSED")
