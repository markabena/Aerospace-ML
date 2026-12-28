---
date: 2026-12-23
project: P2
question: Does storing the P1 forecaster in int8 change how often a bit flip makes detection fail silently, whether MC-dropout uncertainty notices, and which check catches it?
commit: 31cde48 (sweep)
compute: Claude Code cloud container, 4 CPU cores, about 1 h 15 min
seeds: [0, 1, 2]
status: complete
verdict: Supports "int8 weights are robust, int32 biases are the weak point". 0 of 1,584 weight flips and 76 of 2,112 bias flips changed detection. Uncertainty stayed flat in all 76; a range check or a checksum caught all 76.
---

# P2 / F5: bit flips in an int8 version of the P1 forecaster

## Setup
- **Plan, written before the run:** [int8 plan](../docs/superpowers/plans/2026-12-23-bitflip-f5-int8.md). No changes were made to it.
- **Model:** the 33 models of the [fp32 run](2026-12-23_p2_f1-f4-fp32-bitflips.md) (11 channels, seeds 0, 1, 2). Weights stored as int8, biases as int32, one scale per tensor, no retraining.
- **Only storage is simulated.** Stored integers are turned back into floats before the forward pass. This is not a run on int8 hardware.
- **Data, scoring, uncertainty:** as in the fp32 run. Event-level scoring (Hundman 2018), no point adjustment.
- **Faults:** 4,488. Per model: 6 single weight flips at each of bits 0 to 7, 2 single bias flips at each of bits 0 to 31, and 3 runs per bit with 10% of the weights hit.
- **Reproduce:** from `projects/05_bitflip_robustness`: `python -m src.run_int8_sweep`, then `python -m src.summarise_int8`. Versions: [`f5_run_info.json`](../projects/05_bitflip_robustness/results/f5_run_info.json).

## Results
"Detection changed" means the event counts differ from the clean int8 model's, for better or worse. "Worse" means more missed events or more false alarms. Mean ± SD over 3 seeds.

### Cost of int8 itself
Event counts are the same as fp32 on 32 of 33 clean models. The exception is G-3, seed 1, which gains 2 false alarms. Source: [`f5_clean_cost.csv`](../projects/05_bitflip_robustness/results/f5_clean_cost.csv).

### When does it fail?
Source: [`f5_bit_curve.csv`](../projects/05_bitflip_robustness/results/f5_bit_curve.csv).

| Fault | Detection changed | Worse |
|---|---|---|
| One int8 weight, any bit | 0 of 1,584 | 0 of 1,584 |
| One int32 bias, bits 0 to 13 | 0 of 924 | 0 of 924 |
| One int32 bias, bits 14 to 31 | 76 of 1,188 (6.4 ± 2.1%) | 49 of 1,188 |
| 10% of weights, bit 0 | 0 of 99 | 0 of 99 |
| 10% of weights, bit 6 | 34.3 ± 7.0% | 24.2 ± 5.2% |
| 10% of weights, bit 7 (sign) | 31.3 ± 4.6% | 21.2 ± 3.0% |

- The largest forecast change from any single weight flip was 0.046, below the 0.05 at which the detector can react.
- 18 bias flips lost an event the clean model had found.
- No fault gave an inf or NaN forecast.

![Silent failures by bit, fp32 against int8](../projects/05_bitflip_robustness/results/f5_int8.png)

### Is int8 safer than fp32?
Bits whose single flip changes detection, estimated per model. Source: [`f5_vs_fp32.csv`](../projects/05_bitflip_robustness/results/f5_vs_fp32.csv).

| Model | Stored bits | Such bits, all channels | Share of stored bits | Such bits, without G-3 |
|---|---|---|---|---|
| fp32 | 2.89 million | 5,432 ± 1,445 | 0.19 ± 0.05% | 2,474 ± 1,564 |
| int8 | 0.75 million | 1,485 ± 499 | 0.20 ± 0.07% | 473 ± 162 |

