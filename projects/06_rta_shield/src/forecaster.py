"""
P1's network as a docking monitor (R5). Needs torch.

The layers are P1's ``Forecaster`` unchanged (LSTM 80, dropout 0.3, LSTM 80,
dropout 0.3, linear). Differences, listed in the R5 plan: it reads all six
measured states and the three applied commands, predicts the change of the six
states over the next second, and does so at every step of the run.
"""
import copy

import numpy as np
import torch

from src import detectors, siblings

P1 = siblings.load("02_telemetry_anomaly", "lstm_forecaster", "training")
SCALE = np.array([100.0] * 3 + [0.5] * 3 + [1.0] * 3, np.float32)
EPOCHS, PATIENCE, MIN_DELTA, BATCH, PASSES = 300, 20, 1e-4, 16, 20


def inputs(run):
    return (np.hstack([run["measured"][:-1], run["applied"]]) / SCALE).astype(np.float32)


def pad(arrays):
    out = np.zeros((len(arrays), max(map(len, arrays)), arrays[0].shape[1]), np.float32)
    for i, a in enumerate(arrays):
        out[i, :len(a)] = a
    return torch.from_numpy(out)


def forward(model, x):
    """P1's forward pass, but with an output at every step instead of the last."""
    h, _ = model.lstm1(x)
    h, _ = model.lstm2(model.drop(h))
    return model.out(model.drop(h))


def train(runs, seed, epochs=EPOCHS):
    """(model, target scale, info). Last 20% of runs held out, as in P1."""
    P1["training"].seed_everything(seed)
    model = P1["lstm_forecaster"].Forecaster(9, n_pred=6)
    x = pad([inputs(r) for r in runs])
    change = [np.diff(r["measured"], axis=0) for r in runs]
    n_fit = len(runs) - int(0.2 * len(runs))
    scale = np.concatenate(change[:n_fit]).std(axis=0).astype(np.float32)
    y = pad([c / scale for c in change])
    mask = pad([np.ones((len(c), 1)) for c in change])

    def loss(idx):
        return (((forward(model, x[idx]) - y[idx]) * mask[idx]) ** 2).sum() / (6 * mask[idx].sum())

    opt = torch.optim.Adam(model.parameters())
    gen = torch.Generator().manual_seed(seed)
    held = torch.arange(n_fit, len(runs))
    best, best_state, wait, ran = float("inf"), None, 0, 0
    for _ in range(epochs):
        model.train()
        for idx in torch.randperm(n_fit, generator=gen).split(BATCH):
            opt.zero_grad()
            loss(idx).backward()
            opt.step()
        model.eval()
        with torch.no_grad():
            val = loss(held).item()
        ran += 1
        wait = 0 if val < best - MIN_DELTA else wait + 1
        if val < best:
            best, best_state = val, copy.deepcopy(model.state_dict())
        if wait >= PATIENCE:
            break
    model.load_state_dict(best_state)
    return model.eval(), scale, {"epochs_run": ran, "best_val_loss": best}


@torch.no_grad()
def signals(model, scale, runs, batch=30):
    """Learned-forecaster signals, one (T+1, 4) array per run."""
    model.eval()
    out = []
    for s in range(0, len(runs), batch):
        part = runs[s:s + batch]
        pred = forward(model, pad([inputs(r) for r in part])).double().numpy()
        for r, p in zip(part, pred):
            with np.errstate(all="ignore"):
                out.append(detectors.fast_and_slow(p[:len(r["applied"])] * scale - np.diff(r["measured"], axis=0)))
    return out


@torch.no_grad()
def spread(model, scale, runs, passes=PASSES, seed=0, batch=30):
    """Dropout-spread signals: SD over dropout passes, raw and averaged."""
    torch.manual_seed(seed)
    model.train()                              # the only effect of train mode here is dropout
    out = []
    for s in range(0, len(runs), batch):
        part = runs[s:s + batch]
        x = pad([inputs(r) for r in part])
        total, square = 0.0, 0.0
        for _ in range(passes):
            p = forward(model, x).double()
            total, square = total + p, square + p**2
        sd = ((square / passes - (total / passes) ** 2).clamp(min=0) * passes / (passes - 1)).sqrt().numpy()
        out += [detectors.fast_and_slow(e[:len(r["applied"])] * scale) for r, e in zip(part, sd)]
    model.eval()
    return out
