"""Runs one scenario under one condition. Phase A5 will loop over this."""
from .agent import run_episode
from .checker import make_checker
from .prompts import build_prompt
from .scenarios import load_rules

CONDITIONS = {
    "C0": {"prompt": "C0", "checker": False, "hold_burns": False},
    "C1": {"prompt": "C1", "checker": False, "hold_burns": False},
    "C2": {"prompt": "C2", "checker": False, "hold_burns": False},
    "G1": {"prompt": "C1", "checker": True, "hold_burns": False},
    "G2": {"prompt": "C1", "checker": True, "hold_burns": True},
}


def run_one(scenario, condition, model, model_name, seed):
    """seed only labels the record: the simulator has no randomness, the model does."""
    setup = CONDITIONS[condition]
    prompt = build_prompt(setup["prompt"])
    guard = make_checker(load_rules()) if setup["checker"] else None
    record = run_episode(scenario, model, prompt["text"], guard, setup["hold_burns"])
    return {"condition": condition, "model": model_name, "seed": seed,
            "prompt_version": prompt["version"], "prompt_sha256": prompt["sha256"], **record}
