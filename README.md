# Aerospace ML

**Machine learning for flight hardware: predicting engine failures, analysing flight data, and building the physics tools underneath.**

[![tests](https://github.com/markabena/Aerospace-ML/actions/workflows/tests.yml/badge.svg)](https://github.com/markabena/Aerospace-ML/actions/workflows/tests.yml)

I'm Mark Abena, an aerospace engineering graduate (B.Eng, Air Force Institute of Technology, Kaduna, 2026). This repository is my working portfolio for applied ML in aerospace. It holds two flagship projects on NASA data, predictive maintenance for turbofan engines and anomaly detection in spacecraft telemetry, and a foundations track of five tools that build up to it, from rocket equations to a trained classifier.

Every project here follows the same rules:

- **Checked against reference values.** Physics results are compared with published numbers, and those checks run in CI.
- **Honest about data.** Real datasets are cited. Simulated data is labelled as simulated.
- **Reproducible.** One `requirements.txt` and a test suite that runs on every push.

---

## Flagship: Turbofan Remaining Useful Life Prediction

**[`projects/01_turbofan_rul`](projects/01_turbofan_rul/)** · NASA C-MAPSS · ✅ Complete (phases C1–C5)

**Headline result:** gradient boosting on engineered features scores test RMSE **11.6–12.6 cycles on all four C-MAPSS subsets** (test truth capped at 125, one prediction per engine), competitive with published deep-learning results from 2016–2022. Against the raw test truth, FD001 is **12.9** (NASA score 228), against 43.1 for a naive baseline. [Comparison and caveats](projects/01_turbofan_rul/README.md#comparison-with-published-results-c5).

This project predicts how many cycles an aircraft engine has left before failure, using run-to-failure sensor data. Errors are not symmetric: over-predicting remaining life keeps a failing engine in service. The evaluation is built around that.

Work so far:

- **Data pipeline** for C-MAPSS's headerless, whitespace-padded format, tested against mock files that reproduce its quirks.
- **RUL labelling** with a piecewise-linear cap at 125 cycles, so the model isn't trained to see degradation before it starts.
- **116 engineered features**: rolling means, standard deviations and trend slopes over 5- and 20-cycle windows, plus deviation from each engine's own baseline. The best engineered feature reaches |r| = 0.819 with RUL, against 0.775 for the best raw sensor.
- **Data-driven sensor selection** that catches `sensor_6`, a sensor with non-zero variance but only two distinct values across 20,631 rows.
- **Leakage tests** that prove no rolling window crosses between engines or looks forward in time.
- **Baseline models scored the way the benchmark scores**: one prediction per test engine at its last seen cycle, RMSE plus NASA's asymmetric score (late predictions cost more). Model selection uses engine-grouped cross-validation on simulated truncations, so the test set is touched once.
- **Cap ablation**: training without the 125-cycle cap pushes test RMSE from 12.9 to 22.7 and the NASA score from 228 to 4,908.
- **All four subsets**: the same pipeline runs on FD002–FD004. For the six-flight-condition subsets, sensors are z-scored within each condition (KMeans, fitted on train only), which cuts the capped-truth error by about a third.

- **LSTM comparison (C4)**: a two-layer PyTorch LSTM on raw 30-cycle sensor windows scores test RMSE 15.6 ± 0.4 over 5 seeds on FD001. Gradient boosting on the engineered features still wins, most clearly near failure.

- **Benchmark comparison (C5)**: results set against four published C-MAPSS models (CNN 2016, LSTM 2017, DCNN 2018, DAST transformer 2022), with every source linked. It shows that FD002/FD004 comparisons hinge on whether the test truth is capped, which papers rarely state, and how to infer it from a simple RMSE floor.

Next: prediction intervals and a cross-subset transfer test (see the project's [What I'd do next](projects/01_turbofan_rul/README.md#what-id-do-next)).

---

## Flagship: Spacecraft Telemetry Anomaly Detection

**[`projects/02_telemetry_anomaly`](projects/02_telemetry_anomaly/)** · NASA SMAP & MSL · ✅ Complete (phases T1–T5)

**Headline result:** an LSTM forecaster with the published Telemanom dynamic threshold finds anomalies with **event-level F1 0.770 ± 0.024** over 105 labelled anomalies in 81 telemetry channels (82 label rows, 3 seeds). Each anomaly counts once, and every false alarm counts against it. A rolling z-score under the same threshold scores 0.689. With a strictly causal threshold (no look-ahead), the LSTM's F1 falls to 0.489. [Results and caveats](projects/02_telemetry_anomaly/README.md#comparison-with-published-results-t5).

This project detects anomalies in real spacecraft telemetry, one channel at a time. The emphasis is on honest evaluation:

- **One scoring rule for every method**: event-level precision, recall and F1, as in Hundman et al. (2018), with point-wise F1 reported next to it.
- **Four detectors compared under the same threshold**: rolling z-score, Isolation Forest, an LSTM forecaster and an LSTM autoencoder. The autoencoder scores lower (0.638 ± 0.008).
- **The published threshold, ported and checked**: our port reproduces the authors' released 2018 run on all 82 label rows once two documented differences are switched back.
- **What its look-ahead is worth**: an ablation with a strictly causal threshold costs 0.28 event F1.
- **Why point-adjust scores mislead**: under point-adjust, a random detector that sees no data scores F1 **0.948**, higher than every real model. Its event-level F1 is 0.032. Published point-adjust results (F1 0.805–0.967) are set next to it, every source linked.

---

## Foundations Track

**[`foundations/`](foundations/)** holds five tools built in sequence. Each one adds a skill the capstone needs.

| # | Project | What it does | Result |
|---|---------|--------------|--------|
| P1 | [Rocket Performance Evaluator](foundations/p1_rocket_performance/) | Δv, burn time, TWR and apogee from vehicle parameters, with GO/ABORT checks | Tsiolkovsky and energy-method models |
| P2 | [Orbital Parameter Calculator](foundations/p2_orbital_parameters/) | Circular and elliptical orbits via vis-viva | Matches ISS, GEO and GTO reference values |
| P3 | [Flight Data Analyser](foundations/p3_flight_data_analyser/) | Cleans noisy ascent telemetry and detects max-Q, throttle-down and MECO | Max-Q 28.0 kPa at T+54 s |
| P4 | [Flight Visualiser](foundations/p4_flight_visualiser/) | Annotated four-panel ascent profile | See below |
| P5 | [Engine Health Monitor](foundations/p5_engine_health_monitor/) | Random forest that flags degraded engines from static-fire sensors | 90% of degraded engines caught; 98% accuracy vs an 85% baseline |

![Simulated Falcon 9 first-stage ascent profile](foundations/p4_flight_visualiser/Flight_Ascent_Profile.png)

---

## Roadmap

| # | Project | Domain | Status |
|---|---------|--------|--------|
| 01 | [Turbofan RUL Prediction](projects/01_turbofan_rul/) | Predictive maintenance | ✅ Complete (C1–C5) |
| 02 | [Spacecraft Telemetry Anomaly Detection](projects/02_telemetry_anomaly/) | Flight operations (NASA SMAP/MSL) | ✅ Complete (T1–T5) |
| 03 | [CFD Icing Surrogate Model](projects/03_cfd_icing_surrogate/) | Aerodynamics | 🟡 Planned |
| 04 | [Aviation Regulations RAG Assistant](projects/04_aviation_rag/) | LLMs for aviation compliance | 🟡 Planned |

---

## Repository Layout

```
Aerospace-ML/
├── projects/        # Main ML projects, one self-contained folder each
├── foundations/     # P1–P5: the build-up track, physics tools to a first classifier
├── tests/           # Repo-wide checks, run in CI on every push
├── docs/            # Learning log
└── requirements.txt
```

## Run It

Requires **Python 3.11**.

```bash
git clone https://github.com/markabena/Aerospace-ML.git
cd Aerospace-ML
pip install -r requirements.txt
pytest                      # runs every check in the repo
```

Each project's README explains how to run it on its own. The turbofan project needs the NASA dataset; see its [data guide](projects/01_turbofan_rul/data/README.md).

**Stack:** Python · NumPy · pandas · scikit-learn · matplotlib · pytest · MATLAB (via CSV interchange)

---

MIT License. See [LICENSE](LICENSE).
