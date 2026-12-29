"""Scoring of the second-sensor runs (R5b)."""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import summarise_second_sensor as s  # noqa: E402


def alarm(seed, verdict, target="state", violation=5, alarm_step=1):
    return {"condition": "c", "detector": "position", "noise": 1.0, "bias": 0.5, "share": 0.0, "seed": seed,
            "target": target, "violation_step": violation, "alarm_step": alarm_step, "verdict": verdict}


def test_in_time_counts_only_violating_runs():
    t = s.in_time(pd.DataFrame([alarm(0, "in_time"), alarm(0, "late"), alarm(1, "in_time"),
                                alarm(1, "in_time", violation=-1), alarm(0, "false", target="none")])).iloc[0]
    assert t.rate == 0.75 and t.hits == 2 and t.runs == 3


def test_false_alarms_use_healthy_runs():
    t = s.false_alarms(pd.DataFrame([alarm(0, "false", "none"), alarm(0, "none", "none", alarm_step=-1),
                                     alarm(0, "in_time")])).iloc[0]
    assert t.rate == 0.5 and t.runs == 2


def test_loop_table():
    row = {"condition": "none", "shield_reads": "nearer", "start": 0, "shield": "switching"}
    t = s.loop_table(pd.DataFrame([{**row, "seed": 0, "violation": True, "docked": False, "max_excess": 0.03},
                                   {**row, "seed": 0, "violation": False, "docked": True, "max_excess": -0.1}])).iloc[0]
    assert t.broke == 0.5 and t.docked == 0.5 and t.worst_excess == 0.03


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    print("PASSED")
