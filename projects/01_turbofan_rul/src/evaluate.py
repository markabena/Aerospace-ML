"""
Evaluation for C-MAPSS RUL prediction: RMSE, MAE and the NASA scoring function.

Two things make RUL evaluation different from ordinary regression.

1. WHICH ROWS ARE SCORED. The test set is truncated engine histories.
   The benchmark question is "at the last cycle you have seen, how many
   cycles does this engine have left?" -- so exactly ONE prediction per
   engine is scored: the one at its final recorded row. Scoring every
   test row would mostly measure easy, early-life rows the benchmark
   never asks about, and the numbers would not be comparable to
   published work.

2. ERRORS ARE NOT SYMMETRIC. Predicting 20 cycles too LATE (the engine
   fails before you expected) is worse than predicting 20 cycles too
   EARLY (you pull a healthy engine for maintenance). The NASA scoring
   function from the PHM08 challenge (Saxena et al., 2008) encodes this
   with two exponentials:

       d = predicted RUL - true RUL
       s = exp(-d / 13) - 1   if d < 0   (early -- cheaper)
       s = exp( d / 10) - 1   if d >= 0  (late  -- costlier)
       Score = sum of s over all engines     (lower is better)

   Because it is exponential, a single badly-late prediction can dominate
   the whole score. RMSE alone hides that; reporting both shows it.
"""

import numpy as np
import pandas as pd

# Time constants from the PHM08 definition. Late errors use the smaller
# constant, so they grow faster.
EARLY_TAU = 13.0
LATE_TAU = 10.0


def nasa_score_per_engine(y_true, y_pred):
    """Asymmetric penalty for each prediction. d = pred - true."""
    d = np.asarray(y_pred, dtype=float) - np.asarray(y_true, dtype=float)
    return np.where(d < 0, np.exp(-d / EARLY_TAU) - 1.0, np.exp(d / LATE_TAU) - 1.0)


def nasa_score(y_true, y_pred):
    """Total NASA score -- sum over engines, lower is better, 0 is perfect."""
    return float(nasa_score_per_engine(y_true, y_pred).sum())


def rmse(y_true, y_pred):
    d = np.asarray(y_pred, dtype=float) - np.asarray(y_true, dtype=float)
    return float(np.sqrt(np.mean(d ** 2)))


def mae(y_true, y_pred):
    d = np.asarray(y_pred, dtype=float) - np.asarray(y_true, dtype=float)
    return float(np.mean(np.abs(d)))


def last_cycle_rows(df, group_col="unit_number"):
    """
    Keep only each engine's final recorded row -- the row the benchmark scores.
    Returned in unit_number order so it lines up with RUL_FD00X.txt.
    """
    idx = df.groupby(group_col)["time_in_cycles"].idxmax()
    return df.loc[idx].sort_values(group_col).reset_index(drop=True)


def summarise_errors(y_true, y_pred):
    """All headline metrics in one dict, plus the early/late split."""
    d = np.asarray(y_pred, dtype=float) - np.asarray(y_true, dtype=float)
    return {
        "rmse": rmse(y_true, y_pred),
        "mae": mae(y_true, y_pred),
        "nasa_score": nasa_score(y_true, y_pred),
        "n_late": int((d > 0).sum()),
        "n_early": int((d < 0).sum()),
        "worst_late": float(d.max()) if len(d) else 0.0,
        "worst_early": float(d.min()) if len(d) else 0.0,
    }


def per_engine_table(units, y_true, y_pred):
    """One row per engine with its error and penalty, for inspecting outliers."""
    out = pd.DataFrame({
        "unit_number": np.asarray(units),
        "true_rul": np.asarray(y_true, dtype=float),
        "pred_rul": np.asarray(y_pred, dtype=float),
    })
    out["error"] = out["pred_rul"] - out["true_rul"]
    out["nasa_penalty"] = nasa_score_per_engine(out["true_rul"], out["pred_rul"])
    return out
