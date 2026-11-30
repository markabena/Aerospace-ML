"""
Train an LSTM model on every labelled channel and score its errors with the
dynamic threshold. ``kind`` picks the model (see ``KINDS``):
  * "forecaster" (T3): the Telemanom LSTM; errors are strictly causal 1-step
    prediction errors, saved under ``data/processed/t3_errors``;
  * "autoencoder" (T4): the LSTM autoencoder; errors are the rebuild error of
    the last point of each window, saved under ``data/processed/t4_errors``.
Both kinds use the same alignment (error i <-> test index SCORE_WINDOW + i).

For each (seed, distinct channel) we train once on the channel's train array,
compute the causal test errors, and save them to
``data/processed/<errors dir>/seed{s}/{chan}.npy`` (float64; git-ignored;
reused by T5 for point-adjust). Every label row of that channel (P-2 has two) is then
scored against the same flags. T-10 has no label row, so it is skipped.

Built for a long background run:
  * resumable: a (seed, channel) whose error file exists is not retrained;
  * the runs log (epochs_run, best_val_loss, train_seconds) is appended to as
    each channel finishes;
  * ``--summarise-only`` rebuilds every output (channels, summary, runs, example
    plot) from the saved error arrays, for whatever seeds are present.

Labels are used only to score; the threshold and the network never see them.

Run:  python -m src.run_lstm [--seeds 0 1 2] [--channels P-3 ...]
                             [--out-dir DIR] [--summarise-only]
"""

import argparse
import fcntl
import os
import time
from pathlib import Path

import numpy as np
import pandas as pd

from src import config, data_loader, evaluate
from src.dynamic_threshold import dynamic_threshold
from src.run_dynamic_baselines import flags_from_errors, score_label_row, summarise

SEEDS = (0, 1, 2, 3, 4)
RUN_COLS = ["seed", "chan_id", "spacecraft", "n_train", "n_test",
            "epochs_run", "best_val_loss", "train_seconds"]
STAT_COLS = ["tp", "fp", "fn", "precision", "recall", "f1", "point_f1"]
INT_COLS = ["tp", "fp", "fn", "n_label_rows"]

# One entry per model: where its error arrays, result files and plot go.
KINDS = {
    "forecaster": {"errors_dir": "t3_errors", "prefix": "t3_lstm",
                   "plot": "t3_example.png", "plot_label": "Smoothed LSTM error"},
    "autoencoder": {"errors_dir": "t4_errors", "prefix": "t4_ae",
                    "plot": "t4_example.png", "plot_label": "Smoothed autoencoder error"},
}


def _err_dir(err_dir, kind="forecaster"):
    """Error arrays go to data/processed/<kind's errors dir> unless told otherwise."""
    if err_dir is not None:
        return Path(err_dir).resolve()
    return config.PROCESSED_DATA_DIR / KINDS[kind]["errors_dir"]


def _save_atomic(path, arr):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.stem + ".tmp.npy")
    np.save(tmp, arr)
    os.replace(tmp, path)


def _append_run(runs_path, row):
    """Append one row to the runs log, safely.

    The file is locked while we write so two runs cannot interleave their
    lines, and fsync forces the bytes onto the disk before the lock is
    released, so a crash right after cannot lose a finished channel's row.
    """
    with open(runs_path, "a", newline="") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            # Checked after locking: the header is written only if still empty.
            header = f.tell() == 0
            pd.DataFrame([row], columns=RUN_COLS).to_csv(f, header=header, index=False)
            f.flush()
            os.fsync(f.fileno())
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def _train_missing(seeds, chans, spacecraft, data_dir, err_root, runs_path,
                   device, epochs, kind="forecaster"):
    """Train every (seed, channel) with no saved error file, appending the log."""
    # Imported here, not at the top, because torch is only needed for
    # training: modules that reuse this file's helpers (e.g.
    # run_causal_ablation) must import it without torch (CI has none).
    from src.lstm_forecaster import default_device
    if kind == "autoencoder":
        from src.lstm_autoencoder import ae_test_errors as test_errors
        from src.lstm_autoencoder import train_autoencoder as train_fn
    else:
        from src.lstm_forecaster import test_errors, train_forecaster as train_fn
    device = device or default_device()
    epochs = config.EPOCHS if epochs is None else epochs
    n = len(chans)
    t_all = time.time()
    for seed in seeds:
        for i, chan in enumerate(chans, 1):
            path = err_root / f"seed{seed}" / f"{chan}.npy"
            if path.exists():
                print(f"seed {seed} channel {i}/{n} {chan} skipped (errors exist)",
                      flush=True)
                continue
            train, test = data_loader.load_channel(chan, data_dir)
            if len(test) <= config.SCORE_WINDOW:
                info, errors = {"epochs_run": 0, "best_val_loss": float("nan"),
                                "train_seconds": 0.0}, np.empty(0)
            else:
                model, info = train_fn(train, seed=seed, device=device,
                                       epochs=epochs)
                errors = test_errors(model, test, device=device)[0]
                del model
            # Log first, errors last: the error file is the "done" marker, so a
            # crash in between just retrains (the log is de-duplicated later).
            _append_run(runs_path, {"seed": seed, "chan_id": chan,
                                    "spacecraft": spacecraft[chan],
                                    "n_train": len(train), "n_test": len(test), **info})
            _save_atomic(path, errors.astype(np.float64))
            print(f"seed {seed} channel {i}/{n} {chan} epochs={info['epochs_run']} "
                  f"train={info['train_seconds']:.1f}s "
                  f"elapsed={(time.time() - t_all) / 60:.1f}min", flush=True)


