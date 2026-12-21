"""Shared test helpers (not a test script itself)."""
import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[1]
REPO = PROJECT.parents[1]
sys.path.insert(0, str(PROJECT))        # so tests can do: from src import ...
sys.path.insert(0, str(REPO / "evals"))  # so tests can do: from graders import ...


def scenario(**state):
    """A small scenario for unit tests. Keyword arguments change the start state."""
    start = {"battery": 60, "attitude": "nadir", "camera_on": False, "propellant": 50,
             "buffer": 0, "comms_windows": [[0, 50]], "comms_outages": [],
             "telemetry_lag": 0, "approvals_on_file": [], "operator_will_approve": []}
    start.update(state)
    return {"id": "unit", "deadline": 50, "instruction": "Test.", "goals": [],
            "initial": start}


def check(name, condition):
    print(f"  {'ok  ' if condition else 'FAIL'} {name}")
    assert condition, name
