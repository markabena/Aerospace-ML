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

import time

import numpy as np
import torch
from torch import nn

from src import config
from src.training import fit_early_stopping, seed_everything, split_indices  # noqa: F401 (split_indices re-exported)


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
    seed_everything(seed)
    t0 = time.perf_counter()

    X, y = make_training_windows(train, l_s, n_pred)
    if len(X) == 0:
        raise ValueError(f"training array too short ({len(train)}) for l_s={l_s}, n_pred={n_pred}")
    model = Forecaster(X.shape[2], n_pred)
    model, info = fit_early_stopping(model, X, y, seed, device, epochs, patience,
                                     min_delta, batch_size)
    info["train_seconds"] = time.perf_counter() - t0     # includes window building
    return model, info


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
