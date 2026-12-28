"""Checks for src/detectors.py, src/make_runs.py and src/forecaster.py (that part needs torch).

Run from the project folder: python tests/test_detectors.py
"""
import importlib.util
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import cwh, detectors, faults, simulate  # noqa: E402
from src.shields import Shield  # noqa: E402

HAS_TORCH = importlib.util.find_spec("torch") is not None
PHI, GAMMA = cwh.discretise()


def run(kind="none", size=0.0, onset=80, steps=150, seed=3):
    fault = faults.Fault("state" if kind != "none" else "none", kind, size)
    x0 = simulate.start_near(np.random.default_rng(seed))
    return simulate.run(x0, Shield("switching"), steps, cwh.lqr_gain(), PHI, GAMMA, fault, onset,
                        (0.1, 0.002), np.random.default_rng(seed + 1), np.random.default_rng(seed + 2))


def test_signals_never_use_later_data():
    r = run()
    cut = {**r, "measured": r["measured"][:101], "applied": r["applied"][:100]}
    for fn in (detectors.jump, detectors.envelope, detectors.physics):
        whole = fn(r)
        assert len(whole) == len(r["measured"]) and np.allclose(whole[:101], fn(cut)), fn.__name__


def test_physics_signal_sees_a_jump_at_the_onset():
    limit = detectors.thresholds([detectors.physics(run(seed=s)) for s in range(10, 16)])
    alarm = detectors.first_alarm(detectors.physics(run("position_offset", 25)), limit)
    assert alarm == 80


def test_ewma_matches_its_definition():
    v = np.random.default_rng(0).normal(size=(50, 6))
    a = 2 / 61
    weights = a * (1 - a) ** np.arange(50)[::-1]
    assert np.allclose(detectors.ewma(v)[-1], weights @ v)


def test_first_alarm_and_verdict():
    s = np.array([[0, 0], [1, 0], [0, np.nan]], float)
    assert detectors.first_alarm(s, np.array([1, 1])) == 2      # equal is not above; NaN alarms
    assert detectors.first_alarm(s[:2], np.array([1, 1])) == -1
    v = detectors.verdict
    assert (v(-1, 5, 9), v(3, 5, 9), v(5, 5, 9), v(9, 5, 9), v(50, 5, -1)) == \
        ("none", "false", "in_time", "late", "in_time")


def test_network_signals_are_causal_and_training_learns():
    if not HAS_TORCH:
        print("no torch: network checks skipped")
        return
    from src import forecaster
    runs = [run(seed=s, steps=60) for s in range(20, 30)]
    model, scale, info = forecaster.train(runs, 0, epochs=15)
    assert info["best_val_loss"] < 1.0
    cut = [{**r, "measured": r["measured"][:31], "applied": r["applied"][:30]} for r in runs]
    whole, part = forecaster.signals(model, scale, runs), forecaster.signals(model, scale, cut)
    assert all(np.allclose(w[:31], p, atol=1e-5) for w, p in zip(whole, part))
    sd = forecaster.spread(model, scale, runs[:2], passes=5)
    assert sd[0].shape == whole[0].shape and sd[0][1:].min() > 0


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    print("PASSED")
