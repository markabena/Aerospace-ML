"""
Train the Telemanom LSTM forecaster on every labelled channel and score its
errors with the dynamic threshold.

For each (seed, distinct channel) we train once on the channel's train array,
compute the strictly causal 1-step test errors, and save them to
``data/processed/t3_errors/seed{s}/{chan}.npy`` (float64; git-ignored; reused
by T5 for point-adjust). Every label row of that channel (P-2 has two) is then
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


def _err_dir(err_dir):
    """Error arrays always go to data/processed/t3_errors unless told otherwise."""
    if err_dir is not None:
        return Path(err_dir).resolve()
    return config.PROCESSED_DATA_DIR / "t3_errors"


def _save_atomic(path, arr):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.stem + ".tmp.npy")
    np.save(tmp, arr)
    os.replace(tmp, path)


def _append_run(runs_path, row):
    pd.DataFrame([row], columns=RUN_COLS).to_csv(
        runs_path, mode="a", header=not runs_path.exists(), index=False)


def _train_missing(seeds, chans, spacecraft, data_dir, err_root, runs_path,
                   device, epochs):
    """Train every (seed, channel) with no saved error file, appending the log."""
    # Imported here, not at the top, because torch is only needed for
    # training: modules that reuse this file's helpers (e.g.
    # run_causal_ablation) must import it without torch (CI has none).
    from src.lstm_forecaster import default_device, test_errors, train_forecaster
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
                model, info = train_forecaster(train, seed=seed, device=device,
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
    """mean / std rows over seeds, per spacecraft (std: ddof=1, 0 for one seed)."""
    out = []
    for name in ("SMAP", "MSL", "ALL"):
        sub = per_seed[per_seed["spacecraft"] == name]
        for label, fn in (("mean", lambda s: s.mean()),
                          ("std", lambda s: s.std(ddof=1) if len(s) > 1 else 0.0)):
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


def _plot_example(labels, seed, data_dir, err_root, out_path):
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
    axes[1].set_ylabel("Smoothed LSTM error")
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
         summarise_only=False):
    """Train (resumably) and score; write channels, summary and runs CSVs + plot."""
    start = time.time()
    out_dir = Path(out_dir).resolve() if out_dir is not None else config.RESULTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    err_root = _err_dir(err_dir)
    runs_path = out_dir / "t3_lstm_runs.csv"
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
                       device, epochs)
    # Outputs always summarise EVERYTHING on disk (all seeds, all channels with
    # an error file), so a partial call never shrinks them.
    seeds = _available_seeds(err_root, None)

    channels_df = _score(seeds, labels, data_dir, err_root, set(all_chans))
    if channels_df.empty:
        raise RuntimeError(f"no saved error arrays under {err_root} for seeds {seeds}")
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
    summary = pd.concat([per_seed[["seed", "spacecraft", "n_label_rows", *STAT_COLS]],
                         _mean_std_rows(per_seed)], ignore_index=True)

    # Runs log: only de-duplicate (keep the latest attempt); never filter it.
    if runs_path.exists():
        runs = pd.read_csv(runs_path).drop_duplicates(["seed", "chan_id"], keep="last")
        runs.sort_values(["seed", "chan_id"]).to_csv(runs_path, index=False)

    channels_df.to_csv(out_dir / "t3_lstm_channels.csv", index=False)
    summary.to_csv(out_dir / "t3_lstm_summary.csv", index=False)
    if make_plot:
        _plot_example(labels, seeds[0], data_dir, err_root, out_dir / "t3_example.png")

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
