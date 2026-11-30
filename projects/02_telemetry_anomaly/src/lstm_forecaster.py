"""
LSTM forecaster for telemetry anomaly detection (Telemanom, PyTorch port).

What it is: a small recurrent network (two stacked LSTM layers) that reads
the last ``l_s`` = 250 timesteps of a channel (the telemetry value plus the
one-hot command columns) and predicts the next value. It is trained on the
anomaly-free ``train`` array of one channel only, so it learns what "normal"
looks like for that channel, including how commands change the signal.

Why the prediction error is the anomaly signal: on normal data the forecast
is close to the truth. When the telemetry does something the model never saw
in training, the forecast misses, and the absolute error jumps. Those errors
are what ``dynamic_threshold`` turns into anomaly flags.

Strict causality: the prediction for test index t uses only
``test[t-l_s:t]`` (all columns) and is compared with ``test[t, 0]``. Nothing
at or after t enters the input. We use only the 1-step-ahead output of the
n_pred-step head (the published "first" aggregation).

Time-ordered validation split (deviation 2 from the published code): the
published code shuffles the training windows and Keras then takes the last
20% as validation, so its validation set is a random sample, and its windows
overlap the training windows almost completely. We hold out the last 20% of
training windows in time order instead, so validation loss measures
forecasting of the later part of the series.
"""

import copy
import random
import time

import numpy as np
import torch
from torch import nn

from src import config


def make_training_windows(train, l_s=config.L_S, n_pred=config.N_PREDICTIONS):
    """Sliding windows, in time order.

    X[i] = train[i:i+l_s] (all columns); y[i] = train[i+l_s:i+l_s+n_pred, 0].
    N = len(train) - l_s - n_pred (the published count). Returns X of shape
    (N, l_s, n_cols) and y of shape (N, n_pred); both empty-first-axis if
    the series is too short.
    """
    train = np.asarray(train)
    n = max(len(train) - l_s - n_pred, 0)
    n_cols = train.shape[1]
    X = np.empty((n, l_s, n_cols), dtype=train.dtype)
    y = np.empty((n, n_pred), dtype=train.dtype)
    for i in range(n):
        X[i] = train[i:i + l_s]
        y[i] = train[i + l_s:i + l_s + n_pred, 0]
    return X, y


def split_indices(n, validation_split=config.VALIDATION_SPLIT):
    """(train_idx, val_idx): the last ``validation_split`` of n windows, in time order."""
    # DEVIATION: (README deviation 2) the published code shuffles the
    # windows before Keras takes the last 20%; we hold out the last 20% of
    # windows in time order.
    n_val = int(n * validation_split)
    return np.arange(0, n - n_val), np.arange(n - n_val, n)


class Forecaster(nn.Module):
    """LSTM(80) -> Dropout(0.3) -> LSTM(80) -> Dropout(0.3) -> Linear(n_pred), last time step."""

    def __init__(self, n_cols, n_pred=config.N_PREDICTIONS, layers=config.LAYERS,
                 dropout=config.DROPOUT):
        super().__init__()
        self.lstm1 = nn.LSTM(n_cols, layers[0], batch_first=True)
        self.lstm2 = nn.LSTM(layers[0], layers[1], batch_first=True)
        self.drop = nn.Dropout(dropout)
        self.out = nn.Linear(layers[1], n_pred)

    def forward(self, x):
        h, _ = self.lstm1(x)
        h, _ = self.lstm2(self.drop(h))
        return self.out(self.drop(h[:, -1]))


def default_device():
    """mps when available, otherwise CPU."""
    return "mps" if torch.backends.mps.is_available() else "cpu"


def _seed_everything(seed):
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)


@torch.no_grad()
def _mean_loss(model, X, y, idx, batch):
    model.eval()
    total = 0.0
    for s in range(0, len(idx), batch):
        b = idx[s:s + batch]
        total += nn.functional.mse_loss(model(X[b]), y[b], reduction="sum").item()
    return total / (len(idx) * y.shape[1])


def train_forecaster(train, seed, device=None, l_s=config.L_S, n_pred=config.N_PREDICTIONS,
                     epochs=config.EPOCHS, patience=config.PATIENCE,
                     min_delta=config.MIN_DELTA, batch_size=config.LSTM_BATCH_SIZE):
    """Train one forecaster on one channel's training array.

    Adam + MSE, batch 64, shuffled (seeded) training batches, last 20% of
    windows (time order) held out for validation, early stopping when the
    validation loss has not improved by >= min_delta for ``patience`` epochs
    (at most ``epochs``). Best weights are restored at the end.

    Returns (model, {"epochs_run", "best_val_loss", "train_seconds"}).
    """
    device = device or default_device()
    _seed_everything(seed)
    t0 = time.perf_counter()

    X, y = make_training_windows(train, l_s, n_pred)
    if len(X) == 0:
        raise ValueError(f"training array too short ({len(train)}) for l_s={l_s}, n_pred={n_pred}")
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
    model = Forecaster(X.shape[2], n_pred).to(device)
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


@torch.no_grad()
def test_errors(model, test, device=None, l_s=config.L_S, batch_size=1024):
    """1-step-ahead absolute errors on a test array, strictly causal.

    Returns (errors, values), each of length n_test - l_s, with
    errors[i] = |yhat_1(test[i:i+l_s]) - test[i+l_s, 0]| and
    values[i] = test[i+l_s, 0]. The input window for test index t = i + l_s
    is test[t-l_s:t], so it never contains test[t] or later. Empty arrays if
    n_test <= l_s.
    """
    # DEVIATION: (README deviation 3) we score every point from index l_s on
    # (n_test - l_s errors). The published error series drops the last
    # n_pred = 10 test points (n_test - l_s - 10).
    device = device or default_device()
    test = np.asarray(test)
    m = len(test) - l_s
    if m <= 0:
        return np.empty(0), np.empty(0)
    model = model.to(device).eval()
    arr = torch.as_tensor(test, dtype=torch.float32)
    wins = arr.unfold(0, l_s, 1)[:m]                  # (m, n_cols, l_s): window i = arr[i:i+l_s]
    preds = []
    for s in range(0, m, batch_size):
        xb = wins[s:s + batch_size].permute(0, 2, 1).contiguous().to(device)
        preds.append(model(xb)[:, 0].cpu())           # column 0 = 1-step-ahead
    pred = torch.cat(preds).numpy().astype(np.float64)
    values = test[l_s:, 0].astype(np.float64)
    return np.abs(pred - values), values
