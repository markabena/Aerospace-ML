"""
P1 phase U2: are MC-dropout predictive intervals calibrated on SMAP/MSL?

For each (seed, distinct channel) we:
  1. retrain the T3 forecaster with the same settings and seed (T3 saved
     errors, not weights, so U2 must retrain);
  2. save its weights (``model.pt``: U3, U4 and P2's bit flips reuse them);
  3. run 50 MC-dropout passes over every scorable test window and every
     validation window, and save mu, sigma, the dropout-off forecast and the
     true value (``mc.npz``).
Then, from the saved files only, for every label row:
  4. build Gaussian intervals at 19 levels (0.05 to 0.95) with three sigmas:
     ``mc`` (dropout spread only), ``mc+noise`` (plus the validation RMSE) and
     ``noise``, the trivial baseline: the dropout-off forecast +/- one constant,
     its own validation RMSE. If ``mc+noise`` is no better calibrated than
     ``noise``, dropout added nothing;
  5. measure coverage separately on normal points and on labelled-anomaly
     points, mean interval width, and the calibration error;
  6. as a check that the retrained models match T3, score the dropout-off
     errors with the same dynamic threshold and report event F1 next to
     T3's 0.770 +/- 0.024.

Labels are used only to split points into normal and anomalous (step 5) and
to score (step 6). No interval, sigma or threshold is fitted on them.

Outputs (results/):
  u2_mc_runs.csv           one row per (seed, channel): epochs, timing, sigma_noise
  u2_coverage_channels.csv one row per (seed, label row, sigma, level)
  u2_coverage_summary.csv  pooled coverage per (spacecraft, sigma, level): per seed, mean, std
  u2_calibration_summary.csv calibration error and event-F1 check per (spacecraft, sigma)

Built for an overnight run, like run_lstm: resumable (a (seed, channel) with
an ``mc.npz`` is skipped) and ``--summarise-only`` rebuilds every result
file from the saved arrays. ``--max-hours`` stops cleanly between channels, for
free GPU sessions with a time limit; run the same command again to carry on.

Run:  python -m src.run_mc_dropout [--seeds 0 1 2] [--channels P-1 ...]
                                   [--n-samples 50] [--device cpu|mps|cuda]
                                   [--max-hours H] [--summarise-only]
"""

import argparse
import fcntl
import os
import time
from pathlib import Path

import numpy as np
import pandas as pd

from src import config, data_loader, evaluate, intervals

SEEDS = (0, 1, 2)
VARIANTS = ("mc", "mc+noise", "noise")
PROCESSED_SUBDIR = "u2_mc"
RUN_COLS = ["seed", "chan_id", "spacecraft", "n_train", "n_test", "epochs_run",
            "best_val_loss", "train_seconds", "mc_seconds", "n_samples", "device"]
# T3's published-threshold result, for the retrain check (experiments/2026-11-30_p1_t3-...).
T3_EVENT_F1 = {"mean": 0.770, "std": 0.024}


def _root(processed_dir):
    if processed_dir is not None:
        return Path(processed_dir).resolve()
    return config.PROCESSED_DATA_DIR / PROCESSED_SUBDIR


def _pick_device(device):
    if device:
        return device
    import torch
    if torch.cuda.is_available():
        return "cuda"
    from src.lstm_forecaster import default_device
    return default_device()


def _append_run(path, row):
    """Append one row to the runs log under a file lock, fsynced (as in run_lstm).

    Some mounted drives (network or FUSE, such as Google Drive on Colab) may
    refuse file locks. The lock only guards against two runs writing at once,
    so without one we write anyway rather than lose a trained channel.
    """
    with open(path, "a", newline="") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX)
            locked = True
        except OSError:
            locked = False
        try:
            header = f.tell() == 0
            pd.DataFrame([row], columns=RUN_COLS).to_csv(f, header=header, index=False)
            f.flush()
            os.fsync(f.fileno())
        finally:
            if locked:
                fcntl.flock(f, fcntl.LOCK_UN)


