"""
C4: an LSTM that reads raw sensor sequences, scored exactly like C3.

Run:  python -m src.train_lstm               (FD001, 5 seeds)
      python -m src.train_lstm FD002

The question: does a network that learns from the last 30 cycles of
(selected, scaled) sensor readings beat 116 hand-built features plus
gradient boosting? No rolling means, slopes or baselines are given to it;
it has to find those patterns itself.

What an LSTM is, briefly. A Long Short-Term Memory network reads a sequence
one step at a time and carries a "memory" vector forward. At every step
learned gates decide what to keep, what to forget and what to add, which
lets it pick up slow trends (a temperature creeping up over 20 cycles)
without being swamped by cycle-to-cycle noise. Two layers are stacked: the
second reads the first one's outputs. Its final memory vector goes through a
small dense layer to give one number, the predicted RUL.

Training setup, and why:

  target        capped RUL / 125, so the network predicts a value in about
                [0, 1]. Same cap as C3; scaled back to cycles afterwards.
  inputs        the sensors select_sensors() keeps (fitted on train), after
                condition normalisation on FD002/FD004, then min-max scaled
                with training statistics.
  validation    20% of TRAINING engines held out as whole engines (never
                rows), used only for early stopping. The test set is never
                looked at during training.
  early stop    stop when validation RMSE has not improved for PATIENCE
                epochs, and keep the weights from the best epoch.
  seeds         an LSTM's result moves with its random initialisation and
                the order batches are drawn in. One run can be lucky, so
                every number is reported as the mean +/- std of 5 seeds
                (the seed also picks the validation engines).

Scoring: one prediction per test engine at its last recorded cycle, against
RUL_FD00X.txt, using src/evaluate.py, as in C3.
"""
import argparse
import random
import time

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import torch
from torch import nn

from . import config, data_loader as dl, evaluate as ev, features as ft, op_conditions as oc
from . import sequences as sq
from .train_baselines import plot_predictions

SEEDS = (0, 1, 2, 3, 4)
WINDOW = sq.WINDOW
HIDDEN = 64
LAYERS = 2
DROPOUT = 0.2
BATCH = 256
LR = 1e-3
MAX_EPOCHS = 60
PATIENCE = 10
VAL_FRACTION = 0.2


def pick_device():
    """Apple-silicon GPU ('mps') when available, otherwise CPU."""
    return torch.device("mps" if torch.backends.mps.is_available() else "cpu")


def set_seed(seed):
    """Fix every random number generator involved, so a seed reproduces."""
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)          # also seeds the mps generator


class RULLSTM(nn.Module):
    """Two-layer LSTM -> dense -> one RUL value per window."""

    def __init__(self, n_features, hidden=HIDDEN, layers=LAYERS, dropout=DROPOUT):
        super().__init__()
        # batch_first=True: inputs are (batch, time, features).
        # dropout applies between the two LSTM layers, to reduce overfitting.
        self.lstm = nn.LSTM(n_features, hidden, num_layers=layers,
                            batch_first=True, dropout=dropout)
        self.head = nn.Sequential(nn.Linear(hidden, 32), nn.ReLU(), nn.Dropout(dropout),
                                  nn.Linear(32, 1))

    def forward(self, x):
        out, _ = self.lstm(x)              # out: (batch, time, hidden)
        return self.head(out[:, -1, :]).squeeze(-1)   # use the last time step only


# ---------------------------------------------------------------------------
# DATA
# ---------------------------------------------------------------------------
def prepare(subset):
    """Raw files -> scaled per-cycle tables, with everything fitted on train."""
    train = dl.add_training_rul(dl.load_train(subset))
    test_raw, true_rul = dl.load_test(subset)
    test = dl.add_test_rul(test_raw, true_rul)
    if oc.needs_condition_normalisation(subset):
        norm = oc.ConditionNormaliser(config.SUBSETS[subset]["conditions"]).fit(train)
        train, test = norm.transform(train), norm.transform(test)
    sensors, _ = ft.select_sensors(train, verbose=False)
    scaler = sq.MinMaxScaler().fit(train, sensors)
    return scaler.transform(train), scaler.transform(test), sensors, true_rul


