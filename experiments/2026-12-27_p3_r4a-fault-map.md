---
date: 2026-12-27
project: P3
question: Which corrupted commands and which wrong state estimates break AFRL's explicit docking shields, and does a simple physics check notice in time?
commit: e138a05 (main run); the noise-free check was added in the commit that adds this log
compute: Claude Code cloud container, 4 CPU cores, 9 min; noise-free check 3 min
seeds: [0, 1, 2]
status: complete
verdict: The switching shield held for every finite corrupted command (0 of 540 runs broke the limit); optimisation let 3 of 540 through by at most 0.003 m/s over the allowance. A wrong state broke both, in 100% of runs for a 10 m position offset or a velocity reading 10% low. NaN commands switch both shields off.
---

# P3 / R4a: what breaks a docking shield

## Setup
- **Plan, written before the run:** [R1, R2 and R4a plan](../docs/superpowers/plans/2026-12-27-rta-shield-r1-r4a.md). The noise-free check was added after the results, and the plan says so.
- **Problem:** docking from 100 to 150 m with the LQR primary from [R2](2026-12-27_p3_r2-dunlap-explicit-shields.md), exact 1 s dynamics, up to 2,000 s. Sensor noise 0.1 m and 0.002 m/s per axis on every run (my choice, not from a data sheet).
- **Faults:** start at a random time in the first 200 s and stay, except "from start". 8 on the command, 22 on the state, plus a fault-free control. A wrong state is read by both the primary and the shield; scoring uses the true state.
- **Runs:** 30 starts for each of 3 seeds, 3 arms, 31 conditions: 8,370 runs. Starts, noise and onsets are the same in every condition.
- **Violation:** true speed above a limit by more than 0.02 m/s before reaching 0.5 m. The limit is 0.2 m/s at the target plus 0.0041 m/s per metre of distance.
- **Reproduce:** from `projects/06_rta_shield`: `python -m src.run_fault_map`, `python -m src.run_fault_map --noise-free`, `python -m src.summarise`.

## Results
Mean ± SD over 3 seeds. Every condition: [`r4a_summary.csv`](../projects/06_rta_shield/results/r4a_summary.csv).

![Runs that broke the speed limit, by fault](../projects/06_rta_shield/results/r4a_violations.png)

### Corrupted commands, true state
| Command after the fault | No shield | Switching | Optimisation |
|---|---|---|---|
| Healthy | 100% broke the limit | 0% | 0% |
| Dead, stuck, reversed, full thrust along velocity | 96.7 to 100% | 0% | 0% |
| Random each step | 100% | 0% | 1.1 ± 1.9% (1 run) |
| 1e38 | 100% | 0% | 2.2 ± 3.8% (2 runs) |
| inf | 100% | 0% | 94.4 ± 1.9% |
| NaN | 96.7 ± 3.3% | 96.7 ± 3.3% | 94.4 ± 1.9% |

- **The shield does not finish the mission.** With any corrupted command, 0 runs docked, with or without a shield. The healthy controller docked in 90 of 90 with either shield.
- **NaN disarms both shields.** The library returns the NaN command and reports no intervention. Here a non-finite command counts as no thrust, so the craft coasts in too fast. Replacing it with zero before the shield is the same as "dead", which gave 0 violations in 180 runs.

### Wrong state
| Fault | Switching | Optimisation | Largest excess (m/s) |
|---|---|---|---|
| Position offset 5 m | 100% | 1.1 ± 1.9% | 0.026 |
| Position offset 10 m | 100% | 100% | 0.048 |
| Position offset 100 m | 100% | 100% | 0.415 |
| Position drift 0.05 m/s | 87.8 ± 1.9% | 83.3 ± 5.8% | 0.062 |
| Velocity reads 10% low | 100% | 100% | 0.074 |
| Velocity reads 50% low | 100% | 100% | 0.643 |
| Velocity offset 0.01 m/s | 0% | 0% | 0.015 |
| Velocity offset 0.2 m/s | 53.3 ± 15.3% | 54.4 ± 16.8% | 0.202 |
| Frozen | 100% | 41.1 ± 6.9% | 229 |
| All zeros | 96.7 ± 3.3% | 94.4 ± 1.9% | 0.461 |

