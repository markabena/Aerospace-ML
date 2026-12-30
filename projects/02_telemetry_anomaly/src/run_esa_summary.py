"""
P1 phase U5, step 3: do U2, U3 and U4 hold on ESA telemetry? CPU only, no torch.

Reads the forecasts of ``run_esa_forecast`` and answers the five questions of the plan,
whose rules were fixed before any model was trained:
docs/superpowers/plans/2026-12-30-telemetry-u5-esa-adb.md

Each channel and seed is worked out on its own and saved in <out>/summary_parts/, so a
stopped run carries on. Writes, in <out>/results/:
  u5_coverage.csv    covered points per channel, interval and level
  u5_events.csv      every event (floor 0.007) and every alarm (no floor), with its ranks
  u5_detection.csv   what each detector found, and its false alarms
  u5_training.csv    losses of every model, next to repeating the last value
  u5_answers.json    the five answers, for all events and for anomalies alone

Run:  python -m src.run_esa_summary --grid DIR --out DIR
"""

import argparse
import hashlib
import json
import multiprocessing
import os
import time
from pathlib import Path

import numpy as np
import pandas as pd

from src import baselines, config, conformal, esa_adb, esa_threshold, intervals
from src import esa_confidence as conf
from src import event_confidence as ec
from src.esa_windows import load_forecast, load_run_data, test_segments

LEVEL = 0.9
TOLERANCE = 0.05                     # U2's 5-point rule
MIN_UNITS = 20                       # distinct missed events, or weeks with a false alarm
GAUSSIAN = ("mc", "mc+noise", "noise")
CONFORMAL = ("cp", "cp-mc")
SIGNALS = ("dropout", "volatility", "error")
LIMITS = (3, 5)                      # fixed limits, in SD of the training data
SETS = {"all": (esa_adb.ANOMALY, esa_adb.RARE_EVENT), "anomalies": (esa_adb.ANOMALY,)}
BASELINE = -1                        # "seed" of the detectors that use no model


# --- One channel -----------------------------------------------------------

def coverage(val, test, y_val, y, normal, event, week, n_weeks):
    """Rows (one per interval and level) and weekly counts at 90%, for one channel."""
    mu_v, mu, floor = val["mu"], test["mu"], intervals.SIGMA_FLOOR
    noise = intervals.noise_sigma(y_val, mu_v)
    spread = np.maximum(test["sigma"], floor)
    one = np.ones(len(y))
    # Each interval is "score <= q": (score, scale, calibration scores or None for a z-value).
    table = {"mc": (np.abs(y - mu) / spread, spread, None)}
    total = np.maximum(intervals.total_sigma(test["sigma"], noise), floor)
    table["mc+noise"] = (np.abs(y - mu) / total, total, None)
    table["noise"] = (np.abs(y - mu) / max(noise, floor), one * max(noise, floor), None)
    table["cp"] = (np.abs(y - test["det"]), one, np.abs(y_val - val["det"]))
    table["cp-mc"] = (table["mc"][0], spread, np.abs(y_val - mu_v) / np.maximum(val["sigma"], floor))
    rows, weekly = [], {"n": np.bincount(week[normal], minlength=n_weeks).tolist()}
    for name, (score, scale, cal) in table.items():
        cal = None if cal is None else np.sort(cal)
        for level in intervals.CALIBRATION_LEVELS:
            q = intervals.z_for_level(level) if cal is None else conformal.conformal_quantile(cal, level)
            inside = score <= q
            rows.append({"sigma": name, "level": level,
                         "k_normal": int(inside[normal].sum()), "n_normal": int(normal.sum()),
                         "k_event": int(inside[event].sum()), "n_event": int(event.sum()),
                         "width_normal": float(2 * q * scale[normal].mean())})
            if level == LEVEL:
                weekly[name] = np.bincount(week[normal & inside], minlength=n_weeks).tolist()
    return rows, weekly


