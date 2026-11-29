# Obtaining the SMAP/MSL telemetry dataset

The raw data is **not committed to this repository**. One command fetches it.

## Source

NASA SMAP (Soil Moisture Active Passive) and MSL (Mars Science Laboratory)
telemetry with expert-labelled anomalies, released with the Telemanom paper
(Hundman et al., 2018). The original S3 link
(`https://s3-us-west-2.amazonaws.com/telemanom/data.zip`) now returns 403,
so we use a public Kaggle mirror:

Kaggle dataset id: `patrickfleith/nasa-anomaly-detection-dataset-smap-msl`

The labels file is byte-identical (ignoring CR) to
<https://raw.githubusercontent.com/khundman/telemanom/master/labeled_anomalies.csv>.

## How to get it

From `projects/02_telemetry_anomaly`:

```
python -m src.download
```

This downloads about 82 MB (about 260 MB extracted) anonymously through
`kagglehub`, then copies only the files we need into `data/raw/`. It is safe
to re-run: a complete copy is left alone.

## Expected files

```
data/raw/
├── train/*.npy              (82 channel files)
├── test/*.npy               (82 channel files)
└── labeled_anomalies.csv    (82 rows, 81 labelled channels)
```

There are 82 channel files but 81 labelled channels: P-2 has two label rows,
and T-10 has files but no label row (see
`results/t1_file_label_check.csv`).

The download also contains the original authors' model outputs
(`2018-05-19_*`). We do not copy or use them.

## Notes

- Arrays are `(n_timesteps, n_features)`; column 0 is the telemetry value,
  the rest are one-hot command flags.
- Labels: `anomaly_sequences` holds index pairs into the test array,
  inclusive at both ends.
- Limitation: the Telemanom README says values are pre-scaled to (-1, 1)
  using the **test set's** min/max. That is a property of the published
  data and we cannot undo it.

## Citation

K. Hundman, V. Constantinou, C. Laporte, I. Colwell, T. Soderstrom (2018).
"Detecting Spacecraft Anomalies Using LSTMs and Nonparametric Dynamic
Thresholding", KDD 2018.
