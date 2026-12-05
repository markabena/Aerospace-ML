"""
Rescore every detector with point-adjust (PA) and F0.5, next to the usual
event-level and point-wise scores.

What point-adjust is. Many papers score a detector like this: if it flags
even ONE point inside a labelled anomaly, the whole anomaly counts as caught.
Example with a 10-point anomaly (points 10..19): the detector flags only
point 15 and a stray point 60.
  * point-wise:  tp = 1, fp = 1, fn = 9
  * point-adjust: tp = 10, fp = 1, fn = 0   (one touch credits all 10 points)
False alarms outside labels still count as false alarms, and an anomaly that
no flag touches stays fully missed.

Why we report it. PA is kind to detectors, so it makes scores look much
better than they are. It is here ONLY to show how much it inflates the
numbers, so every PA F1 is shown beside the event-level F1 and the
point-wise F1. It is never the headline.

The random detector. To see how far PA alone can lift a detector that knows
nothing, "Random 1%" flags each scorable test point independently with
probability RANDOM_FLAG_RATE (1%), and never flags the first SCORE_WINDOW
points. Its random numbers depend only on (seed, channel name), so the flags
do not change with channel order or with which channels are run.

Where the flags come from (no torch is needed, nothing is retrained):
  * fixed-threshold baselines (T2): rescored from the baseline scores;
  * dynamic-threshold baselines (T3): rescored from the baseline scores;
  * LSTM forecaster (T3) and LSTM autoencoder (T4): the SAVED error arrays
    ``<errors dir>/seed{s}/{chan}.npy`` go through the same dynamic threshold.
Labels are used only to score.

Cross-check: before anything is written, the event-level and point-wise
counts of every row that also exists in the committed T2/T3/T4 channel files
must match them exactly. If they do not, the run stops with a ValueError.

Outputs (in ``out_dir``):
  t5_point_adjust_channels.csv   one row per (detector, seed, label row)
  t5_point_adjust_summary.csv    one row per (detector, SMAP / MSL / ALL):
      counts are summed within one seed, metrics computed, then mean and
      sample std (ddof=1) are taken over seeds (std is NaN for one run).

Run:  python -m src.run_point_adjust [--seeds 0 1 2] [--no-crosscheck]
"""

import argparse
import time
import zlib
from pathlib import Path

import numpy as np
import pandas as pd

from src import config, data_loader, evaluate, run_baselines
from src.run_dynamic_baselines import flags_from_errors, score_label_row

# (detector name, threshold kind), in table order. Names match t4_comparison.csv.
DETECTORS = [
    ("Rolling z-score", "fixed"),
    ("Isolation Forest", "fixed"),
    ("Rolling z-score", "dynamic"),
    ("Isolation Forest", "dynamic"),
    ("LSTM forecaster", "dynamic"),
    ("LSTM autoencoder", "dynamic"),
    ("Random 1%", "none"),
]
_BASELINE_METHOD = {"Rolling z-score": "zscore", "Isolation Forest": "iforest"}

CHANNEL_COLS = ["detector", "threshold", "seed", "chan_id", "spacecraft",
                "label_row", "n_flagged_points", "tp", "fp", "fn",
                "point_tp", "point_fp", "point_fn", "pa_tp", "pa_fp", "pa_fn"]
CHECK_COLS = ["tp", "fp", "fn", "point_tp", "point_fp", "point_fn"]
METRICS = ["precision", "recall", "f1", "f05", "point_f1",
           "pa_precision", "pa_recall", "pa_f1"]


def random_flags(n_test, seed, chan_id):
    """Random flags: each point after SCORE_WINDOW is flagged with RANDOM_FLAG_RATE.

    The generator is seeded with (seed, a checksum of the channel name), so
    the same (seed, channel) always gives the same flags.
    """
    flags = np.zeros(n_test, dtype=bool)
    if n_test <= config.SCORE_WINDOW:
        return flags
    rng = np.random.default_rng([seed, zlib.crc32(chan_id.encode())])
    flags[config.SCORE_WINDOW:] = rng.random(n_test - config.SCORE_WINDOW) \
        < config.RANDOM_FLAG_RATE
    return flags


def _saved_errors(err_root, seed, chan):
    path = Path(err_root) / f"seed{seed}" / f"{chan}.npy"
    if not path.exists():
        raise FileNotFoundError(f"saved errors not found: {path}")
    return np.load(path, allow_pickle=False)


