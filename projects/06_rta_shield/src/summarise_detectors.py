"""
Tables and figure for P3 R5, from the committed per-run and per-flip files.
Run from projects/06_rta_shield: python -m src.summarise_detectors
"""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

RESULTS = Path(__file__).resolve().parent.parent / "results"
ORDER = ["jump", "envelope", "physics", "learned", "spread"]
QUIET = ("none", "noise x2", "thrust 0.9")


def in_time(alarms):
    """Share of violating runs warned in time, per state fault and detector: mean and SD over networks."""
    a = alarms[(alarms.target == "state") & (alarms.violation_step >= 0)]
    per_net = a.assign(hit=a.verdict == "in_time").groupby(["condition", "detector", "network"]).hit.agg(["mean", "size"])
    out = per_net.groupby(level=[0, 1]).agg(rate=("mean", "mean"), sd=("mean", "std"), violating_runs=("size", "first"))
    return out.reset_index()


def false_alarms(alarms):
    """Share of runs with an alarm when the sensors are right."""
    a = alarms[alarms.target != "state"]
    per_net = a.assign(hit=a.alarm_step >= 0).groupby(["condition", "detector", "network"]).hit.agg(["mean", "size"])
    out = per_net.groupby(level=[0, 1]).agg(rate=("mean", "mean"), sd=("mean", "std"), runs=("size", "first"))
    return out.reset_index()


def rules(hit, false):
    """Plan rules 1 to 3 for each state fault."""
    t = hit.pivot(index="condition", columns="detector", values="rate")
    n = hit.groupby("condition").violating_runs.first()
    clean = false[false.condition == "none"].set_index("detector").rate
    others = t[["jump", "envelope", "physics"]].max(axis=1)
    out = pd.DataFrame({"violating_runs": n, "best_without_learning": others})
    for d in ("learned", "spread"):
        out[f"{d}_margin"] = t[d] - others
        out[f"{d}_adds"] = (n >= 20) & (t[d] - others >= 0.10) & (clean[d] <= 0.10)
    out["all_below_half"] = (t < 0.5).all(axis=1)
    return out.reset_index()


def flip_table(flips):
    g = flips.groupby(["group", "network"])[["silenced", "crying_wolf"]].mean()
    out = g.groupby(level=0).agg(["mean", "std"])
    out.columns = [f"{a}_{'sd' if b == 'std' else b}" for a, b in out.columns]
    total = flips.groupby("group")
    out["flips"] = total.size()
    out["silenced_flips"] = total.silenced.sum()
    out["crying_flips"] = total.crying_wolf.sum()
    for check in ("checksum", "weight_range"):
        out[f"silenced_caught_by_{check}"] = (flips.silenced & flips[check]).groupby(flips.group).sum()
        out[f"crying_caught_by_{check}"] = (flips.crying_wolf & flips[check]).groupby(flips.group).sum()
    return out.reset_index()


def figure(hit, false, path):
    order = list(dict.fromkeys(hit.condition))
    kinds = {"position_offset_from_start": ("offset from start", " m"), "position_offset": ("offset at onset", " m"),
             "position_drift": ("drift", " m/s"), "velocity_low": ("velocity reads low", ""),
             "velocity_offset": ("velocity offset", " m/s"), "frozen": ("frozen", ""), "zeros": ("all zeros", "")}

    def key(c):
        kind, _, size = c.partition(" ")
        return list(kinds).index(kind), float(size or 0)

    def label(c):
        kind, _, size = c.partition(" ")
        name, unit = kinds[kind]
        return f"{name} {float(size):.0%}" if kind == "velocity_low" else f"{name} {size}{unit}".strip() if size else name

    order = sorted(order, key=key)
    names = {"none": "FALSE ALARMS: normal run", "noise x2": "FALSE ALARMS: noise doubled",
             "thrust 0.9": "FALSE ALARMS: thrust 10% weak"}
    table = pd.concat([hit, false[false.condition.isin(QUIET)]])
    p = table.pivot(index="condition", columns="detector", values="rate").loc[order + list(QUIET), ORDER] * 100
    fig, ax = plt.subplots(figsize=(8.2, 9.2))
    ax.imshow(p.values, cmap="Blues", vmin=0, vmax=130, aspect="auto")
    for i, row in enumerate(p.values):
        for j, v in enumerate(row):
            ax.text(j, i, f"{v:.0f}", ha="center", va="center", fontsize=9, color="white" if v > 75 else "#1f1f1e")
    ax.set_xticks(range(5), ["jump\n(trivial)", "envelope\n(trivial)", "physics\ncheck", "learned\nforecaster",
                             "dropout\nspread"], fontsize=9)
    ax.set_yticks(range(len(p)), [label(c) for c in order] + [names[c] for c in QUIET], fontsize=9)
    ax.xaxis.tick_top()
    ax.axhline(len(order) - 0.5, color="#1f1f1e", lw=1.5)
    ax.tick_params(length=0)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.set_title("Warned before the speed limit broke, % of violating runs\n(bottom rows: false alarms, % of runs)",
                 loc="left", fontsize=10.5, pad=10)
    fig.savefig(path, dpi=200, bbox_inches="tight", facecolor="white")


def main():
    alarms = pd.read_csv(RESULTS / "r5_alarms.csv.gz", keep_default_na=False)
    flips = pd.read_csv(RESULTS / "r5_flips.csv")
    hit, false = in_time(alarms), false_alarms(alarms)
    for name, t in (("in_time", hit), ("false_alarms", false), ("rules", rules(hit, false)),
                    ("flip_summary", flip_table(flips))):
        t.to_csv(RESULTS / f"r5_{name}.csv", index=False, float_format="%.4g")
    figure(hit, false, RESULTS / "r5_in_time.png")


if __name__ == "__main__":
    main()
