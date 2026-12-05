import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
MOCK = HERE / "mock_data"
START = time.time()
subprocess.run([sys.executable, str(HERE / "make_mock_data.py")], check=True,
               stdout=subprocess.DEVNULL)

from src import data_loader as dl
from src import run_baselines, run_dynamic_baselines, run_lstm
from src import run_point_adjust as rpa

CHANNELS = ("A-1", "A-2", "M-1", "M-2", "S-1")
CHECK_COLS = ["tp", "fp", "fn", "point_tp", "point_fp", "point_fn"]


def build_world(tmp):
    """Mock data + a short channel (S-1, 200 test points), error folders, committed CSVs."""
    data = tmp / "data"
    shutil.copytree(MOCK, data)
    rng = np.random.default_rng(5)
    for split, n in (("train", 400), ("test", 200)):
        arr = np.zeros((n, 5))
        arr[:, 0] = np.sin(np.linspace(0, 9, n)) + rng.normal(0, 0.02, n)
        np.save(data / split / "S-1.npy", arr)
    labels_path = data / "labeled_anomalies.csv"
    with open(labels_path, "a") as f:
        f.write('S-1,SMAP,"[[50, 80]]",[point],200\n')
    res = tmp / "results"
    run_baselines.main(data, labels_path, res, make_plot=False)
    run_dynamic_baselines.main(data, labels_path, res)
    errs = {}
    for kind, name in (("forecaster", "t3_errors"), ("autoencoder", "t4_errors")):
        d = tmp / name
        errs[kind] = d
        for seed in (0, 1):
            for chan in CHANNELS:
                n_test = len(dl.load_channel(chan, data)[1])
                r = np.random.default_rng([seed, 7, len(kind)])
                e = np.abs(r.normal(0.1, 0.01, max(n_test - 250, 0)))
                if chan == "A-1":
                    e[50:100] += 3.0   # bump inside the labelled window 300..349
                (d / f"seed{seed}").mkdir(parents=True, exist_ok=True)
                np.save(d / f"seed{seed}" / f"{chan}.npy", e)
        run_lstm.main(data_dir=data, labels_path=labels_path, out_dir=res,
                      err_dir=d, summarise_only=True, make_plot=False, kind=kind)
    return data, labels_path, res, errs


def run_main(data, labels_path, res, errs, out, **kw):
    return rpa.main(data_dir=data, labels_path=labels_path, out_dir=out,
                    results_dir=res, t3_errors_dir=errs["forecaster"],
                    t4_errors_dir=errs["autoencoder"], seeds=(0, 1), **kw)


print("=" * 64)
print("TEST 1: t5_random_deterministic")
a = rpa.random_flags(5000, 0, "A-1")
assert a.dtype == bool and a.shape == (5000,)
assert (a == rpa.random_flags(5000, 0, "A-1")).all()
assert (a != rpa.random_flags(5000, 1, "A-1")).any()
assert (a != rpa.random_flags(5000, 0, "A-2")).any()
assert not a[:250].any()
big = rpa.random_flags(200_000, 0, "A-1")
assert abs(big[250:].mean() - 0.01) < 0.005, big[250:].mean()
assert not rpa.random_flags(250, 0, "A-1").any()
print("  PASS\n")

