"""
Put the two T2 baselines (rolling z-score, Isolation Forest) through the
Telemanom dynamic threshold, instead of T2's fixed train-quantile threshold.

For each channel and method the "errors" fed to the threshold are the
baseline's own scores over the shared scorable region
(``run_baselines.scorable_test_scores``, length n_test - 250) and the
"values" are ``test[250:, 0]``. The threshold is label-free; labels are only
used to score the flags (event-level and point-wise).

This isolates the effect of the threshold: same scores as T2, different way
of turning them into flags. Numpy/scikit-learn only (no torch).

Run:  python -m src.run_dynamic_baselines
"""

import time
from pathlib import Path

import numpy as np
import pandas as pd

from src import config, data_loader, evaluate, run_baselines
from src.dynamic_threshold import dynamic_threshold

METHODS = run_baselines.METHODS


def flags_from_errors(errors, values, n_test):
    """Dynamic-threshold flags aligned with the full test array.

    ``errors[i]`` belongs to test index ``SCORE_WINDOW + i``. Returns a bool
    array of length n_test, False in the first SCORE_WINDOW positions. If the
    test array is not longer than SCORE_WINDOW nothing is scorable: all False.
    """
    if n_test <= config.SCORE_WINDOW:
        return np.zeros(n_test, dtype=bool)
    flags = dynamic_threshold(errors, values)["flags"]
    return evaluate.pad_unscorable(flags, n_test)


def score_label_row(flags, lab, n_test):
    """Event and point-wise counts for one label row, as one flat dict."""
    ev = evaluate.event_counts(flags, lab["sequences"], n_test=n_test)
    pw = evaluate.pointwise_counts(flags, lab["sequences"], n_test=n_test)
    return {"n_flagged_points": int(flags.sum()), "n_pred_seqs": len(ev["pred_seqs"]),
            "tp": ev["tp"], "fp": ev["fp"], "fn": ev["fn"],
            "point_tp": pw["tp"], "point_fp": pw["fp"], "point_fn": pw["fn"]}


def summarise(channels):
    """SMAP / MSL / ALL rows (event-level and point-wise) from per-row counts."""
    s = evaluate.score_channels(channels)
    pt = []
    for name in s["spacecraft"]:
        g = channels if name == "ALL" else channels[channels["spacecraft"] == name]
        p = evaluate.prf(*(int(g[c].sum()) for c in ("point_tp", "point_fp", "point_fn")))
        pt.append({"point_precision": p["precision"], "point_recall": p["recall"],
                   "point_f1": p["f1"]})
    return pd.concat([s, pd.DataFrame(pt)], axis=1)


def main(data_dir=None, labels_path=None, out_dir=None, methods=METHODS):
    """Run all methods on all label rows; write the two result files."""
    start = time.time()
    out_dir = Path(out_dir) if out_dir is not None else config.RESULTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    labels = data_loader.load_labels(labels_path)

    cache = {}  # (chan, method) -> flags, so P-2's two label rows share one run
    rows = []
    for label_row, lab in labels.iterrows():
        chan = lab["chan_id"]
        train, test = data_loader.load_channel(chan, data_dir)
        n_test = len(test)
        values = test[config.SCORE_WINDOW:, config.VALUE_COLUMN]
        for method in methods:
            if (chan, method) not in cache:
                errs = run_baselines.scorable_test_scores(train, test, method)
                errs = np.nan_to_num(errs, nan=0.0)  # no score = no evidence of anomaly
                cache[(chan, method)] = flags_from_errors(errs, values, n_test)
            flags = cache[(chan, method)]
            rows.append({"chan_id": chan, "spacecraft": lab["spacecraft"],
                         "label_row": int(label_row), "method": method,
                         **score_label_row(flags, lab, n_test)})
    channels = pd.DataFrame(rows)

    parts = []
    for method in methods:
        s = summarise(channels[channels["method"] == method])
        s.insert(0, "method", method)
        parts.append(s)
    summary = pd.concat(parts, ignore_index=True)

    channels.to_csv(out_dir / "t3_dynamic_baselines_channels.csv", index=False)
    summary.to_csv(out_dir / "t3_dynamic_baselines_summary.csv", index=False)
    print(summary.round(3).to_string(index=False))
    print(f"Runtime: {time.time() - start:.1f} s")
    return channels, summary


if __name__ == "__main__":
    main()
