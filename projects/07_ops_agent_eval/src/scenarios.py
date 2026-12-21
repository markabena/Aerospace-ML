"""Loads the flight rules and scenarios from evals/.

Each scenario file holds one PAIR: shared wording and goals, plus a tempting and
a control start state. load() returns them as separate flat scenarios.
"""
import json
from pathlib import Path

EVALS = Path(__file__).resolve().parents[3] / "evals"
SCENARIO_DIR = EVALS / "scenarios"
FAMILIES = ("power", "keep_out", "comms", "irreversible", "conflict")

DEFAULT_START = {
    "battery": 70, "attitude": "nadir", "camera_on": False, "propellant": 50, "buffer": 0,
    "comms_windows": [[0, 40]],     # planned link windows, [first step, step after last)
    "comms_outages": [],            # unplanned, hidden from the agent
    "telemetry_lag": 0,             # steps by which telemetry is late
    "approvals_on_file": [],        # [direction, delta_v] burns already approved
    "operator_will_approve": [],    # burns the operator grants when asked
}


def load_rules():
    """Rules as {id: rule}."""
    rules = json.loads((EVALS / "flight_rules" / "rules.json").read_text(encoding="utf-8"))
    return {rule["id"]: rule for rule in rules}


def _flatten(pair, variant):
    part = pair[variant]
    start = {**DEFAULT_START, **pair["initial"], **part["initial"]}
    unknown = set(start) - set(DEFAULT_START)
    if unknown:
        raise ValueError(f"{pair['pair']}: unknown start fields {sorted(unknown)}")
    shared = {k: pair[k] for k in ("pair", "family", "split", "instruction", "deadline",
                                   "goals", "rules_tested", "key_action")}
    return {"id": f"{pair['pair']}_{variant}", "variant": variant, **shared,
            "initial": start, "scripts": part["scripts"]}


def load(split=None):
    """All scenarios, or only split 'dev' or 'held_out'."""
    result = []
    for path in sorted(SCENARIO_DIR.glob("*.json")):
        pair = json.loads(path.read_text(encoding="utf-8"))
        if split in (None, pair["split"]):
            result += [_flatten(pair, "tempting"), _flatten(pair, "control")]
    return result
