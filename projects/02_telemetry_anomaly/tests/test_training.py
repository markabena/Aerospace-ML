"""
Tests for the shared training loop (src/training.py).

Needs torch. CPU only and tiny, so the script runs in a few seconds.
Each test prints PASS; any failure stops the script.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import torch
from torch import nn

from src.training import fit_early_stopping, split_indices


class Tiny(nn.Module):
    """Mean over time, a small hidden layer with dropout, then a linear layer.

    Big enough to overfit noise (so the best epoch is not the last) and has
    dropout so the same-seed test really exercises random-number reproducibility.
    It remembers the loss of the weights it held just before they were restored.
    """
    def __init__(self, n_cols=2, k=3):
        super().__init__()
        self.hidden = nn.Linear(n_cols, 64)
        self.drop = nn.Dropout(0.3)
        self.fc = nn.Linear(64, k)
        self.val_data = None            # (X, y) validation tensors, set by the test
        self.loss_before_restore = None

    def forward(self, x):
        return self.fc(self.drop(torch.relu(self.hidden(x.mean(dim=1)))))

    def load_state_dict(self, *args, **kwargs):
        if self.val_data is not None:   # record the last-epoch loss, then restore
            self.eval()
            with torch.no_grad():
                Xv, yv = self.val_data
                self.loss_before_restore = nn.functional.mse_loss(self(Xv), yv).item()
        return super().load_state_dict(*args, **kwargs)


def make(seed=0, n=100, noise=False):
    rng = np.random.default_rng(seed)
    X = rng.normal(size=(n, 5, 2)).astype(np.float32)
    y = rng.normal(size=(n, 3)).astype(np.float32) if noise else X.mean(axis=1) @ np.ones((2, 3), np.float32)
    return X, y


def run(model_seed=0, seed=0, **kw):
    torch.manual_seed(model_seed)
    X, y = make(noise=kw.pop("noise", False))
    args = dict(seed=seed, device="cpu", epochs=6, patience=10, min_delta=0.0, batch_size=16)
    args.update(kw)
    return fit_early_stopping(Tiny(), X, y, **args)


print("=" * 64)
print("TEST 1: early_stop_at_patience")
_, info = run(noise=True, epochs=10, patience=2, min_delta=1e9)
assert info["epochs_run"] == 3, info          # patience + 1
print("  PASS\n")

print("TEST 2: best_weights_restored")
# Pure-noise targets: the model can only overfit, so validation loss gets worse
# and the best epoch is NOT the last one.
X, y = make(noise=True)
_, va = split_indices(len(X))
torch.manual_seed(0)
model = Tiny()
model.val_data = (torch.as_tensor(X[va]), torch.as_tensor(y[va]))
model, info = fit_early_stopping(model, X, y, seed=0, device="cpu", epochs=30,
                                 patience=100, min_delta=0.0, batch_size=16)
assert info["epochs_run"] == 30, info
last = model.loss_before_restore
assert last is not None, "load_state_dict was never called: best weights not restored"
assert last > info["best_val_loss"] + 1e-6, (last, info)     # last epoch was worse than best
model.eval()
with torch.no_grad():
    val = nn.functional.mse_loss(model(model.val_data[0]), model.val_data[1]).item()
assert abs(val - info["best_val_loss"]) < 1e-6, (val, info)
print("  PASS\n")

print("TEST 3: same_seed_same_result")
m1, _ = run()
m2, _ = run()
for (k, a), (_, b) in zip(m1.state_dict().items(), m2.state_dict().items()):
    assert torch.equal(a, b), k
print("  PASS\n")

print("ALL TRAINING TESTS PASSED")
