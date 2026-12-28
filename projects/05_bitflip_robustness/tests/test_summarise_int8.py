"""Checks for src/summarise_int8.py. Run from the project folder: python tests/test_summarise_int8.py"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src import summarise_int8 as sm  # noqa: E402

N_W = 320 * (25 + 80) + 320 * 160 + 800
N_B = 1290


def rows(weight_bits, bias_bits, bad):
    """Two flips per cell; in the (kind, bit) cells listed in ``bad`` one of the two is harmful."""
    out = []
    for seed in (0, 1):
        for chan in ("A", "G-3"):
            for kind, bits in (("weight", weight_bits), ("bias", bias_bits)):
                for bit in bits:
                    for rep in range(2):
                        hit = rep == 0 and (kind, bit) in bad
                        out.append({"seed": seed, "chan_id": chan, "spacecraft": "SMAP", "mode": "single",
                                    "kind": kind, "bit": bit, "fp": 0, "clean_fp": 0, "fn": int(hit),
                                    "clean_fn": 0, "sigma_change": "flat",
                                    "outcome": "detection_changed" if hit else "negligible"})
    return pd.DataFrame(out)


def test_critical_bits_and_rate_per_stored_bit():
    fp32 = rows(range(20, 32), range(20, 32), {("weight", 30)})
    int8 = rows(range(8), range(32), {("bias", 31), ("bias", 30)})
    t = sm.compare(fp32, int8).set_index(["format", "channels", "outcome"])
    f, i = t.loc[("fp32", "all", "worse")], t.loc[("int8", "all", "worse")]
    assert f["critical_bits_mean"] == N_W / 2                      # half of all bit-30s
    assert i["critical_bits_mean"] == N_B                          # half of two bits per bias
    assert abs(f["per_bit_mean"] - (N_W / 2) / (32 * (N_W + N_B))) < 1e-12
    assert abs(i["per_bit_mean"] - N_B / (8 * N_W + 32 * N_B)) < 1e-12
    assert f["per_bit_sd"] == 0


def test_g3_can_be_left_out():
    int8 = rows(range(8), range(32), {("bias", 31)})
    int8.loc[(int8["chan_id"] == "A"), ["outcome", "fn"]] = ["negligible", 0]
    t = sm.compare(rows(range(20, 32), range(20, 32), set()), int8).set_index(["format", "channels", "outcome"])
    assert t.loc[("int8", "without G-3", "worse"), "critical_bits_mean"] == 0
    assert t.loc[("int8", "all", "worse"), "critical_bits_mean"] == N_B / 4


def test_clean_cost_lists_models_whose_events_differ():
    d = pd.DataFrame([{"seed": 0, "chan_id": c, "mode": "clean", "tp": 1, "fp": f, "fn": 0,
                       "fp32_tp": 1, "fp32_fp": 0, "fp32_fn": 0} for c, f in (("A", 0), ("B", 2))])
    t = sm.clean_cost(d)
    assert t["changed"].tolist() == [False, True]


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
    print("ALL INT8 SUMMARY TESTS PASSED")
