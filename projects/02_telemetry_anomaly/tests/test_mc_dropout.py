"""
Tests for src/mc_dropout.py. Needs torch; CPU only and tiny (l_s=20).
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import torch

from src import mc_dropout as mc
from src.lstm_forecaster import Forecaster, make_training_windows, test_errors, train_forecaster
from src.training import split_indices

L_S, N_PRED = 20, 10
TINY = dict(l_s=L_S, n_pred=N_PRED, epochs=3, patience=2, device="cpu")


def sine(n, cols=2, seed=0):
    t = np.arange(n)
    out = np.zeros((n, cols))
    out[:, 0] = np.sin(2 * np.pi * t / 25)
    out[:, 1:] = (np.random.default_rng(seed).random((n, cols - 1)) > 0.5)
    return out


train = sine(400)
test = sine(150, seed=3) + np.random.default_rng(4).normal(0, 0.05, (150, 2))
model, _ = train_forecaster(train, seed=0, **TINY)

print("=" * 64)
print("TEST 1: enable_mc_dropout switches on only the Dropout layers")
mc.enable_mc_dropout(model)
assert model.drop.training and not model.lstm1.training and not model.out.training
try:
    mc.enable_mc_dropout(torch.nn.Linear(2, 2))
    raise AssertionError("model without dropout accepted")
except ValueError:
    pass
model.eval()
print("  PASS\n")

print("TEST 2: det equals the T3 forecast, y equals the target")
starts = mc.test_starts(len(test), L_S)
r = mc.mc_forecast(model, test, starts, n_samples=8, seed=0, l_s=L_S)
errs, vals = test_errors(model, test, device="cpu", l_s=L_S)
assert np.allclose(np.abs(r["det"] - r["y"]), errs, atol=1e-6)
assert np.array_equal(r["y"], vals)
assert all(len(r[k]) == len(test) - L_S for k in r)
print("  PASS\n")

print("TEST 3: dropout spreads the passes; same seed repeats, new seed differs")
assert (r["sigma"] > 0).all() and np.isfinite(r["mu"]).all()
r2 = mc.mc_forecast(model, test, starts, n_samples=8, seed=0, l_s=L_S)
r3 = mc.mc_forecast(model, test, starts, n_samples=8, seed=1, l_s=L_S)
assert np.array_equal(r["mu"], r2["mu"]) and np.array_equal(r["sigma"], r2["sigma"])
assert not np.array_equal(r["mu"], r3["mu"])
assert not model.training and not model.drop.training      # left in eval mode
print("  PASS\n")

print("TEST 4: batch size does not change the deterministic forecast or the targets")
r4 = mc.mc_forecast(model, test, starts, n_samples=8, seed=0, l_s=L_S, batch_size=7)
assert np.allclose(r4["det"], r["det"], atol=1e-6) and np.array_equal(r4["y"], r["y"])
print("  PASS\n")

print("TEST 5: causal: rewriting the future leaves earlier forecasts unchanged")
t_cut = 90
fut = test.copy()
fut[t_cut:] = 9.0
r5 = mc.mc_forecast(model, fut, starts, n_samples=8, seed=0, l_s=L_S)
k = t_cut - L_S                                  # windows that end before t_cut
assert np.allclose(r5["det"][:k], r["det"][:k], atol=1e-6)
assert np.allclose(r5["mu"][:k], r["mu"][:k], atol=1e-6)
print("  PASS\n")

print("TEST 6: validation_starts are the training validation windows")
X, y = make_training_windows(train, L_S, N_PRED)
vs = mc.validation_starts(len(train), L_S, N_PRED)
assert np.array_equal(vs, split_indices(len(X))[1])
rv = mc.mc_forecast(model, train, vs, n_samples=4, seed=0, l_s=L_S)
assert np.array_equal(rv["y"], y[vs, 0])
assert len(mc.validation_starts(25, L_S, N_PRED)) == 0
print("  PASS\n")

print("TEST 7: input checks")
for bad in (dict(n_samples=1), dict(starts=np.array([len(test) - L_S]))):
    try:
        kw = dict(n_samples=4, seed=0, l_s=L_S, starts=starts)
        kw.update(bad)
        mc.mc_forecast(model, test, **kw)
        raise AssertionError(f"accepted {bad}")
    except ValueError:
        pass
empty = mc.mc_forecast(model, test, np.array([], dtype=int), n_samples=4, l_s=L_S)
assert all(len(v) == 0 for v in empty.values())
print("  PASS\n")

print("ALL MC DROPOUT TESTS PASSED")
