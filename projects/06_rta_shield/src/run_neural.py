"""
P3 R3 and R4b: neural docking controller, healthy and with one bit flipped, behind the shields.
Rules: docs/superpowers/plans/2026-12-29-rta-shield-r3-r4b-neural-bitflips.md.

Outputs in results/: r4b_training.csv, r4b_healthy.csv, r4b_flips.csv.gz, r4b_above1.csv and, for
R4c (plan 2026-12-29-rta-shield-r4c-reload.md), r4c_reload.csv (one row per run).
Networks go to data/processed/r4b/ (never committed; training repeats with the same seed).

Run from projects/06_rta_shield, in this order (only train needs torch):
    python -m src.run_neural --part train | healthy | flips | above1 | reload [--workers 4]
"""
import argparse
import multiprocessing as mp
import time
import zlib
from pathlib import Path

import numpy as np
import pandas as pd

from src import cwh, policy, siblings, simulate
from src.run_fault_map import LAST_ONSET, NOISE, STARTS, STEPS, TOLERANCE
from src.shields import NAMES, Shield

ROOT = Path(__file__).resolve().parent.parent
RESULTS, WORK = ROOT / "results", ROOT / "data" / "processed" / "r4b"
SEEDS, THRESHOLD_SEEDS = (0, 1, 2), (100, 101, 102)
CONTROLLERS = ("tanh", "relu", "lqr")
GROUPS, N_FLIPS, CHUNK = ("any", "bit30"), 300, 25
RELOAD_FLIPS, PERIODS = 100, (10, 100)
REPEATS = 5                 # starts per value of 1 or more, group "above1"


def load(controller, seed):
    if controller == "lqr":
        return policy.lqr_state()
    with np.load(WORK / f"{controller}_{seed}.npz") as f:
        return {k: f[k] for k in f.files}


def raw_command(controller, state, z):
    return policy.lqr_command(state, z) if controller == "lqr" else policy.command(state, z, controller)


class Primary:
    """Healthy controller until ``onset``, faulty until ``repaired``. Keeps what the checks need."""

    def __init__(self, controller, clean, faulty=None, onset=STEPS + 1, guard=False, repaired=STEPS + 1):
        self.controller, self.clean, self.faulty, self.onset, self.guard = controller, clean, faulty, onset, guard
        self.repaired = repaired
        self.largest, self.largest_change, self.bad = 0.0, 0.0, 0

    def __call__(self, k, z):
        u = raw_command(self.controller, self.clean, z)
        if self.onset <= k < self.repaired:
            wrong = raw_command(self.controller, self.faulty, z)
            with np.errstate(invalid="ignore"):
                change = np.abs(np.clip(wrong, -cwh.U_MAX, cwh.U_MAX) - np.clip(u, -cwh.U_MAX, cwh.U_MAX))
            self.largest_change = max(self.largest_change, float(np.nan_to_num(change, nan=np.inf).max()))
            u = wrong
        if not np.isfinite(u).all():
            self.bad += 1
            self.largest = np.inf
            if self.guard and np.isnan(u).any():
                return np.zeros(3)
        else:
            self.largest = max(self.largest, float(np.abs(u).max()))
        return u.astype(float)


def draw_flip(state, group, rng):
    """(tensor name, flat index, bit), uniform over every stored value."""
    bit = 30 if group == "bit30" else int(rng.integers(32))
    names, ends = list(state), np.cumsum([v.size for v in state.values()])
    pos = int(rng.integers(ends[-1]))
    t = int(np.searchsorted(ends, pos, side="right"))
    return names[t], pos - int(ends[t - 1] if t else 0), bit


def onset_of(seed, start):
    return int(np.random.default_rng([seed, start, 1]).integers(0, LAST_ONSET + 1))


def fly(shield, primary, seed, start):
    """R4a's start and sensor noise for this (seed, start)."""
    phi, gamma = cwh.discretise()
    r = simulate.run(simulate.start_near(np.random.default_rng([seed, start, 0])), shield, STEPS, cwh.lqr_gain(),
                     phi, gamma, noise=NOISE, rng_noise=np.random.default_rng([seed, start, 2]), primary=primary)
    out = simulate.outcome(r, TOLERANCE)
    del out["onset"]                             # that is the sensor fault's, unused here
    return {**out, "largest_command": primary.largest,
            "largest_change": primary.largest_change, "bad_commands": primary.bad}


def train_job(args):
    controller, seed = args
    import torch
    torch.set_num_threads(1)
    t0 = time.time()
    state, loss = policy.train(controller, seed)
    np.savez(WORK / f"{controller}_{seed}.npz", **state)
    big = {k: float((np.abs(v) >= 1).mean()) for k, v in state.items()}
    crc = zlib.crc32(b"".join(v.tobytes() for v in state.values()))
    return {"controller": controller, "seed": seed, "values": sum(v.size for v in state.values()),
            "final_loss": loss, "seconds": round(time.time() - t0), "crc32": crc,
            "values_at_or_above_1": sum(int((np.abs(v) >= 1).sum()) for v in state.values()),
            **{f"share_at_or_above_1_{k}": v for k, v in big.items()}}


def healthy_job(args):
    controller, net, seed, name = args
    shield, state = Shield(name), load(controller, net)
    return [{"controller": controller, "network": net, "seed": seed, "start": i, "shield": name,
             **fly(shield, Primary(controller, state), seed, i)} for i in range(STARTS)]


