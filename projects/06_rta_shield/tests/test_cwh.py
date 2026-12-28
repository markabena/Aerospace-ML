"""Checks for src/cwh.py. Run from the project folder: python tests/test_cwh.py"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from run_time_assurance.zoo.cwh.docking_3d import Docking3dExplicitSwitchingRTA  # noqa: E402
from src import cwh  # noqa: E402


def test_dynamics_match_the_afrl_library():
    rta = Docking3dExplicitSwitchingRTA(integration_method="Euler")
    assert np.allclose(rta.A, cwh.A, atol=1e-9) and np.allclose(rta.B, cwh.B, atol=1e-7)
    x, u = np.array([100., -40, 20, .3, -.2, .1]), np.array([.5, -1, .2])
    phi, gamma = cwh.discretise(1.0, "euler")
    assert np.allclose(rta._pred_state(x, 1.0, u), phi @ x + gamma @ u, atol=1e-4)


def test_exact_step_agrees_with_many_small_euler_steps():
    x, u = np.array([100., -40, 20, .3, -.2, .1]), np.array([.5, -1, .2])
    phi, gamma = cwh.discretise()
    small, y = cwh.discretise(1e-4, "euler"), x.copy()
    for _ in range(10000):
        y = small[0] @ y + small[1] @ u
    assert np.allclose(phi @ x + gamma @ u, y, atol=1e-4)


def test_closed_orbit_returns_to_its_start():
    x = np.array([50., 0, 0, 0, -2 * cwh.N * 50, 0])
    phi, _ = cwh.discretise(2 * np.pi / cwh.N)
    assert np.allclose(phi @ x, x, atol=1e-6)


def test_excess_speed_signs():
    assert np.isclose(cwh.excess_speed([0, 0, 0, .3, 0, 0]), 0.1)
    assert cwh.excess_speed([100, 0, 0, .3, 0, 0]) < 0
    assert np.isclose(cwh.excess_speed([9000, 0, 0, 0, -11, 0]), 1.0)


def test_closest_approach_sees_a_pass_between_steps():
    assert np.isclose(cwh.closest_approach(np.array([-2., .1, 0]), np.array([2., .1, 0])), .1)
    assert np.isclose(cwh.closest_approach(np.array([3., 0, 0]), np.array([2., 0, 0])), 2)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    print("PASSED")