def _save_npz_atomic(path, **arrays):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.stem + ".tmp.npz")
    np.savez(tmp, **arrays)
    os.replace(tmp, path)


def train_and_sample(seeds, chans, spacecraft, data_dir, root, runs_path, device,
                     n_samples, epochs=None, l_s=config.L_S, n_pred=config.N_PREDICTIONS,
                     max_hours=None):
    """Train, save weights and MC-dropout outputs for every missing (seed, channel).

    With ``max_hours``, no new channel is started after that many hours.
    """
    import torch
    from src import mc_dropout
    from src.lstm_forecaster import train_forecaster

    device = _pick_device(device)
    epochs = config.EPOCHS if epochs is None else epochs
    t_all = time.time()
    for seed in seeds:
        for i, chan in enumerate(chans, 1):
            npz = root / f"seed{seed}" / chan / "mc.npz"
            if npz.exists():
                print(f"seed {seed} channel {i}/{len(chans)} {chan} skipped (mc.npz exists)",
                      flush=True)
                continue
            if max_hours is not None and time.time() - t_all >= max_hours * 3600:
                print(f"STOPPED at --max-hours {max_hours} before seed {seed} {chan}; "
                      "run the same command again to finish", flush=True)
                return
            train, test = data_loader.load_channel(chan, data_dir)
            model, info = train_forecaster(train, seed=seed, device=device, epochs=epochs,
                                           l_s=l_s, n_pred=n_pred)
            npz.parent.mkdir(parents=True, exist_ok=True)
            torch.save({k: v.cpu() for k, v in model.state_dict().items()},
                       npz.parent / "model.pt")
            t0 = time.perf_counter()
            te = mc_dropout.mc_forecast(model, test, mc_dropout.test_starts(len(test), l_s),
                                        n_samples, seed, device, l_s)
            va = mc_dropout.mc_forecast(model, train,
                                        mc_dropout.validation_starts(len(train), l_s, n_pred),
                                        n_samples, seed, device, l_s)
            mc_seconds = time.perf_counter() - t0
            _append_run(runs_path, {"seed": seed, "chan_id": chan,
                                    "spacecraft": spacecraft[chan], "n_train": len(train),
                                    "n_test": len(test), **info, "mc_seconds": mc_seconds,
                                    "n_samples": n_samples, "device": device})
            # Saved last: mc.npz is the "done" marker, so a crash just redoes the channel.
            _save_npz_atomic(npz, **{f"test_{k}": v for k, v in te.items()},
                             **{f"val_{k}": v for k, v in va.items()})
            del model
            print(f"seed {seed} channel {i}/{len(chans)} {chan} epochs={info['epochs_run']} "
                  f"train={info['train_seconds']:.1f}s mc={mc_seconds:.1f}s "
                  f"elapsed={(time.time() - t_all) / 60:.1f}min", flush=True)


def _variants(d):
    """{variant: (centre, sigma)} for one channel's saved arrays, plus the noise sigma."""
    noise = intervals.noise_sigma(d["val_y"], d["val_mu"])
    noise_det = intervals.noise_sigma(d["val_y"], d["val_det"])
    s_mc = d["test_sigma"]
    return {
        "mc": (d["test_mu"], s_mc),
        "mc+noise": (d["test_mu"], intervals.total_sigma(s_mc, np.nan_to_num(noise))),
        "noise": (d["test_det"], np.full(len(s_mc), np.nan_to_num(noise_det))),
    }, noise


