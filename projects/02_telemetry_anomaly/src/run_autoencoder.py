"""
Train the LSTM autoencoder on every labelled channel and score it with the
dynamic threshold.

This is a thin wrapper: all the work (resumable training, scoring, summary
files) lives in ``run_lstm.main``; here we only pick ``kind="autoencoder"``.
Error arrays go to ``data/processed/t4_errors/seed{s}/{chan}.npy`` and the
results to ``results/t4_ae_*.csv`` and ``results/t4_example.png``.

Run:  python -m src.run_autoencoder [--seeds 0 1 2] [--channels P-3 ...]
                                    [--out-dir DIR] [--errors-dir DIR]
                                    [--epochs N] [--summarise-only]
"""

import argparse

from src import run_lstm

SEEDS = (0, 1, 2)


def main(seeds=SEEDS, **kwargs):
    """Run the autoencoder pipeline (same arguments as ``run_lstm.main``)."""
    return run_lstm.main(seeds=seeds, kind="autoencoder", **kwargs)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--seeds", type=int, nargs="+", default=list(SEEDS),
                    help="seeds to train/score (default 0 1 2)")
    ap.add_argument("--channels", nargs="+", default=None, help="chan_ids to run")
    ap.add_argument("--out-dir", default=None, help="where CSVs/plot go (default results/)")
    ap.add_argument("--errors-dir", default=None,
                    help="where error arrays go (default data/processed/t4_errors)")
    ap.add_argument("--epochs", type=int, default=None)
    ap.add_argument("--summarise-only", action="store_true")
    a = ap.parse_args()
    main(seeds=a.seeds, out_dir=a.out_dir, epochs=a.epochs, channels=a.channels,
         err_dir=a.errors_dir, summarise_only=a.summarise_only)
