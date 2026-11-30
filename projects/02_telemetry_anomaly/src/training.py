"""
Shared training loop for the telemetry models (forecaster and autoencoder).

The idea: both models train the same way so their results are comparable.
Windows are split in time order (the last 20% are held out for validation),
training batches are shuffled with a seeded generator, and training stops
early once the validation loss has stopped improving. The best epoch's
weights are put back at the end.
"""

import copy
import random
import time

import numpy as np
import torch
from torch import nn

from src import config


def seed_everything(seed):
    """Seed Python, NumPy and PyTorch so a run can be repeated exactly."""
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)


def split_indices(n, validation_split=config.VALIDATION_SPLIT):
    """(train_idx, val_idx): the last ``validation_split`` of n windows, in time order."""
    # DEVIATION: (README deviation 2) the published code shuffles the
    # windows before Keras takes the last 20%; we hold out the last 20% of
    # windows in time order.
    n_val = int(n * validation_split)
    return np.arange(0, n - n_val), np.arange(n - n_val, n)


@torch.no_grad()
def _mean_loss(model, X, y, idx, batch):
    """Mean squared error of the model over the windows ``idx``."""
    model.eval()
    total = 0.0
    for s in range(0, len(idx), batch):
        b = idx[s:s + batch]
        total += nn.functional.mse_loss(model(X[b]), y[b], reduction="sum").item()
    return total / (len(idx) * y.shape[1])


def fit_early_stopping(model, X, y, seed, device, epochs, patience, min_delta, batch_size):
    """Train ``model`` on windows ``X`` (N, ...) to predict ``y`` (N, k).

    The caller must call ``seed_everything(seed)`` before building ``model``:
    this function seeds only the batch shuffle, not the model's initial weights.

    Adam + MSE, seeded shuffled batches, time-ordered validation split, early
    stopping when validation loss has not improved by >= min_delta for
    ``patience`` epochs (at most ``epochs``). Best weights are restored.

    Returns (model, {"epochs_run", "best_val_loss", "train_seconds"}).
    """
    t0 = time.perf_counter()
    tr_idx, va_idx = split_indices(len(X))
    # DEVIATION: (README deviation 7) with too few windows for a validation
    # set we monitor the training windows. Never happens on real channels.
    if len(va_idx) == 0:          # tiny series: fall back to monitoring the training windows
        va_idx = tr_idx
    X = torch.as_tensor(X, dtype=torch.float32, device=device)
    y = torch.as_tensor(y, dtype=torch.float32, device=device)
    tr_idx = torch.as_tensor(tr_idx, device=device)
    va_idx = torch.as_tensor(va_idx, device=device)

    # DEVIATION: (README deviation 8) PyTorch, not Keras. The default weight
    # initialisation and Adam settings differ slightly from Keras, so results
    # are not bit-comparable with the published run.
    model = model.to(device)
    opt = torch.optim.Adam(model.parameters())
    gen = torch.Generator().manual_seed(seed)   # seeded shuffle of training batches

    best, best_state, wait, epochs_run = float("inf"), None, 0, 0
    for _ in range(epochs):
        model.train()
        perm = tr_idx[torch.randperm(len(tr_idx), generator=gen).to(device)]
        for s in range(0, len(perm), batch_size):
            b = perm[s:s + batch_size]
            opt.zero_grad()
            nn.functional.mse_loss(model(X[b]), y[b]).backward()
            opt.step()
        epochs_run += 1
        val = _mean_loss(model, X, y, va_idx, 256)
        if val < best - min_delta:
            best, wait = val, 0
            best_state = copy.deepcopy(model.state_dict())
        else:
            wait += 1
            if best_state is None:       # never improved on inf (NaN loss): keep something
                best_state = copy.deepcopy(model.state_dict())
            if wait >= patience:
                break

    # DEVIATION: restore the best-epoch weights. Keras' EarlyStopping (the
    # published code) keeps the LAST epoch's weights by default; restoring the
    # best is the standard safer choice and the task brief asks for it.
    model.load_state_dict(best_state)
    model.eval()
    if device == "mps":
        torch.mps.synchronize()
    return model, {"epochs_run": epochs_run, "best_val_loss": float(best),
                   "train_seconds": time.perf_counter() - t0}
