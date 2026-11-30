"""
Tests for the causal ablation runner (src/run_causal_ablation.py).

Mock data and made-up error files only, so this always runs (no torch, no
real dataset).
"""
import subprocess
import sys
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import pandas as pd

from src import causal_threshold as ct
from src import data_loader as dl
from src import run_causal_ablation as rca

HERE = Path(__file__).resolve().parent
MOCK = HERE / "mock_data"
LABELS = MOCK / "labeled_anomalies.csv"
subprocess.run([sys.executable, str(HERE / "make_mock_data.py")], check=True,
               stdout=subprocess.DEVNULL)
labels = dl.load_labels(LABELS)
chans = list(dict.fromkeys(labels["chan_id"]))     # A-1, A-2, M-1, M-2
N_TEST = 500

print("=" * 64)
print("TEST 1: alignment (errors[i] is test index 250 + i; n_test <= 250 is all False)")
rng = np.random.default_rng(0)
n_test = 3000
e = np.abs(rng.normal(0.1, 0.01, n_test - 250))
e[1500:1520] = 5.0                       # a run, so the single-point rule keeps it
fl = rca.causal_flags_aligned(e, np.zeros(len(e)), n_test)
assert fl.shape == (n_test,) and fl.dtype == bool and not fl[:250].any()
assert fl.any() and np.flatnonzero(fl).min() >= 250 + 1500, np.flatnonzero(fl)[:5]
assert np.array_equal(fl, np.r_[np.zeros(250, bool), ct.causal_flags(e, np.zeros(len(e)))])
for n in (100, 250):
    f = rca.causal_flags_aligned(np.empty(0), np.empty(0), n)
    assert f.shape == (n,) and not f.any()
print("  PASS\n")

print("TEST 2: runner on mock data; columns, z-score seed -1, labels never passed")
calls = []
real = rca.causal_flags


def recorder(*args, **kwargs):
    # causal_flags must get exactly (errors, values): two arrays, nothing else.
    assert len(args) == 2 and not kwargs, (len(args), list(kwargs))
    assert all(isinstance(a, np.ndarray) and a.shape == (N_TEST - 250,) for a in args)
    errors_in, values_in = args
    # values must be test[250:, 0] of exactly one channel; errors must be one
    # of the saved files (or, for the z-score, a score array of that channel).
    chan = [c for c in chans
            if np.array_equal(values_in, dl.load_channel(c, MOCK)[1][250:, 0])]
    assert chan, "values are not test[250:, 0] of any channel"
    calls.append((errors_in.copy(), chan))
    return real(*args)


rca.causal_flags = recorder
try:
    with tempfile.TemporaryDirectory() as tmp:
      tmp = Path(tmp)
      errs, out = tmp / "errs", tmp / "out"
      for seed in (0, 1):
          for chan in chans:
              (errs / f"seed{seed}").mkdir(parents=True, exist_ok=True)
              np.save(errs / f"seed{seed}" / f"{chan}.npy",
                      np.abs(np.random.default_rng(seed).normal(0.1, 0.01, N_TEST - 250)))
      channels, summary = rca.main(seeds=(0, 1), errors_dir=errs, out_dir=out,
                                   data_dir=MOCK, labels_path=LABELS)
      assert (out / "t3_causal_channels.csv").exists()
      assert (out / "t3_causal_summary.csv").exists()
      on_disk = pd.read_csv(out / "t3_causal_channels.csv")
      assert len(on_disk) == len(channels)

      # Channels CSV: method x seed x label row (5 rows each), z-score seed -1.
      for col in ("method", "seed", "chan_id", "spacecraft", "label_row", "tp", "fp",
                  "fn", "point_tp", "point_fp", "point_fn", "n_flagged_points",
                  "n_pred_seqs"):
          assert col in channels.columns, col
      assert len(channels) == 3 * len(labels), len(channels)
      assert set(channels["method"]) == {"lstm", "zscore"}
      assert set(channels[channels["method"] == "zscore"]["seed"]) == {-1}
      assert set(channels[channels["method"] == "lstm"]["seed"]) == {0, 1}

      # Summary CSV columns and rows.
      assert list(summary.columns) == ["method", "seed", "spacecraft", "n_label_rows",
                                       "tp", "fp", "fn", "precision", "recall", "f1",
                                       "point_f1"], list(summary.columns)
      z = summary[summary["method"] == "zscore"]
      assert list(z["spacecraft"]) == ["SMAP", "MSL", "ALL"] and set(z["seed"]) == {-1}
      n_seq = int(labels["sequences"].map(len).sum())
      for seed in (0, 1, -1):
          meth = "zscore" if seed == -1 else "lstm"
          a = summary[(summary["method"] == meth) & (summary["seed"].astype(str) == str(seed))
                      & (summary["spacecraft"] == "ALL")].iloc[0]
          assert a["tp"] + a["fn"] == n_seq and a["n_label_rows"] == len(labels)
      lstm = summary[summary["method"] == "lstm"]
      assert {"mean", "std"} <= set(lstm["seed"].astype(str))
      # Each (method, seed, channel) is run once; P-2 style double rows share it.
      assert len(calls) == 3 * len(chans), len(calls)

      # M1: every call got exactly the right inputs, in run order
      # (seed 0 channels, seed 1 channels, then the z-score channels).
      order = [("lstm", 0, c) for c in chans] + [("lstm", 1, c) for c in chans] \
          + [("zscore", -1, c) for c in chans]
      for (method, seed, chan), (errs_in, chans_in) in zip(order, calls):
          assert chans_in == [chan], (method, seed, chan, chans_in)
          if method == "lstm":
              saved = np.load(errs / f"seed{seed}" / f"{chan}.npy") \
                  if (errs / f"seed{seed}" / f"{chan}.npy").exists() \
                  else np.abs(np.random.default_rng(seed).normal(0.1, 0.01, N_TEST - 250))
              assert np.array_equal(errs_in, saved), (seed, chan)
          else:
              tr, te = dl.load_channel(chan, MOCK)
              want = np.nan_to_num(rca.run_baselines.scorable_test_scores(tr, te, "zscore"),
                                   nan=0.0)
              assert np.array_equal(errs_in, want), chan

      # M3: the mean / std rows are the mean / sample std of the per-seed ALL rows.
      per = summary[(summary["method"] == "lstm") & (summary["spacecraft"] == "ALL")
                    & summary["seed"].astype(str).isin(["0", "1"])]
      for col in ("f1", "precision", "recall"):
          m = summary[(summary["method"] == "lstm") & (summary["spacecraft"] == "ALL")
                      & (summary["seed"].astype(str) == "mean")].iloc[0][col]
          sd = summary[(summary["method"] == "lstm") & (summary["spacecraft"] == "ALL")
                       & (summary["seed"].astype(str) == "std")].iloc[0][col]
          assert np.isclose(m, per[col].mean()) and np.isclose(sd, per[col].std(ddof=1)), col

      # A missing errors file is an error naming the file.
      (errs / "seed1" / "M-2.npy").unlink()
      try:
          rca.main(seeds=(0, 1), errors_dir=errs, out_dir=out, data_dir=MOCK,
                   labels_path=LABELS)
          raise AssertionError("expected FileNotFoundError")
      except FileNotFoundError as ex:
          assert "M-2.npy" in str(ex), ex
finally:
    rca.causal_flags = real
print("  PASS\n")

print("ALL CAUSAL ABLATION RUNNER TESTS PASSED")
