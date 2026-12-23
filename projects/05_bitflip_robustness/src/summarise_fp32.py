"""
Tables and figure for the fp32 bit-flip runs, from results/f1_fp32_faults.csv (all
12 bits) and results/f1_fp32_bit30.csv (more single weight flips at bit 30).

Rates are computed per seed over all channels, then given as mean and SD
(ddof=1) over seeds. Counts are pooled over seeds.

Outputs (results/):
  f2_bit_curve.csv     outcome rates and Greco's SDC rate by mode, kind and bit
  f2_bit30.csv         the same rates for the bit-30 run
  f2_by_channel.csv    single flips per channel, to show how uneven they are
  f2_per_stored_bit.csv  single-flip rate if every stored bit from 20 to 31 is equally likely
  f3_uncertainty.csv   does sigma rise, stay flat or fall, by outcome
  f4_checks.csv        what each check catches, and its false alarms on clean models
In f3 and f4 the ``run`` column says which file a row comes from.
  f2_f3_fp32.png       the two main results

Run from projects/05_bitflip_robustness:  python -m src.summarise_fp32
"""

from pathlib import Path

import pandas as pd

RESULTS = Path(__file__).resolve().parent.parent / "results"
OUTCOMES = ("loud", "detection_changed", "forecast_shifted", "negligible")
CHANGES = ("rises", "flat", "falls", "nonfinite")
N_BIAS_VALUES = 4 * 320 + 10          # stored bias values in one forecaster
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


def by_channel(df):
    f = _prepare(df[df["mode"] == "single"])
    g = f.groupby("chan_id")
    return pd.concat([g.size().rename("n"),
                      g[["detection_changed", "worse", "forecast_shifted"]].sum().astype(int)],
                     axis=1).reset_index()


def per_stored_bit(df):
    """Silent detection changes per single flip, weights and biases mixed as they are stored."""
    f = _prepare(df[df["mode"] == "single"])
    n_cols = f["spacecraft"].map({"SMAP": 25, "MSL": 55})
    n_weight = 320 * (n_cols + 80) + 320 * 160 + 800       # lstm1, lstm2, output layer
    f["share"] = (n_weight / (n_weight + N_BIAS_VALUES)).where(f["kind"] == "weight",
                                                             N_BIAS_VALUES / (n_weight + N_BIAS_VALUES))
    rows = []
    for col in ("detection_changed", "worse"):
        cell = f.groupby(["seed", "chan_id", "kind"]).agg(rate=(col, "mean"), share=("share", "first"))
        per_seed = (cell["rate"] * cell["share"]).groupby(["seed", "chan_id"]).sum().groupby("seed").mean()
        rows.append({"outcome": col, "rate_mean": per_seed.mean(), "rate_sd": per_seed.std(ddof=1)})
    return pd.DataFrame(rows)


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
    fig, (a, b) = plt.subplots(1, 2, figsize=(12, 4.6), layout="constrained")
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

    names = [("bit30", "single", "detection_changed", "One weight, bit 30:\ndetection changed"),
             ("bit30", "single", "forecast_shifted", "One weight, bit 30:\nforecast shifted only"),
             ("all_bits", "dense10", "detection_changed", "10% of values:\ndetection changed"),
             ("all_bits", "dense10", "forecast_shifted", "10% of values:\nforecast shifted only")]
    u = unc.set_index(["run", "mode", "outcome", "sigma_change"])
    left = [0.0] * len(names)
    for change, color in (("rises", "#2a6fbb"), ("flat", "#c9c9c9"), ("falls", "#c8612c"),
                          ("nonfinite", "#4b4b4b")):
        cells = [u.loc[(*key, change)] for *key, _ in names]
        share = [100 * c["count"] / c["n"] for c in cells]
        if sum(share) == 0:
            continue
        bars = b.barh([f"{n[3]} (n={int(u.loc[(*n[:3], change), 'n'])})" for n in names], share, left=left, color=color, label=change,
                      height=0.55, edgecolor="white")
        b.bar_label(bars, [f"{s:.0f}%" if s >= 6 else "" for s in share], label_type="center",
                    color="white" if color != "#c9c9c9" else ink)
        left = [x + s for x, s in zip(left, share)]
    b.set(xlim=(0, 100), xlabel="Share of faults (%)")
    b.invert_yaxis()
    b.legend(frameon=False, ncols=4, loc="lower center", bbox_to_anchor=(0.5, -0.3))
    b.set_title("What dropout uncertainty does when it happens", loc="left")
    fig.savefig(path, dpi=160)
    plt.close(fig)


def main(results=RESULTS):
    runs = {"all_bits": pd.read_csv(results / "f1_fp32_faults.csv"),
            "bit30": pd.read_csv(results / "f1_fp32_bit30.csv")}
    curve, bit30 = bit_curve(runs["all_bits"]), bit_curve(runs["bit30"])
    unc, chk = (pd.concat([f(d).assign(run=r) for r, d in runs.items()], ignore_index=True)
                for f in (uncertainty, check_rates))
    chans = pd.concat([by_channel(d).assign(run=r) for r, d in runs.items()], ignore_index=True)
    stored = per_stored_bit(runs["all_bits"])
    for table, name in ((chans, "f2_by_channel"), (stored, "f2_per_stored_bit"), (curve, "f2_bit_curve"), (bit30, "f2_bit30"), (unc, "f3_uncertainty"),
                        (chk, "f4_checks")):
        table.to_csv(results / f"{name}.csv", index=False, float_format="%.5f")
    figure(curve, unc, results / "f2_f3_fp32.png")
    return curve, bit30, chans, stored, unc, chk


if __name__ == "__main__":
    for table in main():
        print(table.round(3).to_string(index=False), end="\n\n")
