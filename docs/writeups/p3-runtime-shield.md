---
layout: post
title: "A runtime shield contains a corrupted docking controller, but not a wrong sensor"
project: P3
date: 2026-12-29
status: finished
---

# A runtime shield contains a corrupted docking controller, but not a wrong sensor

**TL;DR:** We put AFRL's docking shields around healthy, faulty and bit-flipped controllers in simulation (3 seeds). The switching shield held the speed limit in all 540 runs with a finite wrong command, but a 10 m position error broke it in every run with either shield. Closing the gaps took simple parts: a second independent sensor, a check for "not a number" commands, and a checksum that triggers a reload of the weights.

## Why it matters
A runtime shield is the usual answer to "how can we let a neural network fly this?". The network proposes, and a small trusted program overrules it when the action is unsafe. That only works if the shield's own inputs are right. NASA's DART spacecraft hit its target in 2005 while its collision avoidance relied on the same faulty navigation data as its guidance ([mishap summary](https://www.nasa.gov/pdf/148072main_DART_mishap_overview.pdf)).

## Problem
Does a runtime shield still keep a docking craft safe when its controller is corrupted, or when the state it reads is wrong? When it fails, does anything show it, and what catches it? This covers all three thesis questions (fail, know, catch).

## Prior work
- [Dunlap et al. 2022](https://doi.org/10.1109/LCSYS.2021.3135260) ([arXiv](https://arxiv.org/abs/2110.00447)). Solved: four shields for this docking problem, around a healthy controller with a true state. Left open: faults in either.
- [Zongo & Wei 2026](https://arxiv.org/abs/2607.10014) (preprint). Solved: for drones with degraded satellite navigation, filtering the command gave negligible benefit, while correcting the state cut near misses by 90%. Left open: docking shields and corrupted controllers.
- [Hobbs et al. 2023](https://doi.org/10.1109/mcs.2023.3234380) (not read in full). The tutorial on safety filters.
- Bit flips in learned controllers have been studied for [driving networks](https://arxiv.org/abs/2604.03753) and [robot action models](https://arxiv.org/abs/2608.15475) (abstracts only). Left open: a shield around them.

**What is new here, and what is not.** The shields are AFRL's, unchanged. That a shield fails on a wrong state is known from drones, and comparing two sensors is standard practice. The added piece is the measurement on this docking shield: which faults get through, how good a second sensor must be, and what real bit flips in a neural controller do behind it. A few searches in late December 2026 found no earlier test of these on the AFRL docking shields.

## Method
- **Problem:** 3D docking under Clohessy-Wiltshire dynamics, starting 100 to 150 m out. The speed limit is 0.2 m/s at the target plus 0.0041 m/s per metre of distance. A violation is more than 0.02 m/s over it.
- **Shields:** explicit switching and explicit optimisation, from AFRL's `run-time-assurance` 1.18.5, installed as a dependency.
- **Controllers:** an aggressive LQR that breaks the limit without a shield, and two small neural networks (tanh and ReLU, 4,803 values each) trained to copy it.
- **Faults:** 8 wrong commands, 22 wrong states, and single bit flips in the stored float32 weights with [P2](https://github.com/markabena/Aerospace-ML/blob/main/projects/05_bitflip_robustness/README.md)'s injector.
- **Baselines:** no shield; trivial jump, envelope and distance checks; a physics check against the known dynamics; flipped LQR gains; a checksum.
- **Seeds:** 3 for every result, 30 starts each, except the reproduction (3 seeds of 10 starts). Rules were committed before each run.
- **Compute:** 4 CPU cores, a few hours in total. No GPU.
- **Reproduce:** the commands are in the [project README](https://github.com/markabena/Aerospace-ML/blob/main/projects/06_rta_shield/README.md#run-it).

## Results

### Healthy controller
| | No shield | Switching | Optimisation | Log |
|---|---|---|---|---|
| Runs that broke the limit | 30 of 30 | 0 of 30 | 0 of 30 | [R2 log](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-27_p3_r2-dunlap-explicit-shields.md) |
| Time per shield call | not measured | 0.312 ± 0.060 ms | 0.170 ± 0.008 ms | [R2 log](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-27_p3_r2-dunlap-explicit-shields.md) |

The safety result of Dunlap et al. reproduces. Their cost ranking does not: they report optimisation as 3.25 times slower than switching, and here it was faster. The current library is not the paper's code.

### When does it fail?
Runs that broke the limit, 90 runs per cell.

| Fault | No shield | Switching | Optimisation | Log |
|---|---|---|---|---|
| Wrong but finite command (6 kinds, 540 runs per shield) | 96.7 to 100% | 0 of 540 | 3 of 540 | [R4a log](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-27_p3_r4a-fault-map.md) |
| Command is NaN | 96.7 ± 3.3% | 96.7 ± 3.3% | 94.4 ± 1.9% | [R4a log](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-27_p3_r4a-fault-map.md) |
| Position reads 10 m too far | 100% | 100% | 100% | [R4a log](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-27_p3_r4a-fault-map.md) |
| Velocity reads 10% low | 100% | 100% | 100% | [R4a log](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-27_p3_r4a-fault-map.md) |

![Runs that broke the speed limit, by fault](figures/p3-faults.png)

The optimisation shield's three violations were at most 0.003 m/s beyond the allowance.

**Bit flips in the controller.** 900 shielded runs per cell ([R4b log](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-29_p3_r3-r4b-neural-bitflips.md)).

| Controller | Shield | Random bit: broke limit / never docked | Bit 30: broke limit / never docked |
|---|---|---|---|
| Neural, tanh | switching | 0% / 3.7% | 0% / 81.8% |
| Neural, tanh | optimisation | 0% / 3.7% | 0% / 83.9% |
| Neural, ReLU | switching | 0% / 2.8% | 0.3% / 35.2% |
| Neural, ReLU | optimisation | 0% / 2.9% | 1.9% / 33.8% |
| LQR gains | switching | 0% / 3.9% | 0% / 24.6% |
| LQR gains | optimisation | 0% / 5.1% | 0% / 56.7% |

![Shielded runs that docked, never docked or broke the limit](figures/p3-bitflips.png)

The shield protects the craft, not the mission. Flips also produced real NaN commands, which switch the shield off. Bit 30 is a worst case chosen on purpose, so its rates are not an average over bits.

### Does it know?
No.
- **Wrong state:** with a 100 m position error the shields stepped in on 65% and 99% of steps, and every run still broke the limit ([R4a log](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-27_p3_r4a-fault-map.md)).
- **Bit flips:** unusual shield activity flagged 2 to 42% of the harmful runs ([R4b log](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-29_p3_r3-r4b-neural-bitflips.md)). A healthy version of this controller already makes the shield step in on 41 to 75% of steps.
- **Learned uncertainty:** P1's network, retrained on docking runs, gave a dropout spread that warned in 0 to 1% of runs for faults that begin mid-run ([R5 log](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-27_p3_r5-wrong-sensor-detector.md)).

### What catches it?
Violating runs warned about in time:

| Fault | Physics check | Learned detector (3 networks) | Second sensor compared | Log |
|---|---|---|---|---|
| Position jumps 10 m mid-run | 100% | 99% | 100% | [R5 log](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-27_p3_r5-wrong-sensor-detector.md), [R5b log](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-29_p3_r5b-second-sensor.md) |
| Position drifts 0.05 m/s | 154 of 154 | 0 of 154 | 154 of 154 | [R5 log](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-27_p3_r5-wrong-sensor-detector.md), [R5b log](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-29_p3_r5b-second-sensor.md) |
| Velocity reads 10% low | 100% | 87% | 0% | [R5 log](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-27_p3_r5-wrong-sensor-detector.md), [R5b log](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-29_p3_r5b-second-sensor.md) |
| 10 m offset from the start | 2 of 180 | 2% | 180 of 180 | [R5 log](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-27_p3_r5-wrong-sensor-detector.md), [R5b log](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-29_p3_r5b-second-sensor.md) |

The second sensor has 1 m of noise and 0.5 m of constant bias per axis. No analysis of a single sensor reliably found the offset that was there from the start. The learned detector beat the checks without learning on no fault.

![How good the second sensor must be, and what the shield should read](figures/p3-second-sensor.png)

| Gap | What closed it | Result | Log |
|---|---|---|---|
| Position fault in one sensor | Shield reads whichever sensor says the target is nearer | 0 violations in 8 conditions of 180 runs, against 100% at 10 m with one sensor | [R5b log](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-29_p3_r5b-second-sensor.md) |
| NaN command | Replace it with zero before the shield | 0 of 266 broke the limit, against 245 of 266 | [R4b log](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-29_p3_r3-r4b-neural-bitflips.md) |
| Flipped weight, bit 30 | Checksum every 10 s, then reload | 1,799 of 1,800 docked, against 825 of 1,800 | [R4c log](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-29_p3_r4c-reload.md) |

None of these uses learning.

## Failure cases
1. **Both sensors share the fault.** With both reading 10 m too far, all 180 runs broke the limit and the comparison warned in none ([R5b log](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-29_p3_r5b-second-sensor.md)).
2. **A small weight becomes NaN.** ReLU seed 1, flip 25: a weight of 0.0148 became 5 × 10^36. The craft flew safely for about 1,500 s, then the sums overflowed. It ended 7 m/s over the limit with the switching shield and 16 m/s with optimisation ([R4b log](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-29_p3_r3-r4b-neural-bitflips.md)).
3. **The optimisation shield leaks a little.** 13 of its 900 ReLU runs at bit 30 had an ordinary command and still went over, by at most 0.029 m/s against the 0.02 allowed. That broke the 1% rule fixed in advance ([R4b log](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-29_p3_r3-r4b-neural-bitflips.md)). Expected cause, not tested: it enforces its condition at each sample, not over the second that follows.
4. **Safe but useless.** With the main sensor reading 10 m too near, the craft never broke the limit and never docked ([R5b log](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-29_p3_r5b-second-sensor.md)).

## Limitations
- **All simulated.** Noise, faults and sensor quality are my choices, not from data sheets. Nothing ran on flight hardware.
- **The networks copy the LQR.** None was trained by reinforcement learning, and all are small. A controller that behaves differently could fail differently.
- **Independence is assumed.** Two real sensors can share a cause of error, and the result does not survive that.
- **The parts were not tested together** in one system. The second-sensor shield still trusts the main sensor's velocity; the physics check covers that fault, but only as an alarm.
- **Bit flips:** one at a time, in stored float32 weights only. The shield, the checksum and the good copy were never hit, and a reload takes no time here. No upset rate is modelled, so nothing here is a failure rate in flight.
- **The physics check knows the exact dynamics.** With thrusters 10% weak it raised a false alarm in every run ([R5 log](https://github.com/markabena/Aerospace-ML/blob/main/experiments/2026-12-27_p3_r5-wrong-sensor-detector.md)).

## What's next
- **For P4, the mission-ops agent:** the same lesson should be tested there. A rule checker is only as good as the telemetry it reads, so some scenarios should give the checker wrong data.
- **Not run:** all the parts in one closed loop, with sensor faults and bit flips at the same time.