- **Per stored bit: no difference.** Per model, int8 has about a quarter as many such bits, because it stores about a quarter as many bits.
- **How firm:** the int8 count comes from biases alone. If weight flips are treated as independent, 0 of 1,584 still allows a rate up to 0.19% (95% limit), or about 1,350 more bits per model. The int8 total would then be about 2,830, still under the fp32 mean. Without G-3 the same allowance gives about 1,960 against 2,474 ± 1,564 for fp32, so there the advantage is not shown.
- fp32 bits 0 to 19 were not tested and count as harmless.

### Does uncertainty rise?
Source: [`f5_uncertainty.csv`](../projects/05_bitflip_robustness/results/f5_uncertainty.csv).

| Faults that changed detection | Sigma rises | Flat | Falls |
|---|---|---|---|
| One bias | 0 of 76 | 76 | 0 |
| 10% of weights | 11 of 104 | 91 | 2 |

The sigma ratio of the 76 single failures runs from 0.92 to 1.32, median 1.01. With 10% of values hit, sigma rose in 157 of 334 fp32 failures but only 11 of 104 here. Those two sets are not matched: fp32 also hit biases, and its flips are far larger.

### Which check catches it?
Source: [`f5_checks.csv`](../projects/05_bitflip_robustness/results/f5_checks.csv).

| Check | One bias (76 failures) | 10% of weights (104 failures) | False alarms on clean models |
|---|---|---|---|
| Checksum (trivial) | 76 | 104 | 0 of 33 |
| Range of stored values | 76 | 97 | 0 of 33 |
| Forecast beyond ±1.1 | 9 | 28 | 9 of 33 |
| Sigma alarm | 0 | 14 | 0 of 33 |
| Sigma with a perfect reference | 0 | 11 | not applicable |

## Baselines
- **fp32 version (run here):** see the comparison above.
- **Checksum (trivial), run here:** catches everything, no false alarms. Nothing beats it for stored values.
- **[Shehayib 2026](https://arxiv.org/abs/2612.09186)** (preprint, Mars-image CNNs, not re-run): int8 weights robust, int32 biases fragile. Same pattern here, on a different network and task.

## Failure cases
1. **All events lost, uncertainty flat.** P-1, seed 0, `lstm1.bias_hh_l0` index 226, bit 24: stored value 4,513 becomes 16,781,730. The clean model finds 2 of 3 events; the faulty one finds none. Sigma ratio 1.15, no sigma alarm.
2. **One channel carries most failures again.** G-3 gives 54 of the 76, and its clean detector already misses its only event. Without it, 22 of 1,080 flips in bits 14 to 31 (2.0%) changed detection. Five channels had none.
3. **What the range check misses.** 7 of 104 failures with 10% of weights hit, all at bits 1 to 4. Six are G-3. The seventh, F-8 seed 2 at bit 4, loses the channel's only event.
4. **The forecast range check is still not usable as set.** All 9 single failures it "caught" are on F-8, M-2 and M-5, where it also alarms on every clean model. On the other channels it caught 0 of 67.

## Against what the plan expected
- Weight flips almost never matter: **held** for single flips.
- High bias bits are the main risk: **held**. Failures start at bit 14 and level off around bit 17.
- Range check does worse on weights than in fp32: **not testable for single flips**, since none failed. With 10% hit it caught 97 of 104, against 306 of 334 in fp32, so no sign of it.

## Verdict
Int8 storage removes the weight problem seen in fp32 and leaves a small, well-defined one in the biases. The detector still does not know when it is failing.

## Notes
- **A cheap fix to test:** the largest stored bias in any of the 33 models is 18,147, which fits in 16 bits. 73 of the 76 failures came from bits 16 to 31, which would not exist in int16. Expected to remove most of the risk; not tested.
- Rates assume a flip has happened. No orbit, shielding or upset rate is modelled.
- Not tested: activations, accumulator overflow, real int8 hardware, per-channel scales, the other 70 channels.
