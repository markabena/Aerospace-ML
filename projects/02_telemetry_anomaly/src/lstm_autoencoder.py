"""
LSTM autoencoder for telemetry anomaly detection (EncDec-AD style).

What an autoencoder is: a network that is trained to copy its input to its
output, but only after squeezing the input through a small "code" (here 80
numbers). Because the code is much smaller than the input (250 time steps),
the network cannot memorise; it has to learn the typical shape of the signal.

How it works here: an encoder LSTM reads a window of 250 time steps (the
telemetry value plus the one-hot command columns). Its last hidden state is
the code. A decoder LSTM is fed that code at every step and a Linear layer
turns each step back into one number, the rebuilt telemetry value. We train
only on the anomaly-free ``train`` array of one channel, so the network gets
good at rebuilding normal behaviour of that channel.

Why reconstruction error flags anomalies: on normal data the rebuilt window
is close to the real one. When the telemetry does something the network never
saw in training, it cannot rebuild it and the error jumps. Those errors go
through the same dynamic threshold as the forecaster's errors.

Score rule (fixed in advance, not tuned on labels): the error for test index
t is the absolute reconstruction error of the LAST point of the window
``test[t-249 : t+1]``, value column only: ``|x_hat_t - test[t, 0]|``. One
score per time point, so an anomaly is not smeared over the next 250 scores
as a window-mean would do.

Causality: the score at t uses only ``test[..t]``. Unlike the forecaster,
``test[t]`` itself is in the input, because the window ends AT t. Nothing
after t is ever read, so a later change cannot alter an earlier score.

Link to the paper: this follows EncDec-AD, Malhotra et al. 2016,
https://arxiv.org/abs/1607.00148. The differences are marked below with
``# DEVIATION (from EncDec-AD):``.
"""

import time

import numpy as np
import torch
from torch import nn

from src import config
from src.lstm_forecaster import default_device
from src.training import fit_early_stopping, seed_everything


def make_ae_windows(train, w=config.AE_WINDOW):
    """Sliding windows, in time order.

    X[i] = train[i:i+w] (all columns); y[i] = train[i:i+w, 0] (the value
    column of the same window: the target is the input itself).
    N = len(train) - w + 1 (0 if the series is shorter than w). Returns X of
    shape (N, w, n_cols) and y of shape (N, w).
    """
    train = np.asarray(train)
    n = max(len(train) - w + 1, 0)
    n_cols = train.shape[1]
    X = np.empty((n, w, n_cols), dtype=train.dtype)
    y = np.empty((n, w), dtype=train.dtype)
    for i in range(n):
        X[i] = train[i:i + w]
        y[i] = train[i:i + w, 0]
    return X, y


class Autoencoder(nn.Module):
    """LSTM(n_cols -> hidden) encoder; last hidden state -> Dropout (the code); code repeated w times -> LSTM(hidden -> hidden) decoder -> Linear(hidden -> 1) per step. One Dropout only."""

    def __init__(self, n_cols, w=config.AE_WINDOW, hidden=config.LAYERS[0],
                 dropout=config.DROPOUT):
        super().__init__()
        self.w = w
        self.encoder = nn.LSTM(n_cols, hidden, batch_first=True)
        self.drop = nn.Dropout(dropout)
        self.decoder = nn.LSTM(hidden, hidden, batch_first=True)
        self.out = nn.Linear(hidden, 1)

    def forward(self, x):
        # DEVIATION (from EncDec-AD): the encoder also reads the command
        # columns, but we rebuild the value column only.
        _, (h, _) = self.encoder(x)
        code = self.drop(h[-1])                                  # (B, hidden)
        # DEVIATION (from EncDec-AD): no teacher forcing and no reverse-order
        # decoding. The decoder is fed the same code at every step instead of
        # its own previous output.
        # repeat makes a contiguous copy; an expand view made the mps LSTM ~3.6x slower.
        rep = code.unsqueeze(1).repeat(1, self.w, 1)             # (B, w, hidden)
        h_dec, _ = self.decoder(rep)
        return self.out(h_dec).squeeze(-1)                  # (B, w)


def train_autoencoder(train, seed, device=None, w=config.AE_WINDOW,
                      epochs=config.EPOCHS, patience=config.PATIENCE,
                      min_delta=config.MIN_DELTA, batch_size=config.LSTM_BATCH_SIZE):
    """Train one autoencoder on one channel's training array.

    Same recipe as the forecaster (see ``training.fit_early_stopping``): Adam
    + MSE, seeded shuffled batches, last 20% of windows held out in time
    order, early stopping, best weights restored.

    Returns (model, {"epochs_run", "best_val_loss", "train_seconds"}).
    """
    device = device or default_device()
    seed_everything(seed)
    t0 = time.perf_counter()

    X, y = make_ae_windows(train, w)
    if len(X) == 0:
        raise ValueError(f"training array too short ({len(train)}) for w={w}")
    model = Autoencoder(X.shape[2], w)
    model, info = fit_early_stopping(model, X, y, seed, device, epochs, patience,
                                     min_delta, batch_size)
    info["train_seconds"] = time.perf_counter() - t0     # includes window building
    return model, info


@torch.no_grad()
def ae_test_errors(model, test, device=None, w=config.AE_WINDOW, batch_size=1024):
    """Reconstruction error of the last point of each window, strictly causal.

    Returns (errors, values), each of length max(n_test - w, 0), with
    errors[i] = |model(test[i+1:i+w+1])[-1] - test[i+w, 0]| and
    values[i] = test[i+w, 0]. The window for test index t = i + w is
    test[t-w+1:t+1]: it ends at t and never contains anything later. Error
    index i lines up with test index w + i, like the forecaster's errors.
    """
    # DEVIATION (from EncDec-AD): a fixed score rule (error of the window's
    # last point) instead of their Gaussian likelihood of the error vector,
    # fitted on a validation set.
    device = device or default_device()
    test = np.asarray(test)
    m = len(test) - w
    if m <= 0:
        return np.empty(0), np.empty(0)
    model = model.to(device).eval()
    arr = torch.as_tensor(test, dtype=torch.float32)
    wins = arr.unfold(0, w, 1)[1:m + 1]               # (m, n_cols, w): window i = arr[i+1:i+w+1]
    preds = []
    for s in range(0, m, batch_size):
        xb = wins[s:s + batch_size].permute(0, 2, 1).contiguous().to(device)
        preds.append(model(xb)[:, -1].cpu())          # last step of the window
    pred = torch.cat(preds).numpy().astype(np.float64)
    values = test[w:, 0].astype(np.float64)
    return np.abs(pred - values), values
