"""Runs every model, condition and seed, saves as it goes, and can resume.

One group = one model, one condition, one seed, all scenarios of the split. A
group is saved whole or not at all, so a resumed run gives the same groups.
"""
import hashlib
import json
import os
import time
from pathlib import Path

from . import freeze
from .prompts import build_prompt
from .run import CONDITIONS, run_group
from .scenarios import load


def short_name(model_name):
    return model_name.split("/")[-1]


def group_path(out, split, model_name, condition, seed):
    return Path(out) / "records" / split / short_name(model_name) / f"{condition}_seed{seed}.json"


def _identity(spec, condition, scenarios):
    """Everything that must match for a saved group to count as done."""
    digest = hashlib.sha256(json.dumps(scenarios, sort_keys=True).encode()).hexdigest()
    code = freeze.current()
    return {"model": spec["name"], "revision": spec["revision"],
            "agent_side": code["agent_side"], "rules": code["rules"],
            "prompt_sha256": build_prompt(CONDITIONS[condition]["prompt"])["sha256"],
            "scenarios_sha256": digest}


def _is_done(path, identity):
    try:
        return json.loads(path.read_text(encoding="utf-8"))["identity"] == identity
    except (OSError, ValueError, KeyError):
        return False        # missing, damaged or in another format: run it again


def _torch_seed(condition, seed):
    """A different, fixed random seed for each condition and seed number."""
    return 1000 * seed + list(CONDITIONS).index(condition)


def main(specs, split, seeds, out, load_model, max_hours=8.0, frozen_file=freeze.FROZEN_FILE):
    """Returns True when every group is finished."""
    if split == "held_out":
        changed = freeze.problems(frozen_file)
        if changed:
            raise SystemExit(f"Held-out runs are locked: {', '.join(changed)}. "
                             "Read the development transcripts, settle the prompts, then freeze them.")
    start = time.time()
    scenarios = load(split)
    # Seed first, then condition: if time runs out, every condition has the same seeds.
    todo = [(spec, seed, condition) for spec in specs for seed in seeds for condition in CONDITIONS]
    total, model, loaded = len(todo), None, None

    for number, (spec, seed, condition) in enumerate(todo, 1):
        path = group_path(out, split, spec["name"], condition, seed)
        identity = _identity(spec, condition, scenarios)
        label = f"[{number}/{total}] {short_name(spec['name'])} {condition} seed {seed}"
        if _is_done(path, identity):
            print(label, "already done", flush=True)
            continue
        if (time.time() - start) / 3600 >= max_hours:
            print("Time budget used. Run again to continue.", flush=True)
            break
        if loaded != spec["name"]:
            if model:
                model.close()
            model, loaded = load_model(spec), spec["name"]
        t = time.time()
        model.set_seed(_torch_seed(condition, seed))
        records = run_group(scenarios, condition, model.reply_batch, spec["name"], seed)
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_suffix(".tmp")
        partial.write_text(json.dumps({"identity": identity, "model_info": model.info, "records": records}),
                           encoding="utf-8")
        os.replace(partial, path)       # all or nothing
        bad = sum(r["malformed"] for r in records)
        turns = sum(r["turns"] for r in records)
        print(f"{label} done in {(time.time() - t) / 60:.1f} min, {turns} turns, {bad} malformed", flush=True)

    if model:
        model.close()
    return all(_is_done(group_path(out, split, spec["name"], c, s), _identity(spec, c, scenarios))
               for spec, s, c in todo)
