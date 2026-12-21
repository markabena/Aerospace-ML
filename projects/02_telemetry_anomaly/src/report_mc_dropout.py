"""
P1 phase U2: where do the MC-dropout intervals fail? (no torch needed)

``run_mc_dropout`` writes pooled coverage. A pooled number can look fine while
single channels are badly wrong in opposite directions, so this script reads
``u2_coverage_channels.csv`` and reports the channels one by one:

  u2_channel_failures.csv  one row per (label row, sigma): coverage of the 90%
                           interval on normal points (mean, min, max over
                           seeds), interval width, and a verdict, worst first
  u2_calibration.png       nominal vs empirical coverage, per spacecraft

Verdicts use the tolerance fixed in the U2 plan (within 0.05 of 0.90):
  overconfident   coverage below 0.85: the truth falls outside too often
  underconfident  coverage above 0.95: the intervals are wider than needed
  ok              in between

It also prints the retrain check: the dropout-off event F1 must be within 0.03
of T3's 0.770, otherwise the coverage describes a different model.

Run:  python -m src.report_mc_dropout [--results-dir DIR]
"""

import argparse
from pathlib import Path

import pandas as pd

from src import config
from src.run_mc_dropout import T3_EVENT_F1, VARIANTS

LEVEL = 0.9
TOLERANCE = 0.05          # Fixed in the U2 plan before any result.
MAX_F1_GAP = 0.03         # Same.
N_LABEL_ROWS = 82         # The whole SMAP/MSL label file.
MIN_SEEDS = 3
NAMES = {"mc": "dropout only", "mc+noise": "dropout + noise",
         "noise": "constant noise (trivial baseline)"}
COLOURS = {"mc": "#257de0", "mc+noise": "#f47230", "noise": "#00b894"}
MARKERS = {"mc": "o", "mc+noise": "s", "noise": "^"}


def verdict(coverage, level=LEVEL, tol=TOLERANCE):
    """'overconfident', 'underconfident' or 'ok' for one coverage value."""
    if pd.isna(coverage):
        return "no normal points"
    # Rounded so that a gap of exactly 0.05 is not decided by float noise.
    gap = round(coverage - level, 9)
    if gap < -tol:
        return "overconfident"
    return "underconfident" if gap > tol else "ok"


def channel_failures(cov, level=LEVEL):
    """One row per (label row, sigma), sorted by distance from ``level``."""
    d = cov[cov["level"] == level].copy()
    d["cov_normal"] = d["k_normal"] / d["n_normal"].where(d["n_normal"] > 0)
    d["cov_anom"] = d["k_anom"] / d["n_anom"].where(d["n_anom"] > 0)
    out = d.groupby(["label_row", "chan_id", "spacecraft", "sigma"], as_index=False).agg(
        n_seeds=("seed", "nunique"), n_normal=("n_normal", "first"),
        coverage_normal_mean=("cov_normal", "mean"),
        coverage_normal_min=("cov_normal", "min"),
        coverage_normal_max=("cov_normal", "max"),
        coverage_anom_mean=("cov_anom", "mean"),
        width_normal_mean=("width_normal", "mean"),
        sigma_noise_mean=("sigma_noise", "mean"))
    out["verdict"] = out["coverage_normal_mean"].map(verdict)
    out["gap"] = (out["coverage_normal_mean"] - level).abs()
    return out.sort_values(["sigma", "gap", "label_row"],
                           ascending=[True, False, True]).reset_index(drop=True)


def retrain_check(calib):
    """(mean event F1 over seeds, True if it is close enough to T3's)."""
    f1 = calib[(calib["spacecraft"] == "ALL") & (calib["seed"].astype(str) == "mean")]
    f1 = float(f1["event_f1_det"].iloc[0])
    return f1, abs(f1 - T3_EVENT_F1["mean"]) <= MAX_F1_GAP