def detection(name, flags, segments):
    """What one detector found on one channel: event IDs and the number of false alarms."""
    _, kind, hit = conf.match(flags, segments)
    real = segments["category"] != esa_adb.GAP
    return {"detector": name, "false_alarms": int((kind == 0).sum()),
            "true_alarms": {str(c): int((kind == c).sum()) for c in SETS["all"]},
            "labelled": {str(r.ID): int(r.category) for r in segments[real].itertuples()},
            "found": sorted(set(segments["ID"][real & hit].astype(str)))}


def missed_and_detected(ranker, flags, segments, week):
    """One row per event on this channel: found or not, ranked on its longest segment."""
    _, _, hit = conf.match(flags, segments)
    seg = segments.assign(hit=hit, length=segments["end"] - segments["start"] + 1)
    rows = []
    for name, g in seg[seg["category"] != esa_adb.GAP].groupby("ID", sort=True):
        s = g.loc[g["length"].idxmax()]
        rows.append(_row(ranker, (s["start"], s["end"]), "detected" if g["hit"].any() else "missed",
                         str(name), s["category"], week))
    return rows


def alarms(ranker, flags, segments, week):
    """One row per alarm: true if it touches an event, false if it touches no label."""
    runs, kind, _ = conf.match(flags, segments)
    return [_row(ranker, r, "true alarm" if k else "false alarm", None, k, week)
            for r, k in zip(runs, kind) if k != esa_adb.GAP]


def _row(ranker, pair, kind, name, category, week):
    ranks, n = ranker.rank(pair)
    return {"kind": kind, "ID": name, "category": int(category), "start": int(pair[0]), "end": int(pair[1]),
            "week": int(week[pair[0]]), "n_windows": n, **{f"rank_{k}": v for k, v in ranks.items()}}


def channel_job(d, seed, c, run_dir):
    """Everything about one channel (index ``c``) and one seed, as plain numbers."""
    first, z = len(d["z"]) - d["n_test"], d["z"][:, c].astype(np.float64)
    y, segments = z[first:], d["segments"][c]
    if seed == BASELINE:
        score = conf.in_blocks(baselines.rolling_zscore, z[first - config.ZSCORE_WINDOW:], config.ZSCORE_WINDOW)
        out = [detection(f"rolling z-score, {k}", esa_threshold.flags(score, y, f), segments)
               for k, f in esa_threshold.FLOORS.items()]
        return {"detection": out + [detection(f"fixed limit, {k} SD", np.abs(y) > k, segments) for k in LIMITS]}

    labelled = d["label"][first:, c] != esa_adb.NOMINAL
    event = np.zeros(len(y), dtype=bool)
    for r in segments.itertuples():
        labelled[r.start:r.end + 1] = True
        if r.category != esa_adb.GAP:
            event[r.start:r.end + 1] = True
    normal = ~labelled
    test = {k: v.astype(np.float64) for k, v in load_forecast(run_dir, "test", c).items()}
    val = {k: v.astype(np.float64) for k, v in load_forecast(run_dir, "val", c).items()}
    rows, weekly = coverage(val, test, z[d["val"] + config.L_S], y, normal, event, d["week"], d["n_weeks"])

    error = np.abs(y - test["det"])
    signals = {"dropout": test["sigma"], "error": error,
               "volatility": conf.in_blocks(ec.volatility, z[first - ec.VOLATILITY_WINDOW:], ec.VOLATILITY_WINDOW)}
    flags = {k: esa_threshold.flags(error, y, f) for k, f in esa_threshold.FLOORS.items()}
    events = missed_and_detected(conf.Ranker(signals, normal & ~flags["pruned"]), flags["pruned"],
                                 segments, d["week"])
    events += alarms(conf.Ranker(signals, normal & ~flags["no floor"]), flags["no floor"],
                     segments, d["week"])
    return {"coverage": rows, "weekly": weekly, "events": events,
            "detection": [detection(f"telemanom, {k}", f, segments) for k, f in flags.items()]}


# --- Answers ---------------------------------------------------------------

