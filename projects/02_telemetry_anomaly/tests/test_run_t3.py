import importlib.util
import subprocess
import sys
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import pandas as pd

from src import data_loader as dl
from src import run_dynamic_baselines as rdb
from src import channel_stats as cs

HERE = Path(__file__).resolve().parent
MOCK = HERE / "mock_data"
LABELS = MOCK / "labeled_anomalies.csv"
subprocess.run([sys.executable, str(HERE / "make_mock_data.py")], check=True,
               stdout=subprocess.DEVNULL)
labels = dl.load_labels(LABELS)
n_seq = int(labels["sequences"].map(len).sum())

print("=" * 64)
print("TEST 1: alignment_full_length")
rng = np.random.default_rng(0)
n_test = 3000
errors = np.abs(rng.normal(0.1, 0.01, n_test - 250))
values = np.zeros(n_test - 250)
errors[1500] = 5.0                       # planted spike at error index 1500
for k in range(1500, 1520):              # a run, so the single-point rule keeps it
    errors[k] = 5.0
flags = rdb.flags_from_errors(errors, values, n_test)
assert flags.shape == (n_test,) and flags.dtype == bool
assert not flags[:250].any()
assert flags[250 + 1500], np.flatnonzero(flags)
assert not flags[1500], "flag landed at the unshifted index"
print("  PASS\n")

print("TEST 2: flags_from_errors with n_test <= 250 is all False")
for n in (100, 250):
    f = rdb.flags_from_errors(np.empty(0), np.empty(0), n)
    assert f.shape == (n,) and not f.any()
print("  PASS\n")

print("TEST 3: run_dynamic_baselines.main on mock data (temp dir)")
with tempfile.TemporaryDirectory() as tmp:
    channels, summary = rdb.main(data_dir=MOCK, labels_path=LABELS, out_dir=tmp)
    for name in ("t3_dynamic_baselines_channels.csv", "t3_dynamic_baselines_summary.csv"):
        assert (Path(tmp) / name).exists(), name
assert len(channels) == 10 and set(channels["method"]) == {"zscore", "iforest"}
for m in ("zscore", "iforest"):
    s = summary[summary["method"] == m]
    assert list(s["spacecraft"]) == ["SMAP", "MSL", "ALL"], s
    a = s[s["spacecraft"] == "ALL"].iloc[0]
    assert a["tp"] + a["fn"] == n_seq, (a["tp"], a["fn"], n_seq)
print("  PASS\n")

print("TEST 4: channel_stats.main covers every channel file incl. unlabelled U-1")
with tempfile.TemporaryDirectory() as tmp:
    df = cs.main(out_dir=tmp, data_dir=MOCK, labels_path=LABELS)
    assert (Path(tmp) / "t3_channel_stats.csv").exists()
assert list(df.columns) == ["chan_id", "spacecraft", "train_std", "test_std",
                            "train_min", "train_max", "test_min", "test_max"]
assert sorted(df["chan_id"]) == ["A-1", "A-2", "M-1", "M-2", "U-1"], list(df["chan_id"])
a1_train, _ = dl.load_channel("A-1", MOCK)
assert np.isclose(df.set_index("chan_id").loc["A-1", "train_max"], a1_train[:, 0].max())
print("  PASS\n")

if importlib.util.find_spec("torch") is None:
    print("SKIP: torch not installed, LSTM runner tests skipped\n")
else:
    from src import run_lstm as rl

    print("TEST 5: run_lstm.main(seeds=(0,), epochs=1) on mock data, resumable")
    n_chan = labels["chan_id"].nunique()
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        out, errs = tmp / "out", tmp / "errs"
        kw = dict(data_dir=MOCK, labels_path=LABELS, out_dir=out, err_dir=errs,
                  device="cpu", epochs=1)
        ch, sm = rl.main(seeds=(0,), make_plot=True, **kw)
        for name in ("t3_lstm_channels.csv", "t3_lstm_summary.csv",
                     "t3_lstm_runs.csv", "t3_example.png"):
            assert (out / name).exists(), name
        efiles = sorted(p.name for p in (errs / "seed0").glob("*.npy"))
        assert efiles == ["A-1.npy", "A-2.npy", "M-1.npy", "M-2.npy"], efiles
        e = np.load(errs / "seed0" / "A-1.npy", allow_pickle=False)
        assert e.dtype == np.float64 and len(e) == 250
        assert len(ch) == 5 and set(ch["seed"]) == {0}      # M-2 has two label rows
        runs = pd.read_csv(out / "t3_lstm_runs.csv")
        assert len(runs) == n_chan and {"epochs_run", "best_val_loss", "train_seconds"} <= set(runs.columns)
        assert (runs["epochs_run"] == 1).all()
        a = sm[(sm["seed"].astype(str) == "0") & (sm["spacecraft"] == "ALL")].iloc[0]
        assert a["tp"] + a["fn"] == n_seq
        # resume: errors file is re-used, not retrained, and runs log is not duplicated
        mtime = (errs / "seed0" / "A-1.npy").stat().st_mtime_ns
        rl.main(seeds=(0,), make_plot=False, **kw)
        assert (errs / "seed0" / "A-1.npy").stat().st_mtime_ns == mtime
        assert len(pd.read_csv(out / "t3_lstm_runs.csv")) == n_chan
        # a second seed keeps the first seed's runs rows and channel rows
        ch, sm = rl.main(seeds=(1,), make_plot=False, **kw)
        runs = pd.read_csv(out / "t3_lstm_runs.csv")
        assert len(runs) == 2 * n_chan and set(runs["seed"]) == {0, 1}, runs
        assert set(pd.read_csv(out / "t3_lstm_channels.csv")["seed"]) == {0, 1}
        assert {"0", "1", "mean", "std"} <= set(sm["seed"].astype(str))
        # a one-channel subset run (new seed) must not shrink anything
        import contextlib, io
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            _, sm = rl.main(seeds=(2,), make_plot=False, channels=["M-2"], **kw)
        # seeds 0/1 have 5 label rows, seed 2 only 2 (M-2): the summary must
        # show it through n_label_rows, and a WARNING must be printed
        assert "WARNING" in buf.getvalue()
        allr = sm[sm["spacecraft"] == "ALL"]
        allr = allr.set_index(allr["seed"].astype(str))
        assert [allr.loc[k, "n_label_rows"] for k in ("0", "1", "2")] == [5, 5, 2]
        assert allr.loc["std", "n_label_rows"] > 0
        assert len(pd.read_csv(out / "t3_lstm_runs.csv")) == 2 * n_chan + 1
        chs = pd.read_csv(out / "t3_lstm_channels.csv")
        assert set(chs["seed"]) == {0, 1, 2} and len(chs) == 5 * 2 + 2
        rl.main(seeds=(0,), make_plot=False, channels=["M-2"], **kw)
        assert len(pd.read_csv(out / "t3_lstm_runs.csv")) == 2 * n_chan + 1
        assert len(pd.read_csv(out / "t3_lstm_channels.csv")) == 5 * 2 + 2
        # summarise-only rebuilds the same thing from disk
        ch2, sm2 = rl.main(data_dir=MOCK, labels_path=LABELS, out_dir=out, err_dir=errs,
                           summarise_only=True, make_plot=False)
        assert len(ch2) == 12 and len(pd.read_csv(out / "t3_lstm_runs.csv")) == 2 * n_chan + 1
    print("  PASS\n")

print("ALL T3 RUNNER TESTS PASSED")
