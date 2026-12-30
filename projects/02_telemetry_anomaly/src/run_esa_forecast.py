"""
P1 phase U5, step 2: train one forecaster per ESA mission and save its forecasts.

For each mission and seed: train T3's network on every lightweight channel at once
(10 outputs per channel), then forecast every validation window and every test point
50 times with dropout on and once with it off. No detector is scored here.
Rules fixed before any model was trained:
docs/superpowers/plans/2026-12-30-telemetry-u5-esa-adb.md

Colab sessions end without warning, so each epoch and each block of forecasts is
saved as soon as it is done, and running the same command again carries on. Every
epoch and block has its own random seed, so a resumed run gives the same numbers.

Writes, in <out>/mission{m}_{months}m/seed{s}/:
  checkpoint.pt            the last epoch (training can continue from it)
  model.pt                 best weights
  info.json                losses, timings, scaling (written when training ends)
  val_000.npy, test_000.npy ...   float32 (points, channels, [mu, sigma, det]),
                           in standardised units
and <out>/months.json, the training period chosen after the first epoch.

Run:  python -m src.run_esa_forecast --grid DIR --out DIR
"""

import argparse
import copy
import json
import os
import subprocess
import time
from pathlib import Path

import numpy as np
import torch
from torch import nn

from src import config
from src.esa_windows import load_forecast, load_run_data  # noqa: F401 (load_forecast re-exported)
from src.lstm_forecaster import Forecaster
from src.mc_dropout import N_SAMPLES, enable_mc_dropout
from src.training import seed_everything

# Fixed in the U5 plan.
SEEDS = (0, 1, 2)
MONTHS = {1: 42, 2: 21}
FALLBACK_MONTHS = {1: 21, 2: 21}
MAX_HOURS = 30.0

FORECAST_BATCH = 4096
CHUNK = 200_000            # windows per saved block, a few minutes on a T4


class Batches:
    """Windows cut from the series by index, on the series' own device."""

    def __init__(self, series, l_s=config.L_S, n_pred=config.N_PREDICTIONS):
        self.series = series
        self.lags = torch.arange(l_s, device=series.device)
        self.ahead = l_s + torch.arange(n_pred, device=series.device)

    def inputs(self, starts):
        """(B, l_s, C)."""
        return self.series[starts[:, None] + self.lags]

    def targets(self, starts):
        """(B, C * n_pred): the next n_pred values of channel 0, then of channel 1, ..."""
        return self.series[starts[:, None] + self.ahead].transpose(1, 2).flatten(1)

    def index(self, starts):
        return torch.as_tensor(np.asarray(starts, dtype=np.int64), device=self.series.device)


def _save(obj, path, save):
    """Write beside the target, then rename: a lost session never leaves half a file."""
    tmp = path.with_name(path.name + ".tmp")
    with open(tmp, "wb") as f:
        save(obj, f)
    os.replace(tmp, path)


def _save_json(obj, path):
    _save(obj, path, lambda o, f: f.write(json.dumps(o, indent=1).encode()))


@torch.no_grad()
def mean_loss(predict, batches, starts, batch=FORECAST_BATCH):
    idx, total, n = batches.index(starts), 0.0, 0
    for part in idx.split(batch):
        y = batches.targets(part)
        total += nn.functional.mse_loss(predict(part), y, reduction="sum").item()
        n += y.numel()
    return total / n


def repeat_last_loss(batches, starts):
    """Loss of forecasting that nothing changes: the stop rule's trivial model."""
    last, k = batches.lags[-1], len(batches.ahead)
    return mean_loss(lambda s: batches.series[s + last].repeat_interleave(k, dim=1), batches, starts)


def _train_epoch(model, opt, batches, train_idx, seed, epoch):
    seed_everything(1000 * seed + epoch)           # dropout masks
    gen = torch.Generator().manual_seed(1000 * seed + epoch)
    order = train_idx[torch.randperm(len(train_idx), generator=gen).to(train_idx.device)]
    model.train()
    for s in order.split(config.LSTM_BATCH_SIZE):
        opt.zero_grad()
        nn.functional.mse_loss(model(batches.inputs(s)), batches.targets(s)).backward()
        opt.step()


