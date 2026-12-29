"""
P2 F1-F4: inject fp32 bit flips into the trained P1 forecasters.

For each (seed, channel): load the P1 U2 weights, forecast the clean test
series, then for every planned fault corrupt the weights, forecast again,
run P1's threshold and event scorer, and record what changed and which check
noticed. Rules: docs/superpowers/plans/2026-12-23-bitflip-f1-f4-fp32.md.

Labels are used only to score. Resumable: a finished (seed, channel) has its
own CSV in ``work_dir`` and is skipped. Fault positions depend only on
(seed, channel, bit, mode), so any part can be rerun alone.

Output: results/f1_fp32_faults.csv, one row per fault plus one "clean" row per model.

Run from projects/05_bitflip_robustness:
    python -m src.run_fp32_sweep [--workers 4] [--seeds 0 1 2] [--channels P-1 ...]
    python -m src.run_fp32_sweep --bits 30 --n-weight 36 --n-bias 0 --n-dense 0 --name f1_fp32_bit30
"""

import argparse
import multiprocessing as mp
import os
import time
import zlib
from pathlib import Path

import numpy as np
import pandas as pd

from src import bitflip, checks, p1

PROJECT = Path(__file__).resolve().parent.parent
CHANNELS = ("P-1", "E-7", "D-1", "A-4", "G-3", "D-11", "A-6", "M-2", "M-5", "D-14", "F-8")
SEEDS = (0, 1, 2)
BITS = tuple(range(20, 32))
N_WEIGHT, N_BIAS, N_DENSE, DENSE_SHARE = 6, 2, 3, 0.10
N_PROBE, N_VAL, N_SAMPLES = 40, 200, 50


def planned_faults(state, seed, chan, bits, n_weight, n_bias, n_dense):
    """Yield (mode, kind, repeat, Fault). Every fault has its own seeded generator."""
    plan = [("single", "weight", n_weight), ("single", "bias", n_bias), ("dense10", "all", n_dense)]
    for bit in bits:
        for m, (mode, kind, n) in enumerate(plan):
            for rep in range(n):
                rng = np.random.default_rng([seed, zlib.crc32(chan.encode()), bit, m, rep])
                fault = (bitflip.sample_dense(state, DENSE_SHARE, bit, rng) if mode == "dense10"
                         else bitflip.sample_single(state, kind, bit, rng))
                yield mode, kind, rep, fault


def evenly_spaced(values, n):
    return values[np.unique(np.linspace(0, len(values) - 1, n).round().astype(int))]


def run_model(job):
    """All fp32 faults for one (seed, channel). Writes and returns its CSV path."""
    seed, chan, bits, n_weight, n_bias, n_dense, *dirs = job
    return evaluate(seed, chan, *dirs, faults=lambda state: planned_faults(
        state, seed, chan, bits, n_weight, n_bias, n_dense))


