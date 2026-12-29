"""Checks for src/summarise.py. Run from the project folder: python tests/test_summarise.py"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import summarise  # noqa: E402

BASE = dict(target="state", size=5.0, shield="switching", docked=False, max_excess=.1, delta_v=1.,
            intervention_rate=.5, steps=10, no_solution=0, non_finite=0)


def runs():
    rows = []
    for seed, hits in ((0, 2), (1, 1), (2, 0)):
        for i in range(2):
            bad = i < hits
            rows.append(dict(BASE, seed=seed, start=i, kind="position_offset", violation=bad,
                             violation_step=50 if bad else -1, alarm_step_1s=60 if bad else -1,
                             alarm_step_60s=40))
    return pd.DataFrame(rows)


def test_rates_are_averaged_over_seeds():
    t = summarise.fault_map(runs())
    assert len(t) == 1 and t.violating_runs[0] == 3 and t.runs[0] == 6
    assert np.isclose(t.violation_mean[0], .5) and np.isclose(t.violation_sd[0], .5)


def test_in_time_means_before_the_violation():
    a = summarise.alarms(runs()).iloc[0]
    assert (a.alarm_1s, a.in_time_1s, a.alarm_60s, a.in_time_60s) == (3, 0, 6, 3)


def test_the_nan_fault_survives_the_committed_file():
    f = summarise.RESULTS / "r4a_summary.csv"
    if f.exists():
        kinds = set(pd.read_csv(f, keep_default_na=False).kind)
        assert {"none", "nan", "inf"} <= kinds


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    print("PASSED")