def _estimate(values, per_seed):
    ok = values[1:][np.isfinite(values[1:])]
    lo, hi = np.percentile(ok, [2.5, 97.5]) if len(ok) else (np.nan, np.nan)
    return {"mean": float(values[0]), "ci": [float(lo), float(hi)], "per_seed": per_seed}


def _weights(n_weeks, n_boot):
    return np.vstack([np.ones(n_weeks), conf.draw_weeks(n_weeks, n_boot)])    # row 0: the data itself


def coverage_answers(cov, weekly, weights):
    """Questions 1 and 2 for one mission."""
    at = cov[cov["level"] == LEVEL]
    pooled = {}
    for name in GAUSSIAN + CONFORMAL:
        by_seed = at[at["sigma"] == name].groupby("seed")[["k_normal", "n_normal"]].sum()
        k = [np.sum([w[name] for w in weekly[s]], axis=0) for s in sorted(weekly)]
        n = [np.sum([w["n"] for w in weekly[s]], axis=0) for s in sorted(weekly)]
        pooled[name] = _estimate(conf.ratio(k, n, weights),
                                 (by_seed["k_normal"] / by_seed["n_normal"]).tolist())
    per = at.groupby(["sigma", "channel"])[["k_normal", "n_normal"]].sum()
    gap = (per["k_normal"] / per["n_normal"] - LEVEL).abs().round(9)
    within = {s: int((gap[s] <= TOLERANCE).sum()) for s in GAUSSIAN + CONFORMAL}
    q1 = {"channels": int(at["channel"].nunique()), "channels_within_5_points": {s: within[s] for s in GAUSSIAN},
          "pooled_coverage_90": {s: pooled[s] for s in GAUSSIAN},
          "holds": within["mc+noise"] <= within["noise"]}
    q2 = {s: {"pooled_coverage_90": pooled[s], "channels_within_5_points": within[s],
              "holds": all(round(abs(v - LEVEL), 9) > TOLERANCE for v in pooled[s]["per_seed"])}
          for s in CONFORMAL}
    return q1, q2


def confidence_answers(events, seeds, n_weeks, model_ok, n_boot):
    """Questions 3 to 5 for one mission and one set of events."""
    weights = _weights(n_weeks, n_boot)
    ok = events.dropna(subset=["rank_dropout"])
    missed = ok[ok["kind"] == "missed"]
    q3 = {"distinct_missed_events": int(min(missed.loc[missed["seed"] == s, "ID"].nunique() for s in seeds)),
          "missed_event_channel_pairs_per_seed": [int((missed["seed"] == s).sum()) for s in seeds],
          "too_few_ordinary_windows": int((events["kind"].eq("missed") & events["rank_dropout"].isna()).sum())}
    if len(missed) == 0:
        q3["verdict"] = "no missed events"
    else:
        for name in SIGNALS:
            q3[name] = _estimate(conf.weekly_mean(missed, f"rank_{name}", weights),
                                 missed.groupby("seed")[f"rank_{name}"].mean().tolist())
        q3["confidence_drops"] = q3["dropout"]["ci"][0] > 0.5
        beats = [a > b for a, b in zip(q3["dropout"]["per_seed"], q3["volatility"]["per_seed"])]
        q3["useful"] = q3["confidence_drops"] and len(beats) == len(seeds) and all(beats)
        q3["verdict"] = "verdict" if model_ok and q3["distinct_missed_events"] >= MIN_UNITS else "descriptive"

    false, true = ok[ok["kind"] == "false alarm"], ok[ok["kind"] == "true alarm"]
    q4 = {"weeks_with_a_false_alarm": int(min(false.loc[false["seed"] == s, "week"].nunique() for s in seeds)),
          "false_alarms_per_seed": [int((false["seed"] == s).sum()) for s in seeds],
          "true_alarms_per_seed": [int((true["seed"] == s).sum()) for s in seeds]}
    if len(false) == 0 or len(true) == 0:
        q4["verdict"] = "no false alarms" if len(false) == 0 else "no true alarms"
        return q3, q4
    one = np.ones((1, n_weeks))
    area, per_seed = {}, {}
    for name in SIGNALS:
        area[name] = conf.weekly_auroc(false, true, f"rank_{name}", weights)
        per_seed[name] = [float(conf.weekly_auroc(false[false["seed"] == s], true[true["seed"] == s],
                                                  f"rank_{name}", one)[0]) for s in seeds]
        q4[name] = _estimate(area[name], per_seed[name])
    q4["reversed_volatility"] = _estimate(1 - area["volatility"], [1 - v for v in per_seed["volatility"]])
    q4["dropout_minus_reversed_volatility"] = _estimate(
        area["dropout"] + area["volatility"] - 1,
        [a + b - 1 for a, b in zip(per_seed["dropout"], per_seed["volatility"])])
    lo, hi = q4["dropout_minus_reversed_volatility"]["ci"]
    q4["dropout_tells_false_alarms"] = q4["dropout"]["ci"][0] > 0.5
    q4["reversed_volatility_tells_false_alarms"] = q4["reversed_volatility"]["ci"][0] > 0.5
    q4["dropout_adds_nothing_shown"] = q4["reversed_volatility_tells_false_alarms"] and lo <= 0 <= hi
    q4["verdict"] = "verdict" if model_ok and q4["weeks_with_a_false_alarm"] >= MIN_UNITS else "descriptive"
    return q3, q4


