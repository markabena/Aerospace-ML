"""Checks for src/esa_windows.py on small made-up missions (numpy and pandas only, runs in CI)."""
import sys
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import pandas as pd

from src import download_esa_adb as dl
from src import esa_adb, esa_windows as ew

rng = np.random.default_rng(0)

print("TEST 1: channels are loaded side by side, and a mismatched grid is refused")
tmp = Path(tempfile.mkdtemp())
cut = int(esa_adb.ns("2007-01-01"))
t0, n = cut - 999 * 30 * 10**9, 2000
for i, c in enumerate(dl.LIGHTWEIGHT_CHANNELS[1]):
    np.savez(tmp / f"{c}.npz", value=np.full(n, i, dtype=np.float32), label=np.zeros(n, np.uint8),
             t0=t0, step_s=30)
d = ew.load_mission(tmp, 1)
assert d["value"].shape == (n, 6) and d["value"][5].tolist() == [0, 1, 2, 3, 4, 5]
assert d["prefixes"][84] == 1000 and d["n_test"] == 1000
np.savez(tmp / "channel_46.npz", value=np.zeros(n + 1, np.float32), label=np.zeros(n + 1, np.uint8),
         t0=t0, step_s=30)
try:
    ew.load_mission(tmp, 1)
    raise SystemExit("a mismatched grid was accepted")
except ValueError:
    pass
print("  PASS")

print("TEST 2: standardising uses normal training points only")
v = rng.normal(5, 2, size=(3000, 2)).astype(np.float32)
lab = np.zeros((3000, 2), np.uint8)
v[100:200, 0], lab[100:200, 0] = 1e4, esa_adb.ANOMALY
v[2000:, 0] += 50
z, mean, sd = ew.standardise(v, lab, 2000)
normal = z[:2000, 0][lab[:2000, 0] == 0]
assert abs(normal.mean()) < 1e-4 and abs(normal.std() - 1) < 1e-4 and z[2000:, 0].mean() > 20
assert np.allclose(z * sd + mean, v, rtol=1e-4)
print("  PASS")

print("TEST 3: no kept window touches a label on any channel; none is dropped needlessly")
for _ in range(50):
    n_train = int(rng.integers(20, 200))
    lab = (rng.random((n_train + 30, 3)) < 0.01).astype(np.uint8)
    tr, va = ew.training_starts(lab, n_train, l_s=7, n_pred=3)
    N = n_train - 10
    want = [s for s in range(N) if not lab[s:s + 10].any()]
    assert sorted([*tr, *va]) == want
    assert all(tr < N - int(N * 0.2)) and all(va >= N - int(N * 0.2))
print("  PASS")

print("TEST 4: every test point is forecast once, from the points just before it")
s = ew.test_starts(2000, 900, l_s=250)
assert len(s) == 900 and s[0] + 250 == 1100 and s[-1] + 250 == 1999
print("  PASS")

print("TEST 5: labelled segments land on the points the grid marks")
step = 30 * 10**9
data = {"value": np.zeros((100, 1)), "n_test": 60, "t0": 0, "step_s": 30}
L = pd.DataFrame([("train", "c", 0, 5 * step, 1), ("cross", "c", 35 * step, 45 * step, 1),
                  ("point", "c", 50 * step + 7, 50 * step + 7, 2), ("other", "x", 60 * step, 61 * step, 1),
                  ("tail", "c", 98 * step, 200 * step, 3)], columns=["ID", "Channel", "start", "end", "category"])
got = ew.test_segments(L, "c", data)
assert got.values.tolist() == [["cross", 1, 0, 5], ["point", 2, 10, 11], ["tail", 3, 58, 59]], got
print("  PASS")
print("\nALL ESA WINDOW TESTS PASSED")
