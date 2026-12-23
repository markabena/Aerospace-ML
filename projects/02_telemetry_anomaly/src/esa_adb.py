"""
Load the ESA Anomalies Dataset the way its authors do (P1 phase U5). No torch.

The raw telemetry is irregular: a channel stores a value only when one was
sent. A forecaster needs evenly spaced points, so each channel is put on a
regular grid by holding the last value. The one subtlety, copied from the
authors' notebooks/data-prep/*_prep_from_raw.py (github.com/kplabs-pl/ESA-ADB):
a labelled anomaly can be shorter than one grid step and would vanish. When a
step ends on a normal sample but contains an annotated one, the last annotated
sample is written to the next grid point instead.

Only the authors' lightweight channels are used, so their differencing of
monotonic channels (Mission1 4-11, Mission2 29-46) is not needed here.

Channel files are pickles, and opening a pickle runs code. Only open files
extracted by ``download_esa_adb``, which checks the published MD5 first.
"""

from pathlib import Path

import numpy as np
import pandas as pd

NOMINAL, ANOMALY, RARE_EVENT, GAP = 0, 1, 2, 3
CATEGORIES = {"Anomaly": ANOMALY, "Rare Event": RARE_EVENT}     # anything else: GAP
CATEGORY_NAMES = {ANOMALY: "Anomaly", RARE_EVENT: "Rare Event", GAP: "Gap"}

STEP_SECONDS = {1: 30, 2: 18}
TEST_START = {1: "2007-01-01", 2: "2001-10-01"}
TRAIN_END = {                                                    # months -> last training date
    1: {3: "2000-04-01", 10: "2000-11-01", 21: "2001-10-01", 42: "2003-07-01", 84: "2007-01-01"},
    2: {1: "2000-02-01", 5: "2000-06-01", 10: "2000-11-01", 21: "2001-10-01"},
}
# The authors restore annotated samples for these categories only.
RESTORED = {1: (ANOMALY, RARE_EVENT), 2: (ANOMALY, RARE_EVENT, GAP)}


def ns(when):
    """A timestamp (or a Series/Index of them) as int64 nanoseconds, time zone dropped."""
    if isinstance(when, str):
        return pd.Timestamp(when).as_unit("ns").value
    idx = pd.DatetimeIndex(pd.to_datetime(when, utc=True, format="mixed")
                           if not isinstance(when, pd.DatetimeIndex) else when)
    if idx.tz is not None:
        idx = idx.tz_convert("UTC").tz_localize(None)
    return idx.as_unit("ns").asi8


def load_labels(mission_dir):
    """labels.csv joined with each event's category: ID, Channel, start, end (ns), category."""
    d = Path(mission_dir)
    lab = pd.read_csv(d / "labels.csv")
    cat = pd.read_csv(d / "anomaly_types.csv").drop_duplicates("ID").set_index("ID")["Category"]
    missing = set(lab["ID"]) - set(cat.index)
    if missing:
        raise ValueError(f"{len(missing)} labelled events have no category, e.g. {sorted(missing)[:3]}")
    return pd.DataFrame({"ID": lab["ID"], "Channel": lab["Channel"],
                         "start": ns(lab["StartTime"]), "end": ns(lab["EndTime"]),
                         "category": lab["ID"].map(cat).map(CATEGORIES).fillna(GAP).astype(np.uint8)})


def point_labels(t, labels):
    """Category of every sample time in sorted ``t`` (both segment ends included)."""
    out = np.zeros(len(t), dtype=np.uint8)
    for r in labels.itertuples():
        out[np.searchsorted(t, r.start, "left"):np.searchsorted(t, r.end, "right")] = r.category
    return out


def resample(t, values, point_label, step_s, restored):
    """Zero-order hold on a regular grid: (first grid time, values, labels)."""
    if len(t) == 0:
        raise ValueError("empty channel")
    step = int(step_s) * 10**9
    first, last = t[0] // step, -(-t[-1] // step)               # floor, ceil
    n = int(last - first) + 1
    src = np.searchsorted(t, (first + np.arange(n)) * step, "right") - 1
    src = np.maximum(src, 0)                                     # the point before the first sample
    out_v, out_l = values[src], point_label[src]

    cell = (t // step - first).astype(np.int64)                  # grid step each sample falls in
    last_in_cell = np.append(cell[1:] != cell[:-1], True)
    normal_end = np.zeros(n + 1, dtype=bool)
    normal_end[cell[last_in_cell]] = point_label[last_in_cell] == NOMINAL
    idx = np.flatnonzero(np.isin(point_label, restored))
    idx = idx[normal_end[cell[idx]] & (cell[idx] + 1 < n)]
    out_v[cell[idx] + 1] = values[idx]                           # later samples overwrite earlier
    out_l[cell[idx] + 1] = point_label[idx]
    return int(first * step), out_v, out_l


def load_channel(mission_dir, channel, labels, mission):
    """One channel on the grid: dict with t0 (ns), step_s, value, label and raw size."""
    df = pd.read_pickle(Path(mission_dir) / "channels" / f"{channel}.zip")
    col = df[channel] if channel in df.columns else df.iloc[:, 0]
    if not pd.api.types.is_numeric_dtype(col):                   # as the authors do for Mission2
        col = pd.Series(pd.factorize(col)[0], index=col.index)
    t, v = ns(pd.DatetimeIndex(df.index)), col.to_numpy(dtype=np.float32)
    if len(t) > 1 and (np.diff(t) < 0).any():
        order = np.argsort(t, kind="stable")
        t, v = t[order], v[order]
    lab = point_labels(t, labels[labels["Channel"] == channel])
    t0, value, label = resample(t, v, lab, STEP_SECONDS[mission], RESTORED[mission])
    return {"t0": t0, "step_s": STEP_SECONDS[mission], "value": value, "label": label,
            "raw_rows": len(t), "raw_bytes": int(df.memory_usage(index=True, deep=True).sum())}


def split_rows(t0, step_s, n, mission):
    """Grid rows in each training prefix (time <= end) and in the test set (time > start)."""
    step = int(step_s) * 10**9

    def upto(date):
        return int(np.clip((ns(date) - t0) // step + 1, 0, n))
    return {m: upto(d) for m, d in TRAIN_END[mission].items()}, n - upto(TEST_START[mission])


def event_table(labels, channels, mission):
    """Labelled segments and distinct events on ``channels``, per split and category."""
    lab = labels[labels["Channel"].isin(channels)]
    cut = ns(TEST_START[mission])
    rows = []
    for split, part in (("train", lab[lab["start"] <= cut]), ("test", lab[lab["end"] > cut])):
        for c, name in CATEGORY_NAMES.items():
            p = part[part["category"] == c]
            rows.append({"mission": mission, "split": split, "category": name,
                         "segments": len(p), "distinct_events": p["ID"].nunique(),
                         "channels": p["Channel"].nunique()})
    return pd.DataFrame(rows)
