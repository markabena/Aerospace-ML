"""
Tests for the LSTM forecaster (src/lstm_forecaster.py).

Needs torch. CPU only and tiny (l_s=20, 3 epochs) so the whole script runs
in well under a minute. Each test prints PASS; any failure stops the script.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
from src.lstm_forecaster import (make_training_windows, split_indices,
                                 train_forecaster, test_errors)

L_S, N_PRED = 20, 10
TINY = dict(l_s=L_S, n_pred=N_PRED, epochs=3, patience=2, device="cpu")


def sine(n, cols=2, seed=0):
    """Clean sine in column 0, a binary flag column(s) after it."""
    t = np.arange(n)
    out = np.zeros((n, cols))
    out[:, 0] = np.sin(2 * np.pi * t / 25)
    if cols > 1:
        out[:, 1:] = (np.random.default_rng(seed).random((n, cols - 1)) > 0.5)
    return out


print("=" * 64)
print("TEST 1: windows_shapes_and_order")
arr = np.random.default_rng(0).normal(size=(100, 3))
X, y = make_training_windows(arr, l_s=20, n_pred=10)
assert X.shape == (70, 20, 3) and y.shape == (70, 10), (X.shape, y.shape)
assert np.array_equal(X[0], arr[0:20])
assert np.array_equal(y[0], arr[20:30, 0])
assert np.array_equal(X[69], arr[69:89]) and np.array_equal(y[69], arr[89:99, 0])
print("  PASS\n")

print("TEST 2: validation_is_time_ordered")
for n in (70, 101, 1000):
    tr, va = split_indices(n)
    n_val = int(n * 0.2)
    assert np.array_equal(va, np.arange(n - n_val, n)), n
    assert np.array_equal(tr, np.arange(0, n - n_val)), n
    assert tr.max() < va.min()
print("  PASS\n")

train = sine(400)
model, info = train_forecaster(train, seed=0, **TINY)
assert set(info) == {"epochs_run", "best_val_loss", "train_seconds"}, info
assert 1 <= info["epochs_run"] <= 3 and np.isfinite(info["best_val_loss"])

print("TEST 3: forecast_causal")
rng = np.random.default_rng(5)
test = sine(120) + rng.normal(0, 0.05, (120, 2))
base, vals = test_errors(model, test, device="cpu", l_s=L_S)
assert np.array_equal(vals, test[L_S:, 0])
t = 70
future = test.copy()
future[t:] = rng.normal(5, 3, future[t:].shape)       # rewrite everything from t on
alt, _ = test_errors(model, future, device="cpu", l_s=L_S)
assert np.allclose(alt[:t - L_S], base[:t - L_S], atol=1e-6), "past errors changed"
# Only the target test[t, 0] changes at index t-l_s: same window, new target.
tgt = test.copy()
tgt[t, 0] += 0.7
alt2, _ = test_errors(model, tgt, device="cpu", l_s=L_S)
assert np.allclose(alt2[:t - L_S], base[:t - L_S], atol=1e-6)
e, a, b = base[t - L_S], test[t, 0], tgt[t, 0]
assert min(abs(alt2[t - L_S] - abs(a + e - b)), abs(alt2[t - L_S] - abs(a - e - b))) < 1e-5
print("  PASS\n")

print("TEST 4: error_length")
e300, v300 = test_errors(model, sine(300), device="cpu", l_s=L_S)
assert e300.shape == (280,) and v300.shape == (280,)
e15, v15 = test_errors(model, sine(15), device="cpu", l_s=L_S)
assert len(e15) == 0 and len(v15) == 0
e20, _ = test_errors(model, sine(20), device="cpu", l_s=L_S)
assert len(e20) == 0
print("  PASS\n")

print("TEST 5: seed_reproducible")
runs = []
for _ in range(2):
    m, _ = train_forecaster(train, seed=7, **TINY)
    runs.append(test_errors(m, test, device="cpu", l_s=L_S)[0])
assert np.allclose(runs[0], runs[1], atol=1e-6), np.abs(runs[0] - runs[1]).max()
m2, _ = train_forecaster(train, seed=8, **TINY)
assert not np.allclose(runs[0], test_errors(m2, test, device="cpu", l_s=L_S)[0], atol=1e-6)
print("  PASS\n")

print("TEST 6: learns_sine")
big = sine(1200)
m, info = train_forecaster(big, seed=0, l_s=L_S, n_pred=N_PRED, epochs=30,
                           patience=10, device="cpu")
errs, _ = test_errors(m, sine(300, seed=3), device="cpu", l_s=L_S)
assert errs.mean() < 0.1, errs.mean()
print(f"  mean error {errs.mean():.4f} after {info['epochs_run']} epochs")
print("  PASS\n")

print("ALL LSTM FORECASTER TESTS PASSED")
