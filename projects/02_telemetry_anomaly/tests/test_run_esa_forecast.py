"""Checks for src/run_esa_forecast.py on tiny made-up missions (needs torch, CPU is enough)."""
import json
import sys
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import torch

from src import download_esa_adb as dl
from src import esa_adb, mc_dropout
from src import run_esa_forecast as fc
from src.lstm_forecaster import Forecaster, make_training_windows

torch.set_num_threads(2)
rng = np.random.default_rng(0)
tmp = Path(tempfile.mkdtemp())


class Lost(Exception):
    """Stands in for a Colab session that dies."""


def make_grid(root, mission, n_train=900, n_test=700):
    d = root / f"mission{mission}"
    d.mkdir(parents=True)
    step = esa_adb.STEP_SECONDS[mission]
    cut = int(esa_adb.ns({1: "2007-01-01", 2: "2001-10-01"}[mission]))
    t0 = cut - (n_train - 1) * step * 10**9
    for i, c in enumerate(dl.LIGHTWEIGHT_CHANNELS[mission]):
        v = 5 + i + np.sin(np.arange(n_train + n_test) / (5 + i)) + rng.normal(size=n_train + n_test) * .05
        lab = np.zeros(len(v), np.uint8)
        lab[n_train + 300:n_train + 320] = 1
        np.savez(d / f"{c}.npz", value=v.astype(np.float32), label=lab, t0=t0, step_s=step)


print("TEST 1: a batch holds the windows T3 would build, for every channel")
x = rng.normal(size=(400, 3)).astype(np.float32)
b = fc.Batches(torch.as_tensor(x))
s = torch.tensor([0, 7, 120])
xb, yb = b.inputs(s), b.targets(s)
assert xb.shape == (3, 250, 3) and yb.shape == (3, 30)
for c in range(3):
    X, y = make_training_windows(np.roll(x, -c, axis=1))
    assert np.array_equal(yb[:, 10 * c:10 * c + 10].numpy(), y[s])
assert np.array_equal(xb.numpy(), make_training_windows(x)[0][s])
print("  PASS")

print("TEST 2: with one channel the forecast equals mc_forecast exactly")
torch.manual_seed(1)
m = Forecaster(1, 10)
starts = np.arange(40, 90)
want = mc_dropout.mc_forecast(m, x[:, :1], starts, n_samples=6, seed=3)
got = fc.forecast_chunk(m, fc.Batches(torch.as_tensor(x[:, :1])), starts, 6, seed=3, batch=512)
for k, name in enumerate(("mu", "sigma", "det")):
    assert np.allclose(got[:, 0, k], want[name], atol=1e-6), name
print("  PASS")

print("TEST 3: a run that dies mid-training and mid-forecast ends with the same numbers")
make_grid(tmp / "grid", 1)
make_grid(tmp / "grid", 2)
data = fc.load_run_data(tmp / "grid", 1, 84)
small = dict(device="cpu", epochs=3, n_samples=3, chunk=200)
a = tmp / "a"
fc.run_one(data, 0, a, **small)


def die_at(k):
    def f(n):
        if n == k:
            raise Lost
    return f


b_dir = tmp / "b"
for hooks in ({"after_epoch": die_at(2)}, {"after_chunk": die_at(2)}, {}):
    try:
        fc.run_one(data, 0, b_dir, **small, **hooks)
    except Lost:
        pass
ia, ib = (json.loads((d / "info.json").read_text()) for d in (a, b_dir))
assert ia["best_val_loss"] == ib["best_val_loss"] and ia["epochs_run"] == ib["epochs_run"] == 3
for split, n in (("val", len(data["val"])), ("test", 700)):
    fa, fb = fc.load_forecast(a, split), fc.load_forecast(b_dir, split)
    assert fa["mu"].shape == (n, 6)
    assert all(np.array_equal(fa[k], fb[k]) for k in fa)
print("  PASS")

print("TEST 4: a finished run is not repeated, and a missing part is noticed")
before = (a / "info.json").stat().st_mtime_ns
fc.run_one(data, 0, a, **small)
assert (a / "info.json").stat().st_mtime_ns == before
next(a.glob("test_*.npy")).unlink()
try:
    fc.load_forecast(a, "test")
    raise SystemExit("an incomplete forecast was accepted")
except ValueError:
    pass
print("  PASS")

print("TEST 5: the model learns, and is compared with repeating the last value")
torch.manual_seed(0)
naive = fc.repeat_last_loss(fc.Batches(torch.as_tensor(data["z"])), data["val"])
i = data["val"][:, None]
z = data["z"]
hand = np.mean((z[i + 250 + np.arange(10)] - z[i + 249]) ** 2)
assert abs(naive - hand) < 1e-5 and ia["repeat_last_loss"] == naive
losses = [h["val_loss"] for h in ia["history"]]
assert losses[-1] < losses[0]
print("  PASS")

print("TEST 6: the stop rule")
work = {1: {42: (640_000, 1000, 2000), 21: (64_000, 100, 2000)}, 2: {21: (6400, 10, 20)}}
rates = {"steps_per_s": 100.0, "val_windows_per_s": 1000.0, "mc_windows_per_s": 10.0}
h = fc.projected_hours(work, {1: 42, 2: 21}, rates)
one = 35 * (10_000 / 100 + 1) + 3000 / 10
two = 35 * (100 / 100 + 0.01) + 30 / 10
assert abs(h - 3 * (one + two) / 3600) < 1e-9
assert fc.choose_months(work, rates, limit=h + 1) == {1: 42, 2: 21}
assert fc.choose_months(work, rates, limit=h - 1e-3) == {1: 21, 2: 21}
print("  PASS")

print("TEST 7: both missions end to end; the choice of months is kept for the next session")
# The tiny grids have only the longest training period, so it stands in for both choices.
out = tmp / "out"
fc.main(tmp / "grid", out, seeds=(0,), months={1: 84, 2: 21}, fallback={1: 84, 2: 21}, **small)
kept = json.loads((out / "months.json").read_text())
assert kept["months"] == {"1": 84, "2": 21} and kept["projected_hours"] > 0
assert sorted(p.name for p in out.iterdir()) == ["mission1_84m", "mission2_21m", "months.json"]
assert fc.load_forecast(out / "mission2_21m" / "seed0", "test")["sigma"].shape == (700, 11)
print("  PASS")
print("\nALL ESA FORECAST TESTS PASSED")
