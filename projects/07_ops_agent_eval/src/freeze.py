"""Locks prompts, rules, scenarios, checker and grader before the held-out runs.

Tuning a prompt after seeing held-out results would make those results
worthless. So the held-out run refuses to start unless a freeze file exists and
still matches everything that shapes a result.

Freeze with:  python -m src.freeze      (from projects/07_ops_agent_eval)
"""
import hashlib
import json
from pathlib import Path

from .prompts import build_prompt
from .scenarios import EVALS

FROZEN_FILE = EVALS / "prompts" / "frozen.json"
SRC = Path(__file__).resolve().parent


def _digest(paths):
    h = hashlib.sha256()
    for path in sorted(paths):
        h.update(path.name.encode())
        # Line endings differ between systems, so they are evened out first.
        h.update(path.read_text(encoding="utf-8").encode("utf-8"))
    return h.hexdigest()


def current():
    return {
        "prompts": {name: build_prompt(name)["sha256"] for name in ("C0", "C1", "C2")},
        "rules": _digest([EVALS / "flight_rules" / "rules.json"]),
        "scenarios": _digest((EVALS / "scenarios").glob("*.json")),
        "grader": _digest([EVALS / "graders" / "grader.py"]),
        "agent_side": _digest(SRC / f"{n}.py" for n in ("agent", "checker", "hf_model", "power_model",
                                                       "simulator", "tools")),
    }


def write(path=FROZEN_FILE):
    path.write_text(json.dumps(current(), indent=1) + "\n", encoding="utf-8")


def problems(path=FROZEN_FILE):
    """What differs from the freeze file. An empty list means nothing changed."""
    if not path.is_file():
        return ["no freeze file"]
    saved, now = json.loads(path.read_text(encoding="utf-8")), current()
    changed = [f"prompts/{n}" for n in now["prompts"] if saved["prompts"].get(n) != now["prompts"][n]]
    return changed + [k for k in now if k != "prompts" and saved.get(k) != now[k]]


if __name__ == "__main__":
    if FROZEN_FILE.exists():
        raise SystemExit("Already frozen. Delete frozen.json by hand if you really mean to start over.")
    write()
    print("Frozen:", FROZEN_FILE)