def detection_table(parts, mission):
    """One row per detector, seed and event set. An event counts once over all channels."""
    rows = []
    for (seed, name), g in pd.DataFrame(parts).groupby(["seed", "detector"], sort=True):
        for which, cats in SETS.items():
            pairs = [(k, c in cats, k in set(r["found"])) for r in g.to_dict("records")
                     for k, c in r["labelled"].items()]
            pairs = [(k, f) for k, keep, f in pairs if keep]
            rows.append({"mission": mission, "events": which, "detector": name,
                         "seed": seed if seed != BASELINE else "none",
                         "events_total": len({k for k, _ in pairs}), "events_found": len({k for k, f in pairs if f}),
                         "event_channel_pairs": len(pairs), "pairs_found": sum(f for _, f in pairs),
                         "false_alarms": int(g["false_alarms"].sum()), "true_alarms": sum(t[str(c)] for t in g["true_alarms"] for c in cats)})
    return pd.DataFrame(rows)


# --- Running it ------------------------------------------------------------

_DATA = {}                           # inherited by the worker processes, so nothing is copied


def _work(job):
    mission, seed, c, run_dir, path = job
    t = time.time()
    with np.errstate(all="ignore"):
        part = channel_job(_DATA[mission], seed, c, run_dir)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(part))
    os.replace(tmp, path)
    what = "baselines" if seed == BASELINE else f"seed {seed}"
    return f"  Mission{mission}, {_DATA[mission]['channels'][c]}, {what}: {time.time() - t:.0f} s"


def _code_version():
    """Changes when the scoring code does, so results of older code are never reused."""
    here = Path(__file__).parent
    names = ("run_esa_summary", "esa_confidence", "esa_threshold", "esa_windows")
    return hashlib.sha256(b"".join((here / f"{n}.py").read_bytes() for n in names)).hexdigest()[:10]


def load_for_scoring(grid, mission, months):
    d = load_run_data(grid, mission, months)
    labels = pd.read_csv(Path(grid) / f"mission{mission}" / "labels.csv")
    shape = {"value": d["z"], "n_test": d["n_test"], "t0": d["t0"], "step_s": d["step_s"]}
    d["segments"] = [test_segments(labels, c, shape) for c in d["channels"]]
    first = len(d["z"]) - d["n_test"]
    week = conf.week_of(d["t0"] + (first + np.arange(d["n_test"])) * d["step_s"] * 10**9)
    d["week"], d["n_weeks"] = week - week[0], int(week[-1] - week[0]) + 1
    return d


