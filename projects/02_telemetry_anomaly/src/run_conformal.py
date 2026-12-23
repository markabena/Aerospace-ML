"""
P1 phase U3: are split-conformal intervals calibrated on SMAP/MSL?

No training and no torch. Reads the arrays U2 saved for every (seed, channel)
(``data/processed/u2_mc/seed*/<chan>/mc.npz``) and U2's committed coverage
table, and writes, in results/:

  u3_coverage_channels.csv   one row per (seed, label row, method, level)
  u3_coverage_summary.csv    pooled coverage: per seed, mean, std
  u3_calibration_summary.csv calibration error and share of label rows near 90%
  u3_channel_failures.csv    90% coverage per label row, worst first
  u3_control.csv             positive control: calibrate on even validation
                             points, measure on odd ones
  u3_detection_channels.csv  event counts per (seed, label row, detector)
  u3_detection_summary.csv   precision, recall, F1, F0.5: per seed, mean, std
  u3_shift.csv               added after the first results, to explain them: how
                             far normal test points sit from the calibration ones
  u3_calibration.png         nominal vs empirical coverage

The rules were fixed before any result:
docs/superpowers/plans/2026-12-23-telemetry-u3-split-conformal.md

Run:  python -m src.run_conformal [--processed-dir DIR]
"""

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from src import config, conformal, data_loader, evaluate, intervals
from src import report_mc_dropout as report
from src import run_mc_dropout as u2
from src.dynamic_threshold import dynamic_threshold

VARIANTS = ("cp", "cp-mc")
DETECT_LEVEL = 0.99       # Fixed in the U3 plan.
KEYS = ["seed", "label_row", "sigma", "level"]
COUNTS = ["k_normal", "n_normal", "k_anom", "n_anom"]
STYLE = {"cp": ("split conformal", "#6c4bd8", "D"),
         "cp-mc": ("split conformal, dropout-scaled", "#d6336c", "v"),
         "noise": ("constant noise (trivial baseline)", "#00b894", "^"),
         "mc+noise": ("dropout + noise (U2)", "#f47230", "s")}


def _load(root, seed, chan):
    npz = root / f"seed{seed}" / chan / "mc.npz"
    if not npz.exists():
        raise FileNotFoundError(f"{npz} is missing; U3 needs every U2 array")
    with np.load(npz, allow_pickle=False) as f:
        return {k: f[k] for k in f.files}


def scores(d, split):
    """{variant: (centre, scale, score)} on the 'val' or 'test' arrays."""
    y, det, mu = d[f"{split}_y"], d[f"{split}_det"], d[f"{split}_mu"]
    sig = np.maximum(d[f"{split}_sigma"], intervals.SIGMA_FLOOR)
    return {"cp": (det, np.ones(len(y)), np.abs(y - det)),
            "cp-mc": (mu, sig, np.abs(y - mu) / sig)}


def coverage_rows(d, lab, label_row, seed):
    y = d["test_y"]
    anom = intervals.label_mask(len(y) + config.L_S, lab["sequences"], config.L_S)
    val, test = scores(d, "val"), scores(d, "test")
    rows, control = [], []
    for v in VARIANTS:
        cal, (_, scale, s) = val[v][2], test[v]
        for level in intervals.CALIBRATION_LEVELS:
            q = conformal.conformal_quantile(cal, level)
            c = s <= q
            rows.append({"seed": seed, "chan_id": lab["chan_id"], "spacecraft": lab["spacecraft"],
                         "label_row": label_row, "sigma": v, "level": level,
                         "k_normal": int(c[~anom].sum()), "n_normal": int((~anom).sum()),
                         "k_anom": int(c[anom].sum()), "n_anom": int(anom.sum()),
                         "width_normal": float(2 * q * scale[~anom].mean()) if (~anom).any()
                         else float("nan"),
                         "n_cal": len(cal), "quantile": q})
            q_even = conformal.conformal_quantile(cal[::2], level)
            odd = cal[1::2]
            control.append({"seed": seed, "chan_id": lab["chan_id"],
                            "spacecraft": lab["spacecraft"], "label_row": label_row, "sigma": v,
                            "level": level, "k": int((odd <= q_even).sum()), "n": len(odd),
                            "coverage": float((odd <= q_even).mean()) if len(odd)
                            else float("nan")})
    return rows, control


