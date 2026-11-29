"""
C3: baseline models for RUL prediction, scored the way the benchmark scores.

Run:  python -m src.train_baselines            (FD001)
      python -m src.train_baselines FD003

What this script does, in order:

1. Loads the C2 feature set (builds it first if it is not on disk).
2. Cross-validates four models on the TRAINING engines with GroupKFold,
   so an engine is never in both the training and validation fold.
3. Refits each model on all training engines and scores it on the test
   set -- one prediction per engine, at its last recorded cycle.
4. Re-runs the best model without the RUL cap, to measure what the cap
   is actually worth.
5. Writes metrics, per-engine predictions and plots to results/.

The four models, from dumbest to strongest:

  naive_mean      -- predicts the average training RUL for every engine.
                     The floor: any real model must beat this.
  ridge           -- linear regression with an L2 penalty. Tells us how far
                     a straight-line combination of features gets.
  random_forest   -- averages many decision trees. Handles non-linearity
                     and needs almost no tuning.
  grad_boosting   -- trees built in sequence, each fixing the last one's
                     errors. Usually the strongest tabular baseline.
"""
import sys
import time

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.dummy import DummyRegressor
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import Ridge
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from . import build_dataset, config, data_loader as dl, evaluate as ev

SEED = 42
N_FOLDS = 5
# Cut points sampled per held-out engine during CV -- see simulated_truncation().
CUTS_PER_ENGINE = 5


def make_models():
    return {
        "naive_mean": DummyRegressor(strategy="mean"),
        "ridge": make_pipeline(StandardScaler(), Ridge(alpha=1.0)),
        "random_forest": RandomForestRegressor(
            n_estimators=300, min_samples_leaf=5, max_features=0.33,
            n_jobs=-1, random_state=SEED,
        ),
        "grad_boosting": HistGradientBoostingRegressor(
            max_iter=400, learning_rate=0.05, max_leaf_nodes=31,
            min_samples_leaf=20, l2_regularization=1.0, random_state=SEED,
        ),
    }


# ---------------------------------------------------------------------------
# DATA
# ---------------------------------------------------------------------------
def load_features(subset):
    train_path = config.PROCESSED_DATA_DIR / f"train_{subset}_features.csv"
    test_path = config.PROCESSED_DATA_DIR / f"test_{subset}_features.csv"
    if not (train_path.exists() and test_path.exists()):
        print(f"No processed features for {subset} -- building them (C2) first.\n")
        build_dataset.main(subset)
    train = pd.read_csv(train_path)
    test = pd.read_csv(test_path)
    feature_cols = [c for c in train.columns if c not in ("unit_number", "rul")]
    return train, test, feature_cols


def uncapped_train_rul(train):
    """Training engines run to failure, so last cycle = failure cycle."""
    last = train.groupby("unit_number")["time_in_cycles"].transform("max")
    return last - train["time_in_cycles"]


# ---------------------------------------------------------------------------
# CROSS-VALIDATION
# ---------------------------------------------------------------------------
def simulated_truncation(val_df, rng, k=CUTS_PER_ENGINE):
    """
    Make the validation fold look like the test set.

    Training engines run all the way to failure, so their last row always
    has RUL = 0. Scoring CV on that row would be meaningless, and scoring
    every row over-weights easy early-life cycles. The test set instead
    stops each engine at a random point before failure.

    So for each held-out engine we sample k random cut points and score
    the row at each one -- the same question the test set asks.
    """
    picks = []
    for _, g in val_df.groupby("unit_number"):
        picks.extend(rng.choice(g.index.to_numpy(), size=min(k, len(g)), replace=False))
    return val_df.loc[picks]


def cross_validate(model_factory, X, y, groups, rng_seed=SEED):
    """
    GroupKFold by engine, scored on simulated-truncation cut points against
    the capped target.

    Why capped: cut points are sampled across each engine's WHOLE life, so
    many land early, where true RUL is 200-300 cycles. A model trained with
    the cap tops out near 125 by design, and scoring it against 300 would
    just measure the cap. The test set never asks those questions (FD001
    test RUL spans 7-145). CV is for CHOOSING between models, and capped
    truth compares them fairly; the test set gives the honest number.
    """
    rng = np.random.default_rng(rng_seed)
    fold_scores = []
    for train_idx, val_idx in GroupKFold(n_splits=N_FOLDS).split(X, y, groups):
        assert not set(groups.iloc[train_idx]) & set(groups.iloc[val_idx]), "engine leaked across folds"
        model = model_factory()
        model.fit(X.iloc[train_idx], y.iloc[train_idx])

        val = X.iloc[val_idx].assign(unit_number=groups.iloc[val_idx])
        cut = simulated_truncation(val, rng)
        pred = np.clip(model.predict(cut[X.columns]), 0, None)
        s = ev.summarise_errors(y.loc[cut.index], pred)
        # Fold sizes differ, so report the NASA penalty per scored engine-cut.
        s["nasa_per_engine"] = s["nasa_score"] / len(pred)
        fold_scores.append(s)
    return pd.DataFrame(fold_scores).mean().to_dict()


