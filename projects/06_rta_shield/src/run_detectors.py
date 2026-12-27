"""
P3 R5: train P1's network on simulated docking runs, score it against checks
that need no learning, then flip bits in its weights.
Rules: docs/superpowers/plans/2026-12-27-rta-shield-r5-wrong-sensor-detector.md.

Outputs: results/r5_alarms.csv (one row per run and detector), results/r5_training.csv,
results/r5_flips.csv (one row per flip). Needs torch and the output of src.make_runs.

Run from projects/06_rta_shield:
    python -m src.run_detectors --part plain | net | flips [--seed 0]   # then
    python -m src.run_detectors --part merge
"""
import argparse
import time
from pathlib import Path

import numpy as np
import pandas as pd

from src import detectors, make_runs

ROOT = Path(__file__).resolve().parent.parent
RESULTS, WORK = ROOT / "results", make_runs.OUT
SEEDS = (0, 1, 2)
TEST = [(name, f) for split, name, f, _, _ in make_runs.conditions() if split == "test"]
FLIP_FAULTS = ("velocity_low 0.25", "position_drift 0.2", "position_offset 25")
N_FLIPS, FLIP_STARTS = 100, 10


def score(detector, seed, signal_fn):
    """Threshold on the threshold runs, then one row per test run."""
    limit = detectors.thresholds(signal_fn(make_runs.load("threshold", "none")))
    rows = []
    for name, fault in TEST:
        runs = make_runs.load("test", name)
        for r, s in zip(runs, signal_fn(runs)):
            onset = r["onset"] if fault.target == "state" else len(s)   # no sensor fault: any alarm is false
            alarm = detectors.first_alarm(s, limit)
            rows.append({"detector": detector, "network": seed, "condition": name, "target": fault.target,
                         "shield": r["shield"], "seed": r["seed"], "start": r["start"], "onset": r["onset"],
                         "violation_step": r["violation_step"], "alarm_step": alarm,
                         "verdict": detectors.verdict(alarm, onset, r["violation_step"])})
    return rows, limit


def plain():
    rows = []
    for name in ("jump", "envelope", "physics"):
        fn = getattr(detectors, name)
        part, limit = score(name, -1, lambda runs: [fn(r) for r in runs])
        print(name, limit)
        rows += part
    pd.DataFrame(rows).to_csv(WORK / "alarms_plain.csv", index=False)


def net(seed):
    import torch
    from src import forecaster
    torch.set_num_threads(1)
    t = time.time()
    both = zip(*(make_runs.load("train", "none", (s,)) for s in ("switching", "optimisation")))
    model, scale, info = forecaster.train([r for pair in both for r in pair], seed)
    torch.save({"state": model.state_dict(), "scale": scale}, WORK / f"net_{seed}.pt")
    info["train_seconds"] = round(time.time() - t)
    print(seed, info, flush=True)
    rows, limit = score("learned", seed, lambda runs: forecaster.signals(model, scale, runs))
    more, limit_sd = score("spread", seed, lambda runs: forecaster.spread(model, scale, runs))
    pd.DataFrame([{"network": seed, **info, **{f"limit_{i}": v for i, v in enumerate(limit)},
                   **{f"spread_limit_{i}": v for i, v in enumerate(limit_sd)}}]).to_csv(
        WORK / f"training_{seed}.csv", index=False)
    np.save(WORK / f"limit_{seed}.npy", limit)
    pd.DataFrame(rows + more).to_csv(WORK / f"alarms_net_{seed}.csv", index=False)


def flip_runs():
    """Fault-free and faulty test runs for the flips; faulty ones are cut at the violation."""
    out = {}
    for name in ("none", *FLIP_FAULTS):
        part = []
        for r in make_runs.load("test", name, ("switching",)):
            if r["start"] < FLIP_STARTS:
                v = r["violation_step"]
                if name != "none" and v >= 0:
                    r = {**r, "measured": r["measured"][:v + 1], "applied": r["applied"][:v]}
                part.append(r)
        out[name] = part
    return out


def flips(seed):
    import torch
    from src import forecaster, siblings
    torch.set_num_threads(1)
    p2 = siblings.load("05_bitflip_robustness", "bitflip", "checks")
    bitflip, checks = p2["bitflip"], p2["checks"]
    saved = torch.load(WORK / f"net_{seed}.pt", weights_only=False)
    limit = np.load(WORK / f"limit_{seed}.npy")
    clean = {k: v.numpy().copy() for k, v in saved["state"].items()}
    crc, ranges = checks.checksum(clean), checks.weight_limits(clean)
    model = forecaster.P1["lstm_forecaster"].Forecaster(9, n_pred=6)
    data = flip_runs()

    def alarms(state):
        model.load_state_dict({k: torch.from_numpy(np.array(v)) for k, v in state.items()})
        out = {}
        for name, runs in data.items():
            sig = forecaster.signals(model, saved["scale"], runs)
            out[name] = np.array([detectors.first_alarm(s, limit) for s in sig])
        good = np.concatenate([[detectors.verdict(a, r["onset"], r["violation_step"]) == "in_time"
                                for a, r in zip(out[n], data[n])] for n in FLIP_FAULTS])
        return good, out["none"] >= 0

    caught0, false0 = alarms(clean)
    sizes = np.cumsum([v.size for v in clean.values()])
    names, rows = list(clean), []
    for group in ("bit30", "bits20to31"):
        for rep in range(N_FLIPS):
            rng = np.random.default_rng([seed, rep, 30 if group == "bit30" else 0])
            bit = 30 if group == "bit30" else int(rng.integers(20, 32))
            pos = int(rng.integers(sizes[-1]))
            t = int(np.searchsorted(sizes, pos, side="right"))
            idx = pos - (sizes[t - 1] if t else 0)
            state = bitflip.apply_fault(clean, bitflip.Fault(bit, {names[t]: np.array([idx])}))
            caught, false = alarms(state)
            lost, new = (caught0 & ~caught).sum(), (~false0 & false).sum()
            crying = bool(new >= 0.5 * (~false0).sum())
            rows.append({"network": seed, "group": group, "rep": rep, "bit": bit, "tensor": names[t],
                         "value": clean[names[t]].reshape(-1)[idx], "faulty_value": state[names[t]].reshape(-1)[idx],
                         "clean_caught": int(caught0.sum()), "lost": int(lost), "clean_quiet": int((~false0).sum()),
                         "new_false": int(new), "crying_wolf": crying,
                         "silenced": bool(lost >= 0.5 * caught0.sum()) and not crying,
                         "checksum": checks.checksum(state) != crc,
                         "weight_range": checks.weight_range_alarm(state, ranges)})
    pd.DataFrame(rows).to_csv(WORK / f"flips_{seed}.csv", index=False)


def merge():
    for out, parts in (("r5_alarms", ["alarms_plain", *(f"alarms_net_{s}" for s in SEEDS)]),
                       ("r5_training", [f"training_{s}" for s in SEEDS]), ("r5_flips", [f"flips_{s}" for s in SEEDS])):
        pd.concat([pd.read_csv(WORK / f"{p}.csv", keep_default_na=False) for p in parts]).to_csv(
            RESULTS / f"{out}.csv", index=False, float_format="%.6g")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--part", choices=("plain", "net", "flips", "merge"), required=True)
    p.add_argument("--seed", type=int, default=0)
    a = p.parse_args()
    {"plain": plain, "merge": merge}.get(a.part, lambda: {"net": net, "flips": flips}[a.part](a.seed))()