def detection_rows(d, lab, label_row, seed):
    """Event counts for the two conformal detectors and the published threshold."""
    y = d["test_y"]
    n_test = len(y) + config.L_S
    anom = intervals.label_mask(n_test, lab["sequences"], config.L_S)
    e_val, e_test = np.abs(d["val_y"] - d["val_det"]), np.abs(d["test_det"] - y)
    s_val, s_test = conformal.smooth(e_val), conformal.smooth(e_test)
    raw = e_test > conformal.conformal_quantile(e_val, DETECT_LEVEL)
    smoothed = s_test > conformal.conformal_quantile(s_val, DETECT_LEVEL)
    dyn = dynamic_threshold(e_test, y)["flags"]
    rows = []
    for name, before, flags in (("cp-raw", raw, raw),
                                ("cp-smooth", smoothed, conformal.widen(smoothed)),
                                ("dynamic", dyn, dyn)):
        ev = evaluate.event_counts(evaluate.pad_unscorable(flags, n_test), lab["sequences"],
                                   n_test=n_test)
        rows.append({"seed": seed, "chan_id": lab["chan_id"], "spacecraft": lab["spacecraft"],
                     "label_row": label_row, "detector": name,
                     "tp": ev["tp"], "fp": ev["fp"], "fn": ev["fn"],
                     "k_flag_normal": int(before[~anom].sum()), "n_normal": int((~anom).sum())})
    return rows


def shift_row(d, lab, label_row, seed):
    """Calibration against normal test points: values, errors, share out of range."""
    y, yv = d["test_y"], d["val_y"]
    normal = ~intervals.label_mask(len(y) + config.L_S, lab["sequences"], config.L_S)
    y, e_test = y[normal], np.abs(y - d["test_det"])[normal]
    return {"seed": seed, "chan_id": lab["chan_id"], "spacecraft": lab["spacecraft"],
            "label_row": label_row, "n_cal": len(yv),
            "val_constant": bool(np.ptp(yv) < 1e-9),
            "median_value_val": np.median(yv), "median_value_test": np.median(y),
            "median_error_val": np.median(np.abs(yv - d["val_det"])),
            "median_error_test": np.median(e_test),
            "share_outside_val_range":
                float(((y < yv.min() - 1e-9) | (y > yv.max() + 1e-9)).mean())}


def check_inputs(recomputed, committed):
    """The arrays must reproduce U2's committed counts exactly."""
    m = recomputed.merge(committed, on=KEYS, suffixes=("", "_u2"), how="outer", indicator=True)
    bad = (m["_merge"] != "both")
    for c in COUNTS:
        bad |= m[c] != m[f"{c}_u2"]
    if bad.any():
        raise ValueError(f"{int(bad.sum())} of {len(m)} rows differ from U2's committed counts; "
                         "these are not the arrays U2 reported on")
    print(f"Input check: all {len(m)} U2 coverage rows reproduced exactly")


def summarise_detection(det):
    both = pd.concat([det, det.assign(spacecraft="ALL")], ignore_index=True)
    g = both.groupby(["detector", "spacecraft", "seed"], as_index=False)[
        ["tp", "fp", "fn", "k_flag_normal", "n_normal"]].sum()
    m = pd.DataFrame([evaluate.prf(a, b, c) for a, b, c in zip(g["tp"], g["fp"], g["fn"])])
    g = pd.concat([g, m], axis=1)
    g["f0.5"] = [evaluate.fbeta(p, r, 0.5) for p, r in zip(g["precision"], g["recall"])]
    g["flag_rate_normal"] = g["k_flag_normal"] / g["n_normal"]
    cols = ["tp", "fp", "fn", "precision", "recall", "f1", "f0.5", "flag_rate_normal"]
    by = g.groupby(["detector", "spacecraft"])[cols]
    return pd.concat([g.assign(seed=g["seed"].astype(str)),
                      by.mean().reset_index().assign(seed="mean"),
                      by.std(ddof=1).reset_index().assign(seed="std")], ignore_index=True)


