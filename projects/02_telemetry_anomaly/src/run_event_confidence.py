"""
P1 phase U4: does confidence drop when the detector is wrong?

No training and no torch. Reads U2's saved arrays, runs the published dynamic
threshold on the dropout-off errors, and asks for every missed event and every
false alarm whether the dropout spread was higher than in ordinary stretches of
the same channel. Writes, in results/:

  u4_events.csv             one row per (seed, label row, event): kind and ranks
  u4_summary.csv            the plan's measures: per seed, mean, SD, 95% interval
  u4_point_correlation.csv  Spearman(sigma, error) on normal points per channel
  u4_ranks.png              the ranks, per event kind and signal

The rules were fixed before any result:
docs/superpowers/plans/2026-12-23-telemetry-u4-confidence-on-errors.md

Run:  python -m src.run_event_confidence [--processed-dir DIR]
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

from src import config, data_loader, evaluate, intervals
from src import event_confidence as ec
from src import run_mc_dropout as u2
from src.dynamic_threshold import dynamic_threshold
from src.run_conformal import _load

SIGNALS = ("dropout", "volatility", "error")
KINDS = ("missed", "detected", "false alarm", "true alarm")
HIGH_RANK = 0.95          # Fixed in the U4 plan.
N_BOOT = 2000             # Same.


def channel_events(d, lab, label_row, seed):
    """(event rows, count row, correlation row, hidden labels) for one label row."""
    y, m = d["test_y"], len(d["test_y"])
    n_test = m + config.L_S
    error = np.abs(d["test_det"] - y)
    signals = {"dropout": d["test_sigma"], "volatility": ec.volatility(y), "error": error}
    flags = dynamic_threshold(error, y)["flags"]
    ev = evaluate.event_counts(evaluate.pad_unscorable(flags, n_test), lab["sequences"],
                               n_test=n_test)
    normal = ~intervals.label_mask(n_test, lab["sequences"], config.L_S)
    ordinary = normal & ~flags
    fp = set(ev["fp_seqs"])
    typed = ([("detected", s) for s in ev["tp_seqs"]] + [("missed", s) for s in ev["fn_seqs"]]
             + [("false alarm" if s in fp else "true alarm", s) for s in ev["pred_seqs"]])
    ids = {"seed": seed, "chan_id": lab["chan_id"], "spacecraft": lab["spacecraft"],
           "label_row": label_row}
    rows, hidden = [], 0
    for kind, seq in typed:
        c = ec.clip(seq, config.L_S, m)
        if c is None:
            hidden += 1
            continue
        row = {**ids, "kind": kind, "start": seq[0], "end": seq[1]}
        for name, x in signals.items():
            row[f"rank_{name}"], row["n_windows"] = ec.event_rank(x, c, ordinary)
        rows.append(row)
    counts = {**ids, "tp": ev["tp"], "fp": ev["fp"], "fn": ev["fn"]}
    pts = pd.DataFrame({"s": d["test_sigma"][normal], "v": signals["volatility"][normal],
                        "e": error[normal]}).rank()
    corr = {**ids, "spearman_dropout_error": pts["s"].corr(pts["e"]),
            "spearman_volatility_error": pts["v"].corr(pts["e"])}
    return rows, counts, corr, hidden


def _seed_job(args):
    seed, labels, root = args
    return [channel_events(_load(root, seed, lab["chan_id"]), lab, int(row), seed)
            for row, lab in labels.iterrows()]


def check_counts(counts, u3):
    u3 = u3[u3["detector"] == "dynamic"]
    m = counts.merge(u3, on=["seed", "label_row"], suffixes=("", "_u3"), how="outer")
    if len(m) != len(counts) or any((m[c] != m[f"{c}_u3"]).any() for c in ("tp", "fp", "fn")):
        raise ValueError("event counts differ from U3's committed dynamic-threshold counts")
    print(f"Input check: event counts match U3 on all {len(m)} rows")


def summarise(events, n_boot=N_BOOT):
    ok = events.dropna(subset=["rank_dropout"])
    rows = []

    def add(measure, signal, df, stat):
        per = [stat(g) for _, g in df.groupby("seed")]
        lo, hi = ec.channel_bootstrap(df, stat, n=n_boot)
        rows.append({"measure": measure, "signal": signal,
                     **{f"seed{s}": v for s, v in zip(sorted(df["seed"].unique()), per)},
                     "mean": np.mean(per), "std": np.std(per, ddof=1),
                     "ci_low": lo, "ci_high": hi,
                     "events": len(df), "channels": df["chan_id"].nunique()})

    for name in SIGNALS:
        c = f"rank_{name}"
        for kind in KINDS:
            df = ok[ok["kind"] == kind]
            if len(df):
                add(f"mean rank, {kind}", name, df, lambda g, c=c: g[c].mean())
        for kind in ("missed", "false alarm"):
            df = ok[ok["kind"] == kind]
            if len(df):
                add(f"share with rank > {HIGH_RANK}, {kind}", name, df,
                    lambda g, c=c: (g[c] > HIGH_RANK).mean())
        alarms = ok[ok["kind"].isin(["false alarm", "true alarm"])]
        if (alarms["kind"] == "false alarm").any():
            add("AUROC, false vs true alarms", name, alarms, lambda g, c=c: ec.auroc(
                g.loc[g["kind"] == "false alarm", c], g.loc[g["kind"] == "true alarm", c]))
    return pd.DataFrame(rows)


def plot(events, path):
    """Rank of every event (all seeds), by kind, for each signal; bar = mean."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    titles = {"dropout": "Dropout spread", "volatility": "Recent volatility (trivial)",
              "error": "Forecast error (reference)"}
    rng = np.random.default_rng(0)
    fig, axes = plt.subplots(1, 3, figsize=(12, 4.6), sharey=True)
    for ax, name in zip(axes, SIGNALS):
        ax.axhline(0.5, color="#8a8a86", lw=1, ls="--")
        for i, kind in enumerate(KINDS):
            r = events.loc[events["kind"] == kind, f"rank_{name}"].dropna()
            ax.scatter(i + rng.uniform(-0.25, 0.25, len(r)), r, s=14, alpha=0.45,
                       color="#d6336c" if kind in ("missed", "false alarm") else "#257de0", lw=0)
            if len(r):
                ax.plot([i - 0.32, i + 0.32], [r.mean()] * 2, color="#1c1c1a", lw=2.5)
        ax.set_xticks(range(len(KINDS)), [k.replace(" ", "\n") for k in KINDS])
        ax.set_title(titles[name])
        ax.set_ylim(-0.03, 1.03)
        ax.spines[["top", "right"]].set_visible(False)
    axes[0].set_ylabel("Rank among ordinary stretches\nof the same channel and length")
    fig.suptitle("Red = the detector was wrong. Dashed line = no different from an ordinary "
                 "stretch. Black bar = mean. 3 seeds.", fontsize=11)
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


