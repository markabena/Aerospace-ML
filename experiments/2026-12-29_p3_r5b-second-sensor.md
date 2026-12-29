---
date: 2026-12-29
project: P3
question: Does a second, independent position sensor catch the 5 to 10 m offset that no single-sensor detector caught, and can the shield use it directly?
commit: 3a0e34a (plan, code and tests); the tables come from src/summarise_second_sensor.py, added in the commit that adds this log
compute: Claude Code cloud container, 4 CPU cores; detection 18 min, in the loop 13 min
seeds: [0, 1, 2]
status: complete
verdict: Supports. With a second sensor of 1 m noise and 0.5 m bias per axis, the comparison warned in time in every violating run at 5 and 10 m. A shield that reads whichever sensor says the target is nearer never broke the limit when one sensor had a position fault. Both fail completely when the two sensors share the fault.
---

# P3 / R5b: a second, independent sensor for the docking shield

## Setup
- **Plan, written before any run:** [R5b plan](../docs/superpowers/plans/2026-12-29-rta-shield-r5b-second-sensor.md).
- **Data:** the simulated docking runs of [R4a](2026-12-27_p3_r4a-fault-map.md) and [R5](2026-12-27_p3_r5-wrong-sensor-detector.md), regenerated. Every run broke the limit at the same step as in R4a (0 mismatches in 5,220).
- **Second sensor:** position only. Reference quality: 1 m noise and 0.5 m constant bias per axis. The main sensor has 0.1 m noise and no bias. These values are my choice, not from a data sheet.
- **Thresholds:** largest value on 180 fault-free threshold runs (seeds 100 to 102), as in R5.
- **In time:** the first alarm is at or after the fault begins and before the speed limit breaks.
- **Reproduce:** from `projects/06_rta_shield`: `python -m src.run_second_sensor --part detect`, `--part loop`, then `python -m src.summarise_second_sensor`.

## Results
Rates pool both shields, mean over 3 seeds. SDs and all faults: [`r5b_in_time.csv`](../projects/06_rta_shield/results/r5b_in_time.csv), [`r5b_false_alarms.csv`](../projects/06_rta_shield/results/r5b_false_alarms.csv), [`r5b_loop_summary.csv`](../projects/06_rta_shield/results/r5b_loop_summary.csv).

![Warnings by quality of the second sensor, and runs over the limit by what the shield reads](../projects/06_rta_shield/results/r5b_second_sensor.png)

### Detection, reference sensor
| Offset from the start | Violating runs | Physics check | Distance comparison (trivial) | Position comparison |
|---|---|---|---|---|
| 5 m | 92 | 12 | 92 | 92 |
| 10 m | 180 | 2 | 180 | 180 |

- **False alarms, position comparison:** 2.2% of fault-free runs, 5.6% with a wrong command, 2.2% with thrusters 10% weak. The physics check alarms on every run in that last case. With noise doubled, both alarm on every run.
- **The two checks cover different faults.** The comparison never saw a wrong velocity. The physics check caught those.
- **The warning can come very late.** At 10 m the switching shield left a median of 12 s between alarm and violation, and 2 s in the worst run ([`r5b_lead_times.csv`](../projects/06_rta_shield/results/r5b_lead_times.csv), added after the results).

### How good the second sensor must be
Constant bias matters most, because averaging cannot remove it.
- At 10 m, 1 m of bias still gave 98 to 100% with noise up to 2 m. 2 m of bias gave 75 to 95%.
- At 5 m, 2 m of bias dropped it to 9 to 13%.
- 5 m of noise broke it at either size, even with no bias (80 and 81%).

### When both sensors share the fault
Position comparison, 10 m from the start: 98% with half the fault shared, 1% with 90% shared, 0% with all of it shared.

### Letting the shield read both
Share of 180 runs that broke the limit. The controller always reads the main sensor.

| Fault | Main only | Second only | Mean of both | Nearer of the two |
|---|---|---|---|---|
| None | 0% | 0% | 0% | 0% |
| Main reads 10 m too far | 100% | 0% | 59% | 0% |
| Main reads 100 m too far | 100% | 0% | 100% | 0% |
| Main drifts 0.2 m/s | 100% | 0% | 100% | 0% |
| Second reads 10 m too far | 0% | 100% | 57% | 0% |
| Both read 10 m too far | 100% | 100% | 100% | 100% |

- **Nearer-of-two needs no alarm and no vote.** Reading the distance too short only makes the shield stricter. It docked in all 180 fault-free runs, 2 to 4 s later on average than with the main sensor alone.
- **Averaging is worse than choosing.** It lets half of the error through.

## Rules fixed in advance
| Rule | Outcome |
|---|---|
| 1. The comparison closes the hole | **Yes**, for the reference sensor: 100% at 5 and 10 m, 2.2% false alarms |
| 2. It adds at least 10 points over the physics check | **Yes**, 99 points at 10 m |
| 3. Independence is what matters | **Yes**, 0% when the fault is fully shared |
| 4. The nearer-of-two shield works without an alarm | **Yes**, 0 violations in every single-sensor position fault, 100% docked fault-free |

## Baselines
- **Physics check** (the best single-sensor check in R5) and **distance comparison** (trivial): run here on the same runs with the same threshold rule.
- The trivial distance comparison did as well as the position comparison. Every offset here points along the line to the target, which flatters it.

## Failure cases
1. **Shared fault.** With both sensors 10 m too far, all 180 runs broke the limit in all four set-ups, and the comparison warned in none.
2. **Main sensor reads 10 m too near.** The shield stays safe, but none of the 180 runs docked: the controller parks about 10 m from the target. The shield protects the speed limit, not the mission.
3. **Biased second sensor.** With 2 m of bias per axis, the comparison missed most violating runs at 5 m.
4. **Quietest margin.** With the nearer-of-two shield the worst excess speed was 0.018 m/s, just under the 0.02 m/s that counts as a violation (switching shield, 100 m offset).

## Verdict
Supports. For this shield, an independent position reading does what no analysis of the single sensor could. Two simple rules were enough: compare the sensors to raise the alarm, and let the shield trust the nearer reading. No learning was involved.

## Notes
- **What this cannot show:** that a real sensor is this good, or that two real sensors are independent. Noise, bias and faults are all simulated by me.
- Comparing independent sensors is standard practice, and NASA's [DART mishap summary](https://www.nasa.gov/pdf/148072main_DART_mishap_overview.pdf) recommends independent collision-avoidance sensing. The new part is only the numbers for this shield.
- **Not tested:** the nearer-of-two shield with a wrong velocity (it still reads the main sensor's velocity), a second sensor worse than the reference in the loop, or one that drops out. An alarm says the sensors disagree, not which one is wrong.
- **Next:** the neural controller with real bit flips (#18, #19), with this shield as the candidate guard.
