"""
Tables and figure for P3 R2 and R4a, from the committed per-run files.
Run from projects/06_rta_shield: python -m src.summarise
"""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

RESULTS = Path(__file__).resolve().parent.parent / "results"
CONDITION = ["target", "kind", "size", "shield"]
RATES = ["violation", "docked", "max_excess", "delta_v", "intervention_rate", "steps"]


def by_seed_mean_sd(df, keys, columns):
    """Mean within each seed, then mean and SD over seeds."""
    per_seed = df.groupby([*keys, "seed"])[columns].mean()
    out = per_seed.groupby(level=keys).agg(["mean", "std"])
    out.columns = [f"{c}_{'sd' if s == 'std' else s}" for c, s in out.columns]
    return out


def fault_map(runs):
    out = by_seed_mean_sd(runs, CONDITION, RATES)
    g = runs.groupby(CONDITION)
    out["runs"] = g.size()
    out["violating_runs"] = g["violation"].sum()
    out["worst_excess"] = g["max_excess"].max()
    out["runs_no_solution"] = g["no_solution"].agg(lambda s: (s > 0).sum())
    out["runs_non_finite"] = g["non_finite"].agg(lambda s: (s > 0).sum())
    return out.reset_index()


def alarms(runs):
    """How often each trivial monitor alarms, and in time, per condition."""
    rows = []
    for key, g in runs[runs.shield != "none"].groupby(CONDITION):
        bad = g[g.violation]
        row = dict(zip(CONDITION, key), runs=len(g), violating_runs=len(bad))
        for w in ("1s", "60s"):
            a = g[f"alarm_step_{w}"]
            row[f"alarm_{w}"] = int((a >= 0).sum())
            row[f"in_time_{w}"] = int(((a >= 0) & (a < g.violation_step))[g.violation].sum())
        rows.append(row)
    return pd.DataFrame(rows)


def figure(table):
    names = {"position_offset": "position offset", "position_offset_from_start": "position offset, from start",
             "position_drift": "position drift", "velocity_low": "velocity reads low",
             "velocity_offset": "velocity offset", "along_velocity": "thrust along velocity"}
    units = {"position_offset": " m", "position_offset_from_start": " m", "position_drift": " m/s",
             "velocity_low": "", "velocity_offset": " m/s"}

    def label(r):
        if r["size"] == 0:
            return names.get(r["kind"], r["kind"])
        size = f"{r['size']:.0%}" if r["kind"] == "velocity_low" else f"{r['size']:g}"
        return f"{names[r['kind']]} {size}{units[r['kind']]}"

    ink, muted, colours = "#1f1f1e", "#6b6a66", {"switching": "#2a78d6", "optimisation": "#eb6834"}
    order = table[table.shield == "switching"].reset_index(drop=True)
    parts = [("Corrupted command", order[order.target == "primary"]),
             ("Wrong state (seen by controller and shield)", order[order.target == "state"])]
    fig, axes = plt.subplots(2, 1, figsize=(8, 9.4), sharex=True,
                             gridspec_kw={"height_ratios": [len(p) for _, p in parts], "hspace": 0.13})
    for ax, (title, part) in zip(axes, parts):
        labels = [label(r) for _, r in part.iterrows()]
        for off, shield in ((-0.17, "switching"), (0.17, "optimisation")):
            t = part[["kind", "size"]].merge(table[table.shield == shield], on=["kind", "size"], how="left")
            y = [i + off for i in range(len(t))]
            ax.errorbar(100 * t.violation_mean, y, xerr=100 * t.violation_sd, fmt="o", ms=5.5,
                        color=colours[shield], elinewidth=1.2, label=shield, clip_on=False, zorder=3)
        ax.set_yticks(range(len(labels)), labels, fontsize=9, color=ink)
        ax.set_ylim(len(labels) - 0.4, -0.6)
        ax.set_xlim(-3, 103)
        ax.set_title(title, loc="left", fontsize=10.5, color=ink, fontweight="bold")
        ax.grid(axis="x", color="#e4e3df", lw=0.8)
        ax.tick_params(length=0, colors=muted)
        for side in ax.spines.values():
            side.set_visible(False)
    axes[0].legend(frameon=False, fontsize=9, loc="upper right", title="shield", title_fontsize=9)
    axes[1].set_xlabel("Runs that broke the speed limit, % (mean and SD over 3 seeds of 30 runs)", color=ink)
    fig.savefig(RESULTS / "r4a_violations.png", dpi=200, bbox_inches="tight", facecolor="white")


def main():
    r2 = pd.read_csv(RESULTS / "r2_runs.csv")
    s = by_seed_mean_sd(r2, ["shield"], RATES + ["reached"])
    s["worst_excess"] = r2.groupby("shield")["max_excess"].max()
    s.to_csv(RESULTS / "r2_summary.csv", float_format="%.6g")
    runs = pd.read_csv(RESULTS / "r4a_runs.csv", keep_default_na=False)   # "nan" is a fault name here
    table = fault_map(runs)
    table.to_csv(RESULTS / "r4a_summary.csv", index=False, float_format="%.6g")
    alarms(runs).to_csv(RESULTS / "r4a_alarms.csv", index=False)
    figure(table)


if __name__ == "__main__":
    main()
