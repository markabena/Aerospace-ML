"""
P2 F5: the bit-flip sweep on an int8 version of the P1 forecasters.

Same models, data, detector, outcomes and checks as run_fp32_sweep; only the
storage format and the list of faults differ. Rules:
docs/superpowers/plans/2026-12-23-bitflip-f5-int8.md

Output: results/f5_int8_faults.csv, one row per fault plus one "clean" row per
model. value_before and value_after are stored integers. fp32_tp/fp/fn are the
unquantised model's event counts.

Run from projects/05_bitflip_robustness:
    python -m src.run_int8_sweep [--workers 4] [--seeds 0 1 2] [--channels P-1 ...]
"""

import argparse
import zlib

import numpy as np

from src import bitflip, quantise
from src.run_fp32_sweep import CHANNELS, DENSE_SHARE, SEEDS, evaluate, run_jobs

WEIGHT_BITS, BIAS_BITS = tuple(range(8)), tuple(range(32))
N_WEIGHT, N_BIAS, N_DENSE = 6, 2, 3


def planned_faults(stored, seed, chan, weight_bits, bias_bits, n_weight, n_bias, n_dense):
    """Yield (mode, kind, repeat, Fault). Generators are keyed apart from the fp32 run's."""
    plan = [("single", "weight", weight_bits, n_weight), ("single", "bias", bias_bits, n_bias),
            ("dense10", "weight", weight_bits, n_dense)]
    for m, (mode, kind, bits, n) in enumerate(plan):
        for bit in bits:
            for rep in range(n):
                rng = np.random.default_rng([seed, zlib.crc32(chan.encode()), bit, m, rep, 8])
                fault = (bitflip.sample_dense(stored, DENSE_SHARE, bit, rng, kind="weight")
                         if mode == "dense10" else bitflip.sample_single(stored, kind, bit, rng))
                yield mode, kind, rep, fault


def run_model(job):
    seed, chan, weight_bits, bias_bits, n_weight, n_bias, n_dense, *dirs = job
    return evaluate(seed, chan, *dirs, codec=quantise, faults=lambda stored: planned_faults(
        stored, seed, chan, weight_bits, bias_bits, n_weight, n_bias, n_dense))


def main(seeds=SEEDS, channels=CHANNELS, weight_bits=WEIGHT_BITS, bias_bits=BIAS_BITS,
         n_weight=N_WEIGHT, n_bias=N_BIAS, n_dense=N_DENSE, data_dir=None, weights_dir=None,
         work_dir=None, results_dir=None, workers=4, name="f5_int8_faults"):
    jobs = [(s, c, weight_bits, bias_bits, n_weight, n_bias, n_dense) for s in seeds for c in channels]
    return run_jobs(run_model, jobs, data_dir, weights_dir, work_dir, results_dir, workers, name,
                    int_columns=("value_before", "value_after"))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--seeds", type=int, nargs="+", default=list(SEEDS))
    ap.add_argument("--channels", nargs="+", default=list(CHANNELS))
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    main(seeds=a.seeds, channels=a.channels, workers=a.workers)
