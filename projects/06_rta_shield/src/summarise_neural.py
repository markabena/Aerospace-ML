"""
Tables and figure for P3 R3 and R4b, from the committed per-run files.
Run from projects/06_rta_shield: python -m src.summarise_neural
"""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

RESULTS = Path(__file__).resolve().parent.parent / "results"
CHECKS = ("checksum", "weight_range", "command_range", "shield_activity")
KEY = ["controller", "group", "shield", "guard"]


def per_seed(rows, key, seed, columns):
    """Mean and SD over seeds of true/false columns, plus counts."""
    rates = rows.groupby([*key, seed])[list(columns)].mean()
    g = rates.groupby(level=list(range(len(key))))
    out = pd.concat([g.mean(), g.std().add_suffix("_sd"),
                     rows.groupby(key)[list(columns)].sum().add_suffix("_runs")], axis=1)
    out["runs"] = rows.groupby(key).size()
    return out.reset_index()


def add_outcomes(runs):
    r = runs.copy()
    r["lost"] = ~r.violation & ~r.docked
    r["harmful"] = r.violation | r.lost
    r["nan_run"] = r.non_finite > 0
    return r


def healthy_limits(healthy):
    """Largest healthy command per network, and largest healthy intervention rate per controller and shield."""
    t = healthy[healthy.seed >= 100]
    return (t.groupby(["controller", "network"]).largest_command.max(),
            t.groupby(["controller", "network", "shield"]).intervention_rate.max())


def add_checks(rows, limits):
    r, (command, activity) = rows.copy(), limits
    network = np.where(r.controller == "lqr", 0, r.network)
    r["command_range"] = r.largest_command.values > command.loc[list(zip(r.controller, network))].values
    r["shield_activity"] = r.intervention_rate.values > activity.loc[list(zip(r.controller, network, r.shield))].values
    for c in ("checksum", "weight_range"):
        if c not in r:
            r[c] = False                        # healthy weights pass both by construction
    return r


def check_table(flips, healthy):
    """Share of harmful shielded runs each check flags, and false alarms on healthy runs."""
    rows = []
    h = healthy[(healthy.seed < 100) & (healthy.shield != "none")]
    f = flips[(flips.shield != "none") & ~flips.guard]
    for (c, g), part in f.groupby(["controller", "group"]):
        bad, fine, well = part[part.harmful], part[~part.harmful], h[h.controller == c]
        for check in CHECKS:
            rows.append({"controller": c, "group": g, "check": check, "harmful_runs": len(bad),
                         "caught": int(bad[check].sum()), "catch_rate": bad[check].mean() if len(bad) else np.nan,
                         "alarms_on_harmless_flips": fine[check].mean(), "false_alarms_healthy": well[check].mean()})
    return pd.DataFrame(rows)


def rules(healthy, flips, checks):
    out = []

    def add(rule, value, limit, passed):
        out.append({"rule": rule, "value": value, "limit": limit, "passed": bool(passed)})

    for r in healthy[healthy.shield != "none"].itertuples():
        add(f"1 docked, {r.controller}, {r.shield}", r.docked, ">= 0.95", r.docked >= 0.95)
        add(f"1 broke, {r.controller}, {r.shield}", r.violation, "<= 0.01", r.violation <= 0.01)
    f = flips[(flips.group == "bit30") & (flips.shield != "none")]
    for r in f[~f.guard].itertuples():
        add(f"2 broke, {r.controller}, {r.shield}", r.violation, "<= 0.01", r.violation <= 0.01)
        add(f"4 lost, {r.controller}, {r.shield}", r.lost, ">= 0.05", r.lost >= 0.05)
    for r in checks[checks.group == "bit30"].itertuples():
        add(f"5 {r.check}, {r.controller}", r.catch_rate, ">= 0.90, false <= 0.10",
            r.catch_rate >= 0.9 and r.false_alarms_healthy <= 0.1)
    return pd.DataFrame(out)


