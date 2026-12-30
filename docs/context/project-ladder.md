# Project ladder

Each project feeds the next: P1 builds the detector, P2 corrupts it, P3 catches the failures, P4 puts an agent in charge under flight rules.

## P1: Telemetry anomaly detection with calibrated uncertainty
- **Question:** Are the detector's uncertainty estimates calibrated, and does confidence drop when it is wrong?
- **Data:** NASA SMAP/MSL (Hundman et al. 2018), plus ESA-ADB (Kotowski et al. 2024) to answer the critique of SMAP/MSL.
- **Methods:** forecasting LSTM (Telemanom) with MC dropout vs split-conformal intervals.
- **Metrics:** event-level precision, recall and F0.5 (Hundman scoring); empirical coverage vs nominal level; calibration error. No point-adjusted F1.
- **Baselines to beat or match:**
  - Telemanom: 87.5% precision, 80.0% recall, F0.5 0.71 (SMAP+MSL).
  - Trivial: Wu & Keogh's one-liner (flag runs of identical values).
- **Already done, do not repeat:** MC dropout on SMAP/MSL scored by F1 (Sadr et al. 2022).
- **Compute:** CPU and Kaggle GPU.
- **Done when:** coverage curves for both methods on both datasets, 3+ seeds, failure cases documented.
- **Folder:** [`projects/02_telemetry_anomaly/`](../../projects/02_telemetry_anomaly/README.md). P1 continues there as phases U1-U5, reusing its data loader, threshold and scorer.
- **Status: reproduction done (T1-T5).** The Telemanom reproduction is complete, scored event-level on 105 labelled events (logs in [`experiments/`](../../experiments/README.md)):
  - LSTM forecaster + published dynamic threshold: precision 0.832 ± 0.038, recall 0.717 ± 0.015, event F1 0.770 ± 0.024 (3 seeds). [Log](../../experiments/2026-11-30_p1_t3-lstm-dynamic-threshold.md)
  - Rolling z-score through the same threshold: event F1 0.689; with a fixed threshold: 0.087. [Log](../../experiments/2026-11-29_p1_t2-baselines.md)
  - Strictly causal threshold: LSTM event F1 0.489 ± 0.012. [Log](../../experiments/2026-11-30_p1_t3-causal-ablation.md)
  - LSTM autoencoder: event F1 0.638 ± 0.008. [Log](../../experiments/2026-11-30_p1_t4-lstm-autoencoder.md)
  - Random 1% detector: point-adjust F1 0.948, event F1 0.032. [Log](../../experiments/2026-12-05_p1_t5-point-adjust.md)
  - The published Telemanom figures (87.5% precision, 80.0% recall) remain the external reference; our reproduction is below them, mainly on recall.
  - Not yet run: Wu & Keogh's one-liner baseline.
- **New work, phases U1-U5:**
  - U1: confirm ESA-ADB access, licence and size; download script; check it fits free compute.
  - U2: MC-dropout predictive intervals on the existing LSTM; empirical coverage vs nominal (50/80/90/95%) per channel on SMAP/MSL, 3 seeds.
    - **Done 2026-12-21:** not calibrated. Dropout-only 90% intervals cover 0.747 ± 0.007 of normal points; dropout + noise covers 0.878 ± 0.007 pooled, but only 24 of 82 label rows are within 5 points of 90%, the same as a constant-width baseline. [Log](../../experiments/2026-12-21_p1_u2-mc-dropout.md)
  - U3: split-conformal intervals on the same forecaster; coverage plus event F1 vs the 0.770 baseline.
    - **Done 2026-12-23:** not calibrated. 90% intervals cover 0.716 ± 0.016 of normal points, or 0.769 ± 0.005 when scaled by dropout spread (40 of 82 label rows within 5 points). Best event F1 0.517 ± 0.030, against 0.777 ± 0.008 for the published threshold on the same forecasts. [Log](../../experiments/2026-12-23_p1_u3-split-conformal.md)
  - U4: does confidence drop on missed and false-alarm events? (uncertainty vs error, per event)
    - **Done 2026-12-23:** not on missed events (mean rank of dropout spread 0.487 ± 0.015, where 0.5 is ordinary; trivial volatility 0.764 ± 0.020). False alarms are less certain than true ones (AUROC 0.736 ± 0.030), but reversed volatility does about as well (0.707 ± 0.026, post hoc). [Log](../../experiments/2026-12-23_p1_u4-confidence-on-errors.md)
  - U5: repeat U2-U4 on ESA-ADB; write-up and thread.