def evaluate(seed, chan, data_dir, weights_dir, work_dir, faults, codec=None):
    """Run ``faults`` on one trained model and write one CSV row per fault.

    ``faults(stored)`` yields (mode, kind, repeat, Fault). ``codec`` is a module
    with quantise/dequantise if the model is not stored as fp32; faults, checksum
    and range check then act on the stored integers, and the clean reference is
    the quantised model.
    """
    path = Path(work_dir) / f"seed{seed}_{chan}.csv"
    if path.exists():
        return path
    import torch
    torch.set_num_threads(1)
    from src.faulted_forecast import L_S, FaultRunner, to_numpy
    P1 = p1.load("data_loader", "dynamic_threshold", "evaluate", "intervals",
                 "mc_dropout", "lstm_forecaster")
    t0 = time.time()
    labels = P1["data_loader"].load_labels(Path(data_dir) / "labeled_anomalies.csv")
    rows = labels[labels["chan_id"] == chan]
    if len(rows) != 1:
        raise ValueError(f"{chan} has {len(rows)} label rows; this sweep expects exactly 1")
    seqs, craft = rows.iloc[0]["sequences"], rows.iloc[0]["spacecraft"]
    train, test = P1["data_loader"].load_channel(chan, data_dir)
    y = test[L_S:, 0].astype(np.float64)
    truth = P1["intervals"].label_mask(len(test), seqs, L_S)

    sd = torch.load(Path(weights_dir) / f"seed{seed}" / chan / "model.pt", weights_only=True)
    fp32 = to_numpy(sd)
    state, scales = codec.quantise(fp32) if codec else (fp32, None)

    def as_float(stored):
        return codec.dequantise(stored, scales) if codec else stored

    model = P1["lstm_forecaster"].Forecaster(test.shape[1])
    model.load_state_dict({k: torch.from_numpy(v) for k, v in as_float(state).items()})
    val = evenly_spaced(P1["mc_dropout"].validation_starts(len(train)), N_VAL)
    sigma_limit = P1["mc_dropout"].mc_forecast(model, train, val, N_SAMPLES, seed)["sigma"].max()

    probe = evenly_spaced(np.arange(len(y)), N_PROBE)
    runner = FaultRunner(as_float(state), test, probe, N_SAMPLES, seed)
    limits, crc = checks.weight_limits(state), checks.checksum(state)

    def detect(pred):
        flags = P1["dynamic_threshold"].dynamic_threshold(np.abs(pred - y), y, l_s=L_S)["flags"]
        padded = P1["evaluate"].pad_unscorable(flags, len(test), window=L_S)
        return flags, P1["evaluate"].event_counts(padded, seqs, n_test=len(test))

    pred0, sigma0 = runner(as_float(state))
    flags0, events0 = detect(pred0)
    fp32_events = detect(runner(fp32)[0])[1] if codec else None

    def row(mode, kind, rep, fault, hit, pred, sigma):
        loud = not np.isfinite(pred).all()
        flags, events = (None, dict.fromkeys(("tp", "fp", "fn"))) if loud else detect(pred)
        with np.errstate(all="ignore"):
            ratio = float(np.mean(sigma) / np.mean(sigma0))
        n_flips = sum(len(i) for i in fault.targets.values()) if fault else 0
        out = {"seed": seed, "chan_id": chan, "spacecraft": craft, "mode": mode, "kind": kind,
               "bit": fault.bit if fault else -1, "repeat": rep, "n_flips": n_flips,
               "tensor": "", "index": -1, "value_before": np.nan, "value_after": np.nan}
        if n_flips == 1:
            (name, (i,)), = fault.targets.items()
            out.update(tensor=name, index=int(i), value_before=state[name].flat[i],
                       value_after=hit[name].flat[i])
        out.update(
            outcome=checks.outcome(pred, pred0, events, events0),
            max_shift=np.nan if loud else np.abs(pred - pred0).max(),
            rms_shift=np.nan if loud else np.sqrt(np.mean((pred - pred0) ** 2)),
            **{k: events[k] for k in ("tp", "fp", "fn")},
            **{f"clean_{k}": events0[k] for k in ("tp", "fp", "fn")},
            greco_sdc=np.nan if loud else checks.greco_sdc(flags, flags0, truth),
            sigma_clean=sigma0.mean(), sigma_ratio=ratio, sigma_change=checks.sigma_change(ratio),
            checksum_alarm=checks.checksum(hit) != crc,
            weight_range_alarm=checks.weight_range_alarm(hit, limits),
            forecast_range_alarm=checks.forecast_range_alarm(pred),
            sigma_alarm=checks.sigma_alarm(sigma, sigma_limit))
        if codec:
            out.update({f"fp32_{k}": fp32_events[k] for k in ("tp", "fp", "fn")})
        return out

    out = [row("clean", "none", 0, None, state, pred0, sigma0)]
    for mode, kind, rep, fault in faults(state):
        hit = bitflip.apply_fault(state, fault)
        with np.errstate(all="ignore"):
            out.append(row(mode, kind, rep, fault, hit, *runner(as_float(hit), changed=list(fault.targets))))
    tmp = path.with_suffix(".tmp")
    pd.DataFrame(out).to_csv(tmp, index=False)
    os.replace(tmp, path)
    print(f"seed {seed} {chan}: {len(out) - 1} faults in {(time.time() - t0) / 60:.1f} min", flush=True)
    return path


def main(seeds=SEEDS, channels=CHANNELS, bits=BITS, n_weight=N_WEIGHT, n_bias=N_BIAS,
         n_dense=N_DENSE, data_dir=None, weights_dir=None, work_dir=None, results_dir=None,
         workers=4, name="f1_fp32_faults"):
    return run_jobs(run_model, [(s, c, bits, n_weight, n_bias, n_dense) for s in seeds for c in channels],
                    data_dir, weights_dir, work_dir, results_dir, workers, name)


def run_jobs(worker, jobs, data_dir, weights_dir, work_dir, results_dir, workers, name, int_columns=()):
    """Run ``worker`` on every job (folders appended) and join the CSVs into results/<name>.csv.

    ``int_columns`` are written as exact integers: the 7 significant digits used
    for floats would round stored int32 values above 10^7."""
    data_dir = Path(data_dir or p1.P1_ROOT / "data" / "raw")
    weights_dir = Path(weights_dir or p1.P1_ROOT / "data" / "processed" / "u2_mc")
    work_dir = Path(work_dir or PROJECT / "data" / "processed" / name)
    results_dir = Path(results_dir or PROJECT / "results")
    work_dir.mkdir(parents=True, exist_ok=True)
    results_dir.mkdir(parents=True, exist_ok=True)
    jobs = [(*j, data_dir, weights_dir, work_dir) for j in jobs]
    if workers > 1:
        with mp.get_context("spawn").Pool(workers) as pool:
            paths = pool.map(worker, jobs, chunksize=1)
    else:
        paths = [worker(j) for j in jobs]
    df = pd.concat([pd.read_csv(p) for p in paths], ignore_index=True)
    df = df.astype({c: "Int64" for c in int_columns})
    df.to_csv(results_dir / f"{name}.csv", index=False, float_format="%.7g")
    return df


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--seeds", type=int, nargs="+", default=list(SEEDS))
    ap.add_argument("--channels", nargs="+", default=list(CHANNELS))
    ap.add_argument("--bits", type=int, nargs="+", default=list(BITS))
    ap.add_argument("--n-weight", type=int, default=N_WEIGHT, help="single weight flips per bit")
    ap.add_argument("--n-bias", type=int, default=N_BIAS, help="single bias flips per bit")
    ap.add_argument("--n-dense", type=int, default=N_DENSE, help="10%% runs per bit")
    ap.add_argument("--name", default="f1_fp32_faults", help="results file and work folder name")
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    main(seeds=a.seeds, channels=a.channels, bits=tuple(a.bits), n_weight=a.n_weight,
         n_bias=a.n_bias, n_dense=a.n_dense, workers=a.workers, name=a.name)
