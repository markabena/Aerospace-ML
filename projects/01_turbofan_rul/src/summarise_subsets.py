"""
C3.5: collect the four per-subset C3 runs into one table.

Run after `python -m src.train_baselines FD00X` for every subset:

    python -m src.summarise_subsets

For each subset the best model is the one with the lowest CROSS-VALIDATION
RMSE (naive baseline excluded), exactly as train_baselines chooses it. The
test numbers are then read off for that model only, so the test set never
influences which model is reported.
"""
import pandas as pd

from . import config

COLUMNS = ["subset", "conditions", "fault_modes", "best_model", "cv_rmse",
           "test_rmse", "test_rmse_capped_truth", "test_nasa_score", "worst_late"]


def main():
    rows = []
    for subset, meta in config.SUBSETS.items():
        path = config.RESULTS_DIR / f"c3_metrics_{subset}.csv"
        if not path.exists():
            print(f"  {subset}: no results yet -- run python -m src.train_baselines {subset}")
            continue
        m = pd.read_csv(path, index_col="model")
        best = m.drop(index="naive_mean")["cv_rmse"].idxmin()
        r = m.loc[best]
        rows.append({
            "subset": subset, "conditions": meta["conditions"], "fault_modes": meta["fault_modes"],
            "best_model": best, "cv_rmse": r["cv_rmse"], "test_rmse": r["test_rmse"],
            "test_rmse_capped_truth": r["test_rmse_capped_truth"],
            "test_nasa_score": r["test_nasa_score"], "worst_late": r["worst_late"],
        })
    table = pd.DataFrame(rows, columns=COLUMNS)
    out = config.RESULTS_DIR / "c3_all_subsets.csv"
    table.round(2).to_csv(out, index=False)
    print(table.round(1).to_string(index=False))
    print(f"\nWritten to {out}")
    return table


if __name__ == "__main__":
    main()
