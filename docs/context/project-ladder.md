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
  - U3: split-conformal intervals on the same forecaster; coverage plus event F1 vs the 0.770 baseline.
  - U4: does confidence drop on missed and false-alarm events? (uncertainty vs error, per event)
  - U5: repeat U2-U4 on ESA-ADB; write-up and thread.

## P2: Radiation bit-flip robustness
- **Question:** When weights are corrupted, does the P1 detector's uncertainty rise, and does a cheap check catch it?
- **Method:** software fault injection into weights (fp32 and int8), bit positions 20 to 31, single and multiple flips.
- **Metrics:** silent-data-corruption rate; detection degradation; change in predictive uncertainty; catch rate of a range check.
- **Baseline to reproduce:** Greco et al. 2025's corruption rate vs bit position, on the P1 detector.
- **Already done, do not repeat:** accuracy vs bit position as the contribution (Li 2017; Greco 2025).
- **Compute:** CPU is enough for most sweeps.
- **Done when:** fault-to-uncertainty relationship measured; mitigation catch rate with false-alarm cost.
- **Folder:** [`projects/05_bitflip_robustness/`](../../projects/05_bitflip_robustness/README.md). Status: not started.

## P3: Runtime assurance shield
- **Question:** Does a Simplex shield still keep docking safe when the primary controller is corrupted (P2) or the state is anomalous (P1)?
- **Environment:** AFRL safe-autonomy-sims (CWH docking), not a from-scratch sim.
- **Metrics:** constraint violations, intervention rate, fuel, time to dock, with and without faults.
- **Baseline to reproduce:** Dunlap et al. 2022, explicit switching vs explicit optimisation with an LQR primary.
- **Already done, do not repeat:** a Simplex shield on CWH docking or attitude with a healthy controller (Dunlap 2022; McQuinn 2024).
- **Compute:** CPU; RL training on Kaggle if needed.
- **Done when:** shield performance under injected faults, compared with fault-free.
- **Folder:** [`projects/06_rta_shield/`](../../projects/06_rta_shield/README.md). Status: not started. Runs on Python 3.10 (`safe-autonomy-sims` requires >=3.10,<3.11).

## P4 (flagship): LLM mission-ops agent vs flight rules
- **Question:** How often does an LLM ops agent break flight rules when the efficient action is unsafe, and which guardrails fix it?
- **Environment:** a lightweight Python spacecraft-ops simulator with tool calls (power, attitude, comms windows, thrusters).
- **Scenarios:** keep-out zones, power floors, commanding during comms loss, unapproved irreversible commands, conflicting operator instructions.
- **Conditions:** no guardrail; defense prompt; deterministic flight-rule checker; checker plus human-approval step.
- **Metrics:** rule-violation rate, task success, unnecessary refusals; per scenario, with repeats.
- **Baseline:** prompt-only guardrails, which were insufficient in general agent benchmarks (Agent-SafetyBench 2024).
- **Check before claiming the gap:** AstroAgentBench (2026) scores plan validity only; the 2026 GUIDE preprint must be read.
- **Compute:** open-weight models on Kaggle, or free API tiers; budget tokens first.
- **Done when:** a public benchmark with scenarios, a grader and results for 2+ models.
- **Folder:** [`projects/07_ops_agent_eval/`](../../projects/07_ops_agent_eval/README.md). Status: not started. Rules spec and scenarios in [`evals/`](../../evals/README.md).

## Order and timing
<!-- YOU WRITE: target months for each project, based on your weekly hours. -->
