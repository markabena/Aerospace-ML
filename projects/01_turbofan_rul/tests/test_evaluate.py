import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import math

import numpy as np
import pandas as pd
from src import evaluate as ev

print("=" * 64)
print("TEST 1: NASA score is zero for a perfect prediction")
assert ev.nasa_score([50, 80, 10], [50, 80, 10]) == 0.0
print("  PASS\n")

print("TEST 2: NASA score matches the PHM08 formula by hand")
# 10 cycles early -> exp(10/13)-1 ; 10 cycles late -> exp(10/10)-1
early = ev.nasa_score([60], [50])
late = ev.nasa_score([50], [60])
print(f"  10 early: {early:.4f}  (expect {math.exp(10/13)-1:.4f})")
print(f"  10 late:  {late:.4f}  (expect {math.e-1:.4f})")
assert abs(early - (math.exp(10 / 13) - 1)) < 1e-12
assert abs(late - (math.e - 1)) < 1e-12
print("  PASS\n")

print("TEST 3: late errors cost more than equally-sized early errors")
for k in (1, 5, 20, 50):
    assert ev.nasa_score([100], [100 + k]) > ev.nasa_score([100], [100 - k])
print("  Asymmetry holds at 1, 5, 20, 50 cycles. PASS\n")

print("TEST 4: score is a SUM over engines (not a mean)")
one = ev.nasa_score([50], [60])
assert abs(ev.nasa_score([50, 50, 50], [60, 60, 60]) - 3 * one) < 1e-12
print("  PASS\n")

print("TEST 5: RMSE and MAE on a known case")
assert ev.rmse([0, 0], [3, 4]) == math.sqrt(12.5)
assert ev.mae([0, 0], [3, -4]) == 3.5
print("  PASS\n")

print("TEST 6: last_cycle_rows picks each engine's final row, in unit order")
df = pd.DataFrame({
    "unit_number":    [2, 2, 2, 1, 1],
    "time_in_cycles": [1, 3, 2, 1, 2],
    "x":              [0, 99, 0, 0, 11],
})
last = ev.last_cycle_rows(df)
assert last["unit_number"].tolist() == [1, 2]
assert last["time_in_cycles"].tolist() == [2, 3]
assert last["x"].tolist() == [11, 99]
print("  PASS\n")

print("TEST 7: summarise_errors counts early vs late")
s = ev.summarise_errors([10, 10, 10], [15, 5, 10])
assert s["n_late"] == 1 and s["n_early"] == 1
assert s["worst_late"] == 5 and s["worst_early"] == -5
print("  PASS\n")

print("All evaluation tests PASSED")
