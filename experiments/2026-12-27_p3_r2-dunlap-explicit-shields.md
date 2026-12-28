---
date: 2026-12-27
project: P3
question: Do AFRL's explicit switching and explicit optimisation shields reproduce Dunlap et al. 2022 on 3D docking with an LQR primary?
commit: e138a05
compute: Claude Code cloud container, 4 CPU cores, 23 s
seeds: [0, 1, 2]
status: complete
verdict: Safety reproduced, cost ranking not. Without a shield 30 of 30 runs broke the speed limit; with either shield none did. The paper has optimisation 3.25 times slower than switching; here it was faster (0.170 against 0.312 ms per call).
---

# P3 / R1 and R2: AFRL's docking shields with a healthy controller

## Setup
- **Plan, written before the runs:** [R1, R2 and R4a plan](../docs/superpowers/plans/2026-12-27-rta-shield-r1-r4a.md). It lists what I had already seen while checking the install, including one timing.
- **Install (R1):** `safe-autonomy-sims` 4.2.3 installs from PyPI on Python 3.10.20, and its docking environment ran to the end of an episode with random actions (62 steps, "Max Velocity Violation"). The runs use only its shield library, `run-time-assurance` 1.18.5.
- **Licence:** the licence file of all three AFRL packages reads, in full, "This software is government owned." It grants no stated rights. We install them as a dependency and copy none of their code.
- **Problem:** 3D Clohessy-Wiltshire docking with the paper's constants and 1 s Euler steps. Start at 9.85 km and 0.866 m/s in random directions, 10 starts per seed, up to 6,000 s.
- **Primary:** LQR with Q = 0.05·I, R = 1000·I. The paper does not give its gains, so its trajectories cannot be matched exactly.
- **Reproduce:** from `projects/06_rta_shield`: `python -m src.run_r2`, then `python -m src.summarise`.

## Results
Mean ± SD over 3 seeds of 10 runs. Sources: [`r2_summary.csv`](../projects/06_rta_shield/results/r2_summary.csv), [`r2_timing.csv`](../projects/06_rta_shield/results/r2_timing.csv).

| | No shield | Switching | Optimisation |
|---|---|---|---|
| Runs that broke a limit by more than 0.01 m/s | 30 of 30 | 0 of 30 | 0 of 30 |
| Worst excess over a limit (m/s) | 34.9 | below 0 | 0.0002 |
| Steps with an intervention | none | 49.6 ± 1.1% | 88.6 ± 0.1% |
| Velocity change used (m/s) | 179.2 ± 3.1 | 148.4 ± 3.6 | 53.5 ± 1.5 |
| Time to reach the target (s) | 1,831 ± 135 | 1,823 ± 43 | 1,668 ± 47 |
| Time per call (ms, 20 repeats) | not measured | 0.312 ± 0.060 | 0.170 ± 0.008 |

## Pass criteria
| Criterion | Result |
|---|---|
| (a) every unshielded run breaks the limit | Pass |
| (b) no shielded run exceeds a limit by more than 0.01 m/s | Pass |
| (c) optimisation costs more per call than switching | **Fail**: 0.54 times, not 3.25 times |

## Baselines
- **Dunlap et al. 2022** ([paper](https://arxiv.org/abs/2110.00447)): all four shields safe; switching 1.00, optimisation 3.25. From the paper, not re-run with its original code.
- **No shield (trivial):** in the table.

## Failure cases
1. **Cost ranking.** The current library is not the paper's code. Its switching shield makes an uncompiled prediction and several separate compiled calls, and its optimiser compiles the constraint step. Expected cause, not tested. The number says nothing about flight processors.
2. **The implicit optimisation shield crashes** on the first call with default settings in the installed versions (`TracerArrayConversionError`). It runs only with compilation off. It was not needed here.
3. **Switching burns 2.8 times the velocity change of optimisation**, because it alternates between full approach and the stop controller.

## Verdict
Supports the paper on safety, contradicts it on relative cost for this version of the library.

## Notes
The implicit shields were not run: the ladder asks only for the explicit pair.
