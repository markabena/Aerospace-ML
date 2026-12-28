---
date: 2026-12-27
project: P3
question: Does P1's detector, retrained on simulated docking runs, catch the wrong sensor readings that beat the shield, and does a bit flip silence it?
commit: d5f976a (plan, and the code that trained the networks); scoring ran with the memory fix added in the commit that adds this log
compute: Claude Code cloud container, 4 CPU cores; training 4 to 5 min per network, scoring about 9 min, bit flips 28 s
seeds: [0, 1, 2]
status: complete
verdict: Contradicts "learning helps here". On no fault did the learned detector beat the checks that need no learning, and it missed a slow drift the physics check caught every time. No detector reliably catches a small offset that was there from the start. None of 600 bit flips silenced the network; 53 made it raise false alarms.
---

# P3 / R5: a learned detector for wrong docking sensors

## Setup
- **Plan, written before training:** [R5 plan](../docs/superpowers/plans/2026-12-27-rta-shield-r5-wrong-sensor-detector.md), with the scoring rules and what the test can and cannot show.
- **Data:** simulated docking runs from [R4a](2026-12-27_p3_r4a-fault-map.md). 300 fault-free runs for training, 180 others for thresholds, and the R4a runs as the test: 22 state faults, 6 command faults and fault-free, 180 runs each. The regenerated test runs broke the limit at the same step as in R4a in every case.
- **Network:** P1's LSTM forecaster, with the changes listed in the plan. Three networks, seeds 0, 1, 2 ([`r5_training.csv`](../projects/06_rta_shield/results/r5_training.csv)).
- **Thresholds:** for every detector, the largest value on the threshold runs.
- **In time:** the first alarm is after the fault begins and before the speed limit breaks.
- **Bit flips:** 100 single flips per network at bit 30, 100 with the bit drawn from 20 to 31, using P2's injector.
- **Reproduce:** from `projects/06_rta_shield`: `python -m src.make_runs`; `python -m src.run_detectors --part plain`; `--part fit`, `net` and `flips` with `--seed 0`, `1`, `2`; `--part merge`; `--part posthoc`; `python -m src.summarise_detectors`.

## Results
Mean over 3 networks; the checks without learning have one value. All faults, with SD: [`r5_in_time.csv`](../projects/06_rta_shield/results/r5_in_time.csv), [`r5_false_alarms.csv`](../projects/06_rta_shield/results/r5_false_alarms.csv).

![Share of violating runs warned in time, by fault and detector](../projects/06_rta_shield/results/r5_in_time.png)

- **Sudden faults are easy.** For offsets that appear mid-run, the physics check warned in 100% of violating runs, the network in 99% and the trivial jump check in 96 to 97%.
- **Slow drift separates them.** At 0.05 m/s the physics check warned in 154 of 154 runs, the network in none. At 0.2 m/s it was 94% against 53%.
- **Dropout spread is useless here**: 0 to 1% on every fault that begins mid-run.
- **The offset from the start stays a hole.** At 5 and 10 m no detector passed 25%. From 25 m up the trivial envelope check does best (59 to 100%), but only because every simulated run starts at 100 to 150 m, so a larger reading looks odd. A real approach would not give it that.

### False alarms when the sensors are right
| Runs | Jump | Envelope | Physics | Learned | Dropout spread |
|---|---|---|---|---|---|
| Fault-free | 3.9% | 1.1% | 5.6% | 0.6% | 0.7% |
| Sensor noise doubled | 83.9% | 2.2% | 100% | 100% | 0.9% |
| Thrusters 10% weak | 3.3% | 1.1% | 100% | 0.6% | 1.9% |
| Wrong command, 6 kinds | 26 to 100% | 50 to 100% | 24.4% | 42 to 100% | 34 to 100% |

- **The network mistakes a bad command for a bad sensor.** It learned what normal docking looks like, not what the dynamics allow. These runs last up to 2,000 s, about six times a normal docking, which gives every detector more chances to alarm.
- **The physics check fails when its model is slightly wrong.** 10% less thrust set it off in every run. Here the network did better.

### Bit flips in the network
Source: [`r5_flip_summary.csv`](../projects/06_rta_shield/results/r5_flip_summary.csv), [`r5_flips.csv`](../projects/06_rta_shield/results/r5_flips.csv).

| | Bit 30 | Any bit from 20 to 31 |
|---|---|---|
| Flips | 300 | 300 |
| Silenced (misses half or more of what it caught) | 0 | 0 |
| Crying wolf (alarms on half or more of the quiet runs) | 49 (16.3 ± 4.0%) | 4 (1.3 ± 0.6%) |
| Crying wolf, caught by a checksum | 49 of 49 | 4 of 4 |
| Crying wolf, caught by a weight range check | 49 of 49 | 4 of 4 |

A broken forecast makes errors larger, so this detector tends to fail loudly. P2's failures were silent partly because P1's threshold adapts to the errors it sees. That is an expected explanation, not tested.

## Rules fixed in advance
| Rule | Outcome |
|---|---|
| 1. The learned detector adds something | **No.** Its best margin over the checks without learning was 0 points; the rule asked for 10 |
| 2. The hole stays open for offsets from the start of 5, 10 and 25 m | **Holds at 5 and 10 m, not at 25 m**, where the envelope check warned in 59%, for the reason above |
| 3. Dropout spread is useful | **No** |
| 4. A bit flip can silence the detector unseen | **Not seen** in 600 flips over 3 networks |

## Baselines
- **Physics check, jump check, envelope check:** run here, same data and same threshold rule.
- **Is the physics check only better because it alarms more?** No. Post hoc, raising its thresholds by 10% removed all false alarms on fault-free runs and changed no fault by more than 5 points; drift at 0.05 m/s stayed at 100% ([`r5_posthoc_physics.csv`](../projects/06_rta_shield/results/r5_posthoc_physics.csv)).

## Failure cases
1. **Drift 0.05 m/s.** All three networks missed all 154 violating runs.
2. **Offset of 10 m from the start.** The physics check warned in 2 of 180 runs, the networks in 2%, and every run broke the limit.
3. **Doubled noise.** The physics check and all three networks alarmed on every healthy run.
4. **Partial loss after a flip.** The worst flip that was neither silenced nor crying wolf (network 2, bit 30, second LSTM) lost 27 of 78 catches and added 14 false alarms in 30 quiet runs.

## Verdict
Contradicts the idea that P1's detector is the missing guard for the shield. For every fault that begins mid-run, the known dynamics do at least as well, and nothing that reads the same single sensor can be relied on for a small constant offset. The next thing to test is a second, independent sensor. Expected, not tested.

## Notes
- **What this cannot show:** performance on a real sensor or in flight. Noise, faults and starts are all simulated by me. The physics check knows the exact dynamics, which flatters it; the network was trained on the simulator it was tested on, which flatters it too.
- One network design and one training recipe, not tuned. A better network might close the gap on drift. It could not see a trace that is not in the data.
- 0 silenced in 300 bit-30 flips does not prove it cannot happen. The flips share three networks.
- **Code change during the run:** the first scoring attempts ran out of memory because a file was reread for every run. Fixing that, and cutting runs at the violation, changed no rule. The three networks were trained before the fix and kept.
