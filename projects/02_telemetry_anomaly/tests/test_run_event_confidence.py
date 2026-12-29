"""
Tests for src/run_event_confidence.py on small made-up mc.npz files (no torch, no data).
Writes only to a temp dir.
"""
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import numpy as np
import pandas as pd

from src import run_conformal as u3
from src import run_event_confidence as run
from src import run_mc_dropout as u2

N = 4000
LABELS = pd.DataFrame({"chan_id": ["A-1", "M-1"], "spacecraft": ["SMAP", "MSL"],
                       "sequences": [[(3000, 3100)], [(10, 20), (3500, 3600)]]})


def arrays(seed, row):
    """A-1: a big error at its label, sigma low there. M-1: label invisible, sigma high there."""
    rng = np.random.default_rng(seed)
    y, sigma = rng.normal(0, 0.1, N), rng.uniform(0.1, 0.2, N)
    if row == 0:
        y[2750:2851] += 5
        sigma[2750:2851] = 0.01
    else:
        sigma[3250:3351] = 1.0
    return dict(test_y=y, test_det=np.zeros(N), test_mu=np.zeros(N), test_sigma=sigma,
                val_y=y[:500], val_det=np.zeros(500), val_mu=np.zeros(500), val_sigma=sigma[:500])


with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    root, out = tmp / "proc", tmp / "results"
    out.mkdir()
    det = []
    for seed in (0, 1, 2):
        for row, lab in LABELS.iterrows():
            d = arrays(seed, row)
            u2._save_npz_atomic(root / f"seed{seed}" / lab["chan_id"] / "mc.npz", **d)
            det += u3.detection_rows(d, lab, row, seed)
    pd.DataFrame(det).to_csv(out / "u3_detection_channels.csv", index=False)
    kw = dict(seeds=(0, 1, 2), labels=LABELS, root=root, out_dir=out, n_boot=50, workers=1)
    res = run.main(**kw)
    ev = res["events"]

    print("TEST 1: events are typed right and the hidden label is dropped but counted")
    assert set(ev.loc[ev["chan_id"] == "A-1", "kind"]) >= {"detected", "true alarm"}
    m = ev[(ev["chan_id"] == "M-1") & ev["kind"].isin(["missed", "detected"])]
    assert (m["kind"] == "missed").all() and len(m) == 3
    assert res["hidden"] == 3
    print("  PASS")

    print("TEST 2: ranks follow the planted sigma")
    assert (ev.loc[ev["kind"] == "missed", "rank_dropout"] == 1.0).all()
    assert (ev.loc[ev["kind"] == "detected", "rank_dropout"] == 0.0).all()
    assert (ev.loc[ev["kind"] == "detected", "rank_error"] == 1.0).all()
    print("  PASS")

    print("TEST 3: summary has every seed, mean, std and an interval; files are written")
    s = res["summary"]
    a = s[(s["measure"] == "mean rank, missed") & (s["signal"] == "dropout")].iloc[0]
    assert a["mean"] == 1.0 and a["ci_low"] == 1.0 and a["seed0"] == 1.0
    for f in ("u4_events.csv", "u4_summary.csv", "u4_point_correlation.csv", "u4_ranks.png"):
        assert (out / f).exists(), f
    print("  PASS")

    print("TEST 4: event counts that differ from U3's stop the run")
    bad = pd.DataFrame(det)
    bad.loc[bad["detector"] == "dynamic", "tp"] += 1
    bad.to_csv(out / "u3_detection_channels.csv", index=False)
    try:
        run.main(**kw)
    except ValueError as e:
        assert "U3" in str(e)
    else:
        raise AssertionError("mismatch accepted")
    print("  PASS")

print("ALL RUN EVENT CONFIDENCE TESTS PASSED")
