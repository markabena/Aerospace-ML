"""Checks for src/quantise.py and integer flips. Run from the project folder: python tests/test_quantise.py"""
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import bitflip as bf, checks, quantise as q, run_fp32_sweep as engine  # noqa: E402


def state():
    rng = np.random.default_rng(0)
    out = {}
    for layer in ("lstm1", "lstm2"):
        for part in ("ih", "hh"):
            out[f"{layer}.weight_{part}_l0"] = rng.uniform(-0.2, 0.2, (12, 5)).astype(np.float32)
            out[f"{layer}.bias_{part}_l0"] = rng.uniform(-0.1, 0.1, 12).astype(np.float32)
    out["out.weight"] = rng.uniform(-0.1, 0.1, (3, 4)).astype(np.float32)
    out["out.bias"] = rng.uniform(-0.1, 0.1, 3).astype(np.float32)
    return out


def test_types_scales_and_rounding_error():
    s = state()
    stored, scales = q.quantise(s)
    back = q.dequantise(stored, scales)
    for k, v in s.items():
        assert stored[k].dtype == (np.int8 if "weight" in k else np.int32), k
        assert back[k].dtype == np.float32 and back[k].shape == v.shape
        assert np.abs(back[k] - v).max() <= scales[k] / 2 + 1e-8, k
    assert np.abs(stored["out.weight"]).max() == 127
    for w, b in (("lstm1.weight_hh_l0", "lstm1.bias_hh_l0"), ("out.weight", "out.bias")):
        assert scales[b] == scales[w] / 127


def test_integer_flips_follow_twos_complement():
    w = np.array([0, 5, -1], np.int8)
    assert bf.flip_bit(w, [0], 7).tolist() == [-128, 5, -1]
    assert bf.flip_bit(w, [1], 0).tolist() == [0, 4, -1]
    assert bf.flip_bit(w, [2], 7).tolist() == [0, 5, 127]
    b = np.array([1], np.int32)
    assert bf.flip_bit(b, [0], 31)[0] == 1 - 2 ** 31
    assert bf.flip_bit(b, [0], 30)[0] == 1 + 2 ** 30


def test_bit_must_exist_in_the_type():
    for arr, bit in ((np.zeros(2, np.int8), 8), (np.zeros(2, np.int32), 32)):
        try:
            bf.flip_bit(arr, [0], bit)
        except ValueError:
            continue
        raise AssertionError("accepted a bit the type does not have")


def test_integer_flips_undo_and_checks_work_on_stored_integers():
    stored, _ = q.quantise(state())
    lim, crc = checks.weight_limits(stored), checks.checksum(stored)
    assert not checks.weight_range_alarm(stored, lim)
    for name, bits in (("lstm1.weight_ih_l0", 8), ("lstm1.bias_ih_l0", 32)):
        for bit in range(bits):
            hit = {**stored, name: bf.flip_bit(stored[name], [3], bit)}
            assert checks.checksum(hit) != crc
            assert np.array_equal(bf.flip_bit(hit[name], [3], bit), stored[name])
    big = {**stored, "out.bias": bf.flip_bit(stored["out.bias"], [0], 30)}
    assert checks.weight_range_alarm(big, lim)


def test_dense_can_be_limited_to_weights():
    f = bf.sample_dense(q.quantise(state())[0], 0.1, 7, np.random.default_rng(0), kind="weight")
    assert f.targets and all("weight" in k for k in f.targets)


def _big_int_worker(job):
    value, *_, work_dir = job
    path = Path(work_dir) / f"{value}.csv"
    after = bf.flip_bit(np.array([value], np.int32), [0], 30)[0]
    pd.DataFrame([{"value_before": np.nan, "value_after": np.nan},
                  {"value_before": value, "value_after": after}]).to_csv(path, index=False)
    return path


def test_joined_csv_keeps_large_integers_exact():
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        engine.run_jobs(_big_int_worker, [(4513,)], tmp, tmp, tmp / "work", tmp / "res", 1, "big",
                        int_columns=("value_before", "value_after"))
        row = pd.read_csv(tmp / "res" / "big.csv").iloc[1]
        assert row["value_after"] == 4513 + 2 ** 30                   # 7 digits would round it


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
    print("ALL QUANTISE TESTS PASSED")
