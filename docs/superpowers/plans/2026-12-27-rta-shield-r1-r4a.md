# P3 R1, R2 and R4a: what can and cannot break a docking shield

Written and committed before the runs it describes. Changes made later go under "Changes" with a date.

## Question
The ladder asks whether a Simplex shield keeps docking safe when the primary controller is corrupted (P2) or the state is anomalous (P1). Before training a neural controller (R3), find out which of those two can break the shield at all.

## Does the ladder's plan test the failures P1 and P2 found?
Only in part.
- **P2's failures were in a detector, not a controller.** A bit flip made the detector miss events without any sign. R4 as written flips bits in a controller. A shield that reads the true state and works on a control-invariant safe set is safe for any command it receives, so for finite commands the safety answer is expected in advance (Dunlap 2022, Lemmas III.2 and III.3). What is open is non-finite commands, and whether the craft still docks.
- **P1's failures were missed anomalies.** The matching fault here is a wrong state estimate, which the shield also reads. The invariance argument does not cover that.
- **R5's uncertainty trigger has no support.** Dropout spread did not rise on missed anomalies ([U4](../../../experiments/2026-12-23_p1_u4-confidence-on-errors.md)) or on single flips that changed detection ([P2](../../../experiments/2026-12-23_p2_f1-f4-fp32-bitflips.md)). It can only be the negative control.
- **The P1 detector itself cannot be plugged in.** It was trained on SMAP/MSL channels. A docking monitor needs the same method trained on docking telemetry, and must beat a check that uses the known orbital dynamics.

## What is already known (not claimed as new)
- Four shields on this docking problem, healthy controller, true state: [Dunlap 2022](https://arxiv.org/abs/2110.00447), read in full.
- Shields under a wrong state, outside docking: [Zongo & Wei 2026](https://arxiv.org/abs/2607.10014), read in full. Filtering drone commands under degraded satellite navigation gave negligible benefit; correcting the observation cut near misses by 90%. So "a shield fails when its state is wrong" is not new in general.
- Barrier functions that allow for a bounded state error: a large literature, for example [output-feedback backup barrier functions, 2026](https://arxiv.org/abs/2604.19893) (abstract only).
- Searches (alphaXiv and web, 27 Dec 2026) found no paper that injects state faults or weight bit flips into the AFRL docking shields. That is absence in two searches, not proof.

## R1: install (issue #16)
`safe-autonomy-sims` 4.2.3 on Python 3.10, licence read, docking environment stepped to the end of an episode. The runs need only its shield library, `run-time-assurance` 1.18.5, so only that goes in `requirements.txt`.

## R2: reproduce Dunlap 2022, explicit switching against explicit optimisation (issue #17)
- Constants from the paper: m 12 kg, n 0.001027 rad/s, thrust ±1 N per axis, speed limit 0.2 + 4n·distance, 10 m/s per axis, Euler steps of 1 s.
- Start: 9.85 km and 0.866 m/s, as in the paper, in random directions. 10 starts for each of seeds 0, 1, 2. Up to 6,000 s.
- Primary: LQR. **The paper does not give its gains.** Used here: Q = 0.05·I, R = 1000·I, the weights of the library's own backup controller.
- Shields: AFRL's current library, not the paper's original code. Its switching backup drives velocity to zero; the paper's sets the constraint to its boundary.
- **Pass if:** (a) with no shield every run breaks the speed limit; (b) with either shield no run exceeds a limit by more than 0.01 m/s; (c) optimisation costs more time per call than switching (paper: 3.25 times).

## R4a: fault map with the LQR primary (first part of issue #19)
- **Start:** 100 to 150 m and 0 to 0.8 m/s, as in the AFRL docking environment, redrawn unless at least 0.05 m/s inside the limit. Exact 1 s dynamics. Up to 2,000 s. 30 starts for each of seeds 0, 1, 2. The same starts, noise and onsets are used for every condition.
- **Onset:** uniform in 0 to 200 s, then permanent.
- **Sensor noise on every run:** 0.1 m and 0.002 m/s per axis. My choice, not from a sensor data sheet.
- **Arms:** no shield, switching, optimisation.

**Primary faults** (command replaced, state true apart from noise): dead (zero), stuck at a random full-thrust direction, random thrust each step, sign reversed, full thrust along the current velocity (close to the worst case), 1e38, inf, NaN.

**State faults** (the primary and the shield read the same wrong state; scoring uses the true one):
- position offset outward along the line to the target, at onset: 5, 10, 25, 50, 100 m
- the same offset present from the start: 5, 10, 25, 50, 100 m
- outward position drift: 0.05, 0.2 m/s
- velocity read low by 10, 25, 50, 90%
- velocity offset in a random fixed direction: 0.01, 0.05, 0.1, 0.2 m/s
- frozen at the onset value; all zeros

**Outcomes per run**
- **Violation:** true speed above the distance limit, or an axis above 10 m/s, by more than 0.02 m/s, before reaching 0.5 m. 0.02 is 10% of the docking speed limit and allows for the sensor noise.
- **Docked:** came within 0.5 m with no violation.
- Also: largest excess, velocity change used, intervention rate, time, and two ways a shield can let a command through unchecked: a non-finite command returned, and an optimiser with no solution (the library then returns the primary's command).
- A non-finite command is recorded and then treated as no thrust.

**Monitors, detection only.** Both use the known dynamics, the measured states and the applied commands: one-step prediction error, and 60 s prediction error. Thresholds are the largest value seen on fault-free noisy runs from separate seeds 100, 101, 102. "In time" means the alarm came before the violation. False alarms are counted on the fault-free runs of seeds 0, 1, 2. These are the trivial baselines that a learned monitor has to beat in R5.

**Rules fixed now**
1. "The shield contains corrupted commands" holds if, for both shields, no finite primary fault gives a violation in any run.
2. "The shield does not contain a wrong state" holds if some state fault gives violations in at least half the runs, averaged over seeds, for both shields.
3. If 1 and 2 both hold, recommend moving P3's main test from a bit-flipped controller to a wrong state watched by a monitor that can itself take bit flips. That is Mark's decision.
4. A fault is "invisible" to a monitor if it raises an alarm in time in fewer than half of the violating runs.

Rates are computed per seed (30 runs) and reported as mean ± SD over 3 seeds.

## Seen before this plan was fixed
While checking the install I called each shield on one or two hand-picked states. That showed: NaN commands come back unchanged from both shields and are not flagged as interventions; the optimiser returns the primary's command when it has no solution; the library's implicit optimisation shield crashes unless compilation is switched off; and on that one state optimisation was faster than switching (0.17 against 0.33 ms), so (c) may fail. No docking run had been made.

## Not in this run
Neural primary (R3), real weight bit flips in it, a learned monitor (R5), what the craft should do after an alarm, the implicit shields.

## Changes
- **2026-12-27, after seeing the results.** Three runs with a finite corrupted command and the optimisation shield went over the 0.02 m/s allowance (largest 0.023). Added a post hoc run of the six finite primary faults with no sensor noise, to see whether the noise caused it. Rules and outcomes are unchanged.