def _channel_flags(chan, train, test, seeds, t3_dir, t4_dir):
    """{(detector, threshold, seed): flags} for one channel (seed None = no seed)."""
    n_test = len(test)
    values = test[config.SCORE_WINDOW:, config.VALUE_COLUMN]
    out = {}
    for name, method in _BASELINE_METHOD.items():
        scores, thr = run_baselines.score_channel(train, test, method)
        out[(name, "fixed", None)] = run_baselines.flags_from_scores(scores, thr, n_test)
        errs = np.nan_to_num(run_baselines.scorable_test_scores(train, test, method),
                             nan=0.0)  # no score = no evidence of anomaly
        out[(name, "dynamic", None)] = flags_from_errors(errs, values, n_test)
    for seed in seeds:
        for name, root in (("LSTM forecaster", t3_dir), ("LSTM autoencoder", t4_dir)):
            out[(name, "dynamic", seed)] = flags_from_errors(
                _saved_errors(root, seed, chan), values, n_test)
        out[("Random 1%", "none", seed)] = random_flags(n_test, seed, chan)
    return out


def _score_row(flags, lab, n_test):
    """Event, point-wise and point-adjust counts for one label row."""
    base = score_label_row(flags, lab, n_test)
    pa = evaluate.point_adjust_counts(flags, lab["sequences"], n_test=n_test)
    return {"n_flagged_points": base["n_flagged_points"],
            **{k: base[k] for k in CHECK_COLS},
            "pa_tp": pa["tp"], "pa_fp": pa["fp"], "pa_fn": pa["fn"]}


def _crosscheck(channels, results_dir):
    """Check every row against the committed T2/T3/T4 channel files.

    Raises FileNotFoundError if a file is missing, and ValueError if a row has
    no match or differs from it.
    """
    results_dir = Path(results_dir)
    sources = [("t2_baselines_channels.csv", "fixed", None),
               ("t3_dynamic_baselines_channels.csv", "dynamic", None),
               ("t3_lstm_channels.csv", "dynamic", "LSTM forecaster"),
               ("t4_ae_channels.csv", "dynamic", "LSTM autoencoder")]
    names = {m: n for n, m in _BASELINE_METHOD.items()}
    for fname, thr, fixed_name in sources:
        path = results_dir / fname
        if not path.exists():
            raise FileNotFoundError(
                f"cross-check needs the committed counterpart {path}; "
                "restore it or pass crosscheck=False (--no-crosscheck)")
        old = pd.read_csv(path)
        old["detector"] = fixed_name if fixed_name else old["method"].map(names)
        old["threshold"] = thr
        if "seed" not in old.columns:
            old["seed"] = np.nan
        mine = channels[(channels["threshold"] == thr)
                        & channels["detector"].isin([fixed_name] if fixed_name
                                                  else list(_BASELINE_METHOD))]
        merged = mine.merge(old, on=["detector", "seed", "chan_id", "label_row"],
                            suffixes=("", "_old"))
        # Every row of ours that has a counterpart detector must find its match,
        # so a deleted or renamed row cannot make the check pass by checking nothing.
        if len(merged) != len(mine) or len(mine) == 0:
            raise ValueError(
                f"{fname}: {len(merged)} of {len(mine)} rows found a committed "
                "match; every row must")
        for _, r in merged.iterrows():
            for c in CHECK_COLS:
                if r[c] != r[c + "_old"]:
                    seed = "none" if pd.isna(r["seed"]) else int(r["seed"])
                    raise ValueError(
                        f"{r['detector']} seed {seed} {r['chan_id']} row "
                        f"{r['label_row']}: {c} is {r[c]} here but {r[c + '_old']} "
                        f"in committed {fname}")
        print(f"cross-check: {len(merged)} rows match {fname}")


def _metrics(g):
    """The metric columns for one group of rows (counts summed first: micro)."""
    s = {c: int(g[c].sum()) for c in CHECK_COLS + ["pa_tp", "pa_fp", "pa_fn"]}
    ev = evaluate.prf(s["tp"], s["fp"], s["fn"])
    pw = evaluate.prf(s["point_tp"], s["point_fp"], s["point_fn"])
    pa = evaluate.prf(s["pa_tp"], s["pa_fp"], s["pa_fn"])
    return {"precision": ev["precision"], "recall": ev["recall"], "f1": ev["f1"],
            "f05": evaluate.fbeta(ev["precision"], ev["recall"], 0.5),
            "point_f1": pw["f1"], "pa_precision": pa["precision"],
            "pa_recall": pa["recall"], "pa_f1": pa["f1"],
            "tp": s["tp"], "fp": s["fp"], "fn": s["fn"]}


