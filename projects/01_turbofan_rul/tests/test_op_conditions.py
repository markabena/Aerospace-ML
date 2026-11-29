"""
Leakage tests for C3.5: operating-condition normalisation and the cycle scale.

Both are FITTED quantities, so the question each test asks is the same:
does anything about the test engines leak into the numbers? Synthetic data
only, so this runs in CI without the real dataset.
"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import pandas as pd
from src import config
from src import features as ft
from src import op_conditions as oc

rng = np.random.default_rng(0)

# Six well-separated flight conditions, like FD002/FD004:
# (altitude kft, Mach, throttle). Each shifts every sensor by a big offset.
CONDITIONS = np.array([[0, 0.00, 100], [10, 0.25, 100], [20, 0.70, 100],
                       [25, 0.62, 60], [35, 0.84, 100], [42, 0.84, 100]], dtype=float)


def make_engines(n_engines, cycles, offset_scale=100.0, wear=0.0, unit_start=1):
    rows = []
    for u in range(unit_start, unit_start + n_engines):
        for t in range(1, cycles + 1):
            c = rng.integers(6)
            settings = CONDITIONS[c] + rng.normal(0, 0.001, 3)
            row = {"unit_number": u, "time_in_cycles": t,
                   "op_setting_1": settings[0], "op_setting_2": settings[1],
                   "op_setting_3": settings[2]}
            for i, s in enumerate(config.SENSOR_COLUMNS):
                # Large condition offset + small noise + optional wear drift.
                row[s] = 500 + offset_scale * c * (1 + i % 3) + rng.normal(0, 1) + wear * t
            rows.append(row)
    return pd.DataFrame(rows)


train = make_engines(8, 60)
test = make_engines(4, 30, unit_start=101)

print("=" * 64)
print("TEST 1: KMeans recovers the six conditions from the op settings")
norm = oc.ConditionNormaliser(n_conditions=6).fit(train)
true_cond = train[config.SETTING_COLUMNS].apply(
    lambda r: int(np.argmin(((CONDITIONS - r.to_numpy()) ** 2).sum(axis=1))), axis=1)
found = pd.crosstab(true_cond, norm.kmeans_.labels_)
# Perfect recovery means every true condition maps to exactly one cluster.
assert ((found > 0).sum(axis=1) == 1).all() and ((found > 0).sum(axis=0) == 1).all()
print("  Each true condition maps to exactly one cluster. PASS\n")

print("TEST 2: normalised sensors no longer depend on the condition")
z = norm.transform(train)
per_cond_mean = z.groupby("condition")["sensor_2"].mean().abs().max()
raw_spread = train.groupby(norm.kmeans_.labels_)["sensor_2"].mean().std()
print(f"  Raw sensor_2: spread of condition means {raw_spread:.1f}")
print(f"  Normalised:   largest |condition mean| {per_cond_mean:.2e}  (must be ~0)")
assert per_cond_mean < 1e-9
print("  Condition offset removed. PASS\n")

print("TEST 3: normalisation statistics come ONLY from training data")
# Fit twice on the same train set: once alone, once after the test engines
# have been altered beyond recognition. If any statistic read the test set,
# the two fits would differ.
means_before = norm.means_.copy()
stds_before = norm.stds_.copy()
centres_before = norm.kmeans_.cluster_centers_.copy()
weird_test = test.copy()
weird_test[config.SENSOR_COLUMNS] = weird_test[config.SENSOR_COLUMNS] * 50 + 1e4
_ = norm.transform(weird_test)        # transform must not refit anything
assert norm.means_.equals(means_before) and norm.stds_.equals(stds_before)
assert np.array_equal(norm.kmeans_.cluster_centers_, centres_before)
refit = oc.ConditionNormaliser(n_conditions=6).fit(train)
assert np.allclose(refit.means_.to_numpy(), means_before.to_numpy())
# And the stored means really are the per-condition TRAIN means.
direct = train.groupby(norm.kmeans_.labels_)[config.SENSOR_COLUMNS].mean()
assert np.allclose(direct.to_numpy(), norm.means_.to_numpy())
print("  transform(test) changes no statistic; means equal train-only means. PASS\n")

print("TEST 4: a test engine's normalised values depend only on its own rows")
# Change engine 101 completely; engine 102's output must not move.
a = norm.transform(test)
test_b = test.copy()
test_b.loc[test_b.unit_number == 101, config.SENSOR_COLUMNS] += 999.0
b = norm.transform(test_b)
same = a[a.unit_number == 102][config.SENSOR_COLUMNS].equals(
    b[b.unit_number == 102][config.SENSOR_COLUMNS])
assert same, "LEAK: one test engine changed another's normalised values"
print("  Rows are transformed independently. PASS\n")

print("TEST 5: wear survives normalisation")
worn = make_engines(1, 200, wear=0.05, unit_start=500)
zw = norm.transform(worn)
slope = np.polyfit(zw["time_in_cycles"], zw["sensor_2"], 1)[0]
print(f"  Normalised sensor_2 trend: {slope:+.4f} per cycle (positive, as injected)")
assert slope > 0
print("  The degradation trend is still there after removing the condition. PASS\n")

print("TEST 6: cycle_normalised uses the TRAINING scale, never test's own")
tr = pd.DataFrame({"unit_number": [1] * 300, "time_in_cycles": range(1, 301)})
te = pd.DataFrame({"unit_number": [2] * 50, "time_in_cycles": range(1, 51)})
scale = float(tr["time_in_cycles"].max())
te_f = ft.add_cycle_features(te, cycle_scale=scale)
print(f"  Test cycle 50 -> {te_f['cycle_normalised'].iloc[-1]:.4f}  (50/300 = {50/300:.4f})")
assert abs(te_f["cycle_normalised"].iloc[-1] - 50 / 300) < 1e-12
assert ft.add_cycle_features(tr)["cycle_normalised"].max() == 1.0
print("  Scale is fitted on train and reused for test. PASS\n")

print("=" * 64)
print("ALL OP-CONDITION TESTS PASSED")