def split_engines(units, seed, frac=VAL_FRACTION):
    """Hold out a random 20% of training ENGINES for early stopping."""
    rng = np.random.default_rng(seed)
    engines = np.unique(units)
    val = rng.choice(engines, size=max(1, int(round(frac * len(engines)))), replace=False)
    return np.isin(units, val)


# ---------------------------------------------------------------------------
# TRAINING
# ---------------------------------------------------------------------------
def predict(model, X, device, batch=4096):
    model.eval()
    out = []
    with torch.no_grad():
        for i in range(0, len(X), batch):
            out.append(model(torch.from_numpy(X[i:i + batch]).to(device)).cpu().numpy())
    return np.concatenate(out) * config.RUL_CAP


def train_one(windows, seed, device, log=print):
    set_seed(seed)
    is_val = split_engines(windows["unit"], seed)
    Xtr, ytr = windows["X"][~is_val], windows["y"][~is_val] / config.RUL_CAP
    Xva, yva = windows["X"][is_val], windows["y"][is_val]
    assert not set(windows["unit"][is_val]) & set(windows["unit"][~is_val]), "engine in both splits"

    model = RULLSTM(Xtr.shape[2]).to(device)
    opt = torch.optim.Adam(model.parameters(), lr=LR)
    loss_fn = nn.MSELoss()
    Xtr_t = torch.from_numpy(Xtr)
    ytr_t = torch.from_numpy(ytr.astype(np.float32))
    gen = torch.Generator().manual_seed(seed)       # fixes the batch order

    best = (np.inf, 0, None)
    history = []
    for epoch in range(1, MAX_EPOCHS + 1):
        model.train()
        order = torch.randperm(len(Xtr_t), generator=gen)
        total = 0.0
        for i in range(0, len(order), BATCH):
            idx = order[i:i + BATCH]
            xb, yb = Xtr_t[idx].to(device), ytr_t[idx].to(device)
            opt.zero_grad()
            loss = loss_fn(model(xb), yb)
            loss.backward()
            opt.step()
            total += loss.item() * len(idx)
        train_rmse = float(np.sqrt(total / len(order))) * config.RUL_CAP
        val_rmse = ev.rmse(yva, predict(model, Xva, device))
        history.append({"seed": seed, "epoch": epoch, "train_rmse": train_rmse, "val_rmse": val_rmse})
        if val_rmse < best[0]:
            # Copy the weights: this is the checkpoint we will keep.
            best = (val_rmse, epoch, {k: v.detach().cpu().clone() for k, v in model.state_dict().items()})
        elif epoch - best[1] >= PATIENCE:
            break
    model.load_state_dict(best[2])
    log(f"    seed {seed}: stopped at epoch {epoch}, best epoch {best[1]}, val RMSE {best[0]:.2f}")
    return model, best[0], best[1], history


# ---------------------------------------------------------------------------
# PLOTS
# ---------------------------------------------------------------------------
def plot_curves(history, subset, path):
    fig, ax = plt.subplots(figsize=(8, 5))
    for seed, h in history.groupby("seed"):
        ax.plot(h["epoch"], h["val_rmse"], lw=1.5, label=f"seed {seed} (val)")
    first = history[history.seed == history.seed.min()]
    ax.plot(first["epoch"], first["train_rmse"], color="#1B2A4A", ls="--", lw=1,
            label=f"seed {history.seed.min()} (train)")
    ax.set_xlabel("Epoch"); ax.set_ylabel("RMSE vs capped RUL (cycles)")
    ax.set_title(f"{subset} LSTM training -- held-out engines")
    ax.set_ylim(0, max(40, first["train_rmse"].iloc[min(2, len(first) - 1)]))
    ax.legend(fontsize=8)
    fig.tight_layout(); fig.savefig(path, dpi=130); plt.close(fig)


