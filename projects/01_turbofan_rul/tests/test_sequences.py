"""
Leakage tests for C4 sequence windowing.

The trick used throughout: give every reading a value that ENCODES where it
came from, value = unit * 1000 + cycle. Then any window can be decoded to
see exactly which engine and which cycles it contains. Synthetic data, no
PyTorch needed, so this runs in CI.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import pandas as pd
from src import sequences as sq

W = 5
lives = {1: 12, 2: 8, 3: 3}          # engine 3 is shorter than the window
df = pd.DataFrame([
    {"unit_number": u, "time_in_cycles": t, "code": u * 1000 + t, "rul": n - t}
    for u, n in lives.items() for t in range(1, n + 1)
])
# Shuffle the rows: windowing must not depend on the input order.
df = df.sample(frac=1.0, random_state=0).reset_index(drop=True)
out = sq.make_windows(df, ["code"], window=W)
codes = out["X"][:, :, 0]

print("=" * 64)
print("TEST 1: shapes -- one window per cycle, (n, window, features)")
assert out["X"].shape == (sum(lives.values()), W, 1), out["X"].shape
print(f"  X shape {out['X'].shape}. PASS\n")

print("TEST 2: no window crosses engines")
for i in range(len(codes)):
    engines_in_window = set((codes[i] // 1000).astype(int))
    assert engines_in_window == {out["unit"][i]}, f"LEAK: window {i} mixes engines {engines_in_window}"
print("  Every window contains readings from its own engine only. PASS\n")

print("TEST 3: the window for cycle t uses only cycles <= t")
for i in range(len(codes)):
    cycles_in_window = codes[i] % 1000
    assert cycles_in_window.max() == out["cycle"][i], "window does not end at its own cycle"
    assert (cycles_in_window <= out["cycle"][i]).all(), "LEAK: future cycle inside window"
    assert (np.diff(cycles_in_window) >= 0).all(), "window is not in time order"
print("  Every window ends at its labelled cycle and looks backward only. PASS\n")

print("TEST 4: label is the RUL at the window's LAST cycle")
for i in range(len(codes)):
    assert out["y"][i] == lives[out["unit"][i]] - out["cycle"][i]
print("  PASS\n")

print("TEST 5: short engines are front-padded with their first reading")
e3 = out["X"][out["unit"] == 3][:, :, 0]
print(f"  Engine 3 (3 cycles), last window: {e3[-1].astype(int).tolist()}")
assert e3[-1].tolist() == [3001, 3001, 3001, 3002, 3003]
print("  PASS\n")

print("TEST 6: last_only gives one window per engine, at its last cycle")
last = sq.make_windows(df, ["code"], window=W, last_only=True)
assert list(last["unit"]) == [1, 2, 3]
assert list(last["cycle"]) == [12, 8, 3]
assert last["X"][0, :, 0].astype(int).tolist() == [1008, 1009, 1010, 1011, 1012]
print("  PASS\n")

print("TEST 7: min-max scaling is fitted on train only")
train = pd.DataFrame({"s": [10.0, 20.0, 30.0]})
test = pd.DataFrame({"s": [40.0, 0.0]})
sc = sq.MinMaxScaler().fit(train, ["s"])
before = (sc.min_.copy(), sc.span_.copy())
t = sc.transform(test)
assert sc.min_.equals(before[0]) and sc.span_.equals(before[1]), "transform refitted the scaler"
assert t["s"].tolist() == [1.5, -0.5], t["s"].tolist()   # outside [0,1]: proof train stats were used
print("  Test values scaled with train min/max (40 -> 1.5, 0 -> -0.5). PASS\n")

print("=" * 64)
print("ALL SEQUENCE TESTS PASSED")
