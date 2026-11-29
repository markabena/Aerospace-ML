"""
C5: put our numbers on the same footing as published C-MAPSS results.

Run:  python -m src.c5_benchmarks      (after the C3 and C4 runs)

Writes two tables:

  results/c5_cap_floor.csv   lowest RMSE a capped model can reach against
                             UNCAPPED test truth (explained below)
  results/c5_our_results.csv our best C3 model and the C4 LSTM, scored
                             against BOTH conventions: raw test truth and
                             test truth capped at 125

Papers rarely say which convention they used, so both are reported.
Everything is recomputed from the per-engine test predictions the C3/C4
scripts already saved (stored to 0.01 cycle, so a NASA score can differ
from the C3 table in the first decimal); nothing is retrained.

The floor.

Why this matters for comparing with papers. A model trained on RUL capped
at 125 essentially never predicts above 125. Suppose it were otherwise
perfect: it would still miss every test engine whose true RUL is above 125
by (true - 125). That alone sets a floor under the RMSE you can get when
scoring against the raw RUL_FD00X.txt values:

    floor = sqrt( mean over engines of max(true - 125, 0)^2 )

If a paper trains with a 125 cap and reports an RMSE BELOW this floor, it
almost certainly scored against capped truth (min(true, 125)), even if the
paper does not say so. That decides which of our two RMSE columns its
number should be compared with.
"""
import numpy as np
import pandas as pd

from . import config, data_loader as dl, evaluate as ev


def our_results(cap=config.RUL_CAP):
    """Best C3 model (chosen on CV) for every subset, plus the C4 LSTM where it was run."""
    rows = []
    for subset in config.SUBSETS:
        files = [("C3 grad_boosting (best on CV)", config.RESULTS_DIR / f"c3_test_predictions_{subset}.csv"),
                 ("C4 LSTM (5-seed average)", config.RESULTS_DIR / f"c4_test_predictions_{subset}.csv")]
        for model, path in files:
            if not path.exists():
                continue
            t = pd.read_csv(path)
            capped = np.minimum(t["true_rul"], cap)
            rows.append({
                "model": model, "subset": subset,
                "rmse_raw_truth": ev.rmse(t["true_rul"], t["pred_rul"]),
                "nasa_raw_truth": ev.nasa_score(t["true_rul"], t["pred_rul"]),
                "rmse_capped_truth": ev.rmse(capped, t["pred_rul"]),
                "nasa_capped_truth": ev.nasa_score(capped, t["pred_rul"]),
            })
    table = pd.DataFrame(rows)
    table.round(2).to_csv(config.RESULTS_DIR / "c5_our_results.csv", index=False)
    print(table.round(1).to_string(index=False))
    return table


def cap_floor(cap=config.RUL_CAP):
    rows = []
    for subset in config.SUBSETS:
        _, truth = dl.load_test(subset)
        r = truth.to_numpy(dtype=float)
        rows.append({
            "subset": subset,
            "test_engines": len(r),
            "engines_above_cap": int((r > cap).sum()),
            "max_true_rul": int(r.max()),
            "rmse_floor_uncapped_truth": float(np.sqrt(np.mean(np.clip(r - cap, 0, None) ** 2))),
        })
    table = pd.DataFrame(rows)
    out = config.RESULTS_DIR / "c5_cap_floor.csv"
    table.round(2).to_csv(out, index=False)
    print(table.round(2).to_string(index=False))
    print(f"\nWritten to {out}\n")
    return table


def main():
    floor = cap_floor()
    ours = our_results()
    return floor, ours


if __name__ == "__main__":
    main()