def _available_seeds(err_root, seeds):
    if seeds is not None:
        return list(seeds)
    found = [int(p.name[4:]) for p in err_root.glob("seed*")
             if p.is_dir() and p.name[4:].isdigit()]
    return sorted(found)


def _mean_std_rows(per_seed):
    """mean / std rows over seeds, per spacecraft (std: ddof=1; one seed gives NaN)."""
    out = []
    for name in ("SMAP", "MSL", "ALL"):
        sub = per_seed[per_seed["spacecraft"] == name]
        for label, fn in (("mean", lambda s: s.mean()),
                          ("std", lambda s: s.std(ddof=1))):
            out.append({"seed": label, "spacecraft": name,
                        **{c: float(fn(sub[c])) for c in STAT_COLS + ["n_label_rows"]}})
    return pd.DataFrame(out)


def _score(seeds, labels, data_dir, err_root, chans):
    """Per-label-row counts for every (seed, channel) that has a saved error file."""
    rows, cache = [], {}
    tests = {}
    for seed in seeds:
        for label_row, lab in labels.iterrows():
            chan = lab["chan_id"]
            if chan not in chans:
                continue
            path = err_root / f"seed{seed}" / f"{chan}.npy"
            if not path.exists():
                continue
            if chan not in tests:
                tests[chan] = data_loader.load_channel(chan, data_dir)[1]
            test = tests[chan]
            n_test = len(test)
            if (seed, chan) not in cache:
                errors = np.load(path, allow_pickle=False)
                values = test[config.SCORE_WINDOW:, config.VALUE_COLUMN]
                cache[(seed, chan)] = flags_from_errors(errors, values, n_test)
            rows.append({"seed": seed, "chan_id": chan, "spacecraft": lab["spacecraft"],
                         "label_row": int(label_row),
                         **score_label_row(cache[(seed, chan)], lab, n_test)})
    return pd.DataFrame(rows)


def _build_summary(channels_df):
    """Per-seed rows (with n_label_rows) followed by mean / std rows.

    tp, fp, fn and n_label_rows are whole numbers for the per-seed rows, so
    they are stored in object columns: the CSV then shows ``3``, not ``3.0``,
    while the mean / std rows keep their decimals.
    """
    seeds = sorted(set(channels_df["seed"]))
    per_seed = []
    for seed in seeds:
        rows_s = channels_df[channels_df["seed"] == seed]
        s = summarise(rows_s)
        s.insert(0, "seed", seed)
        # n_label_rows: label rows scored for this seed (all / per spacecraft),
        # so a summary built from seeds with different channel sets is visible.
        s["n_label_rows"] = [len(rows_s) if sc == "ALL"
                           else int((rows_s["spacecraft"] == sc).sum())
                           for sc in s["spacecraft"]]
        per_seed.append(s)
    per_seed = pd.concat(per_seed, ignore_index=True)
    counts = per_seed[per_seed["spacecraft"] == "ALL"].set_index("seed")["n_label_rows"]
    if counts.nunique() > 1:
        print("WARNING: the seeds on disk do not cover the same channels "
              f"(label rows per seed: {counts.to_dict()}). The mean and std "
              "rows mix different channel sets. Finish the missing runs "
              "(rerun the same command) before using the summary.")
    per_seed_cols = per_seed[["seed", "spacecraft", "n_label_rows", *STAT_COLS]]
    summary = pd.concat([per_seed_cols, _mean_std_rows(per_seed)], ignore_index=True)
    for c in INT_COLS:
        # Per-seed rows hold ints; mean/std rows hold floats (or NaN).
        summary[c] = pd.Series(
            [int(v) if isinstance(sd, (int, np.integer)) else float(v)
             for sd, v in zip(summary["seed"], summary[c])], dtype=object)
    return summary


