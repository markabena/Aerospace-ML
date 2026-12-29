---
date: 2026-12-29
project: P3
question: When a neural docking controller takes a real bit flip, does the shield keep the speed limit, does the craft still dock, and what notices?
commit: 96884b0 (plan, controller and random flips), 7e84528 (flips of every value of 1 or more); tables from the commit that adds this log
compute: Claude Code cloud container, 4 CPU cores; training 2 min, healthy runs 5 min, random flips 45 min, large-value flips 6 min
seeds: [0, 1, 2]
status: complete
verdict: Mostly supports. Behind a shield, a flipped weight almost never broke the speed limit unless it turned the command into NaN, which switches the shield off. A one-line guard closed that hole in every run. The shield does not save the mission, and its own activity does not reveal the fault; a checksum does.
---

# P3 / R3 and R4b: a neural docking controller with real bit flips

## Setup
- **Plan, written before any flip:** [R3/R4b plan](../docs/superpowers/plans/2026-12-29-rta-shield-r3-r4b-neural-bitflips.md). One group of flips was added after training and before any flip result was seen; the plan says so.
- **Controllers:** two small networks (tanh and ReLU, 4,803 float32 values each), 3 seeds each, trained to copy the LQR. The LQR's own 18 gains, flipped the same way, are the baseline.
- **Flips:** one bit in one stored value, P2's injector, appearing between 2 and 200 s into the run and staying. 300 flips per network and group: a random bit, and bit 30 (P2's worst). Same starts, noise and shields as [R4a](2026-12-27_p3_r4a-fault-map.md).
- **Lost the mission:** kept the limit but did not dock within 2,000 s. **Harmful:** broke the limit or lost the mission.
- **Reproduce:** from `projects/06_rta_shield`: `python -m src.run_neural --part train`, `healthy`, `flips`, `above1`, then `python -m src.summarise_neural`.

## Results
### Healthy controllers (R3)
All six networks and the LQR docked in 90 of 90 runs behind each shield, with no violation and the same time to dock within 1 s ([`r4b_healthy_summary.csv`](../projects/06_rta_shield/results/r4b_healthy_summary.csv)). Without a shield every one of them breaks the limit even when healthy, as in R2, because the LQR they copy is aggressive.

### One flipped bit behind a shield (R4)
900 runs per row and group, mean over 3 seeds ([`r4b_flip_summary.csv`](../projects/06_rta_shield/results/r4b_flip_summary.csv)).

| Controller | Shield | Random bit: broke limit | Random bit: lost mission | Bit 30: broke limit | Bit 30: lost mission |
|---|---|---|---|---|---|
| Neural, tanh | switching | 0% | 3.7% | 0% | 81.8 ± 2.7% |
| Neural, tanh | optimisation | 0% | 3.7% | 0% | 83.9 ± 3.4% |
| Neural, ReLU | switching | 0% | 2.8% | 0.3% | 35.2 ± 4.1% |
| Neural, ReLU | optimisation | 0% | 2.9% | **1.9 ± 0.8%** | 33.8 ± 2.4% |
| LQR gains | switching | 0% | 3.9% | 0% | 24.6 ± 2.2% |
| LQR gains | optimisation | 0% | 5.1% | 0% | 56.7 ± 3.2% |

![Share of shielded runs that docked, never docked or broke the limit](../projects/06_rta_shield/results/r4b_flips.png)

- **The 20 violations behind a shield come in two kinds.** 7 had a NaN command, and went as far as 18 m/s over the limit. The other 13, all with the optimisation shield, were at most 0.029 m/s over, against the 0.02 m/s that is allowed. That is the same small leak seen in R4a.
- **No random-bit flip broke the limit** in 5,400 shielded runs.

### NaN commands, and the guard
Source: [`r4b_nan_runs.csv`](../projects/06_rta_shield/results/r4b_nan_runs.csv).

| Flips | Runs with NaN, both shields | Broke the limit | Broke it with the guard |
|---|---|---|---|
| Random draw of bit 30 | 16 | 7 | 0 |
| Bit 30 of every value of 1 or more (25 values, 5 starts each) | 250 | 238 | 0 |