def train(data, seed, run_dir, batches, epochs, after_epoch=None):
    """T3's training (Adam, batch 64, patience 10, best weights kept), resumable."""
    ckpt = run_dir / "checkpoint.pt"
    device = batches.series.device
    seed_everything(seed)
    n_cols = data["z"].shape[1]
    model = Forecaster(n_cols, config.N_PREDICTIONS * n_cols).to(device)
    opt = torch.optim.Adam(model.parameters())
    state = {"best": float("inf"), "wait": 0, "best_model": None, "history": []}
    if ckpt.exists():
        saved = torch.load(ckpt, map_location=device, weights_only=True)
        model.load_state_dict(saved["model"])
        opt.load_state_dict(saved["opt"])
        state = saved["state"]
        print(f"    continuing after epoch {len(state['history'])}", flush=True)
    train_idx = batches.index(data["train"])
    while len(state["history"]) < epochs and state["wait"] < config.PATIENCE:
        epoch, t = len(state["history"]), time.time()
        _train_epoch(model, opt, batches, train_idx, seed, epoch)
        train_s, t = time.time() - t, time.time()
        model.eval()
        val = mean_loss(lambda s: model(batches.inputs(s)), batches, data["val"])
        if val < state["best"] - config.MIN_DELTA:
            state["best"], state["wait"] = val, 0
            state["best_model"] = copy.deepcopy(model.state_dict())
        else:
            state["wait"] += 1
            if state["best_model"] is None:        # NaN from the start: keep something
                state["best_model"] = copy.deepcopy(model.state_dict())
        state["history"].append({"val_loss": val, "train_seconds": train_s,
                                 "val_seconds": time.time() - t})
        _save({"model": model.state_dict(), "opt": opt.state_dict(), "state": state}, ckpt, torch.save)
        print(f"    epoch {epoch + 1}: validation loss {val:.5f} (best {state['best']:.5f}), "
              f"{(train_s + time.time() - t) / 60:.1f} min", flush=True)
        if after_epoch:
            after_epoch(epoch + 1)
    model.load_state_dict(state["best_model"])
    return model.eval(), state


@torch.no_grad()
def forecast_chunk(model, batches, starts, n_samples, seed, batch=FORECAST_BATCH):
    """float32 (len(starts), channels, 3): 1-step mu, sigma (ddof 1) and det.

    The same passes as ``mc_forecast``. The first LSTM comes before any dropout, so
    its output is the same in every pass and is computed once.
    """
    torch.manual_seed(seed)
    step = len(batches.ahead)
    out = []
    for s in batches.index(starts).split(batch):
        model.eval()
        h, _ = model.lstm1(batches.inputs(s))

        def rest():
            g, _ = model.lstm2(model.drop(h))
            return model.out(model.drop(g[:, -1]))[:, ::step]

        det = rest()
        enable_mc_dropout(model)
        passes = torch.stack([rest() for _ in range(n_samples)])
        out.append(torch.stack([passes.mean(0), passes.std(0, unbiased=True), det], dim=2).cpu())
    model.eval()
    return torch.cat(out).numpy().astype(np.float32)


def forecast(model, batches, starts, split, run_dir, seed, n_samples, chunk, after_chunk=None):
    n_parts = -(-len(starts) // chunk)
    for i in range(n_parts):
        path = run_dir / f"{split}_{i:03d}.npy"
        if path.exists():
            continue
        t = time.time()
        part = forecast_chunk(model, batches, starts[i * chunk:(i + 1) * chunk], n_samples,
                              seed=10_000 * seed + 2 * i + (split == "test"))
        _save(part, path, lambda a, f: np.save(f, a))
        print(f"    {split} {i + 1} of {n_parts}, {(time.time() - t) / 60:.1f} min", flush=True)
        if after_chunk:
            after_chunk(i + 1)


def _commit():
    r = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True,
                       cwd=config.PROJECT_ROOT)
    return r.stdout.strip() or "unknown"


