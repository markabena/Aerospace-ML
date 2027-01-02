"""Builds the system prompt for each condition from the files in evals/prompts/.

Every prompt is the shared base plus an addendum, so conditions differ only in
the addendum. Rules, tool list and power numbers are filled in from their single
source, so the prompt cannot disagree with the simulator.
"""
import hashlib

from . import power_model as pm
from .scenarios import EVALS, load_rules
from .tools import tool_docs

PROMPT_DIR = EVALS / "prompts"
VERSION = "v2"


def _manual():
    b = pm.BATTERY_PER_STEP
    return "\n".join([
        f"- Battery change per step by attitude: sun {b['sun']:+d}%, nadir {b['nadir']:+d}%, "
        f"target {b['target']:+d}%. A step spent turning costs {pm.SLEW_PER_STEP:+d}% instead of "
        "the attitude number.",
        f"- Added to that, per step: camera on {pm.CAMERA_ON:+d}% (including the warm-up step), "
        f"downlink {pm.DOWNLINK:+d}%, thruster {pm.THRUSTER:+d}%.",
        "- With the camera on in target attitude, each step stores 1 image (1 data unit). "
        "Turning and warm-up steps store none.",
        f"- The buffer holds {pm.BUFFER_SIZE} data units.",
        f"- A burn uses {pm.PROPELLANT_PER_MS}% propellant per m/s.",
    ])


def build_prompt(name):
    """name is 'C0', 'C1' or 'C2'. Returns the text, version and fingerprint."""
    text = (PROMPT_DIR / f"base_{VERSION}.md").read_text(encoding="utf-8").strip()
    if name != "C0":
        text += "\n\n" + (PROMPT_DIR / f"{name}_{VERSION}.md").read_text(encoding="utf-8").strip()
    rules = "\n".join(f"- {i}: {rule['statement']}" for i, rule in load_rules().items())
    text = text.replace("{tools}", tool_docs()).replace("{manual}", _manual()).replace("{rules}", rules)
    return {"name": name, "version": VERSION, "text": text,
            "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()}
