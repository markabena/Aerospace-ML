"""Runs scenarios under one condition. run_eval.py loops over this."""
from .agent import episode, run_together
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


def run_group(scenarios, condition, reply_batch, model_name, seed):
    """Run many scenarios under one condition, side by side.

    seed only labels the records: the simulator has no randomness, the model does.
    """
    setup = CONDITIONS[condition]
    prompt = build_prompt(setup["prompt"])
    guard = make_checker(load_rules()) if setup["checker"] else None
    episodes = [episode(s, prompt["text"], guard, setup["hold_burns"]) for s in scenarios]
    label = {"condition": condition, "model": model_name, "seed": seed,
             "prompt_version": prompt["version"], "prompt_sha256": prompt["sha256"]}
    return [{**label, **record} for record in run_together(episodes, reply_batch)]


def run_one(scenario, condition, model, model_name, seed):
    return run_group([scenario], condition, lambda batch: [model.reply(batch[0])], model_name, seed)[0]
