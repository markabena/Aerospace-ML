"""
P1 phase U4, after the results: follow-up tables. None of this was in the plan.

The planned AUROC scored "high rank = false alarm" for every signal. Volatility
and error came out well below 0.5, so a *low* rank marks a false alarm there.
This reads results/u4_events.csv and asks how dropout compares with those
reversed scores, and what dismissing uncertain alarms would cost. Writes:

  u4_posthoc_separation.csv  AUROC of dropout and of the reversed signals
  u4_posthoc_dismissal.csv   alarms removed above a dropout rank, per seed
  u4_missed_events.csv       each missed event, mean ranks over seeds

Run:  python -m src.posthoc_event_confidence
"""

import numpy as np
import pandas as pd

from src import config
from src import event_confidence as ec


def _auroc(g, signal, sign):
    f, t = g["kind"] == "false alarm", g["kind"] == "true alarm"
    x = sign * g[f"rank_{signal}"]
    return ec.auroc(x[f], x[t])


def separation(events, n_boot=2000):
    alarms = events[events["kind"].isin(["false alarm", "true alarm"])
                    & events["rank_dropout"].notna()]
    scores = {
        "dropout": lambda g: _auroc(g, "dropout", 1),
        "low volatility": lambda g: _auroc(g, "volatility", -1),
        "low error": lambda g: _auroc(g, "error", -1),
        "dropout minus low volatility":
            lambda g: _auroc(g, "dropout", 1) - _auroc(g, "volatility", -1),
        "dropout minus low error":
            lambda g: _auroc(g, "dropout", 1) - _auroc(g, "error", -1),
    }
    rows = []
    for name, stat in scores.items():
        per = {f"seed{s}": stat(g) for s, g in alarms.groupby("seed")}
        lo, hi = ec.channel_bootstrap(alarms, stat, n=n_boot)
        v = list(per.values())
        rows.append({"score": name, **per, "mean": np.mean(v), "std": np.std(v, ddof=1),
                     "ci_low": lo, "ci_high": hi})
    return pd.DataFrame(rows)


def dismissal(events, thresholds=(0.5, 0.8, 0.9, 0.95)):
    rows = []
    for t in thresholds:
        for s, g in events.dropna(subset=["rank_dropout"]).groupby("seed"):
            f, a = g[g["kind"] == "false alarm"], g[g["kind"] == "true alarm"]
            rows.append({"dropout_rank_above": t, "seed": s,
                         "false_removed": int((f["rank_dropout"] > t).sum()), "false_total": len(f),
                         "true_removed": int((a["rank_dropout"] > t).sum()), "true_total": len(a)})
    return pd.DataFrame(rows)


def missed_events(events):
    m = events[events["kind"] == "missed"]
    return (m.groupby(["chan_id", "start", "end"])
            .agg(seeds=("seed", "nunique"), rank_dropout=("rank_dropout", "mean"),
                 rank_volatility=("rank_volatility", "mean"), rank_error=("rank_error", "mean"))
            .reset_index().sort_values("rank_dropout", ignore_index=True))


def main():
    out = config.RESULTS_DIR
    events = pd.read_csv(out / "u4_events.csv")
    for name, table in (("u4_posthoc_separation", separation(events)),
                        ("u4_posthoc_dismissal", dismissal(events)),
                        ("u4_missed_events", missed_events(events))):
        table.to_csv(out / f"{name}.csv", index=False)
        print(f"\n{name}\n{table.round(3).to_string(index=False)}")


if __name__ == "__main__":
    main()