def _plot_example(labels, seed, data_dir, err_root, out_path,
                  label="Smoothed LSTM error"):
    """Value, smoothed error and flags for the first SMAP contextual label row."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    pick = labels[(labels["spacecraft"] == "SMAP")
                  & labels["classes"].map(lambda c: "contextual" in c)]
    for _, row in pick.iterrows():
        path = err_root / f"seed{seed}" / f"{row['chan_id']}.npy"
        if path.exists():
            break
    else:
        return
    test = data_loader.load_channel(row["chan_id"], data_dir)[1]
    errors = np.load(path, allow_pickle=False)
    values = test[config.SCORE_WINDOW:, config.VALUE_COLUMN]
    res = dynamic_threshold(errors, values)
    flags = flags_from_errors(errors, values, len(test))
    x = np.arange(len(test))
    fig, axes = plt.subplots(2, 1, figsize=(11, 5.5), sharex=True)
    axes[0].plot(x, test[:, config.VALUE_COLUMN], lw=0.7)
    axes[0].set_ylabel("Test value")
    axes[1].plot(x[config.SCORE_WINDOW:], res["smoothed"], lw=0.7)
    axes[1].set_ylabel(label)
    for ax in axes:
        for s, e in row["sequences"]:
            ax.axvspan(s, e + 1, color="orange", alpha=0.3)
        for s, e in evaluate.flags_to_sequences(flags):
            ax.axvspan(s, e + 1, color="red", alpha=0.25)
        ax.axvline(config.SCORE_WINDOW, color="grey", ls=":", lw=1)
    axes[0].set_title(f"{row['chan_id']} (SMAP), seed {seed}: orange = labelled anomaly, "
                      "red = dynamic-threshold flag, dotted = first scorable point")
    axes[-1].set_xlabel("test index")
    fig.tight_layout()
    fig.savefig(out_path, dpi=120)
    plt.close(fig)


def main(seeds=None, data_dir=None, labels_path=None, out_dir=None, device=None,
         epochs=None, make_plot=True, channels=None, err_dir=None,
         summarise_only=False, kind="forecaster"):
    """Train (resumably) and score; write channels, summary and runs CSVs + plot.

    ``kind`` picks the model ("forecaster" or "autoencoder"); see ``KINDS``.
    """
    cfg = KINDS[kind]
    # Both kinds hand their errors to the threshold with the same alignment:
    # error i belongs to test index SCORE_WINDOW + i. The autoencoder's first
    # full window ends at test index AE_WINDOW - 1, and its scores are lined up
    # the same way only when the two windows are equal; otherwise errors and
    # values would silently misalign, so refuse to run.
    if kind == "autoencoder" and config.AE_WINDOW != config.SCORE_WINDOW:
        raise ValueError(f"AE_WINDOW ({config.AE_WINDOW}) must equal "
                         f"SCORE_WINDOW ({config.SCORE_WINDOW})")
    start = time.time()
    out_dir = Path(out_dir).resolve() if out_dir is not None else config.RESULTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    err_root = _err_dir(err_dir, kind)
    runs_path = out_dir / f"{cfg['prefix']}_runs.csv"
    labels = data_loader.load_labels(labels_path)

    spacecraft = dict(zip(labels["chan_id"], labels["spacecraft"]))
    all_chans = list(dict.fromkeys(labels["chan_id"]))     # distinct, file order
    chans = all_chans
    if channels is not None:
        unknown = set(channels) - set(all_chans)
        if unknown:
            raise ValueError(f"channels without a label row: {sorted(unknown)}")
        chans = [c for c in all_chans if c in set(channels)]

    if not summarise_only:
        seeds = SEEDS if seeds is None else tuple(seeds)
        _train_missing(seeds, chans, spacecraft, data_dir, err_root, runs_path,
                       device, epochs, kind)
    # Outputs always summarise EVERYTHING on disk (all seeds, all channels with
    # an error file), so a partial call never shrinks them.
    seeds = _available_seeds(err_root, None)

    channels_df = _score(seeds, labels, data_dir, err_root, set(all_chans))
    if channels_df.empty:
        raise RuntimeError(f"no saved error arrays under {err_root} for seeds {seeds}")
    seeds = sorted(set(channels_df["seed"]))

    summary = _build_summary(channels_df)

    # Runs log: only de-duplicate (keep the latest attempt); never filter it.
    if runs_path.exists():
        runs = pd.read_csv(runs_path).drop_duplicates(["seed", "chan_id"], keep="last")
        runs.sort_values(["seed", "chan_id"]).to_csv(runs_path, index=False)

    channels_df.to_csv(out_dir / f"{cfg['prefix']}_channels.csv", index=False)
    summary.to_csv(out_dir / f"{cfg['prefix']}_summary.csv", index=False)
    if make_plot:
        _plot_example(labels, seeds[0], data_dir, err_root, out_dir / cfg["plot"],
                      cfg["plot_label"])

    print(summary.round(3).to_string(index=False))
    print(f"Runtime: {time.time() - start:.1f} s")
    return channels_df, summary


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--seeds", type=int, nargs="+", default=None,
                    help="seeds to train/score (default 0 1 2 3 4; with "
                         "--summarise-only: every seed found)")
    ap.add_argument("--channels", nargs="+", default=None, help="chan_ids to run")
    ap.add_argument("--out-dir", default=None, help="where CSVs/plot go (default results/)")
    ap.add_argument("--errors-dir", default=None,
                    help="where error arrays go (default data/processed/t3_errors)")
    ap.add_argument("--epochs", type=int, default=None)
    ap.add_argument("--summarise-only", action="store_true")
    a = ap.parse_args()
    main(seeds=a.seeds, out_dir=a.out_dir, epochs=a.epochs, channels=a.channels, err_dir=a.errors_dir,
         summarise_only=a.summarise_only)
