"""Checks for src/shields.py, including two ways the library lets a command through.

Run from the project folder: python tests/test_shields.py
"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.shields import Shield  # noqa: E402

SAFE = np.array([100., 0, 0, -.1, 0, 0])
AT_LIMIT = np.array([100., 0, 0, -.60, 0, 0])       # limit here is 0.611 m/s
FAR_OVER = np.array([5., 0, 0, -3., 0, 0])
PUSH = np.array([-1., 0, 0])


def test_safe_commands_pass_and_unsafe_ones_do_not():
    for name in ("switching", "optimisation"):
        s = Shield(name)
        u, hit, _ = s(SAFE, .1 * PUSH)              # the optimiser limits full thrust even here
        assert np.allclose(u, .1 * PUSH, atol=1e-6) and not hit, name
        u, hit, _ = s(AT_LIMIT, PUSH)
        assert u[0] > -.5 and hit, name


def test_no_shield_only_clips():
    u, hit, unsolved = Shield("none")(FAR_OVER, np.array([-5., 0, 0]))
    assert np.allclose(u, PUSH) and not hit and not unsolved


def test_nan_command_passes_both_library_shields_unflagged():
    for name in ("switching", "optimisation"):
        u, hit, _ = Shield(name)(SAFE, np.full(3, np.nan))
        assert np.isnan(u).all() and not hit, name


def test_optimiser_without_a_solution_returns_the_primary_command():
    u, hit, unsolved = Shield("optimisation")(FAR_OVER, PUSH)
    assert unsolved and not hit and np.allclose(u, PUSH)


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    print("PASSED")
