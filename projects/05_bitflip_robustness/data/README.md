# Data for 05_bitflip_robustness

No new dataset. This project reuses the NASA SMAP/MSL data and the trained detector from [`02_telemetry_anomaly`](../../02_telemetry_anomaly/README.md); see [its data guide](../../02_telemetry_anomaly/data/README.md).

Raw data is never committed. Download scripts, if any are needed, are documented here.

## Trained weights
The sweep reads P1's U2 weights from `projects/02_telemetry_anomaly/data/processed/u2_mc/seed<S>/<channel>/model.pt`. They are not in git. Copy them from Mark's Google Drive, `MyDrive/aerospace_u2/u2_mc/`, or retrain with P1's `python -m src.run_mc_dropout`.

Channels used: P-1, E-7, D-1, A-4, G-3, D-11, A-6, M-2, M-5, D-14, F-8.