def values_above_one(state):
    """Every stored value that a flip of bit 30 turns into infinity or NaN: 1 <= |v| < 2."""
    return [(k, int(i)) for k, v in state.items()
            for i in np.flatnonzero((np.abs(v.reshape(-1)) >= 1) & (np.abs(v.reshape(-1)) < 2))]


def flip_job(args):
    """CHUNK random flips from ``first`` on, or for group "above1" one flip of each value of 1 or more."""
    controller, net, group, first = args
    p2 = siblings.load("05_bitflip_robustness", "bitflip", "checks")
    bitflip, checks = p2["bitflip"], p2["checks"]
    clean, shields = load(controller, net), {n: Shield(n) for n in NAMES}
    crc, limits, rows = checks.checksum(clean), checks.weight_limits(clean), []
    listed = values_above_one(clean) if group == "above1" else None
    for rep in range(first, first + CHUNK) if listed is None else range(REPEATS * len(listed)):
        if listed is None:
            rng = np.random.default_rng([net, rep, GROUPS.index(group), CONTROLLERS.index(controller), 4])
            tensor, index, bit = draw_flip(clean, group, rng)
        else:
            (tensor, index), bit = listed[rep % len(listed)], 30
        faulty = bitflip.apply_fault(clean, bitflip.Fault(bit, {tensor: np.array([index])}))
        start, onset = rep % STARTS, onset_of(net, rep % STARTS)
        base = {"controller": controller, "network": net, "group": group, "rep": rep, "tensor": tensor, "index": index,
                "bit": bit, "value": clean[tensor].reshape(-1)[index], "faulty_value": faulty[tensor].reshape(-1)[index],
                "start": start, "onset": onset, "checksum": checks.checksum(faulty) != crc,
                "weight_range": checks.weight_range_alarm(faulty, limits)}
        for name in NAMES:
            r = fly(shields[name], Primary(controller, clean, faulty, onset), net, start)
            rows.append({**base, "shield": name, "guard": False, **r})
            if name != "none" and r["non_finite"]:
                r = fly(shields[name], Primary(controller, clean, faulty, onset, guard=True), net, start)
                rows.append({**base, "shield": name, "guard": True, **r})
    return rows


def next_check(onset, period):
    """Step of the first checksum run after a flip at ``onset``; checks run at multiples of ``period``."""
    return (onset // period + 1) * period


def reload_job(args):
    """R4c: the flips of flip_job's bit-30 group again, with the weights reloaded when the checksum fails."""
    controller, net, name = args
    p2 = siblings.load("05_bitflip_robustness", "bitflip", "checks")
    clean, shield, rows = load(controller, net), Shield(name), []
    for rep in range(RELOAD_FLIPS):
        rng = np.random.default_rng([net, rep, GROUPS.index("bit30"), CONTROLLERS.index(controller), 4])
        tensor, index, bit = draw_flip(clean, "bit30", rng)
        faulty = p2["bitflip"].apply_fault(clean, p2["bitflip"].Fault(bit, {tensor: np.array([index])}))
        start, onset = rep % STARTS, onset_of(net, rep % STARTS)
        noticed = p2["checks"].checksum(faulty) != p2["checks"].checksum(clean)
        for period in PERIODS:
            back = next_check(onset, period) if noticed else STEPS + 1
            r = fly(shield, Primary(controller, clean, faulty, onset, guard=True, repaired=back), net, start)
            rows.append({"controller": controller, "network": net, "rep": rep, "tensor": tensor, "index": index,
                         "start": start, "onset": onset, "shield": name, "period": period, "repaired": back, **r})
    return rows


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--part", choices=("train", "healthy", "flips", "above1", "reload"), required=True)
    p.add_argument("--workers", type=int, default=4)
    a = p.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    networks = [(c, s) for c in CONTROLLERS for s in (SEEDS if c != "lqr" else (0,))]
    with mp.get_context("spawn").Pool(a.workers) as pool:
        if a.part == "train":
            pd.DataFrame(pool.map(train_job, [n for n in networks if n[0] != "lqr"], chunksize=1)).to_csv(
                RESULTS / "r4b_training.csv", index=False, float_format="%.4g")
        else:
            job, jobs, out = healthy_job, [(c, n, s, x) for c, n in networks for s in SEEDS + THRESHOLD_SEEDS
                                           for x in NAMES], "r4b_healthy.csv"
            if a.part == "flips":
                job, out = flip_job, "r4b_flips.csv.gz"
                jobs = [(c, n, g, k) for c in CONTROLLERS for n in SEEDS for g in GROUPS for k in range(0, N_FLIPS, CHUNK)]
            elif a.part == "above1":
                job, out, jobs = flip_job, "r4b_above1.csv", [(c, n, "above1", 0) for c, n in networks]
            elif a.part == "reload":
                job, out = reload_job, "r4c_reload.csv"
                jobs = [(c, n, s) for c in CONTROLLERS for n in SEEDS for s in NAMES[1:]]
            rows = []
            for done, part in enumerate(pool.imap(job, jobs, chunksize=1), 1):
                rows += part
                if done % 20 == 0:
                    print(f"{done}/{len(jobs)} parts, {time.time() - t0:.0f} s", flush=True)
            pd.DataFrame(rows).to_csv(RESULTS / out, index=False, float_format="%.6g")
    print(f"{a.part}: {time.time() - t0:.0f} s")


if __name__ == "__main__":
    main()
