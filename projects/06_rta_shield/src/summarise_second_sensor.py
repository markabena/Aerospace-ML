"""
Tables and figure for P3 R5b, from the committed per-run files.
Run from projects/06_rta_shield: python -m src.summarise_second_sensor
"""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

RESULTS = Path(__file__).resolve().parent.parent / "results"
KEY = ["condition", "detector", "noise", "bias", "share"]
FROM_START = "position_offset_from_start"


def over_seeds(rows, key, hit):
    """Mean and SD over seeds of a true/false column, with counts."""
    per = rows.assign(hit=hit).groupby([*key, "seed"]).hit.agg(["mean", "sum", "size"])
    return per.groupby(level=list(range(len(key)))).agg(
        rate=("mean", "mean"), sd=("mean", "std"), hits=("sum", "sum"), runs=("size", "sum")).reset_index()


def in_time(alarms):
    a = alarms[(alarms.target == "state") & (alarms.violation_step >= 0)]
    return over_seeds(a, KEY, a.verdict == "in_time")


def false_alarms(alarms):
    a = alarms[alarms.target != "state"]
    return over_seeds(a, KEY, a.alarm_step >= 0)


def lead_times(alarms):
    """Post hoc: seconds between an in-time alarm and the violation, position comparison only."""
    a = alarms[(alarms.detector == "position") & (alarms.verdict == "in_time") & (alarms.violation_step >= 0)]
    a = reference(a).assign(lead=lambda d: d.violation_step - d.alarm_step)
    return a.groupby(["condition", "shield"]).lead.agg(["min", "median", "size"]).reset_index()


def loop_table(runs):
    key = ["condition", "shield_reads"]
    broke, docked = over_seeds(runs, key, runs.violation), over_seeds(runs, key, runs.docked)
    out = broke.rename(columns={"rate": "broke", "sd": "broke_sd", "hits": "broke_runs"})
    out["docked"], out["docked_sd"] = docked.rate, docked.sd
    out["worst_excess"] = runs.groupby(key).max_excess.max().values
    return out


def reference(table, share=0.0):
    return table[(table.noise == 1) & (table.bias == 0.5) & (table.share == share)]


def rules(hit, false, loop):
    """Plan rules 1 to 4: (rule, value, limit, passed)."""
    at = lambda t, c, d: t[(t.condition == c) & (t.detector == d)].rate.iloc[0]  # noqa: E731
    ref, small = reference(hit), [f"{FROM_START} 5", f"{FROM_START} 10"]
    found = [at(ref, c, "position") for c in small]
    gain = [at(ref, c, "position") - at(ref, c, "physics") for c in small]
    quiet = at(reference(false), "none", "position")
    shared = at(reference(hit, 1.0), small[1], "position")
    near = loop[loop.shield_reads == "nearer"].set_index("condition")
    single = near.drop(index=["none", "both +10 m"])
    return pd.DataFrame([
        ("1 warned in time, 5 m", found[0], ">= 0.95", found[0] >= 0.95),
        ("1 warned in time, 10 m", found[1], ">= 0.95", found[1] >= 0.95),
        ("1 false alarms, fault-free", quiet, "<= 0.10", quiet <= 0.10),
        ("2 best margin over the physics check", max(gain), ">= 0.10", max(gain) >= 0.10),
        ("3 warned in time, 10 m, fault fully shared", shared, "<= 0.10", shared <= 0.10),
        ("4 worst share of runs over the limit, single-sensor faults", single.broke.max(), "<= 0.01",
         single.broke.max() <= 0.01),
        ("4 docked, fault-free", near.docked["none"], ">= 0.90", near.docked["none"] >= 0.90),
    ], columns=["rule", "value", "limit", "passed"])


def heat(ax, table, title, fmt="{:.0f}"):
    v = table.values * 100
    ax.imshow(v, cmap="Blues", vmin=0, vmax=130, aspect="auto")
    for i, row in enumerate(v):
        for j, x in enumerate(row):
            ax.text(j, i, fmt.format(x), ha="center", va="center", fontsize=9, color="white" if x > 75 else "#1f1f1e")
    ax.set_xticks(range(table.shape[1]), table.columns, fontsize=9)
    ax.set_yticks(range(table.shape[0]), table.index, fontsize=9)
    ax.tick_params(length=0)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.set_title(title, loc="left", fontsize=10)


def figure(hit, loop, path):
    fig, axes = plt.subplots(1, 3, figsize=(13.5, 4.6), gridspec_kw={"width_ratios": [1, 1, 1.15], "wspace": 0.45})
    for ax, size in zip(axes, (5, 10)):
        t = hit[(hit.condition == f"{FROM_START} {size}") & (hit.detector == "position") & (hit.share == 0)]
        heat(ax, t.pivot(index="noise", columns="bias", values="rate"),
             f"Comparison warned in time, %\n{size} m offset from the start")
        ax.set_xlabel("second sensor: bias per axis, m (SD)")
        ax.set_ylabel("second sensor: noise per axis, m (SD)")
    order = list(dict.fromkeys(loop.condition))
    order = [c for c in ("none", "main +5 m", "main +10 m", "main +25 m", "main +100 m", "main -10 m",
                         "main drift 0.2 m/s", "second +10 m", "second -10 m", "both +10 m") if c in order]
    t = loop.pivot(index="condition", columns="shield_reads", values="broke").loc[order, ["main", "second", "mean", "nearer"]]
    heat(axes[2], t, "Runs over the speed limit, %\nby what the shield reads")
    fig.savefig(path, dpi=200, bbox_inches="tight", facecolor="white")


def main():
    alarms = pd.read_csv(RESULTS / "r5b_alarms.csv.gz", keep_default_na=False)
    hit, false = in_time(alarms), false_alarms(alarms)
    loop = loop_table(pd.read_csv(RESULTS / "r5b_loop.csv", keep_default_na=False))
    for name, t in (("in_time", hit), ("false_alarms", false), ("loop_summary", loop), ("rules", rules(hit, false, loop)),
                    ("lead_times", lead_times(alarms))):
        t.to_csv(RESULTS / f"r5b_{name}.csv", index=False, float_format="%.4g")
    figure(hit, loop, RESULTS / "r5b_second_sensor.png")


if __name__ == "__main__":
    main()