with tempfile.TemporaryDirectory() as t:
    tmp = Path(t)
    data, labels_path, res, errs = build_world(tmp)
    out = tmp / "out"

    print("TEST 2: t5_runs_and_shapes")
    summary = run_main(data, labels_path, res, errs, out)
    assert (out / "t5_point_adjust_channels.csv").exists()
    assert (out / "t5_point_adjust_summary.csv").exists()
    assert len(summary) == 21, len(summary)
    pairs = list(dict.fromkeys(zip(summary["detector"], summary["threshold"])))
    assert pairs == rpa.DETECTORS, pairs
    ns = summary.groupby("detector")["n_seeds"].first().to_dict()
    for det in ("Rolling z-score", "Isolation Forest"):
        assert ns[det] == 1
    for det in ("LSTM forecaster", "LSTM autoencoder", "Random 1%"):
        assert ns[det] == 2, (det, ns)
    assert summary[summary["n_seeds"] == 1]["f1_std"].isna().all()
    assert summary[summary["n_seeds"] == 2]["f1_std"].notna().all()
    ch = pd.read_csv(out / "t5_point_adjust_channels.csv")
    assert list(ch.columns) == ["detector", "threshold", "seed", "chan_id",
                                "spacecraft", "label_row", "n_flagged_points",
                                "tp", "fp", "fn", "point_tp", "point_fp",
                                "point_fn", "pa_tp", "pa_fp", "pa_fn"]
    # 5 label rows + S-1: 4 baselines x 6 rows, 3 seeded detectors x 2 seeds x 6 rows
    assert len(ch) == 4 * 6 + 3 * 2 * 6, len(ch)
    assert ch[ch["detector"] == "Rolling z-score"]["seed"].isna().all()
    assert "f05" in summary.columns and "pa_f1" in summary.columns
    print("  PASS\n")

    print("TEST 3: t5_pa_never_below_point")
    assert (ch["pa_tp"] >= ch["point_tp"]).all()
    assert (ch["pa_fn"] <= ch["point_fn"]).all()
    assert (ch["pa_fp"] == ch["point_fp"]).all()
    assert (ch["pa_tp"] > ch["point_tp"]).any(), "mock gave PA nothing to adjust"
    print("  PASS\n")

    print("TEST 4: t5_crosscheck_passes")
    t2 = pd.read_csv(res / "t2_baselines_channels.csv")
    t3 = pd.read_csv(res / "t3_dynamic_baselines_channels.csv")
    lstm = pd.read_csv(res / "t3_lstm_channels.csv")
    ae = pd.read_csv(res / "t4_ae_channels.csv")
    names = {"zscore": "Rolling z-score", "iforest": "Isolation Forest"}
    n_checked = 0
    for src, det, thr, keyed_by in (
            (t2, None, "fixed", "method"), (t3, None, "dynamic", "method"),
            (lstm, "LSTM forecaster", "dynamic", None),
            (ae, "LSTM autoencoder", "dynamic", None)):
        for _, r in src.iterrows():
            d = names[r["method"]] if keyed_by else det
            m = (ch["detector"] == d) & (ch["threshold"] == thr) \
                & (ch["chan_id"] == r["chan_id"]) & (ch["label_row"] == r["label_row"])
            if keyed_by is None:
                m &= ch["seed"] == r["seed"]
            got = ch[m]
            assert len(got) == 1, (d, thr, r["chan_id"], r["label_row"])
            assert (got.iloc[0][CHECK_COLS] == r[CHECK_COLS]).all(), (d, r["chan_id"])
            n_checked += 1
    assert n_checked == 4 * 12, n_checked   # 12 rows in each of four committed files
    print("  PASS\n")

    print("TEST 5: t5_crosscheck_detects_drift")
    p = res / "t3_lstm_channels.csv"
    bad = lstm.copy()
    bad.loc[0, "tp"] += 1
    bad.to_csv(p, index=False)
    try:
        run_main(data, labels_path, res, errs, tmp / "out2")
    except ValueError as e:
        assert "LSTM forecaster" in str(e) and bad.loc[0, "chan_id"] in str(e), e
    else:
        raise AssertionError("drift not detected")
    lstm.to_csv(p, index=False)
    run_main(data, labels_path, res, errs, tmp / "out3")        # restored: passes
    bad.to_csv(p, index=False)
    run_main(data, labels_path, res, errs, tmp / "out4", crosscheck=False)  # skipped
    lstm.to_csv(p, index=False)
    print("  PASS\n")

    print("TEST 5b: t5_crosscheck_cannot_pass_empty")
    p2 = res / "t2_baselines_channels.csv"
    t2.to_csv(p2, index=False)
    bad2 = t2.copy()
    i = bad2.index[bad2["method"] == "zscore"][0]
    bad2.loc[i, "tp"] += 1                                   # NaN-seed baseline path
    bad2.to_csv(p2, index=False)
    try:
        run_main(data, labels_path, res, errs, tmp / "out6")
    except ValueError as e:
        assert "Rolling z-score" in str(e) and t2.loc[i, "chan_id"] in str(e), e
    else:
        raise AssertionError("baseline drift not detected")
    t2.drop(index=i).to_csv(p2, index=False)                 # one row removed
    try:
        run_main(data, labels_path, res, errs, tmp / "out7")
    except ValueError as e:
        assert "t2_baselines_channels.csv" in str(e), e
    else:
        raise AssertionError("removed row not detected")
    p2.unlink()                                              # file missing
    try:
        run_main(data, labels_path, res, errs, tmp / "out8")
    except FileNotFoundError as e:
        assert "t2_baselines_channels.csv" in str(e), e
    else:
        raise AssertionError("missing counterpart not detected")
    run_main(data, labels_path, res, errs, tmp / "out9", crosscheck=False)
    t2.to_csv(p2, index=False)
    print("  PASS\n")

    print("TEST 6: t5_missing_errors")
    gone = errs["autoencoder"] / "seed1" / "M-2.npy"
    gone.unlink()
    try:
        run_main(data, labels_path, res, errs, tmp / "out5")
    except FileNotFoundError as e:
        assert "M-2.npy" in str(e) and "seed1" in str(e), e
    else:
        raise AssertionError("missing file not reported")
    print("  PASS\n")

    print("TEST 7: t5_short_series")
    s1 = ch[ch["chan_id"] == "S-1"]
    assert len(s1) == 4 + 3 * 2
    assert (s1["n_flagged_points"] == 0).all()
    assert (s1["tp"] == 0).all() and (s1["fp"] == 0).all() and (s1["fn"] == 1).all()
    assert (s1["pa_tp"] == s1["point_tp"]).all() and (s1["pa_fn"] == s1["point_fn"]).all()
    print("  PASS\n")

print("TEST 8: t5_no_torch")
BLOCK = ("import sys\n"
         "class Block:\n"
         "    def find_spec(self, name, path=None, target=None):\n"
         "        if name == 'torch' or name.startswith('torch.'):\n"
         "            raise ImportError('torch blocked')\n"
         "sys.meta_path.insert(0, Block())\n"
         "import src.run_point_adjust\n"
         "assert 'torch' not in sys.modules\n")
r = subprocess.run([sys.executable, "-c", BLOCK], cwd=PROJECT,
                   capture_output=True, text=True)
assert r.returncode == 0, r.stderr[-1500:]
print("  PASS\n")

print(f"ALL T5 POINT-ADJUST TESTS PASSED ({time.time() - START:.1f} s)")
