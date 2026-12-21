---
date: 2026-12-08
project: P1
question: Can ESA-ADB be obtained legally, anonymously and reproducibly, and does it fit free compute (Kaggle/Colab)?
commit: 49045713dcb94397f2decbcb4d06019debdd7803
compute: cloud CPU container, offline tests only (about 1 s); Zenodo and arXiv were blocked from this container, so no real download or inspect was run
seeds: none (no randomness; access and size check)
status: partial
verdict: Access and licence confirmed (open Zenodo, CC BY 3.0 IGO, no account); download script written and tested offline; uncompressed size and the real archive layout are MISSING until --inspect runs on a machine that can reach Zenodo.
---

# P1 / U1: ESA-ADB access, licence and size

Not a model run. This log records what was checked, from where, and what is
still open, so U5 does not rest on unverified facts. Full source table:
[`data/ESA_ADB.md`](../projects/02_telemetry_anomaly/data/ESA_ADB.md).

## Setup
- **Sources read on 2026-12-08:** Zenodo record pages for v1.0 (12528696) and v2 (15237121); the arXiv v2 paper (2406.17826) through a text extract; the kplabs-pl/ESA-ADB repo README, LICENSE, `mission{1,2}_experiments.py` and `notebooks/data-prep/*_prep_from_raw.py`.
- **Code:** `src/download_esa_adb.py` (new). Standard library only. Pins Zenodo v2 and its published MD5s.
- **Tests:** `tests/test_download_esa_adb.py` (new), 10 checks against a local Range-capable HTTP server with fake zips. No network.
- **Reproduce:** `python tests/test_download_esa_adb.py` and `python -m src.download_esa_adb --inspect` from `projects/02_telemetry_anomaly`.

## Results

### Measured (this session)
- Offline test suite: ALL ESA-ADB DOWNLOAD TESTS PASSED. Root suite `pytest tests/`: 70 passed, 6 skipped (torch-only and empty-project skips).
- MD5 check, path-traversal refusal, lightweight-subset extraction, idempotency and zip64 index parsing all behave as intended on fake archives.

### Read from sources (not measured here)
| Fact | Value | Source |
|---|---|---|
| Hosting / access | Zenodo, open, no account | Zenodo v2 page |
| Data licence | CC BY 3.0 IGO | Zenodo v2 page; paper Sec. 5-6 |
| Code licence | MIT | repo LICENSE |
| Archive sizes | 3.8 + 4.1 + 3.7 GB = 11.6 GB (Mission1/2/3, Zenodo display) | Zenodo v2 page |
| Compressed size in paper | 3.51 GB (M1), 3.81 GB (M2) | paper Table 1 |
| Channels | M1 76 (58 target), M2 100 (47 target) | paper Table 1 |
| Events | M1 200 (118 anomalies), M2 644 (31 anomalies) | paper Table 1 |
| Split | first half train, second half test (M1 test from 2007-01-01, M2 from 2001-10-01, anonymised dates) | repo data-prep scripts; paper pp. 16-17 |
| Authors' hardware advice | 64 GB RAM recommended, 32 GB minimum, for the full pipeline | repo README |

### MISSING
- Uncompressed size of each mission, file counts and the zips' top-level folder name. Needs `--inspect` from a network that reaches zenodo.org.
- Whether Zenodo honours HTTP Range (the inspect mode needs it; it stops instead of falling back to a full download).
- Kaggle and Colab disk and RAM quotas from official docs.

## Baselines
Not applicable: no detector was run. The ladder's baselines (Telemanom, Wu & Keogh one-liner) apply from U5.

## Failure cases
1. **Size discrepancy:** Zenodo shows 3.8 / 4.1 GB, the paper 3.51 / 3.81 GB for Missions 1 / 2. Possibly GiB vs GB, possibly changed files in v2. Unresolved; the MD5 pins the exact v2 files either way.
2. **Pickle payloads:** channel files are pandas pickles. Loading them executes code, so the loader written in U5 must only read MD5-verified archives.
3. **RAM:** the authors' full pipeline needs more RAM than a free Colab or Kaggle session is likely to give (quotas unverified). Mitigation: the `--lightweight` subsets the authors themselves used for Telemanom-ESA.
4. **Network from this container:** zenodo.org and arxiv.org were refused by the egress proxy, so nothing real was downloaded here.

## Verdict
Partial: access and licence support using ESA-ADB in P1 on free compute; the size check is inconclusive until `--inspect` runs.

## Notes
- ESA-ADB's own scoring (corrected event-wise F0.5, alarming precision, ADTQC, affiliation) differs from Hundman event-level scoring; decide in U5 whether to report both.
- A Kaggle competition uses this data (kaggle.com/competitions/esa-adb-challenge); its rules were not readable here and it is not needed, since Zenodo is open.

## Correction (2026-12-21)
Added after the fact; everything above is left as first written. It supersedes `status: partial`, the front-matter verdict, and the first two items under MISSING.

- **Status: complete.** `--inspect` was run on 2026-12-08 on Mark's machine for Missions 1, 2 and 3. The numbers were committed to `data/ESA_ADB.md` in b0e4af3 (PR #33) but not to this log. Script version: 4904571, the only one committed. Runtime: MISSING.
- **Measured sizes**, copied from [`data/ESA_ADB.md`](../projects/02_telemetry_anomaly/data/ESA_ADB.md):

| | Archive (bytes) | Uncompressed contents (bytes) | Files | Channel / telecommand files | Top-level folder |
|---|---|---|---|---|---|
| Mission1 | 3,776,246,073 | 3,776,363,122 | 778 | 76 / 698 | `ESA-Mission1` |
| Mission2 | 4,098,539,932 | 4,099,243,187 | 228 | 100 / 123 | `ESA-Mission2` |
| Mission3 | 3,734,403,444 | 3,734,582,483 | 51 | 48 / 0 | `ESA-Mission3` |
| Mission1 + 2 | 7,874,786,005 | 7,875,606,309 | | | |

- **Disk needed for Mission1 + 2:** about 15.8 GB at peak with the zips kept, about 7.9 GB with `--delete-zip`.
- **HTTP Range:** Zenodo honours it. Inferred from the run finishing, since the script stops on any answer other than 206.
- **Failure case 1 (size discrepancy) is resolved:** GiB vs GB. The archives are 3.52 and 3.82 GiB, within rounding of the paper's 3.51 and 3.81.
- **Still MISSING:** Kaggle and Colab disk and RAM quotas from official docs (looked for again on 2026-12-21, not found in readable form), and the size of the channel pickles once the inner per-channel zips are opened. Check both at the start of U5, before the full download.
- **Verdict:** supports for access, licence and size. The fit on free compute is expected on the authors' lightweight channel subsets, not measured.