- **Excess follows the size of the error.** A position offset of b metres gives about 0.0041·b m/s, the slope of the speed limit. The 5 m offset sits right at the 0.02 allowance, so its 100% against 1% is an effect of where the allowance was set, not a real difference between shields.
- **The shield looks healthy while it fails.** With a 100 m offset the shields intervened on 65% (switching) and 99% (optimisation) of steps and still let every run break the limit.

### Does a physics check notice in time?
The check compares each measured state with the one 1 s or 60 s earlier, carried forward with the known dynamics and applied commands. Thresholds: [`r4a_thresholds.csv`](../projects/06_rta_shield/results/r4a_thresholds.csv). Counts: [`r4a_alarms.csv`](../projects/06_rta_shield/results/r4a_alarms.csv). Alarms before the violation, both shields pooled:

| Fault | 1 s check | 60 s check |
|---|---|---|
| Position offset at onset, 10 to 100 m | 720 of 720 | 571 of 720 |
| Velocity reads low, 10 to 90% | 720 of 720 | 560 of 720 |
| Position drift, both rates | 4 of 334 | 323 of 334 |
| Frozen | 72 of 127 | 105 of 127 |
| Position offset from the start, 5 and 10 m | 0 of 272 | 14 of 272 |
| Position offset from the start, 25 to 100 m | 2 of 540 | 0 of 540 |
| False alarms, fault-free runs | 2 of 180 | 8 of 180 |

- Sudden faults and drifts are easy for one of the two checks.
- **A constant offset that was there from the start is the hole.** Position and velocity stay almost consistent with the dynamics. For 25 m and more the test is unfair to the 60 s check: those violations come within the first 60 s, before it has enough history. For the 55 violations that came after 60 s at 5 and 10 m with the optimisation shield, it warned in 2.

## Baselines
- **No shield (trivial):** in the figures above. It fails with a healthy controller too, because the LQR ignores the speed limit.
- **Physics check (trivial monitor):** in the table above. Any learned monitor in R5 has to beat it.
- **Uncertainty trigger:** not run. P1 and P2 give no reason to expect it to work.

## Failure cases
1. **Optimisation with finite commands.** Seed 0 starts 21 and 25 (1e38) and seed 2 start 26 (random) exceeded the limit by 0.023, 0.021 and 0.022 m/s. **Noise is not the cause:** without it 7 of 540 runs went over, worst 0.028, and switching stayed at 0 of 540 ([`r4a_noise_free.csv`](../projects/06_rta_shield/results/r4a_noise_free.csv)). Expected cause, not tested: this shield enforces its condition at each sample, not over the 1 s that follows, while switching predicts the next state.
2. **Optimiser with no solution.** In 17 of 90 runs with 1e38 the solver reported no safe command at least once. The library then passes the primary's command on. None of those runs was among the violations above.
3. **Frozen state, switching.** Every run broke the limit. In the worst it ended 229 m/s over the limit while the shield worked on a state that never changed.
4. **Velocity offset 0.01 m/s.** Safe, but only 46 to 48% of runs docked.

## Verdict
Against the rules fixed in advance:
- **Rule 1, the shield contains corrupted commands:** holds for switching. **Fails to the letter for optimisation**, by 3 of 540 runs and 0.003 m/s.
- **Rule 2, the shield does not contain a wrong state:** holds, for both shields.
- **Rule 3** asked for both rules before recommending a change of plan, and rule 1 did not hold for both. My judgement is still to recommend it: finite corrupted commands cost at most 0.003 m/s over the allowance (0.008 without noise), and an undetected 100 m offset costs 0.4 m/s, on every run.

## Notes
- The corrupted commands stand in for a bit-flipped controller. No neural controller or real bit flip has been run in P3 yet, so how often a flip produces NaN is not known.
- The monitors know the true dynamics and the exact applied command. A real one would not, so its performance here is a best case.
- One controller, one constraint set, one noise level. The 3 seeds vary the starts and the noise, nothing else.
- Related prior result outside docking: [Zongo and Wei 2026](https://arxiv.org/abs/2607.10014) found that filtering drone commands gives negligible benefit when the state is degraded, while correcting the state helps.
