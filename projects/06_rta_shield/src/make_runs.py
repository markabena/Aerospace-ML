"""
P3 R5 data: simulated docking runs, stored as measured states and applied commands.
Rules: docs/superpowers/plans/2026-12-27-rta-shield-r5-wrong-sensor-detector.md.

Files go to data/processed/r5/ (never committed; every run repeats exactly).
Run from projects/06_rta_shield: python -m src.make_runs [--workers 4]
"""
import argparse
import multiprocessing as mp
from pathlib import Path

import numpy as np

from src import cwh, faults, simulate
from src.run_fault_map import LAST_ONSET, NOISE, STARTS, STEPS, TOLERANCE
from src.shields import NAMES, Shield

OUT = Path(__file__).resolve().parent.parent / "data" / "processed" / "r5"
SPLITS = {"train": (200, 201, 202, 203, 204), "threshold": (100, 101, 102), "test": (0, 1, 2)}
NONE = faults.Fault()
COMMAND = tuple(f for f in faults.PRIMARY if f.kind in faults.FINITE_PRIMARY)


def conditions():
    """(split, name, fault, noise factor, thrust factor)"""
    yield "train", "none", NONE, 1, 1
    yield "threshold", "none", NONE, 1, 1
    for f in (NONE, *faults.STATE, *COMMAND):
        yield "test", f.label, f, 1, 1
    yield "test", "noise x2", NONE, 2, 1
    yield "test", "thrust 0.9", NONE, 1, 0.9


def file_name(split, name, shield):
    return OUT / f"{split}_{name.replace(' ', '_')}_{shield}.npz"


def job(args):
    split, name, fault, noise, thrust, shield_name = args
    path = file_name(split, name, shield_name)
    if path.exists():
        return
    shield, gain, (phi, gamma) = Shield(shield_name), cwh.lqr_gain(), cwh.discretise()
    measured, applied, meta = [], [], []
    for seed in SPLITS[split]:
        for i in range(STARTS):
            rng = [np.random.default_rng([seed, i, k]) for k in range(4)]
            r = simulate.run(simulate.start_near(rng[0]), shield, STEPS, gain, phi, thrust * gamma, fault,
                             int(rng[1].integers(0, LAST_ONSET + 1)), tuple(noise * s for s in NOISE), rng[2], rng[3])
            measured.append(r["measured"])
            applied.append(r["applied"])
            meta.append((seed, i, r["onset"], simulate.outcome(r, TOLERANCE)["violation_step"], len(r["applied"])))
    np.savez(path, measured=np.concatenate(measured), applied=np.concatenate(applied), meta=np.array(meta))


def load(split, name, shields=NAMES[1:]):
    """List of dicts: measured (T+1, 6), applied (T, 3), seed, start, onset, violation_step, shield."""
    runs = []
    for shield in shields:
        with np.load(file_name(split, name, shield)) as f:
            d = {k: f[k] for k in f.files}           # read once: indexing the file rereads it
        ends = np.cumsum(d["meta"][:, 4])
        for j, (seed, start, onset, violation, n) in enumerate(d["meta"]):
            a = ends[j] - n
            runs.append({"measured": d["measured"][a + j:a + j + n + 1], "applied": d["applied"][a:a + n],
                         "seed": int(seed), "start": int(start), "onset": int(onset),
                         "violation_step": int(violation), "shield": shield})
    return runs


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--workers", type=int, default=4)
    a = p.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    with mp.get_context("spawn").Pool(a.workers) as pool:
        pool.map(job, [(*c, s) for c in conditions() for s in NAMES[1:]], chunksize=1)


if __name__ == "__main__":
    main()