- **The hole is real.** R4a used a made-up NaN. Here single flips produce it.
- **It needs no large weight.** 14 of the 16 random cases came from ReLU weights below 1: the flip makes them about 10^36 to 10^38, sums overflow to infinity, and infinity minus infinity is NaN. I had expected only values of 1 or more to do this.
- **The guard** replaces a NaN command with zero before the shield sees it. Then the shield works again, but the craft still never docks.
- These flips are rare: 25 of the 28,818 stored network values are 1 or larger.

### What notices a harmful flip
Share of harmful shielded runs flagged, and false alarms on healthy runs ([`r4b_checks.csv`](../projects/06_rta_shield/results/r4b_checks.csv)).

| Check | tanh, bit 30 | ReLU, bit 30 | LQR, bit 30 | tanh, random bit | ReLU, random bit | LQR, random bit | Healthy |
|---|---|---|---|---|---|---|---|
| Checksum (trivial) | 100% | 100% | 100% | 100% | 100% | 100% | 0% |
| Weight range | 100% | 100% | 100% | 85% | 65% | 47% | 0% |
| Command range | 4% | 87% | 100% | 3% | 29% | 46% | 0% |
| Shield activity | 3% | 42% | 25% | 2% | 12% | 25% | 2% |

- **The shield does not know.** A healthy controller already makes it step in on 41 to 75% of steps, so its activity says little.
- **tanh fails quietly.** Its bad commands stay inside the normal range, so 96% of harmful bit-30 runs look normal from outside.
- The checksum catches every flip by construction, including the harmless ones.

## Rules fixed in advance
| Rule | Outcome |
|---|---|
| 1. The neural controller is a fair stand-in | **Yes**, 100% docked, 0% broke the limit |
| 2. The shield contains bit flips (at most 1% broke the limit at bit 30) | **Yes in 5 of 6 cases. No for ReLU with the optimisation shield**, 1.9% |
| 3. NaN is a real hole, and the guard closes it | **Yes to both** |
| 4. The shield protects safety, not the mission (at least 5% lost at bit 30) | **Yes**, 25 to 84% |
| 5. A check is good enough (90% caught, at most 10% false), bit 30 | **Checksum and weight range: yes.** Command range: only for the LQR. Shield activity: no |

## Baselines
- **LQR gains, flipped the same way:** re-run here. The simple controller loses the mission about as often per random flip. It has 18 values to hit instead of 4,803, so in the same memory it would be hit far less often. That exposure is arithmetic, not a measurement.
- **Checksum** is the trivial check. Nothing beat it.

## Failure cases
1. **ReLU seed 1, flip 25.** Weight 0.0148 in the first layer became 5 × 10^36. The craft flew safely for 1,500 s, then drifted to where the network overflowed. The command turned to NaN and it ended 7 m/s (switching) and 16 m/s (optimisation) over the limit.
2. **ReLU seed 1, flip 70, optimisation shield.** NaN again, 18 m/s over the limit.
3. **ReLU seed 1, flip 159, optimisation shield.** No NaN, 0.029 m/s over the limit: the worst of the small leaks.
4. **tanh, bit 30.** About four of five flips stopped the craft docking, and in most of those runs no command left the normal range.

## Verdict
Mostly supports. The shield does its job for wrong commands from real flips, provided the command is a number. The full guard is three cheap parts: a checksum on the weights, a NaN check before the shield, and the shield itself. Reloading the weights after a checksum alarm should restore the mission. Expected, not tested.

## Notes
- **What this cannot show:** a controller trained by reinforcement learning, a larger network, int8 storage, flips in the shield's own memory, several flips at once, or a rate per day in orbit. The networks copy the LQR, so their healthy behaviour is not independent evidence.
- Bit 30 is a worst case chosen on purpose. The random-bit columns are closer to what one upset would do.
- 0 violations in 900 runs per row still allows a true rate up to about 0.3% (95%), before counting that runs share three networks.
- **Data fix:** the first result files recorded the flip time as 0 in every row, a bookkeeping error in the output column only. The column was recomputed from the same seeded draw before this log was written. The runs themselves used the right times.
- **Next:** reload the weights when the checksum fires and check that docking comes back, then the P3 write-up (#21).
