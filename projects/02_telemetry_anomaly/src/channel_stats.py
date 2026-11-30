"""
Per-channel value statistics over every channel file (train and test).

Column 0 (the telemetry value) only. Used to explain why a method fails on a
channel: a constant training signal (train_std = 0) or a test signal that
leaves the training range are the usual suspects. Covers all channel files
present, including T-10, which has no label row.

Run:  python -m src.channel_stats
"""

from pathlib import Path

import pandas as pd

from src import config, data_loader

COLUMNS = ["chan_id", "spacecraft", "train_std", "test_std",
           "train_min", "train_max", "test_min", "test_max"]


def main(out_dir=None, data_dir=None, labels_path=None):
    out_dir = Path(out_dir) if out_dir is not None else config.RESULTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    data_dir = Path(data_dir) if data_dir is not None else config.RAW_DATA_DIR
    labels = data_loader.load_labels(labels_path)
    known = dict(zip(labels["chan_id"], labels["spacecraft"]))
    # Unlabelled channels (T-10) take the spacecraft of their id's letter.
    by_letter = {c[0]: s for c, s in known.items()}

    rows = []
    for f in sorted((data_dir / "train").glob("*.npy")):
        chan = f.stem
        train, test = data_loader.load_channel(chan, data_dir)
        tr, te = train[:, config.VALUE_COLUMN], test[:, config.VALUE_COLUMN]
        rows.append({
            "chan_id": chan,
            "spacecraft": known.get(chan, by_letter.get(chan[0], "unknown")),
            "train_std": float(tr.std()), "test_std": float(te.std()),
            "train_min": float(tr.min()), "train_max": float(tr.max()),
            "test_min": float(te.min()), "test_max": float(te.max()),
        })
    df = pd.DataFrame(rows, columns=COLUMNS)
    df.to_csv(out_dir / "t3_channel_stats.csv", index=False)
    print(f"{len(df)} channels; constant training signal (train_min == train_max) on "
          f"{(df['train_min'] == df['train_max']).sum()}")
    return df


if __name__ == "__main__":
    main()
