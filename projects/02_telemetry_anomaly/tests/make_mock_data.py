"""
Build a tiny fake copy of the SMAP/MSL dataset for the loader tests.

CI machines have no real data (it is 82 MB and git-ignored), so tests point
the loader at ``tests/mock_data`` instead. The mock has the same layout as
the real thing: ``train/``, ``test/`` and ``labeled_anomalies.csv``.

Channels:
  A-1 (SMAP): one label [[300, 349]] plus a point label at the last test index
  A-2 (SMAP): two overlapping labels [[100, 200], [150, 250]]
  M-1 (MSL):  one label [[10, 40]], wholly inside the unscorable prefix
  M-2 (MSL):  appears on TWO CSV rows with different, overlapping labels
              [[300, 400]] and [[350, 450]] (like P-2 in the real data)
  U-1 (none): has train and test files but NO label row (like T-10 in the
              real data), so the file/label check must report it
"""

from pathlib import Path

import numpy as np

MOCK = Path(__file__).resolve().parent / "mock_data"
N_COLS = 5
TRAIN_LEN, TEST_LEN = 400, 500

CSV = '''chan_id,spacecraft,anomaly_sequences,class,num_values
A-1,SMAP,"[[300, 349], [499, 499]]","[contextual, point]",500
A-2,SMAP,"[[100, 200], [150, 250]]","[point, contextual]",500
M-1,MSL,"[[10, 40]]",[point],500
M-2,MSL,"[[300, 400]]",[point],500
M-2,MSL,"[[350, 450]]",[point],500
'''


def make_array(rng, n_rows):
    """Column 0 = telemetry in [-1, 1]; other columns = one-hot command flags."""
    arr = np.zeros((n_rows, N_COLS))
    arr[:, 0] = np.sin(np.linspace(0, 20, n_rows)) + rng.normal(0, 0.02, n_rows)
    arr[:, 0] = np.clip(arr[:, 0], -1, 1)
    arr[np.arange(n_rows), rng.integers(1, N_COLS, n_rows)] = 1.0
    return arr


def main():
    rng = np.random.default_rng(0)
    for split, n in (("train", TRAIN_LEN), ("test", TEST_LEN)):
        (MOCK / split).mkdir(parents=True, exist_ok=True)
        for chan in ("A-1", "A-2", "M-1", "M-2", "U-1"):
            np.save(MOCK / split / f"{chan}.npy", make_array(rng, n))
    (MOCK / "labeled_anomalies.csv").write_text(CSV)
    print(f"Mock data written to {MOCK}")


if __name__ == "__main__":
    main()
