"""Checks for src/summarise_fp32.py. Run from the project folder: python tests/test_summarise_fp32.py"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import summarise_fp32 as sm  # noqa: E402


def rows():
    base = {"chan_id": "A", "mode": "single", "kind": "weight", "bit": 30, "clean_fp": 0, "clean_fn": 0,
            "fp": 0, "fn": 0, "greco_sdc": 0.0, "sigma_change": "flat", "checksum_alarm": True,
            "weight_range_alarm": False, "forecast_range_alarm": False, "sigma_alarm": False}
    out = []
    for seed in (0, 1):
        # Seed 0: 2 of 4 change detection; seed 1: 1 of 4. One fault each is loud.
        kinds = ["detection_changed"] * (2 - seed) + ["loud"] + ["negligible"] * (1 + seed)
        for i, o in enumerate(kinds):
            r = {**base, "seed": seed, "outcome": o}
            if o == "detection_changed":
                r.update(fn=1 if i == 0 else 0, sigma_change="rises" if i == 0 else "falls",
                         weight_range_alarm=i == 0)
            if o == "loud":
                r.update(greco_sdc=float("nan"), fp=float("nan"), fn=float("nan"))
            out.append(r)
        out.append({**base, "seed": seed, "outcome": "negligible", "mode": "clean", "kind": "none",
                    "bit": -1, "checksum_alarm": False, "sigma_alarm": seed == 0})
    return pd.DataFrame(out)


def test_bit_curve_is_mean_and_sd_of_per_seed_rates():
    t = sm.bit_curve(rows()).iloc[0]
    assert t["n"] == 8
    assert t["detection_changed_mean"] == 0.375                     # (0.5 + 0.25) / 2
    assert abs(t["detection_changed_sd"] - 0.17677669) < 1e-6
    assert t["loud_mean"] == 0.25 and t["worse_mean"] == 0.25       # one missed event per seed


def test_uncertainty_is_conditional_on_the_outcome():
    t = sm.uncertainty(rows()).set_index(["mode", "outcome", "sigma_change"])
    r = t.loc[("single", "detection_changed", "rises")]
    assert r["n"] == 3 and r["count"] == 2
    assert r["share_mean"] == 0.75                                  # seed 0: 1 of 2; seed 1: 1 of 1


def test_checks_report_catches_and_false_alarms():
    t = sm.check_rates(rows()).set_index(["check", "mode", "group"])
    assert t.loc[("weight_range", "single", "detection_changed"), "caught"] == 2
    assert t.loc[("weight_range", "single", "detection_changed"), "n"] == 3
    assert t.loc[("sigma_alarm", "clean", "false_alarm"), "caught"] == 1
    assert t.loc[("sigma_alarm", "clean", "false_alarm"), "n"] == 2
    assert t.loc[("sigma_reference", "single", "detection_changed"), "caught"] == 2


def test_by_channel_counts_changed_and_worse():
    t = sm.by_channel(rows()).iloc[0]
    assert (t["n"], t["detection_changed"], t["worse"]) == (8, 3, 2)


def test_per_stored_bit_weights_the_two_kinds_by_how_many_values_exist():
    d = rows()
    d = d[d["mode"] == "single"].assign(spacecraft="SMAP")
    both = pd.concat([d, d.assign(kind="bias", outcome="negligible")])
    r = sm.per_stored_bit(both)
    n_w = 320 * (25 + 80) + 320 * 160 + 800
    assert abs(r.iloc[0]["rate_mean"] - 0.375 * n_w / (n_w + 1290)) < 1e-9


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
    print("ALL SUMMARY TESTS PASSED")