def main(seeds=u2.SEEDS, labels=None, root=None, out_dir=None, n_boot=N_BOOT, workers=None):
    labels = data_loader.load_labels() if labels is None else labels
    root = Path(root) if root is not None else config.PROCESSED_DATA_DIR / u2.PROCESSED_SUBDIR
    out = Path(out_dir) if out_dir is not None else config.RESULTS_DIR
    jobs = [(s, labels, root) for s in seeds]
    if workers == 1:
        done = [_seed_job(j) for j in jobs]
    else:
        with ProcessPoolExecutor(workers or len(jobs)) as pool:
            done = list(pool.map(_seed_job, jobs))
    flat = [r for part in done for r in part]
    events = pd.DataFrame([e for r in flat for e in r[0]])
    check_counts(pd.DataFrame([r[1] for r in flat]), pd.read_csv(out / "u3_detection_channels.csv"))
    corr = pd.DataFrame([r[2] for r in flat])
    hidden = sum(r[3] for r in flat)

    summary = summarise(events, n_boot)
    events.to_csv(out / "u4_events.csv", index=False)
    summary.to_csv(out / "u4_summary.csv", index=False)
    corr.to_csv(out / "u4_point_correlation.csv", index=False)
    plot(events, out / "u4_ranks.png")

    print(f"Events inside the first {config.L_S} points, dropped (all seeds): {hidden}")
    print("Events with too few ordinary windows, dropped (all seeds):")
    print(events[events["rank_dropout"].isna()].groupby("kind").size().to_string())
    print("\nEvents by kind and seed:")
    print(pd.crosstab(events["kind"], events["seed"]).to_string())
    print("\n" + summary.round(3).to_string(index=False))
    print("\nSpearman with error on normal points, median over label rows, by seed:")
    print(corr.groupby("seed")[["spearman_dropout_error", "spearman_volatility_error"]]
          .median().round(3).to_string())
    return {"events": events, "summary": summary, "correlation": corr, "hidden": hidden}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--processed-dir", help="folder holding seed*/<chan>/mc.npz")
    main(root=ap.parse_args().processed_dir)
