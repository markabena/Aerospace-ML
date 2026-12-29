"""
P3 R5b: compare the main sensor with a second one, then let the shield use both.
Rules: docs/superpowers/plans/2026-12-29-rta-shield-r5b-second-sensor.md.

Outputs in results/: r5b_alarms.csv.gz (one row per run, sensor quality, shared fraction
and detector), r5b_thresholds.csv, r5b_loop.csv (one row per closed-loop run).

Run from projects/06_rta_shield: python -m src.run_second_sensor --part detect | loop [--workers 4]
"""
import argparse
import multiprocessing as mp
import time
from pathlib import Path

import numpy as np
import pandas as pd

from src import cwh, detectors, faults, make_runs, second_sensor as two, simulate
from src.run_fault_map import LAST_ONSET, NOISE, STARTS, STEPS, TOLERANCE
from src.shields import NAMES, Shield

RESULTS = Path(__file__).resolve().parent.parent / "results"
GRID = [two.Quality(n, b) for n in (0.1, 0.5, 1.0, 2.0, 5.0) for b in (0.0, 0.5, 1.0, 2.0)]
SHARES = (0.0, 0.5, 0.9, 1.0)
CHECKS = {"distance": two.compare_distance, "position": two.compare_position}
FROM_START = "position_offset_from_start"
GRID_CONDITIONS = ("none", f"{FROM_START} 5", f"{FROM_START} 10", f"{FROM_START} 25")
OFFSET = lambda size: faults.Fault("state", FROM_START, size)  # noqa: E731
# name, main-sensor fault, second-sensor offset (m, positive reads too far)
LOOP = (("none", faults.Fault(), 0.0),
        *((f"main +{s:g} m", OFFSET(s), 0.0) for s in (5, 10, 25, 100)), ("main -10 m", OFFSET(-10), 0.0),
        ("main drift 0.2 m/s", faults.Fault("state", "position_drift", 0.2), 0.0),
        ("second +10 m", faults.Fault(), 10.0), ("second -10 m", faults.Fault(), -10.0),
        ("both +10 m", OFFSET(10), 10.0))


def one_run(seed, start, shield, fault, noise=1, thrust=1, view=None):
    """The same run as in R4a for this seed, start, shield and fault, when ``view`` is None."""
    rng = [np.random.default_rng([seed, start, k]) for k in range(4)]
    phi, gamma = cwh.discretise()
    return simulate.run(simulate.start_near(rng[0]), shield, STEPS, cwh.lqr_gain(), phi, thrust * gamma, fault,
                        int(rng[1].integers(0, LAST_ONSET + 1)), tuple(noise * s for s in NOISE), rng[2], rng[3],
                        shield_view=view)


def sensor_rng(seed, start):
    return np.random.default_rng([seed, start, 10])


def variants(name, fault):
    """(quality, share) pairs to score on one condition."""
    out = [(two.REFERENCE, 0.0)]
    if name in GRID_CONDITIONS:
        out += [(q, 0.0) for q in GRID if q != two.REFERENCE]
    if fault.kind.startswith("position"):
        out += [(two.REFERENCE, s) for s in SHARES[1:]]
    return out


def second_reading(run, fault, quality, share, rng, factor):
    true = run["true"]
    return true[:, :3] + two.errors(quality, rng, len(true), factor) + share * two.fault_offset(fault, run["onset"], true)


def threshold_job(args):
    seed, shield_name = args
    shield, top = Shield(shield_name), {}
    for i in range(STARTS):
        r = one_run(seed, i, shield, faults.Fault())
        found = {("physics", None): detectors.physics(r)}
        for q in GRID:
            b = second_reading(r, faults.Fault(), q, 0.0, sensor_rng(seed, i), 1)
            found.update({(c, q): fn(r["measured"], b) for c, fn in CHECKS.items()})
        for key, s in found.items():
            top[key] = np.maximum(top.get(key, 0.0), s.max(axis=0))
    return top


def detect_job(args):
    (_, name, fault, noise, thrust), seed, shield_name, limits = args
    shield, rows = Shield(shield_name), []
    for i in range(STARTS):
        r = one_run(seed, i, shield, fault, noise, thrust)
        broke = simulate.outcome(r, TOLERANCE)["violation_step"]
        onset = r["onset"] if fault.target == "state" else len(r["measured"])
        physics = detectors.first_alarm(detectors.physics(r), limits["physics", None])
        base = {"condition": name, "target": fault.target, "seed": seed, "start": i, "shield": shield_name,
                "onset": r["onset"], "violation_step": broke}

        def row(detector, quality, share, alarm):
            rows.append({**base, "detector": detector, "noise": quality.noise, "bias": quality.bias, "share": share,
                         "alarm_step": alarm, "verdict": detectors.verdict(alarm, onset, broke)})

        for quality, share in variants(name, fault):
            b = second_reading(r, fault, quality, share, sensor_rng(seed, i), noise)
            alarm = {c: detectors.first_alarm(fn(r["measured"], b), limits[c, quality]) for c, fn in CHECKS.items()}
            alarm["physics"] = physics
            seen = [a for a in (physics, alarm["position"]) if a >= 0]
            alarm["physics_or_position"] = min(seen) if seen else -1
            for c, a in alarm.items():
                row(c, quality, share, a)
    return rows


def loop_job(args):
    (name, fault, offset), mode, seed, shield_name = args
    shield, rows = Shield(shield_name), []
    for i in range(STARTS):
        view = two.ShieldView(mode, two.errors(two.REFERENCE, sensor_rng(seed, i), STEPS + 1), offset)
        r = one_run(seed, i, shield, fault, view=view)
        rows.append({"condition": name, "shield_reads": mode, "seed": seed, "start": i, "shield": shield_name,
                     **simulate.outcome(r, TOLERANCE)})
    return rows


def detect(pool):
    tops = pool.map(threshold_job, [(s, n) for s in make_runs.SPLITS["threshold"] for n in NAMES[1:]])
    limits = {k: np.max([t[k] for t in tops], axis=0) for k in tops[0]}
    pd.DataFrame([{"detector": c, "noise": q.noise if q else "", "bias": q.bias if q else "",
                   **{f"limit_{i}": x for i, x in enumerate(v)}} for (c, q), v in limits.items()]).to_csv(
        RESULTS / "r5b_thresholds.csv", index=False, float_format="%.5g")
    tests = [c for c in make_runs.conditions() if c[0] == "test"]
    rows = pool.map(detect_job, [(c, s, n, limits) for c in tests for s in make_runs.SPLITS["test"]
                                 for n in NAMES[1:]], chunksize=1)
    pd.DataFrame([r for part in rows for r in part]).to_csv(RESULTS / "r5b_alarms.csv.gz", index=False)


def loop(pool):
    rows = pool.map(loop_job, [(c, m, s, n) for c in LOOP for m in two.MODES for s in make_runs.SPLITS["test"]
                               for n in NAMES[1:]], chunksize=1)
    pd.DataFrame([r for part in rows for r in part]).to_csv(RESULTS / "r5b_loop.csv", index=False, float_format="%.5g")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--part", choices=("detect", "loop"), required=True)
    p.add_argument("--workers", type=int, default=4)
    a = p.parse_args()
    t0 = time.time()
    with mp.get_context("spawn").Pool(a.workers) as workers:
        {"detect": detect, "loop": loop}[a.part](workers)
    print(f"{a.part}: {time.time() - t0:.0f} s")
