"""
Run both baselines (rolling z-score, Isolation Forest) on every labelled channel.

For each CSV label row we:
  1. score the channel's test array, causally (see baselines.py);
  2. fix a threshold from that channel's TRAIN scores only;
  3. flag raw points above the threshold (no grouping, no merging);
  4. blank out the first SCORE_WINDOW test points for every method, so all
     methods are judged on the same region;
  5. score the flags against the labels, event-level and point-wise.

Labels are only used in step 5. Nothing is tuned on them.

Why raw flags give many false positives: the baselines flag individual
points. A single anomaly region or a noisy stretch becomes many short runs
that each count as a separate false alarm. Grouping runs together is part of
the dynamic threshold in phase T3, not of these fixed rules.

Each label ROW is scored on its own (P-2 appears twice with different
labels), identified by its 0-based row index in the CSV (``label_row``).
Channels without a label row (T-10) are not scored.

Run:  python -m src.run_baselines
"""

import time
from pathlib import Path

import numpy as np
import pandas as pd

from src import baselines, config, data_loader, evaluate

METHODS = ("zscore", "iforest")


def score_channel(train, test, method):
    """Return (test_scores, threshold) for one channel.

    The threshold is the train-score quantile, so test data never moves it.
    If the train array is too short to give any score (shorter than the
    z-score window), no threshold can be set and nothing is flagged
    (threshold = inf) rather than crashing.
    """
    if method == "zscore":
        train_scores = baselines.rolling_zscore(train[:, config.VALUE_COLUMN])
        test_scores = baselines.rolling_zscore(test[:, config.VALUE_COLUMN])
    elif method == "iforest":
        train_scores, test_scores = baselines.iforest_scores(train, test)
    else:
        raise ValueError(f"unknown method {method!r}; use 'zscore' or 'iforest'")
    if np.isnan(train_scores).all():
        return test_scores, float("inf")
    return test_scores, baselines.fixed_threshold(train_scores)


def scorable_test_scores(train, test, method):
    """Test scores over the shared scorable region only (the T3 contract).

    Returns ``score_channel(...)[0][SCORE_WINDOW:]``, so its length is
    ``len(test) - SCORE_WINDOW`` (empty if the test array is not longer than
    SCORE_WINDOW). The Isolation Forest has finite scores from index 9 and the
    z-score from index 250, so the full arrays cover different regions.
    T3 must consume THESE scores, not the full array, so that every method is
    judged on the same region.
    """
    return score_channel(train, test, method)[0][config.SCORE_WINDOW:]


def flags_from_scores(test_scores, threshold, n_test):
    """Raw flags over the whole test array, False in the unscorable prefix.

    NaN scores (no history yet) become -inf so they can never exceed the
    threshold. If the test array is not longer than SCORE_WINDOW there is
    nothing scorable, so everything is False.
    """
    if n_test <= config.SCORE_WINDOW:
        return np.zeros(n_test, dtype=bool)
    scorable = np.nan_to_num(test_scores[config.SCORE_WINDOW:], nan=-np.inf) > threshold
    return evaluate.pad_unscorable(scorable, n_test)


def _plot_example(labels, data_dir, out_path):
    """Plot value / z-score / IF score for the first SMAP contextual label row."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    pick = labels[(labels["spacecraft"] == "SMAP")
                  & labels["classes"].map(lambda c: "contextual" in c)]
    if pick.empty:
        return
    row = pick.iloc[0]
    train, test = data_loader.load_channel(row["chan_id"], data_dir)
    n = len(test)
    z, z_thr = score_channel(train, test, "zscore")
    f, f_thr = score_channel(train, test, "iforest")
    f = f.copy()
    f[:config.SCORE_WINDOW] = np.nan  # plot only the scorable region, like the z-score
    panels = [("Test value", test[:, config.VALUE_COLUMN], None),
              ("Rolling z-score", z, z_thr), ("Isolation Forest score", f, f_thr)]
    fig, axes = plt.subplots(3, 1, figsize=(11, 7), sharex=True)
    for ax, (title, y, thr) in zip(axes, panels):
        ax.plot(np.arange(n), y, lw=0.7)
        if thr is not None:
            ax.axhline(thr, color="red", ls="--", lw=1, label="threshold")
            ax.legend(loc="upper right")
        for s, e in row["sequences"]:
            ax.axvspan(s, e + 1, color="orange", alpha=0.3)
        ax.axvline(config.SCORE_WINDOW, color="grey", ls=":", lw=1)
        ax.set_ylabel(title)
    axes[0].set_title(f"{row['chan_id']} ({row['spacecraft']}): shaded = labelled "
                      f"anomaly, dotted = first scorable point ({config.SCORE_WINDOW})")
    axes[-1].set_xlabel("test index")
    fig.tight_layout()
    fig.savefig(out_path, dpi=120)
    plt.close(fig)


def main(data_dir=None, labels_path=None, out_dir=None,
         methods=METHODS, make_plot=True):
    """Run all methods on all label rows; write the three result files."""
    start = time.time()
    out_dir = Path(out_dir) if out_dir is not None else config.RESULTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    labels = data_loader.load_labels(labels_path)

    rows = []
    for label_row, lab in labels.iterrows():
        train, test = data_loader.load_channel(lab["chan_id"], data_dir)
        n_test = len(test)
        constant = bool(train[:, config.VALUE_COLUMN].min()
                        == train[:, config.VALUE_COLUMN].max())
        # Same value for both methods: it describes the train signal's z-score
        # windows (fraction with trailing std < STD_FLOOR), not the method.
        floor_frac = baselines.floored_fraction(train[:, config.VALUE_COLUMN])
        for method in methods:
            scores, thr = score_channel(train, test, method)
            flags = flags_from_scores(scores, thr, n_test)
            ev = evaluate.event_counts(flags, lab["sequences"], n_test=n_test)
            pw = evaluate.pointwise_counts(flags, lab["sequences"], n_test=n_test)
            rows.append({
                "chan_id": lab["chan_id"], "spacecraft": lab["spacecraft"],
                "label_row": int(label_row), "method": method, "threshold": thr,
                "n_flagged_points": int(flags.sum()),
                "n_pred_seqs": len(ev["pred_seqs"]),
                "tp": ev["tp"], "fp": ev["fp"], "fn": ev["fn"],
                "point_tp": pw["tp"], "point_fp": pw["fp"], "point_fn": pw["fn"],
                "constant_train": constant,
                "train_floor_frac": floor_frac,
            })
    channels = pd.DataFrame(rows)

    parts = []
    for method in methods:
        sub = channels[channels["method"] == method]
        s = evaluate.score_channels(sub)
        pt = []
        for name in s["spacecraft"]:
            g = sub if name == "ALL" else sub[sub["spacecraft"] == name]
            p = evaluate.prf(*(int(g[c].sum()) for c in
                               ("point_tp", "point_fp", "point_fn")))
            pt.append({"point_precision": p["precision"],
                       "point_recall": p["recall"], "point_f1": p["f1"]})
        s = pd.concat([s, pd.DataFrame(pt)], axis=1)
        s.insert(0, "method", method)
        parts.append(s)
    summary = pd.concat(parts, ignore_index=True)

    channels.to_csv(out_dir / "t2_baselines_channels.csv", index=False)
    summary.to_csv(out_dir / "t2_baselines_summary.csv", index=False)
    if make_plot:
        _plot_example(labels, data_dir, out_dir / "t2_example_scores.png")

    print(summary.round(3).to_string(index=False))
    print(f"Runtime: {time.time() - start:.1f} s")
    return channels, summary


if __name__ == "__main__":
    main()
