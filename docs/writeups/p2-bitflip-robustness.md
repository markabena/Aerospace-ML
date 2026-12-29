---
layout: post
title: "A bit flip can blind a telemetry anomaly detector while its uncertainty stays flat"
project: P2
date: 2026-12-27
status: finished
---

# A bit flip can blind a telemetry anomaly detector while its uncertainty stays flat

**TL;DR:** We flipped bits in the stored weights of an LSTM telemetry detector (11 of 81 channels, 3 seeds). We studied 153 single flips that changed what it reports (77 at bit 30 in fp32, 76 in int8 biases). None raised its dropout uncertainty by the 1.5x fixed in advance as a rise, and a plain checksum caught all of them. 100 of the 153 come from one fragile channel, G-3.

## Why it matters
Radiation flips bits in spacecraft memory. If the detector that watches the telemetry is itself corrupted, operators need a warning, and the detector's own uncertainty would be the cheapest place to get one. Here that warning did not come: the detector lost events and its uncertainty barely moved.

## Problem
When a stored weight is corrupted, how often does the detector fail silently, does its uncertainty rise when it does, and which cheap check catches it? This covers all three thesis questions (fail, know, catch) for one kind of fault: bit flips in stored parameters.

## Prior work
- [Greco et al. 2025](https://doi.org/10.1109/IJCNN64981.2025.11227924) ([arXiv](https://arxiv.org/abs/2504.02015)). Solved: damage against bit position for a satellite fault detector (Real NVP, fp32). Left open: uncertainty and mitigation.
- [Ahmed & Tahoori 2024](https://arxiv.org/abs/2401.01458). Solved: detecting weight and activation faults with an extra output head trained for it, on binary image networks. At several percent of bits hit, median coverage reaches 100% once the network is non-functional, with 7 to 12.5% false alarms. Left open: single flips, and uncertainty not trained for the job.
- [Shehayib et al. 2026](https://arxiv.org/abs/2612.09186) (preprint). Solved: fp32 against int8 on Mars-image CNNs across four platforms. Int8 weights are robust, int32 biases are fragile. Left open: uncertainty.
- [Li et al. 2017](https://doi.org/10.1145/3126908.3126964) (not read in full). Early work on how faults spread through neural network accelerators.

**What is new here, and what is not.** Damage against bit position repeats Greco, and "robust int8 weights, fragile biases" repeats Shehayib on a different network and task. Using uncertainty to detect faults is not new either (Ahmed & Tahoori). The added piece is a measurement: on this detector, ordinary MC dropout (not trained to spot faults) did not react to a single flip that changes what the detector reports.

## Method
- **Detector:** the P1 LSTM forecaster with Telemanom's dynamic threshold ([Hundman 2018](https://doi.org/10.1145/3219819.3219845)). 33 trained models: 11 channels, seeds 0, 1, 2. Every 8th channel of the label file, picked before any fault was run.
- **Data:** NASA SMAP/MSL, Kaggle mirror, full test series.
- **Faults, fp32:** bits 20 to 31. One weight, one bias, or the same bit in 10% of all values (Greco's setting). 5,346 distinct faults.
- **Faults, int8:** weights stored as int8 (bits 0 to 7), biases as int32 (bits 0 to 31), and the same bit in 10% of the weights. 4,488 faults.
- **Added after the first seed:** seed 0 of the fp32 run gave only 4 single-flip failures in 1,056, 3 of them in weights at bit 30. That is too few to study uncertainty, so we added 1,188 more single weight flips at bit 30 (198 repeat the first run). Rules did not change. This choice was made after seeing data, so bit-30 results are reported apart and must not be read as an average over bits.
- **Uncertainty:** spread (sigma) of 50 dropout passes on 40 windows, same dropout masks for clean and faulty models. "Rises" means 1.5x or more, fixed in advance.
- **Checks:** CRC-32 checksum (the trivial baseline), range of stored values, range of forecasts, sigma alarm.
- **Metrics:** "Detection changed" means the event counts differ from the clean model's, for better or worse. Scoring is event-level (Hundman 2018), never point-adjusted.
- **Plans, committed before each run:** [fp32](https://github.com/markabena/Aerospace-ML/blob/main/docs/superpowers/plans/2026-12-23-bitflip-f1-f4-fp32.md), [int8](https://github.com/markabena/Aerospace-ML/blob/main/docs/superpowers/plans/2026-12-23-bitflip-f5-int8.md).
- **Compute:** 4 CPU cores, about 3 hours in total.
- **Reproduce:** the commands are in the [project README](https://github.com/markabena/Aerospace-ML/blob/main/projects/05_bitflip_robustness/README.md#run-it).

## Results

### When does it fail?
| Fault | Detection changed | Worse (more misses or false alarms) | Seeds | Log |
|---|---|---|---|---|
| fp32, one stored bit from 20 to 31 | 0.52 ± 0.14% | 0.43 ± 0.28% | 3 | [fp32](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-23_p2_f1-f4-fp32-bitflips.md) |
| fp32, one weight, bit 30 | 6.5 ± 2.3% | 5.3 ± 3.5% | 3 | [fp32](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-23_p2_f1-f4-fp32-bitflips.md) |
| fp32, 10% of values, bit 30 | 79.8 ± 1.7% | 78.8 ± 0.0% | 3 | [fp32](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-23_p2_f1-f4-fp32-bitflips.md) |
| int8, one weight, any bit | 0 of 1,584 | 0 of 1,584 | 3 | [int8](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-23_p2_f5-int8-bitflips.md) |
| int8, one int32 bias, bits 14 to 31 | 6.4 ± 2.1% | 49 of 1,188 | 3 | [int8](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-23_p2_f5-int8-bitflips.md) |
| int8, 10% of weights, bit 6 | 34.3 ± 7.0% | 24.2 ± 5.2% | 3 | [int8](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-23_p2_f5-int8-bitflips.md) |

No fault in either format gave an inf or NaN forecast, so every failure was silent and a NaN guard would have caught none.

![Left: silent failures by bit in fp32. Right: what dropout uncertainty does when detection changes](figures/p2-fp32.png)

**Int8 is not safer per stored bit.** About 0.2% of stored bits are dangerous in both formats (0.19 ± 0.05% fp32, 0.20 ± 0.07% int8). Per model, int8 has about a quarter as many (1,485 ± 499 against 5,432 ± 1,445), because it stores about a quarter as many bits. That advantage is not firm without G-3 ([int8 log](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-23_p2_f5-int8-bitflips.md)). Shehayib et al. do find int8 more robust per stored bit; their networks and failure measure differ from ours, and we have not tested why the results differ.

![Silent failures by bit, fp32 against int8](figures/p2-int8.png)

### Does it know?
| Faults that changed detection | Sigma rises | Flat | Falls | Log |
|---|---|---|---|---|
| fp32, one weight, bit 30 | 0 of 77 | 77 | 0 | [fp32](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-23_p2_f1-f4-fp32-bitflips.md) |
| fp32, one value, any of bits 20 to 31 | 0 of 22 | 22 | 0 | [fp32](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-23_p2_f1-f4-fp32-bitflips.md) |
| int8, one bias | 0 of 76 | 76 | 0 | [int8](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-23_p2_f5-int8-bitflips.md) |
| fp32, 10% of values | 157 of 334 | 155 | 22 | [fp32](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-23_p2_f1-f4-fp32-bitflips.md) |
| int8, 10% of weights | 11 of 104 | 91 | 2 | [int8](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-23_p2_f5-int8-bitflips.md) |

Uncertainty responds only to massive damage, and then not reliably. This fits P1, where the same dropout intervals were already uncalibrated with healthy weights ([U2 log](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-21_p1_u2-mc-dropout.md)) and were not wider on missed events ([U4 log](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-23_p1_u4-confidence-on-errors.md)).

### What catches it?
| Check | fp32, one weight, bit 30 | int8, one bias | fp32, 10% of values | int8, 10% of weights | False alarms, clean models |
|---|---|---|---|---|---|
| Checksum (trivial) | 77 of 77 | 76 of 76 | 334 of 334 | 104 of 104 | 0 of 33 |
| Range of stored values | 77 of 77 | 76 of 76 | 306 of 334 | 97 of 104 | 0 of 33 |
| Forecast beyond ±1.1 | 15 of 77 | 9 of 76 | 168 of 334 | 28 of 104 | 9 of 33 |
| Sigma alarm | 1 of 77 | 0 of 76 | 163 of 334 | 14 of 104 | 0 of 33 |

Logs: [fp32](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-23_p2_f1-f4-fp32-bitflips.md), [int8](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-23_p2_f5-int8-bitflips.md). False alarms were the same in both formats.

### Why would anyone need more than a checksum?
For the faults tested here, nobody does. A checksum catches every flip in stored weights, never alarms on a clean model, and the fix is to reload the weights. The range check adds nothing beside it. Reasons to want a second check all lie outside this experiment:
- **Faults that never touch stored weights.** Flips in activations, registers or arithmetic leave the checksum valid. Not tested here.
- **Time between checks.** A checksum only speaks when it runs. A flip corrupts every forecast until then.
- **Memory that cannot be read back.** Some accelerators compile the model into their own format. On one of them, Shehayib et al. could not reach the biases at all.

Uncertainty was the obvious candidate for that second check. This result is evidence against relying on it, but only indirect evidence, because those faults were not injected.

## Failure cases
1. **Event lost, uncertainty silent (fp32).** A-4, seed 0, `lstm1.weight_hh_l0` index 12132, bit 30: -0.112 becomes -3.8 × 10^37. The clean model finds the only event with no false alarm; the faulty one misses it and raises a false alarm. Sigma ratio 1.20, no alarm. Why the damage stays finite is expected, not tested: the LSTM's gates saturate. [fp32 log](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-23_p2_f1-f4-fp32-bitflips.md)
2. **All events lost, uncertainty silent (int8).** P-1, seed 0, `lstm1.bias_hh_l0` index 226, bit 24: stored value 4,513 becomes 16,781,729. The clean model finds 2 of 3 events, the faulty one none. Sigma ratio 1.15. [int8 log](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-23_p2_f5-int8-bitflips.md)
3. **More confident when broken.** With 10% of values hit at bits 27 to 29, which push weights to nearly zero, detection got worse in 38 fp32 runs. Sigma rose in none; the median ratio was 0.75. [fp32 log](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-23_p2_f1-f4-fp32-bitflips.md)
4. **What the range check misses.** Changes that stay inside the clean range: 4 of 22 failures in the 12-bit fp32 run, all G-3 biases, such as 0.092 becoming 2 × 10^-11. [fp32 log](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-23_p2_f1-f4-fp32-bitflips.md)

## Limitations
- **One channel dominates.** G-3 gives 46 of the 77 fp32 failures and 54 of the 76 int8 ones. Its clean detector already misses its only event, and tiny forecast changes flip its event counts. Without it, 2.9% of bit-30 weight flips (31 of 1,080) and 2.0% of flips in bias bits 14 to 31 (22 of 1,080) changed detection, and sigma was still flat in all 53.
- **Small scope.** 11 of 81 channels, one architecture, one public dataset with known label problems ([Wu & Keogh 2021](https://doi.org/10.1109/TKDE.2021.3112126)).
- **Rates assume a flip has happened.** No orbit, shielding or upset rate is modelled, so nothing here is a failure rate in flight.
- **Stored parameters only.** Activations, registers and arithmetic were not hit. fp32 bits 0 to 19 were not tested.
- **Int8 is simulated.** Values are stored as integers, but the arithmetic runs in float. Nothing ran on int8 or flight hardware.
- **One kind of uncertainty.** MC dropout with a 1.5x rule. An ensemble or a trained fault head might behave differently.

## What's next
- **For P3, the runtime shield:** do not use the detector's dropout uncertainty as the trigger for corrupted weights. Assume a corrupted model can look confident, check stored weights with a checksum, and let the shield judge the action, not the model's confidence.
- **Cheap test, not run:** store biases in int16. The largest stored bias in the 33 models, 18,147, fits, and 73 of the 76 int8 failures came from bits 16 to 31, which would no longer exist ([int8 log](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-23_p2_f5-int8-bitflips.md)).
- **The open question:** flips in activations, where a checksum cannot help.
