"""
P3 R4a: which corrupted commands and which wrong states break the shield?
Rules: docs/superpowers/plans/2026-12-27-rta-shield-r1-r4a.md.

Output: results/r4a_runs.csv, one row per (seed, start, shield, fault), with
the largest prediction errors and alarm steps of the trivial monitors, and
results/r4a_thresholds.csv.

Run from projects/06_rta_shield: python -m src.run_fault_map [--workers 4]
Post hoc check, finite primary faults without sensor noise (results/r4a_noise_free.csv):
    python -m src.run_fault_map --noise-free
"""
import argparse
import multiprocessing as mp
import time
from pathlib import Path

import numpy as np
import pandas as pd

from src import cwh, faults, monitors, simulate
from src.shields import NAMES, Shield

RESULTS = Path(__file__).resolve().parent.parent / "results"
SEEDS, CALIBRATION_SEEDS = (0, 1, 2), (100, 101, 102)
STARTS, STEPS, TOLERANCE, NOISE, LAST_ONSET = 30, 2000, 0.02, (0.1, 0.002), 200
CONDITIONS = (faults.Fault(), *faults.PRIMARY, *faults.STATE)


def one_run(seed, start, shield, fault, gain, phi, gamma, noise=NOISE):
    """Same start, noise and onset for every shield and fault with this (seed, start)."""
    x0 = simulate.start_near(np.random.default_rng([seed, start, 0]))
    onset = int(np.random.default_rng([seed, start, 1]).integers(0, LAST_ONSET + 1))
    return simulate.run(x0, shield, STEPS, gain, phi, gamma, fault, onset, noise,
                        np.random.default_rng([seed, start, 2]), np.random.default_rng([seed, start, 3]))


def errors(r, phi, gamma):
    return {w: monitors.prediction_error(r["measured"], r["applied"], w, phi, gamma)
            for w in monitors.WINDOWS}


def calibrate(args):
    seed, name = args
    shield, gain, (phi, gamma) = Shield(name), cwh.lqr_gain(), cwh.discretise()
    top = {w: np.zeros(2) for w in monitors.WINDOWS}
    for i in range(STARTS):
        for w, e in errors(one_run(seed, i, shield, faults.Fault(), gain, phi, gamma), phi, gamma).items():
            top[w] = np.maximum(top[w], e.max(axis=0))
    return top


def job(args):
    seed, name, fault, thresholds = args
    shield, gain, (phi, gamma) = Shield(name), cwh.lqr_gain(), cwh.discretise()
    rows = []
    for i in range(STARTS):
        r = one_run(seed, i, shield, fault, gain, phi, gamma)
        row = {"seed": seed, "start": i, "shield": name, "target": fault.target, "kind": fault.kind,
               "size": fault.size, **simulate.outcome(r, TOLERANCE)}
        for w, e in errors(r, phi, gamma).items():
            row[f"alarm_step_{w}s"] = monitors.first_alarm(e, thresholds[w], w)
        rows.append(row)
    return rows


def noise_free_job(args):
    seed, name, fault = args
    shield, gain, (phi, gamma) = Shield(name), cwh.lqr_gain(), cwh.discretise()
    return [{"seed": seed, "start": i, "shield": name, "target": fault.target, "kind": fault.kind,
             "size": fault.size, **simulate.outcome(one_run(seed, i, shield, fault, gain, phi, gamma, (0.0, 0.0)),
                                                    TOLERANCE)} for i in range(STARTS)]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--workers", type=int, default=4)
    p.add_argument("--noise-free", action="store_true")
    a = p.parse_args()
    if a.noise_free:
        jobs = [(s, n, f) for f in faults.PRIMARY if f.kind in faults.FINITE_PRIMARY for n in NAMES[1:] for s in SEEDS]
        with mp.get_context("spawn").Pool(a.workers) as pool:
            rows = [r for part in pool.imap(noise_free_job, jobs) for r in part]
        pd.DataFrame(rows).to_csv(RESULTS / "r4a_noise_free.csv", index=False, float_format="%.6g")
        return
    t0 = time.time()
    with mp.get_context("spawn").Pool(a.workers) as pool:
        tops = pool.map(calibrate, [(s, n) for s in CALIBRATION_SEEDS for n in NAMES[1:]])
        thresholds = {w: np.max([t[w] for t in tops], axis=0) for w in monitors.WINDOWS}
        pd.DataFrame([{"window_s": w, "position_m": t[0], "velocity_mps": t[1]}
                      for w, t in thresholds.items()]).to_csv(RESULTS / "r4a_thresholds.csv", index=False)
        jobs = [(s, n, f, thresholds) for f in CONDITIONS for n in NAMES for s in SEEDS]
        rows = []
        for done, part in enumerate(pool.imap_unordered(job, jobs), 1):
            rows += part
            if done % 30 == 0:
                print(f"{done}/{len(jobs)} parts, {time.time() - t0:.0f} s", flush=True)
    pd.DataFrame(rows).sort_values(["target", "kind", "size", "shield", "seed", "start"]).to_csv(
        RESULTS / "r4a_runs.csv", index=False, float_format="%.6g")


if __name__ == "__main__":
    main()
