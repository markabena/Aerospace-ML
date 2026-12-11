"""
Monte Carlo dropout for the Telemanom LSTM forecaster (P1 phase U2).

The idea (Gal & Ghahramani 2016): the forecaster already has dropout
(p = 0.3) after each LSTM layer. Normally dropout is switched off when
predicting. If we leave it ON and predict the same window many times, each
pass drops a different random set of units, so the predictions spread out.
That spread is the model's own estimate of how unsure it is. We take the
mean of the passes as the forecast and their standard deviation as sigma.

Only the 1-step-ahead output is used, as in T3. Windows are built exactly as
in ``lstm_forecaster``: the prediction for index t uses arr[t-l_s:t] and is
compared with arr[t, 0], so it is strictly causal.

Everything here also returns the ordinary dropout-off ("deterministic")
forecast, so U2 can check that its retrained models match T3, and U3 can
build conformal intervals on the same forecaster without retraining.
"""

import numpy as np
import torch
from torch import nn

from src import config
from src.training import split_indices

# Fixed before any U2 result. 50 passes keeps the standard error of a
# sample std at about 10% (1 / sqrt(2 * 49)), at 50x the T3 inference cost.
N_SAMPLES = 50


def enable_mc_dropout(model):
    """Eval mode everywhere except the Dropout layers, which are switched on."""
    model.eval()
    n = 0
    for m in model.modules():
        if isinstance(m, nn.Dropout):
            m.train()
            n += 1
    if n == 0:
        raise ValueError("model has no Dropout layer, so MC dropout would do nothing")
    return model


def test_starts(n_test, l_s=config.L_S):
    """Window starts for every scorable test point: i -> predicts test[i + l_s]."""
    return np.arange(max(n_test - l_s, 0))


def validation_starts(n_train, l_s=config.L_S, n_pred=config.N_PREDICTIONS):
    """Window starts of the validation windows used in training (last 20%, time order).

    Training builds N = n_train - l_s - n_pred windows and holds out the last
    20% of them (``training.split_indices``). These are those same windows.
    """
    n = max(n_train - l_s - n_pred, 0)
    return split_indices(n)[1]


@torch.no_grad()
def mc_forecast(model, arr, starts, n_samples=N_SAMPLES, seed=0, device="cpu",
                l_s=config.L_S, batch_size=512):
    """MC-dropout 1-step forecasts for the windows arr[s:s+l_s], s in ``starts``.

    Returns a dict of float64 arrays, each of length len(starts):
      ``mu``: mean of the dropout-on passes (the U2 forecast);
      ``sigma``: their standard deviation (ddof=1);
      ``det``: the ordinary dropout-off forecast (as in T3);
      ``y``: the true value arr[s + l_s, 0].
    The dropout masks come from torch's global generator, seeded with
    ``seed`` here, so a run on the same device repeats exactly.
    """
    if n_samples < 2:
        raise ValueError("n_samples must be at least 2 to estimate a spread")
    arr = np.asarray(arr)
    starts = np.asarray(starts, dtype=np.int64)
    out = {k: np.empty(len(starts)) for k in ("mu", "sigma", "det", "y")}
    if len(starts) == 0:
        return out
    if starts.min() < 0 or starts.max() + l_s >= len(arr):
        raise ValueError("a window or its target falls outside the array")
    out["y"] = arr[starts + l_s, 0].astype(np.float64)

    t = torch.as_tensor(arr, dtype=torch.float32)
    wins = t.unfold(0, l_s, 1)                     # (len-l_s+1, n_cols, l_s), views only
    idx = torch.as_tensor(starts)
    model = model.to(device)
    torch.manual_seed(seed)
    for s in range(0, len(starts), batch_size):
        xb = wins[idx[s:s + batch_size]].permute(0, 2, 1).contiguous().to(device)
        model.eval()
        det = model(xb)[:, 0]
        enable_mc_dropout(model)
        samples = torch.stack([model(xb)[:, 0] for _ in range(n_samples)])
        sl = slice(s, s + len(xb))
        out["det"][sl] = det.double().cpu().numpy()
        out["mu"][sl] = samples.mean(0).double().cpu().numpy()
        out["sigma"][sl] = samples.std(0, unbiased=True).double().cpu().numpy()
    model.eval()
    return out
