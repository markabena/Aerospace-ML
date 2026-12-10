"""
Run the Wu & Keogh one-liner baselines on every labelled SMAP/MSL channel.

For each CSV label row and each rule in ``one_liners.METHODS`` we:
  1. compute raw flags over the test array (thresholds from TRAIN only);
  2. blank the first SCORE_WINDOW test points, so the one-liners are judged
     on the same region as the LSTM and the T2 baselines;
  3. score the flags against the labels, event-level (Hundman et al. 2018)
     and point-wise. Never point-adjusted.

Labels are used only in step 3. Nothing is tuned on them.

Each label ROW is scored on its own (P-2 appears twice), identified by its
0-based row index in the CSV (``label_row``). T-10 has no label row and is
not scored. CPU only, numpy and pandas: no torch, no scikit-learn.

Writes results/b1_one_liners_channels.csv and results/b1_one_liners_summary.csv.

Run:  python -m src.run_one_liners
"""

import time
from pathlib import Path

import numpy as np
import pandas as pd

from src import config, data_loader, evaluate, one_liners


def blank_prefix(flags, window=config.SCORE_WINDOW):
    """Copy of ``flags`` with the first ``window`` points set to False."""
    out = np.asarray(flags, dtype=bool).copy()
    out[:window] = False
    return out


def summarise(channels, methods):
    """SMAP / MSL / ALL rows per method: event P/R/F1/F0.5 and point P/R/F1."""
    parts = []
    for method in methods:
        sub = channels[channels["method"] == method]
        s = evaluate.score_channels(sub)
        s["f0_5"] = [evaluate.fbeta(p, r, 0.5) for p, r in zip(s["precision"], s["recall"])]
        pt = []
        for name in s["spacecraft"]:
            g = sub if name == "ALL" else sub[sub["spacecraft"] == name]
            p = evaluate.prf(*(int(g[c].sum()) for c in ("point_tp", "point_fp", "point_fn")))
            pt.append({"point_precision": p["precision"], "point_recall": p["recall"],
                       "point_f1": p["f1"]})
        s = pd.concat([s, pd.DataFrame(pt)], axis=1)
        s.insert(0, "method", method)
        parts.append(s)
    return pd.concat(parts, ignore_index=True)


def main(data_dir=None, labels_path=None, out_dir=None, methods=one_liners.METHODS):
    """Run every rule on every label row; write the two result files."""
    start = time.time()
    out_dir = Path(out_dir) if out_dir is not None else config.RESULTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    labels = data_loader.load_labels(labels_path)

    rows = []
    for label_row, lab in labels.iterrows():
        train, test = data_loader.load_channel(lab["chan_id"], data_dir)
        tr = train[:, config.VALUE_COLUMN]
        te = test[:, config.VALUE_COLUMN]
        n_test = len(test)
        for method in methods:
            flags = blank_prefix(one_liners.flags(method, tr, te))
            ev = evaluate.event_counts(flags, lab["sequences"], n_test=n_test)
            pw = evaluate.pointwise_counts(flags, lab["sequences"], n_test=n_test)
            rows.append({
                "chan_id": lab["chan_id"], "spacecraft": lab["spacecraft"],
                "label_row": int(label_row), "method": method,
                "n_flagged_points": int(flags.sum()),
                "n_pred_seqs": len(ev["pred_seqs"]),
                "tp": ev["tp"], "fp": ev["fp"], "fn": ev["fn"],
                "point_tp": pw["tp"], "point_fp": pw["fp"], "point_fn": pw["fn"],
                "constant_train": bool(tr.min() == tr.max()),
                "max_train_run": one_liners.max_train_run(tr),
                "max_train_step": one_liners.max_train_step(tr),
            })
    channels = pd.DataFrame(rows)
    summary = summarise(channels, methods)

    channels.to_csv(out_dir / "b1_one_liners_channels.csv", index=False)
    summary.to_csv(out_dir / "b1_one_liners_summary.csv", index=False)
    print(summary.round(3).to_string(index=False))
    print(f"Runtime: {time.time() - start:.1f} s")
    return channels, summary


if __name__ == "__main__":
    main()
