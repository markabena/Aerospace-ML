"""Neural controller, bit flips in it and the guard (R3, R4b). Needs no torch."""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src import cwh, policy, run_neural as rn, siblings, simulate  # noqa: E402
from src.shields import Shield  # noqa: E402


def network(seed=0):
    rng = np.random.default_rng(seed)
    shapes = {"0.weight": (64, 6), "0.bias": (64,), "1.weight": (64, 64), "1.bias": (64,), "2.weight": (3, 64), "2.bias": (3,)}
    return {k: rng.normal(size=s).astype(np.float32) * 0.1 for k, s in shapes.items()}


def test_command_shape_and_activation():
    x = np.ones(6)
    out = {a: policy.command(network(), x, a) for a in policy.ACTIVATIONS}
    assert all(u.shape == (3,) and u.dtype == np.float32 for u in out.values())
    assert not np.allclose(out["tanh"], out["relu"])


def test_stored_lqr_matches_gain():
    x = np.array([100.0, -50, 20, 0.1, 0.2, -0.3])
    assert np.allclose(policy.lqr_command(policy.lqr_state(), x), -cwh.lqr_gain() @ x, atol=1e-5)


def test_lqr_as_primary_flies_the_same():
    phi, gamma = cwh.discretise()
    x0, shield = np.array([100.0, 0, 0, 0, 0, 0]), Shield("switching")
    a = simulate.run(x0, shield, 50, cwh.lqr_gain(), phi, gamma)
    b = simulate.run(x0, shield, 50, cwh.lqr_gain(), phi, gamma, primary=rn.Primary("lqr", policy.lqr_state()))
    assert np.allclose(a["true"], b["true"], atol=1e-4)


def test_flip_starts_at_onset_and_guard_zeroes_nan():
    p2 = siblings.load("05_bitflip_robustness", "bitflip")["bitflip"]
    clean = network()
    clean["2.weight"][0, 0] = 1.5                               # bit 30 turns 1.5 into NaN
    faulty = p2.apply_fault(clean, p2.Fault(30, {"2.weight": np.array([0])}))
    x = np.ones(6)
    p = rn.Primary("tanh", clean, faulty, onset=3)
    assert np.isfinite(p(2, x)).all() and p.bad == 0
    assert np.isnan(p(3, x)[0]) and p.bad == 1 and p.largest == np.inf and p.largest_change == np.inf
    assert np.array_equal(rn.Primary("tanh", clean, faulty, 0, guard=True)(0, x), np.zeros(3))


def test_draws_cover_every_tensor_and_bit():
    clean, rng = network(), np.random.default_rng(0)
    draws = [rn.draw_flip(clean, "any", rng) for _ in range(4000)]
    assert {d[2] for d in draws} == set(range(32)) and {d[0] for d in draws} >= {"0.weight", "1.weight", "2.weight"}
    assert all(0 <= i < clean[t].size for t, i, _ in draws)
    assert {rn.draw_flip(clean, "bit30", rng)[2] for _ in range(20)} == {30}


def test_reload_brings_the_clean_controller_back():
    clean = network()
    faulty = {**clean, "2.bias": clean["2.bias"] + 1}
    p, x = rn.Primary("tanh", clean, faulty, onset=3, repaired=10), np.ones(6)
    good = policy.command(clean, x, "tanh")
    assert [np.allclose(p(k, x), good) for k in (2, 3, 9, 10)] == [True, False, False, True]
    assert [rn.next_check(k, 10) for k in (3, 10, 11)] == [10, 20, 20]


def test_values_above_one():
    clean = network()
    clean["1.bias"][5], clean["0.weight"][2, 1] = -1.0, 1.99
    clean["2.bias"][0] = 2.5
    assert rn.values_above_one(clean) == [("0.weight", 13), ("1.bias", 5)]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    print("PASSED")
