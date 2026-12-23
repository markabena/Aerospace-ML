"""
Tables and figure for the fp32 bit-flip sweep, from results/f1_fp32_faults.csv only.

Rates are computed per seed over all channels, then given as mean and SD
(ddof=1) over seeds. Counts are pooled over seeds.

Outputs (results/):
  f2_bit_curve.csv     outcome rates and Greco's SDC rate by mode, kind and bit
  f3_uncertainty.csv   does sigma rise, stay flat or fall, by outcome
  f4_checks.csv        what each check catches, and its false alarms on clean models
  f2_f3_fp32.png       the two main results

Run from projects/05_bitflip_robustness:  python -m src.summarise_fp32
"""

from pathlib import Path

import pandas as pd

RESULTS = Path(__file__).resolve().parent.parent / "results"
OUTCOMES = ("loud", "detection_changed", "forecast_shifted", "negligible")
CHANGES = ("rises", "flat", "falls", "nonfinite")
CHECKS = {"checksum": "checksum_alarm", "weight_range": "weight_range_alarm",
          "forecast_range": "forecast_range_alarm", "sigma_alarm": "sigma_alarm",
          "sigma_reference": "sigma_up"}


def _prepare(df):
    df = df.copy()
    for o in OUTCOMES:
        df[o] = (df["outcome"] == o).astype(float)
    df["worse"] = ((df["fp"] > df["clean_fp"]) | (df["fn"] > df["clean_fn"])).astype(float)
    df["sigma_up"] = df["sigma_change"].isin(["rises", "nonfinite"])
    return df


def bit_curve(df):
    f = _prepare(df[df["mode"] != "clean"])
    keys, cols = ["mode", "kind", "bit"], [*OUTCOMES, "worse", "greco_sdc"]
    per_seed = f.groupby([*keys, "seed"])[cols].mean().groupby(keys)
    out = pd.concat([f.groupby(keys).size().rename("n"), per_seed.mean().add_suffix("_mean"),
                     per_seed.std(ddof=1).add_suffix("_sd")], axis=1)
    return out.reset_index()


def uncertainty(df):
    f = _prepare(df[df["mode"] != "clean"])
    rows = []
    groups = [(o, f[f["outcome"] == o]) for o in OUTCOMES] + [("worse", f[f["worse"] == 1])]
    for name, g in groups:
        for mode, m in g.groupby("mode"):
            for c in CHANGES:
                hit = m["sigma_change"] == c
                per_seed = hit.groupby(m["seed"]).mean()
                rows.append({"mode": mode, "outcome": name, "sigma_change": c, "n": len(m),
                             "count": int(hit.sum()), "share_mean": per_seed.mean(),
                             "share_sd": per_seed.std(ddof=1)})
    return pd.DataFrame(rows)


def check_rates(df):
    f = _prepare(df)
    faults, clean = f[f["mode"] != "clean"], f[f["mode"] == "clean"]
    rows = []

    def add(check, mode, group, hits, seeds):
        per_seed = hits.groupby(seeds).mean()
        rows.append({"check": check, "mode": mode, "group": group, "n": len(hits),
                     "caught": int(hits.sum()), "rate_mean": per_seed.mean(),
                     "rate_sd": per_seed.std(ddof=1)})

    for check, col in CHECKS.items():
        for mode, m in faults.groupby("mode"):
            for group in (*OUTCOMES, "worse"):
                g = m[m[group] == 1]
                if len(g):
                    add(check, mode, group, g[col].astype(bool), g["seed"])
        add(check, "clean", "false_alarm", clean[col].astype(bool), clean["seed"])
    return pd.DataFrame(rows)


def figure(curve, unc, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    ink, muted = "#222222", "#666666"
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False,
                         "axes.edgecolor": muted, "text.color": ink, "axes.labelcolor": ink})
    fig, (a, b) = plt.subplots(1, 2, figsize=(11, 4.2), layout="constrained")
    for mode, kind, label, color, marker in (
            ("single", "weight", "one weight", "#2a6fbb", "o"),
            ("single", "bias", "one bias", "#c8612c", "s"),
            ("dense10", "all", "10% of all values", "#4b4b4b", "^")):
        c = curve[(curve["mode"] == mode) & (curve["kind"] == kind)]
        a.errorbar(c["bit"], 100 * c["detection_changed_mean"], 100 * c["detection_changed_sd"],
                   color=color, marker=marker, ms=5, lw=1.8, capsize=2, label=label)
    a.set(xlabel="Bit flipped (23 to 30 exponent, 31 sign)", ylim=(0, None),
          ylabel="Faults that silently change detected events (%)", xticks=range(20, 32))
    a.legend(frameon=False, title="Values hit")
    a.set_title("How often the detector fails silently", loc="left")

    u = unc[unc["mode"] == "single"]
    names = [("detection_changed", "Detection\nchanged"), ("forecast_shifted", "Forecast\nshifted only")]
    left = [0.0] * len(names)
    for change, color in (("rises", "#2a6fbb"), ("flat", "#c9c9c9"), ("falls", "#c8612c"),
                          ("nonfinite", "#4b4b4b")):
        t = u[u["sigma_change"] == change].set_index("outcome")
        share = [100 * t.loc[o, "count"] / t.loc[o, "n"] if o in t.index else 0 for o, _ in names]
        if sum(share) == 0:
            continue
        bars = b.barh([n for _, n in names], share, left=left, color=color, label=change,
                      height=0.5, edgecolor="white")
        b.bar_label(bars, [f"{s:.0f}%" if s >= 6 else "" for s in share], label_type="center",
                    color="white" if color != "#c9c9c9" else ink)
        left = [x + s for x, s in zip(left, share)]
    b.set(xlim=(0, 100), xlabel="Share of single-flip faults (%)")
    b.invert_yaxis()
    b.legend(frameon=False, ncols=4, loc="lower center", bbox_to_anchor=(0.5, -0.36))
    b.set_title("What dropout uncertainty does when it happens", loc="left")
    fig.savefig(path, dpi=160)
    plt.close(fig)


def main(results=RESULTS):
    df = pd.read_csv(results / "f1_fp32_faults.csv")
    curve, unc, chk = bit_curve(df), uncertainty(df), check_rates(df)
    curve.to_csv(results / "f2_bit_curve.csv", index=False, float_format="%.4f")
    unc.to_csv(results / "f3_uncertainty.csv", index=False, float_format="%.4f")
    chk.to_csv(results / "f4_checks.csv", index=False, float_format="%.4f")
    figure(curve, unc, results / "f2_f3_fp32.png")
    return curve, unc, chk


if __name__ == "__main__":
    for table in main():
        print(table.round(3).to_string(index=False), end="\n\n")