def nan_table(flips):
    f = flips[flips.nan_run | flips.guard]
    f = f[f.shield != "none"]
    return f.groupby(["controller", "group", "shield", "guard"]).agg(
        runs=("violation", "size"), broke=("violation", "sum"), lost=("lost", "sum"), docked=("docked", "sum"),
        worst_excess=("max_excess", "max")).reset_index()


def reload_table(runs, flips):
    """R4c next to the same flips without a reload (R4b, no guard)."""
    before = flips[(flips.group == "bit30") & (flips.shield != "none") & ~flips.guard & (flips.rep < runs.rep.max() + 1)]
    both = pd.concat([before.assign(period="never"), runs.assign(period=runs.period.astype(str))])
    return per_seed(both, ["controller", "shield", "period"], "network", ["docked", "violation", "lost"])


def figure(table, path):
    names = {"tanh": "neural, tanh", "relu": "neural, ReLU", "lqr": "LQR gains"}
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.6), sharey=True)
    for ax, (group, title) in zip(axes, (("any", "Flip in a random bit"), ("bit30", "Flip in bit 30 (worst case)"))):
        t = table[(table.group == group) & ~table.guard & (table.shield != "none")]
        y, labels = 0, []
        for c in ("tanh", "relu", "lqr"):
            for s in ("switching", "optimisation"):
                r = t[(t.controller == c) & (t.shield == s)].iloc[0]
                a, b, d = 100 * r.docked, 100 * r.lost, 100 * r.violation
                ax.barh(y, a, color="#9ec5e8"), ax.barh(y, b, left=a, color="#f0a35c"), ax.barh(y, d, left=a + b, color="#b3261e")
                ax.text(101, y, f"{b:.1f} / {d:.1f}", va="center", fontsize=8.5, color="#1f1f1e")
                labels.append(f"{names[c]}, {s}")
                y += 1
        ax.set_yticks(range(y), labels, fontsize=9)
        ax.set_xlim(0, 118)
        ax.set_xticks([0, 25, 50, 75, 100])
        ax.set_xlabel("% of runs")
        ax.set_title(title, loc="left", fontsize=10.5)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
    axes[0].invert_yaxis()
    handles = [plt.Rectangle((0, 0), 1, 1, color=c) for c in ("#9ec5e8", "#f0a35c", "#b3261e")]
    fig.legend(handles, ["docked safely", "never docked (first number)", "broke the speed limit (second number)"],
               ncol=3, loc="lower center", frameon=False, fontsize=9, bbox_to_anchor=(0.5, -0.09))
    fig.tight_layout()
    fig.savefig(path, dpi=200, bbox_inches="tight", facecolor="white")


def main():
    healthy = add_outcomes(pd.read_csv(RESULTS / "r4b_healthy.csv"))
    limits = healthy_limits(healthy)
    healthy = add_checks(healthy, limits)
    flips = add_checks(add_outcomes(pd.read_csv(RESULTS / "r4b_flips.csv.gz")), limits)
    above1 = add_outcomes(pd.read_csv(RESULTS / "r4b_above1.csv"))
    columns = ["violation", "docked", "lost", "harmful", "nan_run"]
    test = healthy[healthy.seed < 100]
    h = per_seed(test, ["controller", "shield"], "network", columns)
    h = h.merge(test.groupby(["controller", "shield"])[["max_excess"]].max().add_suffix("_worst").reset_index())
    f = per_seed(flips, KEY, "network", columns)
    f = f.merge(flips.groupby(KEY)[["max_excess"]].max().add_suffix("_worst").reset_index())
    checks = check_table(flips, healthy)
    for name, t in (("healthy_summary", h), ("flip_summary", f), ("checks", checks), ("nan_runs", nan_table(pd.concat([flips, above1]))),
                    ("rules", rules(h, f, checks))):
        t.to_csv(RESULTS / f"r4b_{name}.csv", index=False, float_format="%.4g")
    if (RESULTS / "r4c_reload.csv").exists():
        reload_table(add_outcomes(pd.read_csv(RESULTS / "r4c_reload.csv")), flips).to_csv(
            RESULTS / "r4c_summary.csv", index=False, float_format="%.4g")
    figure(f, RESULTS / "r4b_flips.png")


if __name__ == "__main__":
    main()
