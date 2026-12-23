"""Checks for src/bitflip.py. Run from the project folder: python tests/test_bitflip.py"""
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import bitflip as bf  # noqa: E402


def f32(*v):
    return np.array(v, dtype=np.float32)


def test_known_ieee754_values():
    # 1.0 = sign 0, exponent 127 (0111 1111), mantissa 0.
    cases = {31: -1.0, 30: np.inf, 23: 0.5, 22: 1.5, 0: 1.0 + 2.0 ** -23}
    for bit, want in cases.items():
        assert bf.flip_bit(f32(1.0), [0], bit)[0] == np.float32(want), bit
    # 0.5 has exponent 126, so setting bit 30 multiplies it by 2^128: 2^127, still finite.
    assert bf.flip_bit(f32(0.5), [0], 30)[0] == np.float32(2.0 ** 127)


def test_flip_changes_only_the_target_and_not_the_input():
    a = np.arange(1, 7, dtype=np.float32).reshape(2, 3)
    keep = a.copy()
    out = bf.flip_bit(a, [4], 31)
    assert np.array_equal(a, keep)
    assert out.shape == a.shape and out[1, 1] == -5
    out[1, 1] = 5
    assert np.array_equal(out, a)


def test_flip_twice_restores_every_bit_position():
    rng = np.random.default_rng(0)
    a = rng.normal(size=50).astype(np.float32)
    for bit in range(32):
        idx = [3, 17, 40]
        once = bf.flip_bit(a, idx, bit)
        assert np.sum(once.view(np.uint32) != a.view(np.uint32)) == 3
        assert np.array_equal(bf.flip_bit(once, idx, bit), a)


def test_rejects_bad_input():
    for args in [(np.zeros(3), [0], 1), (f32(1), [0], 32), (f32(1), [0], -1),
                 (f32(1), [1], 3), (f32(1, 2), [0, 0], 3)]:
        try:
            bf.flip_bit(*args)
        except (TypeError, ValueError, IndexError):
            continue
        raise AssertionError(f"accepted {args}")


def state():
    return {"a.weight": np.ones((10, 30), np.float32), "a.bias": np.ones(10, np.float32),
            "b.weight": np.ones((5, 20), np.float32), "b.bias": np.ones(5, np.float32)}


def test_single_fault_hits_one_value_of_the_right_kind():
    for kind in ("weight", "bias"):
        seen = set()
        for i in range(200):
            f = bf.sample_single(state(), kind, 31, np.random.default_rng(i))
            assert len(f.targets) == 1
            (name, idx), = f.targets.items()
            assert kind in name and len(idx) == 1
            seen.add(name)
            hit = bf.apply_fault(state(), f)
            assert sum(int((v == -1).sum()) for v in hit.values()) == 1
        assert len(seen) == 2


def test_single_weight_faults_are_uniform_over_values_not_tensors():
    n = 4000
    rng = np.random.default_rng(1)
    big = sum("a.weight" in bf.sample_single(state(), "weight", 5, rng).targets for _ in range(n))
    assert abs(big / n - 300 / 400) < 0.03       # a.weight holds 300 of the 400 weight values


def test_dense_fault_hits_ten_percent_of_every_tensor():
    f = bf.sample_dense(state(), 0.10, 31, np.random.default_rng(0))
    hit = bf.apply_fault(state(), f)
    assert {k: int((v == -1).sum()) for k, v in hit.items()} == \
        {"a.weight": 30, "a.bias": 1, "b.weight": 10, "b.bias": 1}   # at least 1 per tensor


def test_apply_leaves_the_clean_state_alone():
    s = state()
    bf.apply_fault(s, bf.sample_dense(s, 0.5, 30, np.random.default_rng(0)))
    assert all((v == 1).all() for v in s.values())


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
    print("ALL BITFLIP TESTS PASSED")