def summarise(channels):
    """One row per (detector, SMAP/MSL/ALL): mean and sample std over seeds."""
    rows = []
    for name, thr in DETECTORS:
        sub = channels[(channels["detector"] == name) & (channels["threshold"] == thr)]
        # Deterministic detectors have no seed: treat them as one run.
        seed_key = sub["seed"].fillna(-1)
        for sc in (*config.SPACECRAFT, "ALL"):
            per_seed = []
            for sd in sorted(seed_key.unique()):
                g = sub[seed_key == sd]
                g = g if sc == "ALL" else g[g["spacecraft"] == sc]
                per_seed.append(_metrics(g))
            df = pd.DataFrame(per_seed)
            row = {"detector": name, "threshold": thr, "spacecraft": sc,
                   "n_seeds": len(df)}
            for m in METRICS:
                row[m] = float(df[m].mean())
                row[m + "_std"] = float(df[m].std(ddof=1)) if len(df) > 1 else np.nan
            for m in ("tp", "fp", "fn"):
                row[m] = float(df[m].mean())
            rows.append(row)
    return pd.DataFrame(rows)


def main(data_dir=None, labels_path=None, out_dir=None, results_dir=None,
         t3_errors_dir=None, t4_errors_dir=None, seeds=config.RANDOM_SEEDS,
         crosscheck=True):
    """Rescore all detectors; write the channels and summary CSVs; return the summary."""
    start = time.time()
    results_dir = Path(results_dir) if results_dir is not None else config.RESULTS_DIR
    out_dir = Path(out_dir) if out_dir is not None else results_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    t3_dir = Path(t3_errors_dir) if t3_errors_dir is not None \
        else config.PROCESSED_DATA_DIR / "t3_errors"
    t4_dir = Path(t4_errors_dir) if t4_errors_dir is not None \
        else config.PROCESSED_DATA_DIR / "t4_errors"
    seeds = tuple(seeds)
    labels = data_loader.load_labels(labels_path)

    flag_cache, n_tests = {}, {}   # chan -> {(detector, threshold, seed): flags}
    rows = []
    for label_row, lab in labels.iterrows():
        chan = lab["chan_id"]
        if chan not in flag_cache:     # P-2 has two label rows: load it once
            train, test = data_loader.load_channel(chan, data_dir)
            n_tests[chan] = len(test)
            flag_cache[chan] = _channel_flags(chan, train, test, seeds, t3_dir, t4_dir)
        n_test = n_tests[chan]
        for name, thr in DETECTORS:
            for seed in (seeds if (name, thr, seeds[0]) in flag_cache[chan] else [None]):
                flags = flag_cache[chan][(name, thr, seed)]
                rows.append({"detector": name, "threshold": thr, "seed": seed,
                             "chan_id": chan, "spacecraft": lab["spacecraft"],
                             "label_row": int(label_row),
                             **_score_row(flags, lab, n_test)})
    channels = pd.DataFrame(rows, columns=CHANNEL_COLS)
    channels["seed"] = channels["seed"].astype("Int64")   # blank, not 0.0, when no seed

    if crosscheck:
        _crosscheck(channels, results_dir)
    summary = summarise(channels)

    cols = ["detector", "threshold", "spacecraft", "n_seeds"]
    for m in METRICS:
        cols += [m, m + "_std"]
    summary = summary[cols + ["tp", "fp", "fn"]]
    channels.to_csv(out_dir / "t5_point_adjust_channels.csv", index=False)
    summary.to_csv(out_dir / "t5_point_adjust_summary.csv", index=False)
    print(summary.round(3).to_string(index=False))
    print(f"Runtime: {time.time() - start:.1f} s")
    return summary


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--seeds", type=int, nargs="+", default=list(config.RANDOM_SEEDS),
                    help="seeds for the LSTM rows and Random 1%% (default 0 1 2)")
    ap.add_argument("--t3-errors-dir", default=None,
                    help="default data/processed/t3_errors")
    ap.add_argument("--t4-errors-dir", default=None,
                    help="default data/processed/t4_errors")
    ap.add_argument("--out-dir", default=None, help="where CSVs go (default results/)")
    ap.add_argument("--no-crosscheck", action="store_true",
                    help="skip the comparison with the committed T2/T3/T4 channel files")
    a = ap.parse_args()
    main(out_dir=a.out_dir, t3_errors_dir=a.t3_errors_dir,
         t4_errors_dir=a.t4_errors_dir, seeds=a.seeds,
         crosscheck=not a.no_crosscheck)