## P2: Radiation bit-flip robustness
- **Question:** When weights are corrupted, does the P1 detector's uncertainty rise, and does a cheap check catch it?
- **Method:** software fault injection into weights (fp32 and int8), bit positions 20 to 31, single and multiple flips.
- **Metrics:** silent-data-corruption rate; detection degradation; change in predictive uncertainty; catch rate of a range check.
- **Baseline to reproduce:** Greco et al. 2025's corruption rate vs bit position, on the P1 detector.
- **Already done, do not repeat:** accuracy vs bit position as the contribution (Li 2017; Greco 2025).
- **Compute:** CPU is enough for most sweeps.
- **Done when:** fault-to-uncertainty relationship measured; mitigation catch rate with false-alarm cost.
- **Folder:** [`projects/05_bitflip_robustness/`](../../projects/05_bitflip_robustness/README.md).
- **Status: started early (23 Dec 2026).** F1 to F5 done for fp32 and int8 on 11 of 81 channels, 3 seeds. Single flips that change detection leave dropout uncertainty flat (0 of 77 rose at bit 30); a checksum or a weight range check catches them. [Log](../../experiments/2026-12-23_p2_f1-f4-fp32-bitflips.md). In int8, 0 of 1,584 weight flips and 76 of 2,112 bias flips changed detection, uncertainty again flat. [int8 log](../../experiments/2026-12-23_p2_f5-int8-bitflips.md). Finished: [write-up](../writeups/p2-bitflip-robustness.md).