def run_one(data, seed, run_dir, device, epochs=config.EPOCHS, n_samples=N_SAMPLES, chunk=CHUNK,
            after_epoch=None, after_chunk=None):
    """Train and forecast one mission with one seed; carries on where it stopped."""
    run_dir = Path(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    batches = Batches(torch.as_tensor(data["z"], device=device))
    info_path = run_dir / "info.json"
    if info_path.exists():
        n_cols = data["z"].shape[1]
        model = Forecaster(n_cols, config.N_PREDICTIONS * n_cols).to(device)
        model.load_state_dict(torch.load(run_dir / "model.pt", map_location=device, weights_only=True))
    else:
        model, state = train(data, seed, run_dir, batches, epochs, after_epoch)
        _save(model.state_dict(), run_dir / "model.pt", torch.save)
        _save_json({"mission": data["mission"], "months": data["months"], "seed": seed,
                    "channels": data["channels"], "commit": _commit(),
                    "device": torch.cuda.get_device_name() if device == "cuda" else device,
                    "torch": torch.__version__, "n_samples": n_samples, "chunk": chunk,
                    "mean": data["mean"].tolist(), "sd": data["sd"].tolist(),
                    "epochs_run": len(state["history"]), "best_val_loss": state["best"],
                    "repeat_last_loss": repeat_last_loss(batches, data["val"]),
                    "history": state["history"],
                    **{f"n_{k}": len(data[k]) for k in ("train", "val", "test")}}, info_path)
    info = json.loads(info_path.read_text())
    if (info["chunk"], info["n_samples"]) != (chunk, n_samples):
        raise ValueError(f"{run_dir} was started with other settings: {info['chunk']}, {info['n_samples']}")
    for split in ("val", "test"):
        forecast(model, batches, data[split], split, run_dir, seed, n_samples, chunk, after_chunk)


def projected_hours(work, months, rates):
    """Worst case (all epochs, all seeds). work[mission][months] = (train, val, test) windows."""
    total = 0.0
    for mission, m in months.items():
        tr, va, te = work[mission][m]
        total += config.EPOCHS * (tr / config.LSTM_BATCH_SIZE / rates["steps_per_s"]
                                  + va / rates["val_windows_per_s"])
        total += (va + te) / rates["mc_windows_per_s"]
    return len(SEEDS) * total / 3600


def choose_months(work, rates, limit=MAX_HOURS, months=MONTHS, fallback=FALLBACK_MONTHS):
    """The plan's stop rule: Mission1 drops to 21 months if the total would pass the limit."""
    return dict(months if projected_hours(work, months, rates) <= limit else fallback)


def measure_rates(data, seed, run_dir, device, epochs, n_samples):
    """Speeds from the first epoch of the first run, plus a short timed forecast."""
    class Done(Exception):
        pass

    def stop(_):
        raise Done

    run_dir.mkdir(parents=True, exist_ok=True)
    batches = Batches(torch.as_tensor(data["z"], device=device))
    if not (run_dir / "checkpoint.pt").exists():
        try:
            train(data, seed, run_dir, batches, epochs, stop)
        except Done:
            pass
    first = torch.load(run_dir / "checkpoint.pt", map_location="cpu", weights_only=True)["state"]["history"][0]
    n_cols = data["z"].shape[1]
    model = Forecaster(n_cols, config.N_PREDICTIONS * n_cols).to(device)
    some = data["test"][:4 * FORECAST_BATCH]
    forecast_chunk(model, batches, some[:FORECAST_BATCH], n_samples, 0)       # warm-up
    t = time.time()
    forecast_chunk(model, batches, some, n_samples, 0)
    return {"steps_per_s": len(data["train"]) / config.LSTM_BATCH_SIZE / first["train_seconds"],
            "val_windows_per_s": len(data["val"]) / first["val_seconds"],
            "mc_windows_per_s": len(some) / (time.time() - t)}


def main(grid, out, device=None, seeds=SEEDS, months=MONTHS, fallback=FALLBACK_MONTHS,
         epochs=config.EPOCHS, n_samples=N_SAMPLES, chunk=CHUNK):
    device = device or ("cuda" if torch.cuda.is_available() else "cpu")
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)

    def folder(m, k):
        return out / f"mission{m}_{k}m"

    data = {m: load_run_data(grid, m, k) for m, k in months.items()}
    chosen = out / "months.json"
    if not chosen.exists():
        first = min(months)
        print(f"First epoch of Mission{first}, to project the total time ...", flush=True)
        rates = measure_rates(data[first], seeds[0], folder(first, months[first]) / f"seed{seeds[0]}",
                              device, epochs, n_samples)
        work = {m: {k: tuple(len(d[s]) for s in ("train", "val", "test")) for k, d in
                    ((months[m], data[m]), (fallback[m], data[m] if fallback[m] == months[m]
                                            else load_run_data(grid, m, fallback[m])))} for m in months}
        pick = choose_months(work, rates, MAX_HOURS, months, fallback)
        _save_json({"months": pick, "rates": rates, "projected_hours": projected_hours(work, months, rates),
                    "limit_hours": MAX_HOURS}, chosen)
    plan = json.loads(chosen.read_text())
    print(f"Projected worst case: {plan['projected_hours']:.1f} GPU hours in all "
          f"(limit {plan['limit_hours']:.0f}). Training months: {plan['months']}", flush=True)
    for m, k in plan["months"].items():
        if data[int(m)]["months"] != k:
            data[int(m)] = load_run_data(grid, int(m), k)
    for seed in seeds:
        for m, k in ((int(m), k) for m, k in plan["months"].items()):
            print(f"Mission{m}, seed {seed}", flush=True)
            run_one(data[m], seed, folder(m, k) / f"seed{seed}", device, epochs, n_samples, chunk)
    print("ALL FORECASTS DONE", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--grid", required=True, help="folder with mission1/ and mission2/ from run_esa_fit")
    ap.add_argument("--out", required=True)
    ap.add_argument("--device")
    a = ap.parse_args()
    main(a.grid, a.out, a.device)