# ---------------------------------------------------------------------------
# PLOTS
# ---------------------------------------------------------------------------
def plot_predictions(table, model_name, subset, path):
    fig, axes = plt.subplots(1, 2, figsize=(13, 5))

    ax = axes[0]
    ax.scatter(table["true_rul"], table["pred_rul"], s=22, alpha=0.75, color="#2E5BA8")
    lim = max(table["true_rul"].max(), table["pred_rul"].max()) + 10
    ax.plot([0, lim], [0, lim], color="#1B2A4A", lw=1, label="perfect")
    ax.fill_between([0, lim], [0, lim], [lim, lim], color="#E8700A", alpha=0.08,
                    label="late (costlier)")
    ax.set_xlim(0, lim); ax.set_ylim(0, lim)
    ax.set_xlabel("True RUL (cycles)"); ax.set_ylabel("Predicted RUL (cycles)")
    ax.set_title(f"{subset} test engines -- {model_name}")
    ax.legend(loc="upper left")

    ax = axes[1]
    order = table.sort_values("true_rul").reset_index(drop=True)
    ax.plot(order.index, order["true_rul"], color="#1B2A4A", lw=2, label="true")
    ax.scatter(order.index, order["pred_rul"], s=14, color="#E8700A", label="predicted")
    ax.set_xlabel("Test engines, sorted by true RUL"); ax.set_ylabel("RUL (cycles)")
    ax.set_title("Per-engine predictions")
    ax.legend(loc="upper left")

    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


def plot_importance(model, feature_cols, path, top=15):
    imp = pd.Series(model.feature_importances_, index=feature_cols).nlargest(top)[::-1]
    fig, ax = plt.subplots(figsize=(8, 6))
    ax.barh(imp.index, imp.values, color="#2E5BA8")
    ax.set_xlabel("Impurity-based importance")
    ax.set_title(f"Random forest -- top {top} features")
    fig.tight_layout()
    fig.savefig(path, dpi=130)
    plt.close(fig)


# ---------------------------------------------------------------------------
# MAIN
# ---------------------------------------------------------------------------
def main(subset=config.DEFAULT_SUBSET):
    t0 = time.time()
    print(f"C3 baselines on {subset}\n" + "=" * 64)

    train, test, feature_cols = load_features(subset)
    X, groups = train[feature_cols].copy(), train["unit_number"]
    y_capped = train["rul"]                    # learning target (cap = 125)
    y_true = uncapped_train_rul(train)         # what actually happens

    # Test: one row per engine at its last seen cycle, scored against the
    # official ground truth file (uncapped).
    _, official_rul = dl.load_test(subset)
    test_last = ev.last_cycle_rows(test)
    test_true = test_last["unit_number"].map(official_rul).to_numpy()
    print(f"Train: {len(train):,} rows, {groups.nunique()} engines, {len(feature_cols)} features")
    print(f"Test:  {len(test_last)} engines scored at their last recorded cycle\n")

    rows, tables, fitted = [], {}, {}
    for name, factory in make_models().items():
        mk = lambda n=name: make_models()[n]
        cv = cross_validate(mk, X, y_capped, groups)

        model = mk().fit(X, y_capped)
        pred = np.clip(model.predict(test_last[feature_cols]), 0, None)
        res = ev.summarise_errors(test_true, pred)
        res_capped = ev.rmse(np.minimum(test_true, config.RUL_CAP), pred)

        rows.append({
            "model": name,
            "cv_rmse": cv["rmse"], "cv_nasa_per_engine": cv["nasa_per_engine"],
            "test_rmse": res["rmse"], "test_rmse_capped_truth": res_capped,
            "test_mae": res["mae"], "test_nasa_score": res["nasa_score"],
            "n_late": res["n_late"], "worst_late": res["worst_late"],
        })
        tables[name] = ev.per_engine_table(test_last["unit_number"], test_true, pred)
        fitted[name] = model
        print(f"  {name:<14} CV RMSE {cv['rmse']:6.2f} | test RMSE {res['rmse']:6.2f} "
              f"| NASA {res['nasa_score']:8.1f} | worst late {res['worst_late']:+.0f}")

    metrics = pd.DataFrame(rows).set_index("model")
    # Model choice is made on CV, never on the test set.
    best = metrics.drop(index="naive_mean")["cv_rmse"].idxmin()
    print(f"\nBest on cross-validation: {best}")

    # --- Ablation: what is the RUL cap worth? -------------------------------
    uncapped_model = make_models()[best].fit(X, y_true)
    pred_unc = np.clip(uncapped_model.predict(test_last[feature_cols]), 0, None)
    unc = ev.summarise_errors(test_true, pred_unc)
    ablation = pd.DataFrame([
        {"target": f"capped at {config.RUL_CAP}", "test_rmse": metrics.loc[best, "test_rmse"],
         "test_nasa_score": metrics.loc[best, "test_nasa_score"]},
        {"target": "uncapped", "test_rmse": unc["rmse"], "test_nasa_score": unc["nasa_score"]},
    ])
    print(f"Cap ablation ({best}): capped RMSE {metrics.loc[best, 'test_rmse']:.2f} "
          f"vs uncapped {unc['rmse']:.2f}")

    # --- Write results ------------------------------------------------------
    out = config.RESULTS_DIR
    out.mkdir(parents=True, exist_ok=True)
    metrics.round(3).to_csv(out / f"c3_metrics_{subset}.csv")
    ablation.round(3).to_csv(out / f"c3_cap_ablation_{subset}.csv", index=False)
    tables[best].round(2).to_csv(out / f"c3_test_predictions_{subset}.csv", index=False)
    plot_predictions(tables[best], best, subset, out / f"c3_predictions_{subset}.png")
    plot_importance(fitted["random_forest"], feature_cols, out / f"c3_rf_importance_{subset}.png")

    worst = tables[best].nlargest(3, "nasa_penalty")
    print("\nEngines driving the NASA score (best model):")
    print(worst.round(1).to_string(index=False))
    print(f"\nResults written to {out}/  ({time.time()-t0:.0f}s)")
    return metrics, ablation


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else config.DEFAULT_SUBSET)