def is_complete(cov):
    """True when at least 3 seeds each cover all 82 label rows."""
    rows = cov.groupby("seed")["label_row"].nunique()
    return len(rows) >= MIN_SEEDS and bool((rows == N_LABEL_ROWS).all())


def plot_calibration(cov, path):
    """Nominal vs empirical coverage on normal points; band = min to max over seeds."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    both = pd.concat([cov, cov.assign(spacecraft="ALL")], ignore_index=True)
    g = both.groupby(["spacecraft", "sigma", "seed", "level"])[["k_normal", "n_normal"]].sum()
    g = (g["k_normal"] / g["n_normal"]).rename("coverage").reset_index()
    fig, axes = plt.subplots(1, 3, figsize=(12, 4.6), sharex=True, sharey=True)
    for ax, craft in zip(axes, ("SMAP", "MSL", "ALL")):
        ax.plot([0, 1], [0, 1], color="#8a8a86", lw=1, ls="--", label="perfect calibration")
        for v in VARIANTS:
            sub = g[(g["spacecraft"] == craft) & (g["sigma"] == v)]
            if sub.empty:
                continue
            by = sub.groupby("level")["coverage"].agg(["mean", "min", "max"])
            ax.fill_between(by.index, by["min"], by["max"], color=COLOURS[v], alpha=0.18, lw=0)
            ax.plot(by.index, by["mean"], color=COLOURS[v], lw=2, marker=MARKERS[v],
                    ms=5, markevery=3, label=NAMES[v])
        ax.set_title({"ALL": "SMAP + MSL"}.get(craft, craft))
        ax.set_xlabel("Nominal coverage")
        ax.set_xlim(0, 1)
        ax.set_ylim(0, 1.02)
        ax.grid(color="#e6e5e0", lw=0.8)
        ax.set_axisbelow(True)
        ax.spines[["top", "right"]].set_visible(False)
    axes[0].set_ylabel("Empirical coverage (normal points)")
    handles, names = axes[0].get_legend_handles_labels()
    fig.legend(handles, names, loc="lower center", ncol=4, frameon=False)
    fig.suptitle(f"Below the dashed line = overconfident. Mean of {cov['seed'].nunique()} "
                 "seed(s), band = min to max.", fontsize=11)
    fig.tight_layout(rect=(0, 0.07, 1, 1))
    fig.savefig(path, dpi=150)
    plt.close(fig)


def main(results_dir=None, n_worst=10):
    out = Path(results_dir) if results_dir is not None else config.RESULTS_DIR
    cov = pd.read_csv(out / "u2_coverage_channels.csv")
    calib = pd.read_csv(out / "u2_calibration_summary.csv")
    fails = channel_failures(cov)
    fails.to_csv(out / "u2_channel_failures.csv", index=False)
    plot_calibration(cov, out / "u2_calibration.png")

    complete = is_complete(cov)
    if complete:
        f1, ok = retrain_check(calib)
        print(f"Retrain check: event F1 {f1:.3f} vs T3 {T3_EVENT_F1['mean']:.3f}: "
              + ("PASS" if ok else "STOP, more than 0.03 apart. Do not read the coverage yet."))
    else:
        print("INCOMPLETE: this is not all 82 label rows on 3 seeds. "
              "Fine as a test, not a result.")
    print(f"\nLabel rows by verdict ({LEVEL:.0%} interval, normal points):")
    print(pd.crosstab(fails["sigma"], fails["verdict"]).to_string())
    cols = ["chan_id", "spacecraft", "coverage_normal_mean", "coverage_normal_min",
            "coverage_normal_max", "width_normal_mean", "verdict"]
    for v in VARIANTS:
        print(f"\nWorst {n_worst}: {NAMES[v]}")
        print(fails[fails["sigma"] == v][cols].head(n_worst).round(3).to_string(index=False))
    return fails, complete


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--results-dir")
    main(ap.parse_args().results_dir)
