"""
P1 phase U5, step 1: does ESA-ADB fit free compute?

Trains no useful model and scores no detector. One mission at a time it
downloads the data, puts the lightweight channels on the authors' grid, saves
them in a small file each and deletes the raw data. Then it times the U2
forecaster on made-up inputs of the same shape and projects the GPU hours U5
would need. Rules fixed before any measurement:
docs/superpowers/plans/2026-12-23-telemetry-u5-fit-check.md

Writes, in <out>/results/:
  u5_fit_channels.csv     raw and gridded size of each channel
  u5_fit_events.csv       labelled segments and distinct events per split
  u5_fit_projection.csv   projected GPU hours per mission and training prefix
  u5_fit_info.json        machine, timings, peak memory, decisions
and in <out>/esa_grid/mission{1,2}/ one .npz per channel plus labels.csv, which
U5 reuses. A finished mission is skipped, so the run can be repeated.

Run:  python -m src.run_esa_fit --out DIR [--raw-dir DIR] [--device cuda|cpu]
"""

import argparse
import http.client
import json
import os
import platform
import resource
import shutil
import time
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

from src import config, esa_adb
from src import download_esa_adb as dl

# Fixed in the plan.
SEEDS = 3
MC_SAMPLES = 50
STRIDES = (1, 10)               # dropout on every test point, or 1 in 10
MAX_HOURS_PER_MISSION = 15.0
MAX_MEMORY_SHARE = 0.80
MIN_TEST_ANOMALIES = 20
INFER_BATCH = 4096


def total_ram_gb():
    return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1e9


def peak_memory_gb():
    """Peak resident memory of this process so far (Linux reports kilobytes)."""
    scale = 1 if platform.system() == "Darwin" else 1024
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * scale / 1e9


