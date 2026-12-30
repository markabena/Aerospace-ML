# Obtaining the ESA Anomalies Dataset (ESA-ADB)

Used from P1 phase U5. Raw data is **not committed**; one command fetches it.
Facts below were checked on 2026-12-08 against the sources linked; anything
not confirmed there is marked unverified.

## Source

| Item | Value | Source |
|---|---|---|
| Hosting | Zenodo record 15237121, "ESA Anomaly Dataset", v2, published 2025-04-17 (concept DOI 10.5281/zenodo.12528695; v1.0 is record 12528696, 2024-06-25) | [Zenodo v2](https://zenodo.org/records/15237121), [concept DOI](https://doi.org/10.5281/zenodo.12528695) |
| Access | Open, anonymous HTTPS. No account, token or terms to accept | Zenodo record |
| Data licence | CC BY 3.0 IGO (attribution required; commercial use allowed) | Zenodo record; paper Sec. 5-6 |
| Code licence | MIT (benchmark code, fork of TimeEval) | [repo LICENSE](https://github.com/kplabs-pl/ESA-ADB/blob/main/LICENSE) |
| Files | `ESA-Mission1.zip` 3.8 GB, `ESA-Mission2.zip` 4.1 GB, `ESA-Mission3.zip` 3.7 GB; 11.6 GB total (Zenodo's rounded display) | Zenodo record |
| MD5 | in `src/download_esa_adb.py`, copied from the Zenodo page | Zenodo record |
| Paper | Kotowski et al., DMLR 2026; arXiv v2 2025-08-17 | [arXiv:2406.17826](https://arxiv.org/abs/2406.17826), [DMLR PDF](https://data.mlr.press/assets/pdf/v03-23.pdf) |

The paper (Table 1) gives compressed sizes of 3.51 GB (Mission1) and 3.81 GB
(Mission2). Zenodo shows 3.8 and 4.1 GB. The gap is GiB vs GB: the measured
archives below are 3.52 GiB and 3.82 GiB, within rounding of the paper's figures.

### Measured sizes (`--inspect`, run 2026-12-08 on Mark's machine)

Read from each zip's central directory with HTTP Range requests; nothing was
downloaded or unpacked.

| | Archive (bytes) | Uncompressed contents (bytes) | Files | Channel / telecommand files | Top-level folder |
|---|---|---|---|---|---|
| Mission1 | 3,776,246,073 | 3,776,363,122 | 778 | 76 / 698 | `ESA-Mission1` |
| Mission2 | 4,098,539,932 | 4,099,243,187 | 228 | 100 / 123 | `ESA-Mission2` |
| Mission3 | 3,734,403,444 | 3,734,582,483 | 51 | 48 / 0 | `ESA-Mission3` |
| Mission1 + 2 | 7,874,786,005 | 7,875,606,309 | | | |

Uncompressed is almost equal to compressed because the outer zip mostly holds
files that are already compressed (each `channels/channel_N.zip` and
`telecommands/<name>.zip` is its own zip). So extracting the outer archive
yields about 7.9 GB for Mission1 + 2. Channel and telecommand counts match
paper Table 1. The size of the pickles once the inner per-channel zips are
opened is **not measured**: the central directory of the outer zip does not
show it.

## What is in it (paper Table 1, p. 6; Mission3 is not in the benchmark)

| | Mission1 | Mission2 |
|---|---|---|
| Channels (target / non-target) | 76 (58 / 18) | 100 (47 / 53) |
| Telecommands | 698 | 123 |
| Span (anonymised) | 14 years | 3.5 years |
| Annotated events | 200: 118 anomalies, 78 rare nominal events, 4 comm gaps | 644: 31 anomalies, 613 rare nominal events |
| Annotated points | 1.80% | 0.58% (text on p. 7 says 0.57%) |
| Data points | 774,856,895 | 776,734,364 |
| Lightweight subset | channel_41 to channel_46 (6) | channel_18 to channel_28 (11) |
| Resampling in benchmark | 30 s (0.033 Hz) | 18 s (0.056 Hz) |

Timestamps are irregular; the authors resample. Split: first half train,
second half test. Mission1 trains on up to 84 months (test from 2007-01-01,
anonymised dates), Mission2 on up to 21 months (test from 2001-10-01), with
shorter training prefixes (3/10/21/42 and 1/5/10 months) also benchmarked.
Split dates are from the repo's `notebooks/data-prep/*_prep_from_raw.py`.

## How to get it

From `projects/02_telemetry_anomaly` (standard library only, nothing to install):

```
python -m src.download_esa_adb --inspect                 # sizes from the zip index, a few MB
python -m src.download_esa_adb                           # Mission1 + Mission2, about 7.9 GB of zips
python -m src.download_esa_adb --lightweight --delete-zip  # subsets only, zips removed afterwards
```

Each zip is checked against Zenodo's MD5 before extraction. Extraction
refuses `..` and absolute paths. Re-running is safe.

## Expected layout (from the repo's data-prep scripts)

```
data/raw/esa_adb/
├── zips/ESA-Mission{1,2}.zip     (removed with --delete-zip)
└── ESA-Mission1/                 (top-level folder name confirmed by --inspect)
    ├── channels/channel_N.zip    (one pandas pickle per channel, zip-compressed)
    ├── telecommands/<name>.zip
    ├── labels.csv                (ID, Channel, StartTime, EndTime)
    ├── anomaly_types.csv
    └── telecommands.csv
```

**Safety:** channel files are pickles (`pd.read_pickle` in the ESA-ADB repo).
Unpickling runs code. Only load files from a zip that passed the MD5 check.

## Free compute fit

- **Disk:** the zips are 7.87 GB for the two benchmark missions and the
  extracted outer contents another 7.88 GB (measured, see above), so about
  15.8 GB peak with zips kept, about 7.9 GB with `--delete-zip`. Kaggle
  and Colab disk quotas are not confirmed from official docs here: **unverified**.
  One free Colab session on 2026-12-29 had about 120 GB free and 13.6 GB of RAM; the
  lightweight channels of both missions fit it with a peak of 1.5 GB of memory
  ([log](../../../experiments/2026-12-29_p1_u5-fit-check.md)).
- **RAM:** the authors recommend 64 GB (32 GB minimum) for their full
  pipeline, which preprocesses all channels to CSV. Free Colab and Kaggle
  sessions have less. Plan U5 on the lightweight subsets (6 and 11 channels),
  as the authors did for their Telemanom-ESA and DC-VAE runs.
- **Network:** Colab has internet by default. Kaggle notebooks need internet
  turned on in settings (which may need a verified account: unverified).

## Scoring note

ESA-ADB's own pipeline uses corrected event-wise F0.5, alarming precision,
ADTQC and modified affiliation metrics (paper Table 2). For U5 we keep
Hundman event-level scoring for comparability with U2-U4 and may add the
ESA metrics. No point-adjusted F1.

## Citation

K. Kotowski, C. Haskamp, J. Andrzejewski, B. Ruszczak, J. Nalepa, D. Lakey,
P. Collins, J. Martinez-Heras, G. De Canio. "European Space Agency Dataset
and Benchmark for Real-World Anomaly Detection in Spacecraft Time Series".
DMLR, 2026. arXiv:2406.17826.

## Running U5
[`notebooks/u5_esa_adb.ipynb`](../notebooks/u5_esa_adb.ipynb) does everything on a Colab T4: it
prepares the data, trains, forecasts and scores. It takes several sessions; **Run all** carries on
where the last one stopped. The rules are in the
[plan](../../../docs/superpowers/plans/2026-12-30-telemetry-u5-esa-adb.md). By hand, from the
project folder: `python -m src.run_esa_forecast --grid GRID --out OUT`, then
`python -m src.run_esa_summary --grid GRID --out OUT` (CPU only).
