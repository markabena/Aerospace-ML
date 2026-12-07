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

## P2: Radiation bit-flip robustness
- **Question:** When weights are corrupted, does the P1 detector's uncertainty rise, and does a cheap check catch it?
- **Method:** software fault injection into weights (fp32 and int8), bit positions 20 to 31, single and multiple flips.
- **Metrics:** silent-data-corruption rate; detection degradation; change in predictive uncertainty; catch rate of a range check.
- **Baseline to reproduce:** Greco et al. 2025's corruption rate vs bit position, on the P1 detector.
- **Already done, do not repeat:** accuracy vs bit position as the contribution (Li 2017; Greco 2025).
- **Compute:** CPU is enough for most sweeps.
- **Done when:** fault-to-uncertainty relationship measured; mitigation catch rate with false-alarm cost.

## P3: Runtime assurance shield
- **Question:** Does a Simplex shield still keep docking safe when the primary controller is corrupted (P2) or the state is anomalous (P1)?
- **Environment:** AFRL safe-autonomy-sims (CWH docking), not a from-scratch sim.
- **Metrics:** constraint violations, intervention rate, fuel, time to dock, with and without faults.
- **Baseline to reproduce:** Dunlap et al. 2022, explicit switching vs explicit optimisation with an LQR primary.
- **Already done, do not repeat:** a Simplex shield on CWH docking or attitude with a healthy controller (Dunlap 2022; McQuinn 2024).
- **Compute:** CPU; RL training on Kaggle if needed.
- **Done when:** shield performance under injected faults, compared with fault-free.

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

## Order and timing
<!-- YOU WRITE: target months for each project, based on your weekly hours. -->
