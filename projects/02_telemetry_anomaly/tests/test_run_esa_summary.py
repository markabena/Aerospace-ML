"""Checks for src/run_esa_summary.py on made-up forecasts whose answers are known (runs in CI)."""
import json
import sys
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import pandas as pd

from src import download_esa_adb as dl
from src import esa_adb, esa_windows
from src import run_esa_summary as rs

tmp = Path(tempfile.mkdtemp())
rng = np.random.default_rng(0)
# Mission 1, made up: 300 training points and 26 weeks of test at 30 s would be 500,000
# points, so the grid is thinned to one point per 30 minutes by patching the step.
STEP = 1800
esa_adb.STEP_SECONDS[1] = STEP
N_TRAIN, N_TEST, NS = 3000, 48 * 7 * 30, 10**9
cut = int(esa_adb.ns("2007-01-01"))
t0 = cut - (N_TRAIN - 1) * STEP * NS
grid = tmp / "grid" / "mission1"
grid.mkdir(parents=True)
channels = dl.LIGHTWEIGHT_CHANNELS[1]
n = N_TRAIN + N_TEST

# One event a week. Odd ones move the signal (detected); even ones do not (missed).
events, moved = [], []
for w in range(30):
    a = N_TRAIN + w * 336 + 150
    events.append((f"id_{w}", a, a + 20, 1 if w % 3 == 0 else 2))
    if w % 2:
        moved.append((a, a + 20))
labels, truth = [], {}
for i, c in enumerate(channels):
    v = rng.normal(size=n) * 0.1
    lab = np.zeros(n, np.uint8)
    for (name, a, b, cat) in events:
        lab[a:b + 1] = cat
        labels.append((name, c, t0 + a * STEP * NS, t0 + b * STEP * NS, cat))
        if (a, b) in moved:
            v[a:b + 1] += 8
    lab[N_TRAIN + 5:N_TRAIN + 9] = 3                                  # a gap at the start
    labels.append(("gap", c, t0 + (N_TRAIN + 5) * STEP * NS, t0 + (N_TRAIN + 8) * STEP * NS, 3))
    np.savez(grid / f"{c}.npz", value=v.astype(np.float32), label=lab, t0=t0, step_s=STEP)
pd.DataFrame(labels, columns=["ID", "Channel", "start", "end", "category"]).to_csv(grid / "labels.csv", index=False)

data = esa_windows.load_run_data(tmp / "grid", 1, 84)
fc = tmp / "u5"
for seed in (0, 1, 2):
    d = fc / "mission1_84m" / f"seed{seed}"
    d.mkdir(parents=True)
    for split in ("val", "test"):
        at = data[split] + 250
        y = data["z"][at]
        # The forecast is 0 (the noise is not predictable). Its claimed spread is 1.0, which is
        # right for every ordinary point, and 1.5 on the events that nobody detects.
        sigma = 1 + 0.01 * rng.random(y.shape)
        if split == "test":
            for (_, a, b, _) in events:
                if (a, b) not in moved:
                    sigma[a - N_TRAIN:b + 1 - N_TRAIN] = 1.5
        det = np.zeros_like(y)
        a3 = np.stack([det, sigma, det], axis=2).astype(np.float32)
        for k in range(2):                                             # saved in two blocks
            np.save(d / f"{split}_{k:03d}.npy", np.array_split(a3, 2)[k])
    (d / "info.json").write_text(json.dumps({
        "mission": 1, "months": 84, "seed": seed, "n_val": len(data["val"]), "n_test": len(data["test"]),
        "best_val_loss": 1.0, "repeat_last_loss": 2.0, "epochs_run": 3, "commit": "x", "device": "cpu"}))
(fc / "months.json").write_text(json.dumps({"months": {"1": 84}}))

print("TEST 1: calibrated intervals are found calibrated, and too wide ones are not")
ans = rs.main(tmp / "grid", fc, forecasts=fc, workers=2, n_boot=300)
res = fc / "results"
cov = pd.read_csv(res / "u5_coverage.csv")
c90 = cov[cov.level == 0.9].groupby("sigma")[["k_normal", "n_normal"]].sum()
c90 = c90.k_normal / c90.n_normal
assert abs(c90["mc"] - 0.9) < 0.01 and abs(c90["noise"] - 0.9) < 0.02 and abs(c90["cp"] - 0.9) < 0.02
assert c90["mc+noise"] > 0.97
m1 = ans["mission1"]
assert m1["q1_dropout_intervals"]["channels_within_5_points"] == {"mc": 6, "mc+noise": 0, "noise": 6}
assert m1["q1_dropout_intervals"]["holds"] is True               # U2's finding: dropout is no better
assert m1["q2_conformal"]["cp"]["holds"] is False                # U3's finding (not calibrated) fails here
print("  PASS")

