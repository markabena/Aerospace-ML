"""
Tests for the LSTM autoencoder (src/lstm_autoencoder.py).

Needs torch. CPU only and tiny (w=20, a few epochs) so the whole script runs
in well under a minute. Each test prints PASS; any failure stops the script.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import torch
from src.training import seed_everything
from src.lstm_autoencoder import (make_ae_windows, Autoencoder,
                                  train_autoencoder, ae_test_errors)

W = 20
TINY = dict(w=W, epochs=3, patience=2, device="cpu")


def sine(n, cols=2, seed=0):
    """Clean sine in column 0, binary flag column(s) after it."""
    t = np.arange(n)
    out = np.zeros((n, cols))
    out[:, 0] = np.sin(2 * np.pi * t / 25)
    if cols > 1:
        out[:, 1:] = (np.random.default_rng(seed).random((n, cols - 1)) > 0.5)
    return out


print("=" * 64)
print("TEST 1: ae_windows_shapes")
arr = np.random.default_rng(0).normal(size=(100, 3))
X, y = make_ae_windows(arr, w=20)
assert X.shape == (81, 20, 3) and y.shape == (81, 20), (X.shape, y.shape)
assert np.array_equal(X[0], arr[0:20])
assert np.array_equal(y[80], arr[80:100, 0])
X0, y0 = make_ae_windows(arr[:15], w=20)
assert len(X0) == 0 and len(y0) == 0
print("  PASS\n")

print("TEST 2: ae_output_shape")
out = Autoencoder(3, w=20)(torch.zeros(4, 20, 3))
assert tuple(out.shape) == (4, 20), out.shape
print("  PASS\n")

train = sine(400)
model, info = train_autoencoder(train, seed=0, **TINY)
assert set(info) == {"epochs_run", "best_val_loss", "train_seconds"}, info
assert 1 <= info["epochs_run"] <= 3 and np.isfinite(info["best_val_loss"])
try:
    train_autoencoder(sine(15), seed=0, **TINY)
    raise AssertionError("expected ValueError")
except ValueError:
    pass

rng = np.random.default_rng(5)
test = sine(120) + rng.normal(0, 0.05, (120, 2))
base, vals = ae_test_errors(model, test, device="cpu", w=W)

print("TEST 3: ae_causal")
assert np.array_equal(vals, test[W:, 0])
t = 70
future = test.copy()
future[t + 1:] = rng.normal(5, 3, future[t + 1:].shape)   # rewrite everything after t
changed, _ = ae_test_errors(model, future, device="cpu", w=W)
assert np.allclose(changed[:t - W + 1], base[:t - W + 1], atol=1e-6)
assert not np.allclose(changed[t - W + 1:], base[t - W + 1:], atol=1e-6)
print("  PASS\n")

print("TEST 4: ae_window_bounds")
i = 30
before = test.copy()
before[i, 0] += 1.0                       # just before the window test[i+1:i+W+1]
e, _ = ae_test_errors(model, before, device="cpu", w=W)
assert abs(e[i] - base[i]) <= 1e-6, (e[i], base[i])
last = test.copy()
last[i + W, 1] = 1 - last[i + W, 1]       # command column of the window's last point; values untouched
e, _ = ae_test_errors(model, last, device="cpu", w=W)
assert abs(e[i] - base[i]) > 1e-6, (e[i], base[i])
print("  PASS\n")

print("TEST 5: ae_short_series")
for n in (15, 20):
    e, v = ae_test_errors(model, sine(n), device="cpu", w=W)
    assert len(e) == 0 and len(v) == 0, n
t300 = sine(300) + rng.normal(0, 0.05, (300, 2))
e, v = ae_test_errors(model, t300, device="cpu", w=W)
assert len(e) == 280 and np.array_equal(v, t300[W:, 0])
assert e.dtype == np.float64
print("  PASS\n")

print("TEST 6: ae_learns_sine")
clean = sine(400)
trained, _ = train_autoencoder(clean, seed=0, w=W, epochs=30, patience=30, device="cpu")
seed_everything(0)
untrained = Autoencoder(clean.shape[1], w=W)
e_tr, _ = ae_test_errors(trained, clean, device="cpu", w=W)
e_un, _ = ae_test_errors(untrained, clean, device="cpu", w=W)
assert e_tr.mean() < e_un.mean(), (e_tr.mean(), e_un.mean())
print(f"  trained {e_tr.mean():.4f} < untrained {e_un.mean():.4f}")
print("  PASS\n")

print("ALL LSTM AUTOENCODER TESTS PASSED")
