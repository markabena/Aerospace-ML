"""Checks for src/checks.py. Run from the project folder: python tests/test_checks.py"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import bitflip as bf, checks  # noqa: E402


def state():
    rng = np.random.default_rng(0)
    return {"w": rng.normal(0, 0.1, (20, 20)).astype(np.float32),
            "b": rng.normal(0, 0.1, 20).astype(np.float32)}


def test_checksum_sees_every_single_flip():
    s = state()
    ref = checks.checksum(s)
    assert checks.checksum(state()) == ref
    for bit in range(32):
        hit = {**s, "w": bf.flip_bit(s["w"], [7], bit)}
        assert checks.checksum(hit) != ref, bit


def test_weight_range_passes_clean_and_catches_out_of_range_and_nonfinite():
    s = state()
    lim = checks.weight_limits(s)
    assert not checks.weight_range_alarm(s, lim)
    for bad in (1.0, -1.0, np.nan, np.inf):
        hit = {k: v.copy() for k, v in s.items()}
        hit["b"][3] = bad
        assert checks.weight_range_alarm(hit, lim), bad


def test_weight_range_misses_a_flip_that_stays_in_range():
    s = state()
    hit = {**s, "w": s["w"].copy()}
    hit["w"][0, 0] = 0.0                       # a 1-to-0 exponent flip shrinks a weight
    assert not checks.weight_range_alarm(hit, checks.weight_limits(s))


def test_forecast_range():
    assert not checks.forecast_range_alarm(np.array([-1.1, 0, 1.1]))
    assert checks.forecast_range_alarm(np.array([0, 1.11]))
    assert checks.forecast_range_alarm(np.array([0, np.nan]))


def test_sigma_alarm_needs_more_than_five_percent():
    s = np.full(40, 0.1)
    s[:2] = 9
    assert not checks.sigma_alarm(s, 0.5)      # 2 of 40 is exactly 5%
    s[2] = 9
    assert checks.sigma_alarm(s, 0.5)
    s[:] = 0.1
    s[:3] = np.nan                             # an undefined sigma counts as an alarm
    assert checks.sigma_alarm(s, 0.5)


def test_sigma_change_classes():
    assert [checks.sigma_change(r) for r in (1.5, 1.49, 0.67, 1 / 1.5, np.nan)] == \
        ["rises", "flat", "flat", "falls", "nonfinite"]


def test_outcomes():
    clean = np.zeros(5)
    ev = {"tp": 1, "fp": 0, "fn": 0}
    f = checks.outcome
    assert f(np.array([0, 0, np.inf, 0, 0]), clean, None, ev) == "loud"
    assert f(clean + 0.01, clean, ev, ev) == "negligible"
    assert f(clean + 0.05, clean, ev, ev) == "forecast_shifted"
    assert f(clean + 0.01, clean, {"tp": 0, "fp": 0, "fn": 1}, ev) == "detection_changed"


def test_greco_sdc_counts_only_points_the_clean_model_got_right():
    truth = np.array([0, 0, 1, 1], bool)
    clean = np.array([0, 1, 1, 0], bool)       # right on points 0 and 2
    faulty = np.array([1, 0, 1, 1], bool)      # wrong on 0; right on 2
    assert checks.greco_sdc(faulty, clean, truth) == 0.5


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
    print("ALL CHECKS TESTS PASSED")
