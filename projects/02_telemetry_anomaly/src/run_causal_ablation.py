"""
Ablation: what is the dynamic threshold's look-ahead worth?

T3 scored the LSTM errors (and the rolling z-score scores) with Telemanom's
dynamic threshold exactly as published. That threshold peeks a little into
the future. Here we change ONE thing: the threshold may only see errors up
to the point it is judging (``causal_threshold.causal_flags``). Everything
else is T3 again: the same saved LSTM errors, the same threshold settings,
the same alignment (``errors[i]`` is test index 250 + i, the first 250 test
points are never flagged) and the same scorer.

Labels are used only to score the flags, never to make them.

Reads the LSTM errors saved by ``run_lstm`` (``<errors-dir>/seed<N>/<chan>.npy``).
A missing file is an error, not a silent skip. Writes:
  * ``t3_causal_channels.csv``  one row per method x seed x label row
  * ``t3_causal_summary.csv``   SMAP / MSL / ALL per method and seed, plus
                                mean and std over the LSTM seeds

Run:  python -m src.run_causal_ablation --seeds 0 1 2 --errors-dir <dir>
"""

import argparse
import time
from pathlib import Path

import numpy as np
import pandas as pd

from src import config, data_loader, evaluate, run_baselines
from src.causal_threshold import causal_flags
from src.run_dynamic_baselines import score_label_row, summarise
from src.run_lstm import _mean_std_rows

STAT_COLS = ["tp", "fp", "fn", "precision", "recall", "f1", "point_f1"]
SUMMARY_COLS = ["method", "seed", "spacecraft", "n_label_rows", *STAT_COLS]


def causal_flags_aligned(errors, values, n_test):
    """Causal flags aligned with the full test array (same layout as T3).

    ``errors[i]`` belongs to test index ``SCORE_WINDOW + i``. Returns a bool
    array of length n_test, False in the first SCORE_WINDOW positions. If the
    test array is not longer than SCORE_WINDOW nothing is scorable: all False.
    Only errors and values go in; labels never do.
    """
    if n_test <= config.SCORE_WINDOW:
        return np.zeros(n_test, dtype=bool)
    if len(errors) != n_test - config.SCORE_WINDOW:
        raise ValueError(f"expected {n_test - config.SCORE_WINDOW} errors for a "
                         f"test array of {n_test} points, got {len(errors)}")
    return evaluate.pad_unscorable(causal_flags(errors, values), n_test)


def _summarise_method(rows, method, seed):
    s = summarise(rows)
    s.insert(0, "seed", seed)
    s.insert(0, "method", method)
    s["n_label_rows"] = [len(rows) if sc == "ALL"
                         else int((rows["spacecraft"] == sc).sum())
                         for sc in s["spacecraft"]]
    return s


def main(seeds=(0, 1, 2), errors_dir=None, channels=None, out_dir=None,
         data_dir=None, labels_path=None):
    """Score every label row causally; write the channels and summary CSVs."""
    start = time.time()
    out_dir = Path(out_dir).resolve() if out_dir is not None else config.RESULTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    err_root = (Path(errors_dir).resolve() if errors_dir is not None
                else config.PROCESSED_DATA_DIR / "t3_errors")
    labels = data_loader.load_labels(labels_path)
    if channels is not None:
        unknown = set(channels) - set(labels["chan_id"])
        if unknown:
            raise ValueError(f"channels without a label row: {sorted(unknown)}")
        labels = labels[labels["chan_id"].isin(channels)]
    seeds = tuple(seeds)
    n_chan = labels["chan_id"].nunique()

    rows, cache, loaded = [], {}, {}
    t_pass = time.time()
    for method, seed in [("lstm", s) for s in seeds] + [("zscore", -1)]:
        done = set()
        for label_row, lab in labels.iterrows():
            chan = lab["chan_id"]
            if chan not in loaded:
                loaded[chan] = data_loader.load_channel(chan, data_dir)
            train, test = loaded[chan]
            n_test = len(test)
            if (method, seed, chan) not in cache:
                values = test[config.SCORE_WINDOW:, config.VALUE_COLUMN]
                if method == "lstm":
                    path = err_root / f"seed{seed}" / f"{chan}.npy"
                    if not path.exists():
                        raise FileNotFoundError(f"missing LSTM errors file: {path}")
                    errors = np.load(path, allow_pickle=False)
                else:
                    errors = run_baselines.scorable_test_scores(train, test, "zscore")
                    errors = np.nan_to_num(errors, nan=0.0)  # as in run_dynamic_baselines
                cache[(method, seed, chan)] = causal_flags_aligned(errors, values, n_test)
                done.add(chan)
                print(f"{method} seed {seed} channel {len(done)}/{n_chan} {chan} "
                      f"elapsed={(time.time() - t_pass) / 60:.1f}min", flush=True)
            rows.append({"method": method, "seed": seed, "chan_id": chan,
                         "spacecraft": lab["spacecraft"], "label_row": int(label_row),
                         **score_label_row(cache[(method, seed, chan)], lab, n_test)})
    channels_df = pd.DataFrame(rows)

    parts, lstm_parts = [], []
    for method, seed in [("lstm", s) for s in seeds] + [("zscore", -1)]:
        sub = channels_df[(channels_df["method"] == method) & (channels_df["seed"] == seed)]
        s = _summarise_method(sub, method, seed)
        parts.append(s)
        if method == "lstm":
            lstm_parts.append(s)
    summary = pd.concat(parts, ignore_index=True)[SUMMARY_COLS]
    ms = _mean_std_rows(pd.concat(lstm_parts, ignore_index=True))
    ms.insert(0, "method", "lstm")
    summary = pd.concat([summary, ms[SUMMARY_COLS]], ignore_index=True)

    channels_df.to_csv(out_dir / "t3_causal_channels.csv", index=False)
    summary.to_csv(out_dir / "t3_causal_summary.csv", index=False)
    print(summary.round(3).to_string(index=False))
    print(f"Runtime: {time.time() - start:.1f} s")
    return channels_df, summary


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--seeds", type=int, nargs="+", default=[0, 1, 2])
    ap.add_argument("--errors-dir", default=None,
                    help="saved LSTM errors (default data/processed/t3_errors)")
    ap.add_argument("--channels", nargs="+", default=None, help="chan_ids to run")
    ap.add_argument("--out-dir", default=None, help="where CSVs go (default results/)")
    a = ap.parse_args()
    main(seeds=a.seeds, errors_dir=a.errors_dir, channels=a.channels, out_dir=a.out_dir)