print("TEST 2: normal points exclude every label, events exclude gaps")
row = cov[(cov.level == 0.9) & (cov.sigma == "mc")].iloc[0]
assert row.n_event == 30 * 21 and row.n_normal == N_TEST - 30 * 21 - 4, row
ev = pd.read_csv(res / "u5_events.csv")
assert "gap" not in set(ev["ID"].dropna())
print("  PASS")

print("TEST 3: missed and detected events, and a detector table that adds up")
det = pd.read_csv(res / "u5_detection.csv").drop_duplicates(["events", "detector"]).set_index(["events", "detector"])
for name in ("telemanom, pruned", "telemanom, no floor", "fixed limit, 5 SD"):
    r = det.loc[("all", name)]
    assert r["events_total"] == 30 and r["events_found"] >= 15, (name, r)
assert det.loc[("all", "fixed limit, 5 SD"), "events_found"] == 15
assert det.loc[("anomalies", "fixed limit, 5 SD"), "events_total"] == 10
assert det.loc[("all", "fixed limit, 5 SD"), "true_alarms"] == 90
assert det.loc[("anomalies", "fixed limit, 5 SD"), "true_alarms"] == 30
print("  PASS")

print("TEST 4: a spread that rises on missed events is found, and volatility is not credited")
q3 = m1["q3_missed_events"]["all"]
assert q3["distinct_missed_events"] >= 10 and q3["dropout"]["ci"][0] > 0.9, q3
assert q3["confidence_drops"] is True and q3["useful"] is True
assert q3["verdict"] == "descriptive"                            # fewer than 20 distinct missed events
assert abs(q3["volatility"]["mean"] - 0.5) < 0.25
print("  PASS")

print("TEST 5: finished channels are reused, and the answer does not change")
parts = sorted((fc / "summary_parts").rglob("*.json"))
stamp = [p.stat().st_mtime_ns for p in parts]
assert len(parts) == 6 * 4                                       # three seeds and the baselines
parts[0].unlink()
assert rs.main(tmp / "grid", fc, workers=1, n_boot=300) == ans
assert [p.stat().st_mtime_ns for p in parts[1:]] == stamp[1:]
print("  PASS")

print("TEST 6: a model no better than repeating the last value makes the results descriptive")
p = fc / "mission1_84m" / "seed1" / "info.json"
info = json.loads(p.read_text())
p.write_text(json.dumps({**info, "best_val_loss": 2.5}))
again = rs.main(tmp / "grid", fc, workers=1, n_boot=50)["mission1"]
assert again["forecaster_beats_repeating_last_value"] is False
print("  PASS")

print("TEST 7: the rules for questions 3 to 5, on hand-made event tables")
rows = []
for seed in range(3):
    for w in range(40):
        rows.append(dict(seed=seed, week=w, kind="missed", ID=f"m{w}", category=2,
                         rank_dropout=0.4 + 0.2 * (w % 2), rank_volatility=0.5, rank_error=0.5))
        for kind, shift in (("false alarm", 0.3), ("true alarm", 0.0)):
            u = rng.random() * 0.5
            rows.append(dict(seed=seed, week=w, kind=kind, ID=None, category=1 + (w % 2),
                             rank_dropout=u + shift, rank_volatility=1 - u - shift, rank_error=u))
t = pd.DataFrame(rows)
q3, q4 = rs.confidence_answers(t, (0, 1, 2), 40, True, n_boot=300)
assert q3["confidence_drops"] is False and q3["useful"] is False and q3["verdict"] == "verdict"
assert q4["dropout"]["ci"][0] > 0.5 and q4["dropout_tells_false_alarms"] is True
assert q4["reversed_volatility_tells_false_alarms"] is True and q4["dropout_adds_nothing_shown"] is True
assert abs(q4["reversed_volatility"]["mean"] - q4["dropout"]["mean"]) < 1e-12
assert rs.confidence_answers(t[t.kind != "true alarm"], (0, 1, 2), 40, True, n_boot=50)[1]["verdict"] == "no true alarms"
assert [q["verdict"] for q in rs.confidence_answers(t, (0, 1, 2), 40, False, n_boot=50)] == ["descriptive"] * 2
q3, q4 = rs.confidence_answers(t[:0], (0, 1, 2), 40, True, n_boot=50)
assert (q3["verdict"], q4["verdict"]) == ("no missed events", "no false alarms")
print("  PASS")
print("\nALL ESA SUMMARY TESTS PASSED")