def plot(cov, path):
    """Nominal vs empirical coverage on normal points; band = min to max over seeds."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    both = pd.concat([cov, cov.assign(spacecraft="ALL")], ignore_index=True)
    g = both.groupby(["spacecraft", "sigma", "seed", "level"])[["k_normal", "n_normal"]].sum()
    g = (g["k_normal"] / g["n_normal"]).rename("coverage").reset_index()
    fig, axes = plt.subplots(1, 3, figsize=(12, 4.9), sharex=True, sharey=True)
    for ax, craft in zip(axes, ("SMAP", "MSL", "ALL")):
        ax.plot([0, 1], [0, 1], color="#8a8a86", lw=1, ls="--", label="perfect calibration")
        for v, (name, colour, marker) in STYLE.items():
            by = g[(g["spacecraft"] == craft) & (g["sigma"] == v)].groupby("level")[
                "coverage"].agg(["mean", "min", "max"])
            ax.fill_between(by.index, by["min"], by["max"], color=colour, alpha=0.18, lw=0)
            ax.plot(by.index, by["mean"], color=colour, lw=2, marker=marker, ms=5,
                    markevery=3, label=name)
        ax.set_title({"ALL": "SMAP + MSL"}.get(craft, craft))
        ax.set_xlabel("Nominal coverage")
        ax.set_xlim(0, 1)
        ax.set_ylim(0, 1.02)
        ax.grid(color="#e6e5e0", lw=0.8)
        ax.set_axisbelow(True)
        ax.spines[["top", "right"]].set_visible(False)
    axes[0].set_ylabel("Empirical coverage (normal points)")
    handles, names = axes[0].get_legend_handles_labels()
    fig.legend(handles, names, loc="lower center", ncol=3, frameon=False)
    fig.suptitle(f"Below the dashed line = overconfident. Mean of {cov['seed'].nunique()} "
                 "seeds, band = min to max.", fontsize=11)
    fig.tight_layout(rect=(0, 0.12, 1, 1))
    fig.savefig(path, dpi=150)
    plt.close(fig)


def main(seeds=u2.SEEDS, labels=None, root=None, out_dir=None):
    labels = data_loader.load_labels() if labels is None else labels
    root = Path(root) if root is not None else config.PROCESSED_DATA_DIR / u2.PROCESSED_SUBDIR
    out = Path(out_dir) if out_dir is not None else config.RESULTS_DIR
    committed = pd.read_csv(out / "u2_coverage_channels.csv")

    again, cov, control, det, shift = [], [], [], [], []
    for seed in seeds:
        for row, lab in labels.iterrows():
            d = _load(root, seed, lab["chan_id"])
            again += u2.coverage_rows(d, lab, int(row), seed)[0]
            c, k = coverage_rows(d, lab, int(row), seed)
            cov += c
            control += k
            det += detection_rows(d, lab, int(row), seed)
            shift.append(shift_row(d, lab, int(row), seed))
    check_inputs(pd.DataFrame(again), committed)

    cov, control, det = pd.DataFrame(cov), pd.DataFrame(control), pd.DataFrame(det)
    everything = pd.concat([cov, committed], ignore_index=True)
    # Same pooling code as U2; its event-F1 column is the dynamic threshold's.
    cov_summary, calib = u2.summarise(everything, det[det["detector"] == "dynamic"])
    fails = report.channel_failures(everything)
    det_summary = summarise_detection(det)

    cov.to_csv(out / "u3_coverage_channels.csv", index=False)
    cov_summary.to_csv(out / "u3_coverage_summary.csv", index=False)
    calib.to_csv(out / "u3_calibration_summary.csv", index=False)
    fails.to_csv(out / "u3_channel_failures.csv", index=False)
    control.to_csv(out / "u3_control.csv", index=False)
    det.to_csv(out / "u3_detection_channels.csv", index=False)
    det_summary.to_csv(out / "u3_detection_summary.csv", index=False)
    pd.DataFrame(shift).to_csv(out / "u3_shift.csv", index=False)
    plot(everything, out / "u3_calibration.png")

    ctl = control[control["level"].isin(intervals.NOMINAL_LEVELS)]
    ctl = ctl.groupby(["sigma", "seed", "level"])[["k", "n"]].sum()
    print("\nControl, held-out validation points (should be near nominal):")
    print((ctl["k"] / ctl["n"]).unstack("level").round(3).to_string())
    is_all = cov_summary["spacecraft"] == "ALL"
    for stat in ("mean", "std"):
        print(f"\nCoverage of normal points, SMAP + MSL, {stat} over seeds:")
        print(cov_summary[is_all & (cov_summary["seed"] == stat)].pivot(
            index="sigma", columns="level", values="coverage_normal").round(3).to_string())
    print("\nCalibration error and share of label rows near 90%:")
    print(calib[calib["spacecraft"] == "ALL"].round(4).to_string(index=False))
    print("\nLabel rows by verdict at 90%:")
    print(pd.crosstab(fails["sigma"], fails["verdict"]).to_string())
    print(f"\nRows with an infinite interval at 90%: "
          f"{int(np.isinf(cov.loc[cov['level'] == 0.9, 'quantile']).sum())}")
    print("\nDetection:")
    print(det_summary[det_summary["spacecraft"] == "ALL"].round(4).to_string(index=False))
    return {"coverage": cov, "control": control, "detection": det, "calibration": calib,
            "failures": fails, "detection_summary": det_summary}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--processed-dir", help="folder holding seed*/<chan>/mc.npz")
    main(root=ap.parse_args().processed_dir)