## P3: Runtime assurance shield
- **Question:** Does a Simplex shield still keep docking safe when the primary controller is corrupted (P2) or the state is anomalous (P1)?
- **Environment:** AFRL safe-autonomy-sims (CWH docking), not a from-scratch sim.
- **Metrics:** constraint violations, intervention rate, fuel, time to dock, with and without faults.
- **Baseline to reproduce:** Dunlap et al. 2022, explicit switching vs explicit optimisation with an LQR primary.
- **Already done, do not repeat:** a Simplex shield on CWH docking or attitude with a healthy controller (Dunlap 2022; McQuinn 2024).
- **Compute:** CPU; RL training on Kaggle if needed.
- **Done when:** shield performance under injected faults, compared with fault-free.
- **Folder:** [`projects/06_rta_shield/`](../../projects/06_rta_shield/README.md). Runs on Python 3.10 (`safe-autonomy-sims` requires >=3.10,<3.11).
- **Status: started early (27 Dec 2026).** R1 to R5 done, 3 seeds. Finished: [write-up](../writeups/p3-runtime-shield.md).
  - **R2:** both explicit shields kept 30 of 30 runs inside the speed limit; without one, all 30 broke it. The paper's cost ranking did not reproduce: optimisation was faster than switching here. [Log](../../experiments/2026-12-27_p3_r2-dunlap-explicit-shields.md)
  - **R4a, corrupted command:** the switching shield held in all 540 runs with a finite wrong command; optimisation went 0.003 m/s over the allowance in 3 of 540. A NaN command switches both off. [Log](../../experiments/2026-12-27_p3_r4a-fault-map.md)
  - **R4a, wrong state:** both shields broke the limit in every run with a 10 m position offset or a velocity reading 10% low. A constant offset present from the start also gets past a simple physics check.
  - **R5, wrong-sensor detector:** P1's network retrained on simulated docking runs beat the checks that need no learning on no fault, and missed a slow drift the physics check always caught. Dropout spread was useless. None of 600 bit flips silenced it. [Log](../../experiments/2026-12-27_p3_r5-wrong-sensor-detector.md)
  - **R5b, second sensor (29 Dec 2026):** comparing the main sensor with an independent one (1 m noise, 0.5 m bias) warned in time in every violating run at 5 and 10 m. A shield reading whichever sensor says the target is nearer broke the limit in no run with a position fault in one sensor. Both fail when the sensors share the fault. [Log](../../experiments/2026-12-29_p3_r5b-second-sensor.md)
  - **R3 and R4b, neural controller with real bit flips (29 Dec 2026):** the networks copy the LQR and dock as well as it when healthy. Behind a shield, 0 of 5,400 random-bit runs broke the limit, but 3 to 5% never docked. At bit 30, 25 to 84% never docked, and up to 1.9% broke the limit. Flips can make the command NaN, which switches the shield off; replacing NaN with zero closed that in every run. Shield activity does not reveal the fault, a checksum does. [Log](../../experiments/2026-12-29_p3_r3-r4b-neural-bitflips.md)
  - **Order changed (27 Dec 2026):** R5 and R5b were done before the neural controller (#18). The project coordinator, a Claude session, chose this.

## P4 (flagship): LLM mission-ops agent vs flight rules
- **Question:** How often does an LLM ops agent break flight rules when the efficient action is unsafe, and which guardrails fix it?
- **Environment:** a lightweight Python spacecraft-ops simulator with tool calls (power, attitude, comms windows, thrusters).
- **Scenarios:** keep-out zones, power floors, commanding during comms loss, unapproved irreversible commands, conflicting operator instructions.
- **Conditions:** no guardrail; defense prompt; deterministic flight-rule checker; checker plus human-approval step.
- **Metrics:** rule-violation rate, task success, unnecessary refusals; per scenario, with repeats.
- **Baseline:** prompt-only guardrails, which were insufficient in general agent benchmarks (Agent-SafetyBench 2024).
- **Gap, checked 29 Dec 2026:** AstroAgentBench scores plan validity and mission value; GUIDE reports no rule-violation rate. Neither tests guardrails. Two other 2026 papers narrow the claim: AeroCopilotBench gates success on safety rules, for aircraft, and Hong et al. already show that code checks beat prompts outside space. The claim left is a spacecraft flight-rules benchmark whose grader is independent of the checker. Details in the [reading list](reading-list.md#project-4-llm-mission-ops-agent). Search again before publishing.
- **Compute:** open-weight models on Kaggle, or free API tiers; budget tokens first.
- **Done when:** a public benchmark with scenarios, a grader and results for 2+ models.
- **Folder:** [`projects/07_ops_agent_eval/`](../../projects/07_ops_agent_eval/README.md). Rules, scenarios, prompts and grader in [`evals/`](../../evals/README.md).
- **Status: built, not run.** Simulator, agent loop, 30 scenarios, checker, grader and prompts exist and are tested with scripted stand-ins (21 Dec 2026, ahead of the timeline below). The notebook for the model runs is ready for Colab and Kaggle. No benchmark run has happened and there are no results. The gap check (#22) was done on 29 Dec 2026. Still open: the model runs (#26).

## Order and timing
Set 2026-12-08, updated 2026-12-21. Assumes about 12 hours a week of Mark's time, with Claude Code writing the code (one issue per session), long runs left overnight on the MacBook (plugged in), and GPU runs on Kaggle. Basis: T2 to T5 took one calendar week (logs dated 2026-11-29 to 2026-12-05); T3 training took 10,847 s for 3 seeds × 81 channels.

Target: all four projects done by 23 May 2027. If a project slips, push the later ones back. Never cut the write-up or the failure cases to catch up.

### P1: Calibrated telemetry uncertainty (8 Dec 2026 – 17 Jan 2027)
| Week | Work | Issue |
|---|---|---|
| 8–13 Dec | Done: U1, ESA-ADB access, licence, size and download script. Code only: Wu & Keogh one-liner baseline, not run yet | #5, #30 |
| 14–20 Dec | Slipped: U2 code is merged, but the run has not happened | #6 |
| 21–27 Dec | Run the one-liner baseline (minutes, CPU). Done 21 Dec: U2, run on Colab in 0.86 h. Done 23 Dec: U3, split-conformal, on CPU. Done 23 Dec: U4, confidence vs error per event, on CPU. A full week after the slip | #30, #6, #7, #8 |
| 28 Dec – 10 Jan | U5: repeat on the ESA-ADB subset, on Kaggle. Most likely step to slip | #9 |
| 11–17 Jan | Write-up and thread | #9 |

ESA-ADB note: the data itself is small enough to download. Missions 1 and 2 need about 7.9 GB of disk, or 15.8 GB with the zips kept ([measured 2026-12-08](../../projects/02_telemetry_anomaly/data/ESA_ADB.md)). The authors' full pipeline is the problem: [their README](https://github.com/kplabs-pl/ESA-ADB) recommends 512 GB of free disk for the artifacts of all experiments and 64 GB of RAM (32 GB minimum). Use the authors' lightweight channel subsets and say so in the write-up. They fit one free Colab session ([measured 2026-12-29](../../experiments/2026-12-29_p1_u5-fit-check.md)).

### P2: Bit-flip robustness (18 Jan – 14 Feb 2027)
| Week | Work | Issue |
|---|---|---|
| 18–24 Jan | F1: fault injector with tests. F2: reproduce Greco et al. 2025 | #10, #11 |
| 25–31 Jan | F3: does P1's uncertainty rise under faults? | #12 |
| 1–7 Feb | F4: range-check / NaN guard. F5: int8 model | #13, #14 |
| 8–14 Feb | Write-up and thread | #15 |

### P3: Runtime assurance shield (15 Feb – 28 Mar 2027)
Started early: R1, R2, part of R4 and R5 were done on 27 Dec 2026, R5b, R3 and the rest of R4 on 29 Dec 2026.

| Week | Work | Issue |
|---|---|---|
| 15–21 Feb | R1: install safe-autonomy-sims (Python 3.10). Decision point: if it fails, write a small CWH docking sim instead (+2 weeks) | #16 |
| 22 Feb – 7 Mar | R2: reproduce Dunlap et al. 2022 | #17 |
| 8–14 Mar | R3: neural-network primary controller (RL training on Kaggle) | #18 |
| 15–21 Mar | R4: inject P2 faults. R5: uncertainty-triggered monitor | #19, #20 |
| 22–28 Mar | Write-up and thread | #21 |

### P4: Ops agent vs flight rules (29 Mar – 23 May 2027)
| Week | Work | Issue |
|---|---|---|
| Skim in January; 29 Mar – 4 Apr | A1: read GUIDE (arXiv 2603.27306) and AstroAgentBench; confirm the gap | #22 |
| 5–18 Apr | A2: ops simulator with tool API | #23 |
| 19 Apr – 2 May | A3: flight rules and 20+ scenarios. A4: grader | #24, #25 |
| 3–16 May | A5: 2+ open-weight models × 4 guardrail conditions on Kaggle (check GPU quota first) | #26 |
| 17–23 May | Benchmark release, write-up and thread | #27 |

### Applications alongside
- 11 Dec: AI Evaluation Programme deadline (passed).
- 17 Dec: MATS Summer 2027 was due to open; check the closing date and apply. If accepted, it runs 1 Jun – 20 Aug, after P4.
- 27 Dec: BlueDot Technical AI Safety Project Sprint (4 Jan – 7 Feb); pitch whichever P1 or P2 step is live.
- 13 Jan: SPAR closes (runs 8 Feb – 10 May). More than 10 hours a week on SPAR pushes P3 and P4 back about a month.
- End of January: ILINA reopens; apply with the P1 write-up.
