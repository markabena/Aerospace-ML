"""
P3 R2: reproduce Dunlap et al. 2022, explicit switching against explicit
optimisation with an LQR primary. Rules:
docs/superpowers/plans/2026-12-27-rta-shield-r1-r4a.md.

Outputs: results/r2_runs.csv (one row per run) and results/r2_timing.csv.
Run from projects/06_rta_shield: python -m src.run_r2 [--workers 4]
"""
import argparse
import multiprocessing as mp
import time
from pathlib import Path

import numpy as np
import pandas as pd

from src import cwh, simulate
from src.shields import NAMES, Shield

RESULTS = Path(__file__).resolve().parent.parent / "results"
SEEDS, STARTS, STEPS, TOLERANCE = (0, 1, 2), 10, 6000, 0.01



def job(args):
    seed, name = args
    shield, gain = Shield(name), cwh.lqr_gain()
    phi, gamma = cwh.discretise(1.0, "euler")
    rows = []
    for i in range(STARTS):
        x0 = simulate.start_far(np.random.default_rng([seed, i]))
        r = simulate.run(x0, shield, STEPS, gain, phi, gamma)
        rows.append({"seed": seed, "start": i, "shield": name, **simulate.outcome(r, TOLERANCE)})
    return rows


def timing(n_states=200, repeats=20):
    """Time per call on the same states for both shields, alone on the machine."""
    gain = cwh.lqr_gain()
    phi, gamma = cwh.discretise(1.0, "euler")
    r = simulate.run(simulate.start_far(np.random.default_rng([0, 0])), Shield("optimisation"),
                     STEPS, gain, phi, gamma)
    pick = np.linspace(0, len(r["applied"]) - 1, n_states).astype(int)
    states = r["true"][pick]
    commands = np.clip(-states @ gain.T, -1, 1)
    rows = []
    shields = {name: Shield(name) for name in NAMES[1:]}
    for s in shields.values():
        for x, u in zip(states[:20], commands[:20]):
            s(x, u)                        # compile first
    for rep in range(repeats):
        for name, s in shields.items():
            t = time.perf_counter()
            for x, u in zip(states, commands):
                s(x, u)
            rows.append({"shield": name, "repeat": rep,
                         "ms_per_call": (time.perf_counter() - t) / n_states * 1e3})
    return pd.DataFrame(rows)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--workers", type=int, default=4)
    a = p.parse_args()
    timing().to_csv(RESULTS / "r2_timing.csv", index=False)
    with mp.get_context("spawn").Pool(a.workers) as pool:
        rows = [r for part in pool.imap_unordered(job, [(s, n) for s in SEEDS for n in NAMES]) for r in part]
    df = pd.DataFrame(rows).sort_values(["shield", "seed", "start"])
    df.to_csv(RESULTS / "r2_runs.csv", index=False)
    print(df.groupby("shield")[["violation", "max_excess", "reached", "steps", "delta_v", "intervention_rate"]].mean())


if __name__ == "__main__":
    main()
