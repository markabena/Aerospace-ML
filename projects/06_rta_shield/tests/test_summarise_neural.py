"""Scoring of the bit-flip runs (R4b)."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import summarise_neural as s  # noqa: E402


def run(**kw):
    return {"controller": "tanh", "network": 0, "seed": 0, "group": "bit30", "shield": "switching", "guard": False,
            "violation": False, "docked": True, "non_finite": 0, "largest_command": 1.0, "intervention_rate": 0.4,
            "checksum": True, "weight_range": False, "max_excess": 0.0, **kw}


def test_outcomes():
    r = s.add_outcomes(pd.DataFrame([run(), run(docked=False), run(docked=False, violation=True, non_finite=3)]))
    assert list(r.lost) == [False, True, False] and list(r.harmful) == [False, True, True]
    assert list(r.nan_run) == [False, False, True]


def test_checks_use_healthy_threshold_runs():
    healthy = s.add_outcomes(pd.DataFrame([run(seed=100), run(seed=0, largest_command=1.2)]).drop(columns=["checksum", "weight_range"]))
    limits = s.healthy_limits(healthy)
    healthy = s.add_checks(healthy, limits)
    assert list(healthy.command_range) == [False, True] and not healthy.checksum.any()
    flips = s.add_checks(s.add_outcomes(pd.DataFrame([run(docked=False, largest_command=np.inf), run(docked=False),
                                                       run(intervention_rate=0.9)])), limits)
    t = s.check_table(flips, healthy).set_index("check")
    assert t.catch_rate["checksum"] == 1 and t.catch_rate["command_range"] == 0.5 and t.catch_rate["shield_activity"] == 0
    assert t.false_alarms_healthy["command_range"] == 1 and t.alarms_on_harmless_flips["shield_activity"] == 1


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    print("PASSED")
