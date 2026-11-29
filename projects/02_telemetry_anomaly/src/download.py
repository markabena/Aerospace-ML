"""
Download the SMAP/MSL telemetry data into data/raw/.

Why this exists: the original NASA S3 link now returns 403, so we pull a
public Kaggle mirror with kagglehub (no account needed). Run it from the
project folder:

    python -m src.download

We only COPY files out of the download; nothing in it is ever executed or
loaded. We also skip its model-output folder (2018-05-19_*): those are the
original authors' predictions, not data, and must never be used as such.
The script is idempotent: a complete copy already in place is left alone.
"""

import shutil
from pathlib import Path

from src.config import (
    KAGGLE_DATASET,
    LABELS_PATH,
    RAW_DATA_DIR,
    TEST_DIR,
    TRAIN_DIR,
)

EXPECTED_CHANNELS = 82


def _is_complete() -> bool:
    """True when train/test hold all channels and the labels file exists."""
    return (
        LABELS_PATH.exists()
        and len(list(TRAIN_DIR.glob("*.npy"))) == EXPECTED_CHANNELS
        and len(list(TEST_DIR.glob("*.npy"))) == EXPECTED_CHANNELS
    )


def _print_counts() -> None:
    n_train = len(list(TRAIN_DIR.glob("*.npy")))
    n_test = len(list(TEST_DIR.glob("*.npy")))
    print(f"train files: {n_train}")
    print(f"test files:  {n_test}")
    print(f"labels CSV:  {'present' if LABELS_PATH.exists() else 'MISSING'}")


def _copy_npy(src_dir: Path, dst_dir: Path) -> None:
    """Copy only *.npy files, so stray files in the download never come along."""
    dst_dir.mkdir(parents=True, exist_ok=True)
    for f in sorted(src_dir.glob("*.npy")):
        shutil.copy2(f, dst_dir / f.name)


def main() -> None:
    if _is_complete():
        print("Data already present, nothing to do.")
        _print_counts()
        return

    # Imported here so the rest of the project works without kagglehub.
    import kagglehub

    download_dir = Path(kagglehub.dataset_download(KAGGLE_DATASET))
    source = download_dir / "data" / "data"
    if not source.is_dir():
        raise FileNotFoundError(f"Unexpected download layout: {source} missing")

    RAW_DATA_DIR.mkdir(parents=True, exist_ok=True)
    _copy_npy(source / "train", TRAIN_DIR)
    _copy_npy(source / "test", TEST_DIR)
    shutil.copy2(download_dir / "labeled_anomalies.csv", LABELS_PATH)
    _print_counts()
    # A changed layout in the mirror must not look like success.
    if not _is_complete():
        n_train = len(list(TRAIN_DIR.glob("*.npy")))
        n_test = len(list(TEST_DIR.glob("*.npy")))
        raise RuntimeError(
            f"Download incomplete: expected {EXPECTED_CHANNELS} train and "
            f"{EXPECTED_CHANNELS} test files plus {LABELS_PATH.name}, found "
            f"{n_train} train, {n_test} test, labels "
            f"{'present' if LABELS_PATH.exists() else 'MISSING'}"
        )


if __name__ == "__main__":
    main()
