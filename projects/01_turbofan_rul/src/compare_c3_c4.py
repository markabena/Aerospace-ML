"""
C4: side-by-side comparison of the C3 winner and the LSTM on one subset.

Run after train_baselines and train_lstm:

    python -m src.compare_c3_c4            (FD001)

Reads the per-engine test predictions both scripts wrote, so nothing is
retrained and nothing is chosen here. Writes:

  results/c4_vs_c3_{subset}.csv        headline metrics, one row per model
  results/c4_vs_c3_bands_{subset}.csv  RMSE by true-RUL band
  results/c4_vs_c3_{subset}.png        per-engine errors and band RMSE

The band split answers WHERE one model is better: near failure (where it
matters most operationally) or on young engines (where the cap dominates).
"""
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from . import config, evaluate as ev

BANDS = [(0, 50), (50, 100), (100, 125), (125, 1000)]


def band_label(lo, hi):
    return f"> {lo}" if hi >= 1000 else f"{lo}-{hi}"


def main(subset=config.DEFAULT_SUBSET):
    out = config.RESULTS_DIR
    c3 = pd.read_csv(out / f"c3_test_predictions_{subset}.csv")
    c4 = pd.read_csv(out / f"c4_test_predictions_{subset}.csv")
    best_c3 = pd.read_csv(out / f"c3_metrics_{subset}.csv", index_col="model").drop(
        index="naive_mean")["cv_rmse"].idxmin()
    seeds = pd.read_csv(out / f"c4_lstm_seeds_{subset}.csv")
    assert (c3["unit_number"].to_numpy() == c4["unit_number"].to_numpy()).all()

    def metrics(name, t):
        s = ev.summarise_errors(t["true_rul"], t["pred_rul"])
        return {"model": name, "test_rmse": s["rmse"],
                "test_rmse_capped_truth": ev.rmse(np.minimum(t["true_rul"], config.RUL_CAP), t["pred_rul"]),
                "test_mae": s["mae"], "test_nasa_score": s["nasa_score"],
                "n_late": s["n_late"], "worst_late": s["worst_late"]}

    rows = [metrics(f"C3 {best_c3}", c3),
            {"model": f"C4 LSTM, mean of {len(seeds)} seeds",
             "test_rmse": seeds["test_rmse"].mean(), "test_rmse_std": seeds["test_rmse"].std(),
             "test_rmse_capped_truth": seeds["test_rmse_capped_truth"].mean(),
             "test_mae": seeds["test_mae"].mean(), "test_nasa_score": seeds["test_nasa_score"].mean(),
             "test_nasa_std": seeds["test_nasa_score"].std(),
             "n_late": seeds["n_late"].mean(), "worst_late": seeds["worst_late"].mean()},
            metrics(f"C4 LSTM, {len(seeds)}-seed ensemble", c4)]
    headline = pd.DataFrame(rows)
    headline.round(3).to_csv(out / f"c4_vs_c3_{subset}.csv", index=False)

    band_rows = []
    for lo, hi in BANDS:
        m = (c3["true_rul"] > lo) & (c3["true_rul"] <= hi) if lo else (c3["true_rul"] <= hi)
        if m.any():
            band_rows.append({"true_rul_band": band_label(lo, hi), "engines": int(m.sum()),
                              "c3_rmse": ev.rmse(c3.true_rul[m], c3.pred_rul[m]),
                              "c4_ensemble_rmse": ev.rmse(c4.true_rul[m], c4.pred_rul[m])})
    bands = pd.DataFrame(band_rows)
    bands.round(2).to_csv(out / f"c4_vs_c3_bands_{subset}.csv", index=False)

    fig, axes = plt.subplots(1, 2, figsize=(13, 5))
    ax = axes[0]
    ax.scatter(c3["true_rul"], c3["error"], s=20, alpha=0.7, color="#2E5BA8", label=f"C3 {best_c3}")
    ax.scatter(c4["true_rul"], c4["error"], s=20, alpha=0.7, color="#E8700A", label="C4 LSTM (ensemble)")
    ax.axhline(0, color="#1B2A4A", lw=1)
    ax.set_xlabel("True RUL (cycles)"); ax.set_ylabel("Predicted - true (cycles, + = late)")
    ax.set_title(f"{subset} per-engine errors"); ax.legend()
    ax = axes[1]
    x = np.arange(len(bands)); w = 0.38
    ax.bar(x - w / 2, bands["c3_rmse"], w, color="#2E5BA8", label=f"C3 {best_c3}")
    ax.bar(x + w / 2, bands["c4_ensemble_rmse"], w, color="#E8700A", label="C4 LSTM (ensemble)")
    ax.set_xticks(x, [f"{b}\n(n={n})" for b, n in zip(bands.true_rul_band, bands.engines)])
    ax.set_xlabel("True RUL band (cycles)"); ax.set_ylabel("RMSE (cycles)")
    ax.set_title("Error by how close the engine is to failure"); ax.legend()
    fig.tight_layout(); fig.savefig(out / f"c4_vs_c3_{subset}.png", dpi=130); plt.close(fig)

    print(headline.round(2).to_string(index=False))
    print()
    print(bands.round(1).to_string(index=False))
    return headline, bands


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else config.DEFAULT_SUBSET)