def main(grid, out, forecasts=None, workers=None, n_boot=conf.N_BOOT):
    out = Path(out)
    forecasts = Path(forecasts or out)
    results, parts = out / "results", out / "summary_parts" / _code_version()
    results.mkdir(parents=True, exist_ok=True)
    parts.mkdir(parents=True, exist_ok=True)
    months = {int(m): k for m, k in json.loads((forecasts / "months.json").read_text())["months"].items()}
    infos, jobs, paths = {}, [], {}
    for m, k in months.items():
        _DATA[m] = load_for_scoring(grid, m, k)
        runs = sorted((forecasts / f"mission{m}_{k}m").glob("seed*/info.json"))
        infos[m] = [json.loads(p.read_text()) for p in runs]
        for seed, folder in [(i["seed"], p.parent) for i, p in zip(infos[m], runs)] + [(BASELINE, None)]:
            for c, name in enumerate(_DATA[m]["channels"]):
                path = parts / f"m{m}_seed{seed}_{name}.json"
                paths[m, seed, c] = path
                if not path.exists():
                    jobs.append((m, seed, c, folder, path))
    print(f"{len(jobs)} of {len(paths)} channel runs to score", flush=True)
    if workers == 1:
        for j in jobs:
            print(_work(j), flush=True)
    elif jobs:
        with multiprocessing.get_context("fork").Pool(workers or os.cpu_count()) as pool:
            for line in pool.imap_unordered(_work, jobs):
                print(line, flush=True)

    cov_all, ev_all, det_all, answers = [], [], [], {}
    for m in months:
        d, cov, ev, det, weekly = _DATA[m], [], [], [], {}
        for (mission, seed, c), path in paths.items():
            if mission != m:
                continue
            part, ids = json.loads(path.read_text()), {"mission": m, "seed": seed, "channel": d["channels"][c]}
            det += [{**ids, **r} for r in part["detection"]]
            if seed != BASELINE:
                cov += [{**ids, **r} for r in part["coverage"]]
                ev += [{**ids, **r} for r in part["events"]]
                weekly.setdefault(seed, []).append(part["weekly"])
        cov, ev = pd.DataFrame(cov), pd.DataFrame(ev)
        table = detection_table(det, m)
        model_ok = all(i["best_val_loss"] < i["repeat_last_loss"] for i in infos[m])
        q1, q2 = coverage_answers(cov, weekly, _weights(d["n_weeks"], n_boot))
        a = {"seeds": [i["seed"] for i in infos[m]], "test_weeks": d["n_weeks"],
             "forecaster_beats_repeating_last_value": model_ok,
             "q1_dropout_intervals": q1, "q2_conformal": q2, "q3_missed_events": {}, "q4_false_alarms": {}}
        for which, cats in SETS.items():
            keep = ev[ev["category"].isin(cats) | (ev["kind"] == "false alarm")]
            a["q3_missed_events"][which], a["q4_false_alarms"][which] = confidence_answers(
                keep, a["seeds"], d["n_weeks"], model_ok, n_boot)
        answers[f"mission{m}"] = a
        cov_all.append(cov)
        ev_all.append(ev)
        det_all.append(table)
    pd.concat(cov_all).to_csv(results / "u5_coverage.csv", index=False)
    pd.concat(ev_all).to_csv(results / "u5_events.csv", index=False)
    pd.concat(det_all).to_csv(results / "u5_detection.csv", index=False)
    pd.DataFrame([{k: i.get(k) for k in ("mission", "months", "seed", "epochs_run", "best_val_loss",
                                         "repeat_last_loss", "n_train", "n_val", "n_test", "device", "commit")}
                  for m in months for i in infos[m]]).to_csv(results / "u5_training.csv", index=False)
    answers = json.loads(json.dumps(answers, default=float))
    (results / "u5_answers.json").write_text(json.dumps(answers, indent=1))
    print(pd.concat(det_all).to_string(index=False))
    print(json.dumps(answers, indent=1))
    return answers


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--grid", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--forecasts", help="where the forecasts are, if not in --out (a faster disk)")
    ap.add_argument("--workers", type=int)
    a = ap.parse_args()
    main(a.grid, a.out, a.forecasts, a.workers)
