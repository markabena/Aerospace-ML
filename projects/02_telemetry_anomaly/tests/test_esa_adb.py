"""Checks for src/esa_adb.py on tiny made-up channels (numpy and pandas only, runs in CI)."""
import sys
import tempfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import pandas as pd

from src import esa_adb as esa

S = 10**9
A, R, G = esa.ANOMALY, esa.RARE_EVENT, esa.GAP


def grid(secs, vals, labs, step=30, restored=(A, R)):
    return esa.resample(np.array(secs, dtype=np.int64) * S, np.array(vals, dtype=np.float32),
                        np.array(labs, dtype=np.uint8), step, restored)


def reference(secs, vals, labs, step, restored):
    """The authors' pandas code, kept as close to the original as possible."""
    rule = pd.Timedelta(seconds=step)
    df = pd.DataFrame({"value": np.array(vals, dtype=np.float32), "label": np.array(labs, dtype=np.uint8)},
                      index=pd.to_datetime(np.array(secs), unit="s"))
    rng = pd.date_range(df.index[0].floor(rule), df.index[-1].ceil(rule), freq=rule)
    out = df.reindex(rng, method="ffill")
    out.iloc[0] = df.iloc[0]
    for ts, g in df.groupby(pd.Grouper(freq=rule)).indices.items():
        if len(g) <= 1:
            continue
        org = df.iloc[g]
        if org.label.values[-1] != 0:
            continue
        hit = org.label.isin(restored)
        if hit.any():
            out.loc[ts + rule] = org[hit].iloc[-1]
    return out


print("TEST 1: last value is held, and the first point is filled")
t0, v, l = grid([10, 40, 200], [1, 2, 3], [0, 0, 0])
assert t0 == 0 and v.tolist() == [1, 1, 2, 2, 2, 2, 2, 3], v
print("  PASS")

print("TEST 2: an anomaly shorter than a step is not lost; a gap is kept only for Mission2")
secs, vals = [0, 5, 10, 60], [1, 9, 1, 1]
_, v, l = grid(secs, vals, [0, A, 0, 0])
assert v[1] == 9 and l.tolist() == [0, A, 0]
assert grid(secs, vals, [0, G, 0, 0])[2].tolist() == [0, 0, 0]
assert grid(secs, vals, [0, G, 0, 0], restored=(A, R, G))[2].tolist() == [0, G, 0]
print("  PASS")

print("TEST 3: identical to the authors' pandas code on 300 random channels")
rng = np.random.default_rng(0)
for k in range(300):
    n = int(rng.integers(2, 60))
    secs = np.sort(rng.choice(np.arange(1, 1500), n, replace=False)) + 946684800
    vals, labs = rng.random(n), rng.choice([0, 0, 0, A, R, G], n)
    step, keep = ((30, (A, R)), (18, (A, R, G)))[k % 2]
    ref = reference(secs, vals, labs, step, keep)
    t0, v, l = grid(secs, vals, labs, step, keep)
    ref = ref[ref.index <= pd.Timestamp(t0) + pd.Timedelta(seconds=step) * (len(v) - 1)]
    assert t0 == ref.index[0].value and len(ref) == len(v)
    assert np.array_equal(ref["value"].to_numpy(np.float32), v), k
    assert np.array_equal(ref["label"].to_numpy(np.uint8), l), k
print("  PASS")

print("TEST 4: labels, channel file, splits and event counts from a mission folder")
tmp = Path(tempfile.mkdtemp())
(tmp / "channels").mkdir()
idx = pd.date_range("2006-12-31 23:00", "2007-01-01 01:00", freq="60s")
pd.DataFrame({"channel_41": np.arange(len(idx), dtype=float)}, index=idx).to_pickle(
    tmp / "channels" / "channel_41.zip")
pd.DataFrame({"ID": ["id_1", "id_1", "id_2"], "Channel": ["channel_41", "channel_9", "channel_41"],
              "StartTime": ["2006-12-31T23:10:00Z"] * 2 + ["2007-01-01T00:30:00.500Z"],
              "EndTime": ["2006-12-31T23:12:00Z"] * 2 + ["2007-01-01T00:31:00.000Z"]}
             ).to_csv(tmp / "labels.csv", index=False)
pd.DataFrame({"ID": ["id_1", "id_2"], "Category": ["Anomaly", "Rare Event"]}
             ).to_csv(tmp / "anomaly_types.csv", index=False)
lab = esa.load_labels(tmp)
assert lab["category"].tolist() == [A, A, R]
c = esa.load_channel(tmp, "channel_41", lab, 1)
assert c["raw_rows"] == 121 and len(c["value"]) == 241
assert (c["label"] == A).sum() == 6 and (c["label"] == R).sum() == 2     # 23:10-23:12 and 00:31, 30 s grid
prefixes, n_test = esa.split_rows(c["t0"], 30, 241, 1)
assert prefixes[84] == 121 and prefixes[3] == 0 and n_test == 120
ev = esa.event_table(lab, ["channel_41"], 1).set_index(["split", "category"])["distinct_events"]
assert ev["train", "Anomaly"] == 1 and ev["test", "Rare Event"] == 1 and ev.sum() == 2
print("  PASS")

print("ALL ESA-ADB LOADER TESTS PASSED")
