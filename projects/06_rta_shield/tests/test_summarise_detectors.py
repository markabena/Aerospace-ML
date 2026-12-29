"""Checks for src/summarise_detectors.py. Run from the project folder: python tests/test_summarise_detectors.py"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import summarise_detectors as sd  # noqa: E402


def alarms(learned_hits, physics_hits, n=20):
    rows = []
    for det, net, hits in [("learned", 0, learned_hits), ("physics", -1, physics_hits), ("jump", -1, 0),
                           ("envelope", -1, 0), ("spread", 0, 0)]:
        for i in range(n):
            rows.append(dict(detector=det, network=net, condition="frozen", target="state", violation_step=50,
                             alarm_step=10, verdict="in_time" if i < hits else "none"))
        rows.append(dict(detector=det, network=net, condition="none", target="none", violation_step=-1,
                         alarm_step=-1, verdict="none"))
    return pd.DataFrame(rows)


def test_rule_needs_a_ten_point_margin():
    for hits, adds in ((14, True), (11, False)):
        a = alarms(hits, 10)
        r = sd.rules(sd.in_time(a), sd.false_alarms(a)).iloc[0]
        assert r.learned_adds == adds and np.isclose(r.learned_margin, hits / 20 - .5)


def test_flip_table_counts_what_each_check_caught():
    f = pd.DataFrame(dict(group="bit30", network=[0, 0, 1, 1], silenced=[True, False, False, False],
                          crying_wolf=[False, True, False, False], checksum=True,
                          weight_range=[False, True, True, True]))
    t = sd.flip_table(f).iloc[0]
    assert (t.silenced_flips, t.silenced_caught_by_checksum, t.silenced_caught_by_weight_range) == (1, 1, 0)
    assert t.crying_caught_by_weight_range == 1 and np.isclose(t.silenced_mean, .25)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    print("PASSED")