def coverage_rows(d, lab, label_row, seed, l_s=config.L_S):
    """Coverage rows for one label row (all variants and levels) plus its F1 check row."""
    y = d["test_y"]
    n_test = len(y) + l_s
    anom = intervals.label_mask(n_test, lab["sequences"], l_s)
    normal = ~anom
    variants, noise = _variants(d)
    rows = []
    for variant, (mu, sig) in variants.items():
        for level in intervals.CALIBRATION_LEVELS:
            c = intervals.covered(y, mu, sig, level)
            rows.append({"seed": seed, "chan_id": lab["chan_id"],
                         "spacecraft": lab["spacecraft"], "label_row": label_row,
                         "sigma": variant, "level": level,
                         "k_normal": int(c[normal].sum()), "n_normal": int(normal.sum()),
                         "k_anom": int(c[anom].sum()), "n_anom": int(anom.sum()),
                         "width_normal": intervals.mean_width(sig, level, normal),
                         "sigma_noise": noise})

    from src.dynamic_threshold import dynamic_threshold
    errors = np.abs(d["test_det"] - y)
    flags = evaluate.pad_unscorable(dynamic_threshold(errors, y, l_s=l_s)["flags"], n_test,
                                    window=l_s) if len(y) else np.zeros(n_test, dtype=bool)
    ev = evaluate.event_counts(flags, lab["sequences"], n_test=n_test)
    check = {"seed": seed, "chan_id": lab["chan_id"], "spacecraft": lab["spacecraft"],
             "label_row": label_row, "tp": ev["tp"], "fp": ev["fp"], "fn": ev["fn"]}
    return rows, check


def _pooled(cov, group_cols):
    g = cov.groupby(group_cols, as_index=False)[["k_normal", "n_normal", "k_anom", "n_anom"]].sum()
    g["coverage_normal"] = g["k_normal"] / g["n_normal"].where(g["n_normal"] > 0)
    g["coverage_anom"] = g["k_anom"] / g["n_anom"].where(g["n_anom"] > 0)
    return g


def summarise(cov, checks):
    """Pooled coverage and calibration per spacecraft, per seed then mean/std over seeds."""
    both = pd.concat([cov, cov.assign(spacecraft="ALL")], ignore_index=True)
    per_seed = _pooled(both, ["seed", "spacecraft", "sigma", "level"])
    cov_summary = per_seed[per_seed["level"].isin(intervals.NOMINAL_LEVELS)].copy()

    # Calibration error: mean |pooled coverage - level| over the 19 levels, per seed.
    per_seed["gap"] = (per_seed["coverage_normal"] - per_seed["level"]).abs()
    calib = per_seed.groupby(["seed", "spacecraft", "sigma"], as_index=False)["gap"].mean()
    calib = calib.rename(columns={"gap": "calibration_error_normal"})

    # Share of label rows whose 90% normal-point coverage is within 0.05 of 0.90.
    row90 = cov[cov["level"] == 0.9].copy()
    row90["ok"] = ((row90["k_normal"] / row90["n_normal"]) - 0.9).abs() <= 0.05
    row90 = pd.concat([row90, row90.assign(spacecraft="ALL")], ignore_index=True)
    within = row90.groupby(["seed", "spacecraft", "sigma"], as_index=False)["ok"].mean()
    calib = calib.merge(within.rename(columns={"ok": "share_rows_90_within_5pts"}),
                        on=["seed", "spacecraft", "sigma"])

    ch = pd.concat([checks, checks.assign(spacecraft="ALL")], ignore_index=True)
    f1 = ch.groupby(["seed", "spacecraft"], as_index=False)[["tp", "fp", "fn"]].sum()
    f1["event_f1_det"] = [evaluate.prf(a, b, c)["f1"] for a, b, c in
                          zip(f1["tp"], f1["fp"], f1["fn"])]
    calib = calib.merge(f1[["seed", "spacecraft", "event_f1_det"]], on=["seed", "spacecraft"])

    def add_mean_std(df, keys, cols):
        agg = df.groupby(keys)[cols]
        m = agg.mean().reset_index().assign(seed="mean")
        s = agg.std(ddof=1).reset_index().assign(seed="std")
        return pd.concat([df.assign(seed=df["seed"].astype(str)), m, s], ignore_index=True)

    cov_summary = add_mean_std(cov_summary, ["spacecraft", "sigma", "level"],
                               ["coverage_normal", "coverage_anom"])
    calib = add_mean_std(calib, ["spacecraft", "sigma"],
                         ["calibration_error_normal", "share_rows_90_within_5pts",
                          "event_f1_det"])
    return cov_summary, calib


