"""
Tables and figure for the int8 bit-flip run (P2 F5), next to the fp32 run.

Reads results/f5_int8_faults.csv and results/f1_fp32_faults.csv only. Rates are
per seed, then mean and SD (ddof=1) over seeds.

Outputs (results/):
  f5_bit_curve.csv    outcome rates by mode, kind and bit (int8)
  f5_by_channel.csv   single flips per channel (int8)
  f5_uncertainty.csv  what sigma does, by outcome (int8)
  f5_checks.csv       what each check catches (int8)
  f5_clean_cost.csv   event counts of the clean int8 and fp32 models
  f5_vs_fp32.csv      critical bits per model and rate per stored bit, both formats
  f5_int8.png         silent failures by bit, both formats

"Critical bits" is the expected number of stored bits in one model whose single
flip changes the outcome. fp32 bits 0-19 were not tested and count as harmless.

Run from projects/05_bitflip_robustness:  python -m src.summarise_int8
"""

import pandas as pd

from src.summarise_fp32 import (N_BIAS_VALUES, RESULTS, _prepare, bit_curve, by_channel, check_rates,
                                uncertainty)

FRAGILE = "G-3"
COLS = {"SMAP": 25, "MSL": 55}
WEIGHT_WIDTH = {"fp32": 32, "int8": 8}


def _n_weight(spacecraft):
    return 320 * (COLS[spacecraft] + 80) + 320 * 160 + 800


def critical_bits(df, fmt):
    """One row per (seed, channel): critical bits and share of all stored bits."""
    f = _prepare(df[df["mode"] == "single"])
    rows = []
    for (seed, chan), g in f.groupby(["seed", "chan_id"]):
        count = {"weight": _n_weight(g["spacecraft"].iloc[0]), "bias": N_BIAS_VALUES}
        total = WEIGHT_WIDTH[fmt] * count["weight"] + 32 * count["bias"]
        rates = g.groupby(["kind", "bit"])[["detection_changed", "worse"]].mean()
        for outcome in rates:
            n = sum(rate * count[kind] for (kind, _), rate in rates[outcome].items())
            rows.append({"format": fmt, "seed": seed, "chan_id": chan, "outcome": outcome,
                         "stored_bits": total, "critical_bits": n, "per_bit": n / total})
    return pd.DataFrame(rows)


def compare(fp32, int8):
    each = pd.concat([critical_bits(fp32, "fp32"), critical_bits(int8, "int8")], ignore_index=True)
    out = []
    for label, d in (("all", each), (f"without {FRAGILE}", each[each["chan_id"] != FRAGILE])):
        keys = ["format", "outcome"]
        per_seed = d.groupby([*keys, "seed"])[["stored_bits", "critical_bits", "per_bit"]].mean().groupby(keys)
        t = pd.concat([per_seed.mean().add_suffix("_mean"), per_seed.std(ddof=1).add_suffix("_sd")], axis=1)
        out.append(t.drop(columns="stored_bits_sd").reset_index().assign(channels=label))
    return pd.concat(out, ignore_index=True)


def clean_cost(int8):
    c = int8[int8["mode"] == "clean"]
    cols = ["tp", "fp", "fn"]
    out = c[["seed", "chan_id", *cols, *(f"fp32_{k}" for k in cols)]].reset_index(drop=True)
    out["changed"] = (out[cols].to_numpy() != out[[f"fp32_{k}" for k in cols]].to_numpy()).any(axis=1)
    return out


def figure(fp32_curve, int8_curve, path):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    muted = "#666666"
    plt.rcParams.update({"font.size": 10, "axes.spines.top": False, "axes.spines.right": False,
                         "axes.edgecolor": muted})
    fig, axes = plt.subplots(1, 3, figsize=(12, 3.8), sharey=True, layout="constrained",
                             width_ratios=[1.2, 0.9, 2])
    panels = (
        (fp32_curve, (("weight", "#2a6fbb", "o"), ("bias", "#c8612c", "s")),
         "fp32: weights and biases", range(20, 32)),
        (int8_curve, (("weight", "#2a6fbb", "o"),), "int8 model: int8 weights", range(8)),
        (int8_curve, (("bias", "#c8612c", "s"),), "int8 model: int32 biases", range(0, 32, 2)))
    for ax, (curve, kinds, title, ticks) in zip(axes, panels):
        for kind, color, marker in kinds:
            c = curve[(curve["mode"] == "single") & (curve["kind"] == kind)]
            ax.errorbar(c["bit"], 100 * c["detection_changed_mean"], 100 * c["detection_changed_sd"],
                        color=color, marker=marker, ms=5, lw=1.6, capsize=2, label=f"one {kind}")
        ax.set(xlabel="Bit flipped", xticks=ticks)
        ax.set_title(title, loc="left")
        ax.legend(frameon=False, loc="upper left")
    axes[0].set_ylim(0, None)  # After all panels: the y axis is shared.
    axes[0].set_ylabel("Flips that silently change\ndetected events (%)")
    fig.savefig(path, dpi=160)
    plt.close(fig)


def main(results=RESULTS):
    fp32, int8 = (pd.read_csv(results / f"{n}.csv") for n in ("f1_fp32_faults", "f5_int8_faults"))
    curve = bit_curve(int8)
    tables = {"f5_bit_curve": curve, "f5_by_channel": by_channel(int8), "f5_uncertainty": uncertainty(int8),
              "f5_checks": check_rates(int8), "f5_clean_cost": clean_cost(int8), "f5_vs_fp32": compare(fp32, int8)}
    for name, t in tables.items():
        t.to_csv(results / f"{name}.csv", index=False, float_format="%.6g")
    figure(bit_curve(fp32), curve, results / "f5_int8.png")
    return tables


if __name__ == "__main__":
    for name, table in main().items():
        print(name, table.round(5).to_string(index=False), sep="\n", end="\n\n")
