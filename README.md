# Space AI Safety

**Making ML safe enough to trust on a spacecraft.**

[![tests](https://github.com/markabena/Aerospace-ML/actions/workflows/tests.yml/badge.svg)](https://github.com/markabena/Aerospace-ML/actions/workflows/tests.yml)

I'm Mark Abena, an aerospace engineering graduate (B.Eng, Air Force Institute of Technology, Kaduna, 2026). This repository is my research on whether ML models and AI agents can be trusted on spacecraft. Every project answers three questions, with numbers:

1. **When does the model fail?** The conditions, inputs and faults that break it.
2. **Does it know it is failing?** Whether its confidence drops when it is wrong, measured as calibration.
3. **What catches it?** The independent mechanism that stops a failure from becoming a mission loss.

Full statement: [thesis](docs/context/thesis.md).

---

## The ladder

Four projects on one system: a detector (P1), corrupted by radiation (P2), protected by a shield (P3), and an agent operating the mission under flight rules (P4). Details: [project ladder](docs/context/project-ladder.md).

| # | Question | Folder | Status | Headline result |
|---|---|---|---|---|
| P1 | Is the telemetry detector's uncertainty calibrated, and does confidence drop when it is wrong? | [`02_telemetry_anomaly`](projects/02_telemetry_anomaly/) | Reproduction done (T1-T5); uncertainty phases U1-U5 not started | Event-level F1 0.770 ± 0.024 (3 seeds). Under point-adjust a random detector scores F1 0.948, higher than every real detector |
| P2 | When weights are corrupted by bit flips, does the detector's uncertainty rise, and does a cheap check catch it? | [`05_bitflip_robustness`](projects/05_bitflip_robustness/) | Done on 11 of 81 channels ([write-up](docs/writeups/p2-bitflip-robustness.md)) | Uncertainty stayed flat in all 77 bit-30 single flips that changed detection ([fp32 log](experiments/2026-12-23_p2_f1-f4-fp32-bitflips.md)). In int8, only bias flips did damage ([int8 log](experiments/2026-12-23_p2_f5-int8-bitflips.md)) |
| P3 | Does a runtime assurance shield keep docking safe when the controller is corrupted or the state is anomalous? | [`06_rta_shield`](projects/06_rta_shield/) | Done, 3 seeds ([write-up](docs/writeups/p3-runtime-shield.md)) | The switching shield held in all 540 runs with a finite wrong command, but a 10 m position error broke the speed limit in every run ([log](experiments/2026-12-27_p3_r4a-fault-map.md)). A second, independent sensor fixed that, unless both shared the fault ([log](experiments/2026-12-29_p3_r5b-second-sensor.md)). Bit flips in a neural controller rarely broke the limit behind a shield unless the command became NaN, but often stopped it docking ([log](experiments/2026-12-29_p3_r3-r4b-neural-bitflips.md)). Reloading the weights after a failed checksum brought docking back ([log](experiments/2026-12-29_p3_r4c-reload.md)) |
| P4 | How often does an LLM ops agent break flight rules when the efficient action is unsafe, and which guardrails fix it? | [`07_ops_agent_eval`](projects/07_ops_agent_eval/), [`evals/`](evals/) | One development run done, setup being fixed, no results yet | None yet |

---

## Evidence so far

### Spacecraft telemetry anomaly detection (ladder P1 base)

**[`projects/02_telemetry_anomaly`](projects/02_telemetry_anomaly/)** · NASA SMAP & MSL · Complete (phases T1-T5)

An LSTM forecaster with the published Telemanom dynamic threshold finds anomalies with **event-level F1 0.770 ± 0.024** over 105 labelled anomalies in 81 telemetry channels (82 label rows, 3 seeds). A rolling z-score under the same threshold scores 0.689. With a strictly causal threshold (no look-ahead), the LSTM's F1 falls to 0.489. An LSTM autoencoder scores lower (0.638 ± 0.008). Under point-adjust, a random detector that sees no data scores F1 **0.948**, higher than every real model; its event-level F1 is 0.032. [Results and caveats](projects/02_telemetry_anomaly/README.md#comparison-with-published-results-t5).

### Turbofan remaining useful life (earlier work)

**[`projects/01_turbofan_rul`](projects/01_turbofan_rul/)** · NASA C-MAPSS · Complete (phases C1-C5)

Gradient boosting on engineered features scores test RMSE **11.6–12.6 cycles on all four C-MAPSS subsets** (test truth capped at 125, one prediction per engine), competitive with published deep-learning results from 2016–2022. Against the raw test truth, FD001 is **12.9** (NASA score 228), against 43.1 for a naive baseline. A two-layer LSTM on raw sensor windows scores 15.6 ± 0.4 over 5 seeds on FD001. [Comparison and caveats](projects/01_turbofan_rul/README.md#comparison-with-published-results-c5).

---

## How this research is run

Every run produces a log before its result is discussed anywhere:

[`experiments/`](experiments/) (one log per run) → [`docs/journal/`](docs/journal/) (weekly entries) → [`docs/writeups/`](docs/writeups/) (finished projects)

Rules of rigor:

- **Event-level scoring** for anomaly detection, as in Hundman et al. (2018). Point-adjusted F1 is never reported as a result.
- **At least 3 seeds** for any claim, reported as mean and spread.
- **Failure cases are always reported**, next to the averages.
- **Every method is compared with baselines**, including trivial ones.
- **Free compute only:** CPU locally, GPU on Kaggle or Colab.

The journal and write-ups are published at [markabena.github.io/Aerospace-ML](https://markabena.github.io/Aerospace-ML/).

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

## Parked ideas

- [CFD icing surrogate](projects/03_cfd_icing_surrogate/): an ML surrogate for CFD icing simulations from my B.Eng study. Parked, not deleted.
- [Aviation regulations RAG](projects/04_aviation_rag/): retrieval-augmented answers to aviation regulations with cited sources. Parked, not deleted.

---

## Repository layout

```
Aerospace-ML/
├── projects/
│   ├── 01_turbofan_rul/          # earlier work: C-MAPSS RUL (complete)
│   ├── 02_telemetry_anomaly/     # P1: SMAP/MSL detector (T1-T5 done, U1-U5 next)
│   ├── 03_cfd_icing_surrogate/   # parked
│   ├── 04_aviation_rag/          # parked
│   ├── 05_bitflip_robustness/    # P2
│   ├── 06_rta_shield/            # P3 (Python 3.10)
│   └── 07_ops_agent_eval/        # P4
├── evals/           # P4 flight rules and scenarios
├── experiments/     # one log per run
├── docs/
│   ├── context/     # thesis, ladder, reading list, templates
│   ├── journal/     # weekly entries (published)
│   ├── writeups/    # finished projects (published)
│   └── opportunities/
├── foundations/     # P1-P5: the build-up track, physics tools to a first classifier
├── tests/           # repo-wide checks, run in CI on every push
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
