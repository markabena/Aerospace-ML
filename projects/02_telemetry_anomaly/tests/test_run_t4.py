import importlib.util
import re
import subprocess
import sys
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import pandas as pd

from src import data_loader as dl
from src import run_lstm as rl

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
MOCK = HERE / "mock_data"
LABELS = MOCK / "labeled_anomalies.csv"
subprocess.run([sys.executable, str(HERE / "make_mock_data.py")], check=True,
               stdout=subprocess.DEVNULL)


def _per_seed(seeds):
    rows = []
    for sd in seeds:
        for sc in ("SMAP", "MSL", "ALL"):
            rows.append({"seed": sd, "spacecraft": sc, "tp": 3 + sd, "fp": 1,
                         "fn": 2, "precision": 0.5, "recall": 0.6, "f1": 0.55,
                         "point_f1": 0.4, "n_label_rows": 5})
    return pd.DataFrame(rows)


print("=" * 64)
print("TEST 1: single_seed_std_nan")
one = rl._mean_std_rows(_per_seed([0]))
std = one[one["seed"] == "std"]
assert len(std) == 3
assert std[rl.STAT_COLS + ["n_label_rows"]].isna().all().all(), std
two = rl._mean_std_rows(_per_seed([0, 1]))
std2 = two[two["seed"] == "std"]
assert np.isfinite(std2["tp"].astype(float)).all() and (std2["tp"] > 0).all()
print("  PASS\n")

print("TEST 2: summary_ints")
rows = []
for sd in (0, 1):
    for chan, sc in (("A-1", "SMAP"), ("M-1", "MSL")):
        rows.append({"seed": sd, "chan_id": chan, "spacecraft": sc, "label_row": 0,
                     "n_flagged_points": 5, "n_pred_seqs": 1, "tp": 1, "fp": sd,
                     "fn": 0, "point_tp": 3, "point_fp": 2, "point_fn": 1})
summary = rl._build_summary(pd.DataFrame(rows))
with tempfile.TemporaryDirectory() as tmp:
    p = Path(tmp) / "s.csv"
    summary.to_csv(p, index=False)
    lines = p.read_text().splitlines()
header = lines[0].split(",")
per_seed_lines = [ln.split(",") for ln in lines[1:] if ln.split(",")[0] in ("0", "1")]
assert len(per_seed_lines) == 6
for f in per_seed_lines:
    for col in ("tp", "fp", "fn", "n_label_rows"):
        assert re.fullmatch(r"\d+", f[header.index(col)]), (col, f)
mean_rows = [ln.split(",") for ln in lines[1:] if ln.split(",")[0] == "mean"]
assert len(mean_rows) == 3
print("  PASS\n")

print("TEST 3: runs_log_append")
with tempfile.TemporaryDirectory() as tmp:
    p = Path(tmp) / "runs.csv"
    for sd in (0, 1):
        rl._append_run(p, {"seed": sd, "chan_id": "A-1", "spacecraft": "SMAP",
                           "n_train": 10, "n_test": 20, "epochs_run": 1,
                           "best_val_loss": 0.1, "train_seconds": 1.0})
    text = p.read_text()
    assert text.count("seed,chan_id") == 1, text
    assert len(pd.read_csv(p)) == 2
print("  PASS\n")

print("TEST 4: imports_without_torch")
# A finder that refuses "torch" makes the import fail like a missing package.
# (sys.modules['torch'] = None would also work for our code, but scipy
# peeks at sys.modules['torch'] and crashes on the None.)
BLOCK = ("import sys\n"
         "class Block:\n"
         "    def find_spec(self, name, path=None, target=None):\n"
         "        if name == 'torch' or name.startswith('torch.'):\n"
         "            raise ImportError('torch blocked')\n"
         "sys.meta_path.insert(0, Block())\n"
         "import src.run_autoencoder, src.run_lstm\n"
         "assert 'torch' not in sys.modules\n")
r = subprocess.run([sys.executable, "-c", BLOCK],
                   cwd=PROJECT, capture_output=True, text=True)
assert r.returncode == 0, r.stderr[-1500:]
print("  PASS\n")

if importlib.util.find_spec("torch") is None:
    print("SKIP: torch not installed, autoencoder runner test skipped\n")
else:
    from src import run_autoencoder as ra

    print("TEST 5: run_autoencoder main on mock data (CPU, 1 epoch)")
    labels = dl.load_labels(LABELS)
    n_seq = int(labels["sequences"].map(len).sum())
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        out, errs = tmp / "out", tmp / "errs"
        kw = dict(data_dir=MOCK, labels_path=LABELS, out_dir=out, err_dir=errs,
                  device="cpu", epochs=1)
        ch, sm = ra.main(seeds=(0,), make_plot=True, **kw)
        for name in ("t4_ae_channels.csv", "t4_ae_summary.csv", "t4_ae_runs.csv",
                     "t4_example.png"):
            assert (out / name).exists(), name
        assert not list(out.glob("t3_*")), list(out.glob("t3_*"))
        for chan in ("A-1", "A-2", "M-1", "M-2"):
            n_test = len(dl.load_channel(chan, MOCK)[1])
            e = np.load(errs / "seed0" / f"{chan}.npy", allow_pickle=False)
            assert len(e) == n_test - 250, (chan, len(e), n_test)
        a = sm[(sm["seed"].astype(str) == "0") & (sm["spacecraft"] == "ALL")].iloc[0]
        assert a["tp"] + a["fn"] == n_seq
        mtime = (errs / "seed0" / "A-1.npy").stat().st_mtime_ns
        ra.main(seeds=(0,), make_plot=False, **kw)
        assert (errs / "seed0" / "A-1.npy").stat().st_mtime_ns == mtime
        assert not list(out.glob("t3_*"))
    print("  PASS\n")

print("ALL T4 RUNNER TESTS PASSED")