def download_resumable(url, dest, max_stalls=8, wait=15):
    """Download ``url`` to ``dest``, carrying on where a dropped connection stopped.

    Zenodo sends about 5 MB/s, so one mission takes over ten minutes and a dropped
    connection must not cost the whole file. Gives up after ``max_stalls`` attempts
    in a row that bring no new bytes. The MD5 is checked by the caller.
    """
    if dest.exists():
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    stalls, reported, t0 = 0, 0, time.time()
    while True:
        have = part.stat().st_size if part.exists() else 0
        start, total, problem = have, None, "connection closed early"
        req = urllib.request.Request(url, headers={"Range": f"bytes={have}-"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                # Zenodo sends no Content-Length, so the size comes from Content-Range.
                if r.status != 206:
                    raise dl.RangeNotSupported(f"{url}: server answered {r.status}, not 206")
                total = int(r.headers["Content-Range"].rsplit("/", 1)[1])
                with open(part, "ab" if have else "wb") as f:
                    while block := r.read(dl.CHUNK):
                        f.write(block)
                        have += len(block)
                        if have - reported >= 256 * dl.CHUNK:
                            reported = have
                            print(f"  {dest.name}: {have / 1e9:.2f} of {total / 1e9:.2f} GB, "
                                  f"{(time.time() - t0) / 60:.0f} min", flush=True)
        except (OSError, http.client.HTTPException) as e:
            problem = f"{type(e).__name__}: {e}"
        if total is not None and have == total:
            part.rename(dest)
            return
        stalls = 0 if have > start else stalls + 1
        if stalls >= max_stalls:
            raise RuntimeError(f"{dest.name}: download failed at {have / 1e9:.2f} GB ({problem})")
        print(f"  {dest.name}: {problem}; continuing from {have / 1e9:.2f} GB", flush=True)
        time.sleep(wait * (stalls + 1))            # longer waits if the server stays busy


def _fetch(mission, raw_dir):
    if not dl._marker(raw_dir, mission).exists():
        download_resumable(dl.url_for(mission), raw_dir / "zips" / dl.MISSIONS[mission]["file"])
    dl.fetch_mission(mission, raw_dir, lightweight=True, delete_zip=True)   # checks the MD5


def prepare_mission(mission, raw_dir, grid_dir, fetch=_fetch):
    """Download, grid and save one mission; returns its info dict. Skips if done."""
    done = grid_dir / "info.json"
    if done.exists():
        print(f"Mission{mission}: already prepared, skipping", flush=True)
        return json.loads(done.read_text())
    raw_dir.mkdir(parents=True, exist_ok=True)
    grid_dir.mkdir(parents=True, exist_ok=True)
    free0, t = shutil.disk_usage(raw_dir).free, time.time()
    fetch(mission, raw_dir)
    fetch_s, t = time.time() - t, time.time()
    mission_dir = raw_dir / f"ESA-Mission{mission}"
    labels = esa_adb.load_labels(mission_dir)
    channels = dl.LIGHTWEIGHT_CHANNELS[mission]
    rows = []
    for name in channels:
        c = esa_adb.load_channel(mission_dir, name, labels, mission)
        prefixes, n_test = esa_adb.split_rows(c["t0"], c["step_s"], len(c["value"]), mission)
        np.savez_compressed(grid_dir / f"{name}.npz", value=c["value"], label=c["label"],
                            t0=c["t0"], step_s=c["step_s"])
        rows.append({"mission": mission, "channel": name, "raw_rows": c["raw_rows"],
                     "raw_mb_in_memory": c["raw_bytes"] / 1e6, "grid_rows": len(c["value"]),
                     "first": str(pd.Timestamp(c["t0"])), "step_s": c["step_s"],
                     "distinct_values": len(np.unique(c["value"])),
                     "missing_values": int(np.isnan(c["value"]).sum()),
                     **{f"train_{m}m": n for m, n in prefixes.items()}, "test": n_test})
        print(f"  {name}: {c['raw_rows']:,} raw rows, {len(c['value']):,} on the grid", flush=True)
    labels[labels["Channel"].isin(channels)].to_csv(grid_dir / "labels.csv", index=False)
    info = {"mission": mission, "fetch_seconds": fetch_s, "grid_seconds": time.time() - t,
            "free_disk_gb_before": free0 / 1e9,
            "free_disk_gb_after_extract": shutil.disk_usage(raw_dir).free / 1e9,
            "peak_memory_gb": peak_memory_gb(), "ram_gb": total_ram_gb(),
            "channels": rows,
            "events": esa_adb.event_table(labels, channels, mission).to_dict("records")}
    done.write_text(json.dumps(info, indent=1))    # last: marks the mission as complete
    shutil.rmtree(mission_dir)
    dl._marker(raw_dir, mission).unlink(missing_ok=True)
    return info


def throughput(n_cols, device, train_steps=300, infer_batches=30, n=200_000):
    """Training steps per second (batch 64) and forecast windows per second."""
    import torch
    from torch import nn
    from src.lstm_forecaster import Forecaster
    from src.mc_dropout import enable_mc_dropout

    torch.manual_seed(0)
    series = torch.randn(n, n_cols, device=device)
    # Windows are cut on the device by index: stored one by one they would need
    # 250 times the memory of the series.
    lags = torch.arange(config.L_S, device=device)
    ahead = torch.arange(config.N_PREDICTIONS, device=device)
    model = Forecaster(n_cols).to(device)
    opt = torch.optim.Adam(model.parameters())

    def sync():
        if device == "cuda":
            torch.cuda.synchronize()

    def starts(b):
        return torch.randint(n - config.L_S - config.N_PREDICTIONS, (b,), device=device)

    def step():
        s = starts(config.LSTM_BATCH_SIZE)[:, None]
        opt.zero_grad()
        nn.functional.mse_loss(model(series[s + lags]), series[s + config.L_S + ahead, 0]).backward()
        opt.step()

    @torch.no_grad()
    def infer():
        model(series[starts(INFER_BATCH)[:, None] + lags])

    out = {}
    for name, fn, reps, unit in (("train_steps_per_s", step, train_steps, 1),
                                 ("windows_per_s", infer, infer_batches, INFER_BATCH)):
        if name == "windows_per_s":
            enable_mc_dropout(model)
        for _ in range(max(reps // 10, 1)):        # warm-up, not timed
            fn()
        sync()
        t = time.perf_counter()
        for _ in range(reps):
            fn()
        sync()
        out[name] = reps * unit / (time.perf_counter() - t)
    return out


def project(channels, rates):
    """Worst-case GPU hours per mission, training prefix and dropout stride."""
    rows = []
    for mission, g in channels.groupby("mission"):
        r = rates[int(mission)]
        for months in esa_adb.TRAIN_END[int(mission)]:
            n = (g[f"train_{months}m"] - config.L_S - config.N_PREDICTIONS).clip(lower=0).sum()
            val = config.VALIDATION_SPLIT * n
            test = (g["test"] - config.L_S).clip(lower=0).sum()
            train_s = config.EPOCHS * ((n - val) / config.LSTM_BATCH_SIZE / r["train_steps_per_s"]
                                       + val / r["windows_per_s"])
            for stride in STRIDES:
                forecast_s = (val * (1 + MC_SAMPLES) + test
                              + test / stride * MC_SAMPLES) / r["windows_per_s"]
                rows.append({"mission": int(mission), "train_months": months, "dropout_stride": stride,
                             "train_hours": SEEDS * train_s / 3600,
                             "forecast_hours": SEEDS * forecast_s / 3600,
                             "total_hours": SEEDS * (train_s + forecast_s) / 3600})
    return pd.DataFrame(rows)


def choose(projection, limit=MAX_HOURS_PER_MISSION):
    """Per mission: longest prefix within the limit, every point first, then 1 in 10."""
    picks = {}
    for mission, g in projection.groupby("mission"):
        ok = g[g["total_hours"] <= limit].sort_values(["dropout_stride", "train_months"],
                                                      ascending=[True, False])
        picks[int(mission)] = None if ok.empty else {
            "train_months": int(ok.iloc[0]["train_months"]),
            "dropout_stride": int(ok.iloc[0]["dropout_stride"]),
            "total_hours": float(ok.iloc[0]["total_hours"])}
    return picks


def decide(infos, events, picks):
    anomalies = events[(events["split"] == "test") & (events["category"] == "Anomaly")]
    return {
        "disk_fits": True,                         # reaching this line means both missions ran
        "memory_fits": all(i["peak_memory_gb"] < MAX_MEMORY_SHARE * i["ram_gb"] for i in infos),
        "compute_fits": all(p is not None for p in picks.values()),
        "option": picks,
        "enough_test_anomalies": {int(r.mission): bool(r.distinct_events >= MIN_TEST_ANOMALIES)
                                  for r in anomalies.itertuples()}}


def main(out, raw_dir, device=None, missions=(1, 2), fetch=_fetch, **timing):
    import torch
    device = device or ("cuda" if torch.cuda.is_available() else "cpu")
    out, raw_dir = Path(out), Path(raw_dir)
    results = out / "results"
    results.mkdir(parents=True, exist_ok=True)

    infos = [prepare_mission(m, raw_dir, out / "esa_grid" / f"mission{m}", fetch) for m in missions]
    channels = pd.DataFrame([r for i in infos for r in i["channels"]])
    events = pd.DataFrame([r for i in infos for r in i["events"]])
    print("Timing the forecaster ...", flush=True)
    rates = {m: throughput(len(dl.LIGHTWEIGHT_CHANNELS[m]), device, **timing) for m in missions}
    projection = project(channels, rates)
    decision = decide(infos, events, choose(projection))

    channels.to_csv(results / "u5_fit_channels.csv", index=False)
    events.to_csv(results / "u5_fit_events.csv", index=False)
    projection.to_csv(results / "u5_fit_projection.csv", index=False)
    info = {"device": torch.cuda.get_device_name(0) if device == "cuda" else device,
            "python": platform.python_version(), "torch": torch.__version__,
            "numpy": np.__version__, "pandas": pd.__version__, "cpus": os.cpu_count(),
            "rates": rates, "decision": decision,
            "missions": [{k: v for k, v in i.items() if k not in ("channels", "events")} for i in infos]}
    (results / "u5_fit_info.json").write_text(json.dumps(info, indent=1))

    print("\nChannels\n" + channels.round(1).to_string(index=False))
    print("\nLabelled events\n" + events.to_string(index=False))
    print("\nProjected GPU hours, 3 seeds, worst case\n" + projection.round(2).to_string(index=False))
    print("\n" + json.dumps({k: info[k] for k in ("device", "rates", "missions", "decision")}, indent=1))
    return info


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--out", required=True)
    ap.add_argument("--raw-dir", default=str(dl.ESA_RAW_DIR))
    ap.add_argument("--device", choices=("cuda", "cpu"))
    a = ap.parse_args()
    main(a.out, a.raw_dir, a.device)
