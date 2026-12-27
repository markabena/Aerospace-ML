"""Checks for src/faults.py, src/monitors.py and src/simulate.py.

Run from the project folder: python tests/test_faults_and_monitors.py
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import cwh, faults, monitors, simulate  # noqa: E402
from src.shields import Shield  # noqa: E402

X = np.array([100., 0, 0, -.4, 0, 0])
PHI, GAMMA = cwh.discretise()


def injector(target, kind, size=0.0, onset=10):
    return faults.Injector(faults.Fault(target, kind, size), onset, np.random.default_rng(0))


def test_nothing_happens_before_onset():
    for f in (*faults.PRIMARY, *faults.STATE):
        inj = faults.Injector(f, 10, np.random.default_rng(0))
        if f.kind != "position_offset_from_start":
            assert np.array_equal(inj.measure(9, X, X), X), f
        assert np.array_equal(inj.command(9, X, np.ones(3)), np.ones(3)), f


def test_state_faults_do_what_they_say():
    assert np.allclose(injector("state", "position_offset", 25).measure(10, X, X), X + [25, 0, 0, 0, 0, 0])
    assert np.allclose(injector("state", "position_offset_from_start", 25).measure(0, X, X)[0], 125)
    assert np.allclose(injector("state", "position_drift", .2).measure(20, X, X)[0], 102)
    assert np.allclose(injector("state", "velocity_low", .25).measure(10, X, X)[3], -.3)
    assert np.isclose(np.linalg.norm(injector("state", "velocity_offset", .1).measure(10, X, X) - X), .1)
    assert not injector("state", "zeros").measure(10, X, X).any()
    inj = injector("state", "frozen")
    inj.measure(10, X, X)
    assert np.array_equal(inj.measure(50, 2 * X, 2 * X), X)


def test_primary_faults_do_what_they_say():
    u = np.array([.5, 0, 0])
    assert not injector("primary", "dead").command(10, X, u).any()
    assert np.allclose(injector("primary", "reversed").command(10, X, u), -u)
    assert np.allclose(injector("primary", "along_velocity").command(10, X, u), [-1, 0, 0])
    assert np.isclose(np.abs(injector("primary", "stuck").command(10, X, u)).max(), 1)
    assert np.isnan(injector("primary", "nan").command(10, X, u)[0])


def test_window_error_equals_direct_propagation():
    rng = np.random.default_rng(1)
    z, u = rng.normal(size=(12, 6)), rng.normal(size=(11, 3))
    e = monitors.prediction_error(z, u, 5, PHI, GAMMA)
    y = z[3]
    for k in range(3, 8):
        y = PHI @ y + GAMMA @ u[k]
    d = z[8] - y
    assert len(e) == 7 and np.allclose(e[3], [np.linalg.norm(d[:3]), np.linalg.norm(d[3:])])


def test_monitor_is_silent_on_a_perfect_run_and_sees_a_jump():
    args = (X, Shield("none"), 60, cwh.lqr_gain(), PHI, GAMMA)
    r = simulate.run(*args)
    e = monitors.prediction_error(r["measured"], r["applied"], 1, PHI, GAMMA)
    assert e.max() < 1e-9
    r = simulate.run(*args, fault=faults.Fault("state", "position_offset", 5), onset=30)
    e = monitors.prediction_error(r["measured"], r["applied"], 1, PHI, GAMMA)
    assert monitors.first_alarm(e, np.array([1., 1.]), 1) == 30


def test_runs_repeat_and_nonfinite_commands_are_counted():
    f = faults.Fault("primary", "nan")
    out = []
    for _ in range(2):
        r = simulate.run(X, Shield("switching"), 50, cwh.lqr_gain(), PHI, GAMMA, f, 20, (0.1, 0.002),
                         np.random.default_rng(5), np.random.default_rng(6))
        out.append(r["true"])
    assert np.array_equal(*out) and r["non_finite"] == 30 and np.isfinite(out[0]).all()


def test_start_near_is_inside_the_limit():
    for i in range(50):
        x = simulate.start_near(np.random.default_rng(i))
        assert cwh.excess_speed(x) <= -.05 and 100 <= np.linalg.norm(x[:3]) <= 150


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    print("PASSED")