def summarise_saved(seeds, labels, root, out_dir, l_s=config.L_S):
    """Rebuild every result file from the saved mc.npz files."""
    cov_rows, checks, missing = [], [], []
    for seed in seeds:
        for label_row, lab in labels.iterrows():
            npz = root / f"seed{seed}" / lab["chan_id"] / "mc.npz"
            if not npz.exists():
                missing.append((seed, lab["chan_id"]))
                continue
            with np.load(npz, allow_pickle=False) as f:
                d = {k: f[k] for k in f.files}
            rows, check = coverage_rows(d, lab, int(label_row), seed, l_s)
            cov_rows += rows
            checks.append(check)
    if not cov_rows:
        raise FileNotFoundError(f"no mc.npz files under {root}; run without --summarise-only first")
    if missing:
        print(f"WARNING: INCOMPLETE RUN. {len(missing)} of {len(seeds) * len(labels)} "
              "(seed, label row) pairs have no results yet, so the mean and std rows mix "
              "different channel sets. Finish the run (same command) before using them.")
    cov = pd.DataFrame(cov_rows)
    cov_summary, calib = summarise(cov, pd.DataFrame(checks))
    out_dir.mkdir(parents=True, exist_ok=True)
    cov.to_csv(out_dir / "u2_coverage_channels.csv", index=False)
    cov_summary.to_csv(out_dir / "u2_coverage_summary.csv", index=False)
    calib.to_csv(out_dir / "u2_calibration_summary.csv", index=False)
    show = calib[calib["seed"].isin(["mean", "std"])]
    print(show.round(3).to_string(index=False))
    print(f"T3 reference event F1 (ALL): {T3_EVENT_F1['mean']} +/- {T3_EVENT_F1['std']}")
    return cov, cov_summary, calib


def main(seeds=SEEDS, channels=None, n_samples=None, device=None, epochs=None,
         data_dir=None, labels_path=None, out_dir=None, processed_dir=None,
         summarise_only=False, l_s=config.L_S, n_pred=config.N_PREDICTIONS, max_hours=None):
    out_dir = Path(out_dir) if out_dir is not None else config.RESULTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    root = _root(processed_dir)
    labels = data_loader.load_labels(labels_path)
    if channels:
        labels = labels[labels["chan_id"].isin(channels)]
    chans = list(dict.fromkeys(labels["chan_id"]))     # distinct, file order (P-2 once)
    spacecraft = dict(zip(labels["chan_id"], labels["spacecraft"]))
    if not summarise_only:
        from src import mc_dropout
        n_samples = mc_dropout.N_SAMPLES if n_samples is None else n_samples
        train_and_sample(seeds, chans, spacecraft, data_dir, root,
                         out_dir / "u2_mc_runs.csv", device, n_samples, epochs, l_s, n_pred,
                         max_hours)
    return summarise_saved(seeds, labels, root, out_dir, l_s)


def _cli():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    p.add_argument("--seeds", type=int, nargs="+", default=list(SEEDS))
    p.add_argument("--channels", nargs="+")
    p.add_argument("--n-samples", type=int)
    p.add_argument("--device")
    p.add_argument("--max-hours", type=float,
                   help="start no new channel after this many hours")
    p.add_argument("--summarise-only", action="store_true")
    a = p.parse_args()
    main(seeds=a.seeds, channels=a.channels, n_samples=a.n_samples, device=a.device,
         summarise_only=a.summarise_only, max_hours=a.max_hours)


if __name__ == "__main__":
    _cli()
