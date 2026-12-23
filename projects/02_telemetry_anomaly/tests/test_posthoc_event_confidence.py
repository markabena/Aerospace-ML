"""Checks for src/posthoc_event_confidence.py (numpy and pandas only, runs in CI)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd

from src import posthoc_event_confidence as ph

rows = [(0, "A", "false alarm", 0.9, 0.2, 0.1), (0, "A", "true alarm", 0.1, 0.8, 0.9),
        (0, "B", "true alarm", 0.95, 0.9, 1.0), (0, "B", "missed", 0.3, 0.7, 0.6),
        (1, "A", "false alarm", 0.6, 0.2, 0.1), (1, "B", "true alarm", 0.2, 0.9, 1.0),
        (1, "B", "missed", 0.5, 0.9, 0.8)]
ev = pd.DataFrame(rows, columns=["seed", "chan_id", "kind", "rank_dropout",
                                 "rank_volatility", "rank_error"])
ev["start"], ev["end"] = 300, 349

print("TEST 1: reversed AUROC scores a low rank as the sign of a false alarm")
t = ph.separation(ev, n_boot=50).set_index("score")
assert t.loc["low error", "seed0"] == 1.0 and t.loc["dropout", "seed0"] == 0.5
assert t.loc["dropout minus low error", "seed0"] == -0.5
assert t.loc["dropout", "seed1"] == 1.0
print("  PASS")

print("TEST 2: dismissing alarms counts what is removed on each side")
d = ph.dismissal(ev, thresholds=(0.8,)).set_index("seed")
assert d.loc[0, ["false_removed", "false_total", "true_removed", "true_total"]].tolist() == [1, 1, 1, 2]
assert d.loc[1, ["false_removed", "true_removed"]].tolist() == [0, 0]
print("  PASS")

print("TEST 3: missed events are averaged over the seeds that missed them")
m = ph.missed_events(ev)
assert len(m) == 1 and m.loc[0, "seeds"] == 2 and abs(m.loc[0, "rank_dropout"] - 0.4) < 1e-12
print("  PASS")

print("ALL POST HOC EVENT CONFIDENCE TESTS PASSED")