# ---------------------------------------------------------------------------
# MAIN
# ---------------------------------------------------------------------------
def main(subset=config.DEFAULT_SUBSET, seeds=SEEDS, device=None):
    t0 = time.time()
    device = device or pick_device()
    print(f"C4 LSTM on {subset} | device {device} | seeds {list(seeds)}\n" + "=" * 64)

    train, test, sensors, true_rul = prepare(subset)
    windows = sq.make_windows(train, sensors, window=WINDOW)
    test_w = sq.make_windows(test, sensors, window=WINDOW, last_only=True)
    truth = pd.Series(test_w["unit"]).map(true_rul).to_numpy()
    print(f"Inputs: {len(sensors)} sensors x {WINDOW} cycles | {len(windows['X']):,} training windows "
          f"| {len(test_w['X'])} test engines")

    rows, preds, histories = [], [], []
    for seed in seeds:
        model, val_rmse, best_epoch, hist = train_one(windows, seed, device)
        pred = np.clip(predict(model, test_w["X"], device), 0, None)
        res = ev.summarise_errors(truth, pred)
        rows.append({
            "seed": seed, "best_epoch": best_epoch, "val_rmse": val_rmse,
            "test_rmse": res["rmse"],
            "test_rmse_capped_truth": ev.rmse(np.minimum(truth, config.RUL_CAP), pred),
            "test_mae": res["mae"], "test_nasa_score": res["nasa_score"],
            "n_late": res["n_late"], "worst_late": res["worst_late"],
        })
        preds.append(pred)
        histories.extend(hist)
        print(f"      test RMSE {res['rmse']:.2f} | NASA {res['nasa_score']:.1f}")

    per_seed = pd.DataFrame(rows)
    # Average of the 5 seeds' predictions: a simple ensemble. No choice is
    # made on test -- every seed is kept, whatever it scored.
    ens_pred = np.mean(preds, axis=0)
    ens = ev.summarise_errors(truth, ens_pred)
    summary = {
        "subset": subset, "n_seeds": len(seeds),
        "test_rmse_mean": per_seed["test_rmse"].mean(), "test_rmse_std": per_seed["test_rmse"].std(),
        "test_rmse_capped_mean": per_seed["test_rmse_capped_truth"].mean(),
        "test_rmse_capped_std": per_seed["test_rmse_capped_truth"].std(),
        "nasa_mean": per_seed["test_nasa_score"].mean(), "nasa_std": per_seed["test_nasa_score"].std(),
        "val_rmse_mean": per_seed["val_rmse"].mean(),
        "ensemble_test_rmse": ens["rmse"],
        "ensemble_test_rmse_capped": ev.rmse(np.minimum(truth, config.RUL_CAP), ens_pred),
        "ensemble_nasa": ens["nasa_score"],
    }

    out = config.RESULTS_DIR
    out.mkdir(parents=True, exist_ok=True)
    per_seed.round(3).to_csv(out / f"c4_lstm_seeds_{subset}.csv", index=False)
    table = ev.per_engine_table(test_w["unit"], truth, ens_pred)
    table["pred_std_across_seeds"] = np.std(preds, axis=0)
    table.round(2).to_csv(out / f"c4_test_predictions_{subset}.csv", index=False)
    plot_predictions(table, "LSTM (5-seed mean)", subset, out / f"c4_predictions_{subset}.png")
    plot_curves(pd.DataFrame(histories), subset, out / f"c4_training_curves_{subset}.png")

    # One row per subset in c4_summary.csv, replacing any earlier run.
    summary_path = out / "c4_summary.csv"
    old = pd.read_csv(summary_path) if summary_path.exists() else pd.DataFrame()
    if len(old):
        old = old[old["subset"] != subset]
    pd.concat([old, pd.DataFrame([summary])]).sort_values("subset").round(3).to_csv(summary_path, index=False)

    print(f"\n{subset} LSTM, {len(seeds)} seeds: test RMSE {summary['test_rmse_mean']:.2f} "
          f"+/- {summary['test_rmse_std']:.2f} | capped truth {summary['test_rmse_capped_mean']:.2f} "
          f"+/- {summary['test_rmse_capped_std']:.2f} | NASA {summary['nasa_mean']:.0f} "
          f"+/- {summary['nasa_std']:.0f}")
    print(f"5-seed ensemble: test RMSE {ens['rmse']:.2f} | NASA {ens['nasa_score']:.0f}")
    print(f"Results written to {out}/  ({time.time()-t0:.0f}s)")
    return per_seed, summary


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__.splitlines()[1])
    p.add_argument("subset", nargs="?", default=config.DEFAULT_SUBSET)
    p.add_argument("--seeds", type=int, default=len(SEEDS), help="number of seeds (default 5)")
    p.add_argument("--cpu", action="store_true", help="force CPU even if mps is available")
    a = p.parse_args()
    main(a.subset, seeds=tuple(range(a.seeds)), device=torch.device("cpu") if a.cpu else None)
