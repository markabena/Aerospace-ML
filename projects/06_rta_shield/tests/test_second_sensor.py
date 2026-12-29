"""Second-sensor comparison and shield view (R5b)."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import cwh, detectors, faults, second_sensor as two, simulate  # noqa: E402


class PassThrough:
    def reset(self):
        self.seen = []

    def __call__(self, state, command):
        self.seen.append(state)
        return command, False, False


def test_fault_offset_matches_injector():
    true = np.random.default_rng(0).normal(size=(40, 6)) * 50
    for fault in [f for f in faults.STATE if f.kind.startswith("position")]:
        inject = faults.Injector(fault, 7, np.random.default_rng(1))
        want = np.array([inject.measure(k, x, x)[:3] - x[:3] for k, x in enumerate(true)])
        assert np.allclose(two.fault_offset(fault, inject.onset, true), want)
    assert not two.fault_offset(faults.Fault("state", "velocity_low", 0.5), 7, true).any()


def test_average_matches_r5():
    v = np.random.default_rng(2).normal(size=(200, 3))
    assert np.allclose(two.average(v), detectors.ewma(v))


def test_comparison_sees_a_fault_only_when_it_is_not_shared():
    true = np.tile([100.0, 0, 0, 0, 0, 0], (50, 1))
    fault = faults.Fault("state", "position_offset_from_start", 10)
    off = two.fault_offset(fault, 0, true)
    main = true.copy()
    main[:, :3] += off
    for fn in (two.compare_position, two.compare_distance):
        assert np.allclose(fn(main, true[:, :3])[:, 0], 10)
        assert np.allclose(fn(main, true[:, :3] + off), 0)
    side = true[:, :3] + [0, 1.0, 0]                       # sideways: position sees it, distance barely does
    assert np.allclose(two.compare_position(true, side)[:, 0], 1)
    assert two.compare_distance(true, side)[:, 0].max() < 0.01


def test_shield_view():
    true, measured = np.array([100.0, 0, 0, -0.1, 0, 0]), np.array([110.0, 0, 0, -0.2, 0, 0])
    error = np.zeros((3, 3))
    want = {"main": 110, "second": 100, "mean": 105, "nearer": 100}
    for mode, x in want.items():
        out = two.ShieldView(mode, error)(0, true, measured)
        assert np.isclose(out[0], x) and out[3] == -0.2
    assert np.isclose(two.ShieldView("nearer", error, 20.0)(0, true, measured)[0], 110)
    assert measured[0] == 110


def test_view_changes_only_what_the_shield_reads():
    phi, gamma = cwh.discretise()
    args = (np.array([100.0, 0, 0, 0, 0, 0]), PassThrough(), 20, cwh.lqr_gain(), phi, gamma)
    a = simulate.run(*args)
    b = simulate.run(*args, shield_view=two.ShieldView("second", np.ones((21, 3))))
    assert np.array_equal(a["true"], b["true"])
    assert np.allclose(args[1].seen[5][:3], b["true"][5][:3] + 1)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    print("PASSED")
