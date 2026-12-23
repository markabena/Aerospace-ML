# P2 F5: bit flips in an int8 version of the P1 forecaster

Written and committed before any int8 fault was run. The [fp32 results](../../../experiments/2026-12-23_p2_f1-f4-fp32-bitflips.md) were already known. Changes made later go under "Changes" with a date.

## Question
Does storing the detector in int8 change how often a bit flip makes it fail silently, whether dropout uncertainty notices, and which check catches it?

## The int8 model
- **Weights:** int8, one scale per tensor, symmetric: scale = largest absolute weight / 127. No retraining.
- **Biases:** int32, as integer runtimes store them. Scale = weight scale / 127, because LSTM inputs and states here lie in [-1, 1] and would be int8 with scale 1/127.
- **What is simulated:** the storage. Stored integers are turned back into float32 before the forward pass, and activations stay float. This is not a run on int8 hardware, and overflow of an int32 accumulator is not modelled.
- Why biases are included: [Shehayib 2026](https://arxiv.org/abs/2612.09186) found int8 weights robust and their int32 biases the weak point. Testing weights only would miss that.

## Faults
Two's complement. Bit 7 is the sign of a weight, bit 31 the sign of a bias. Same 33 models, data, detector and scorer as the fp32 run.
- **Single weight flip:** bits 0 to 7, 6 per model and bit (1,584 faults).
- **Single bias flip:** bits 0 to 31, 2 per model and bit (2,112 faults).
- **10% of weights:** the same bit in 10% of the values of every weight tensor, 3 per model and bit (792 faults). Biases are left alone, because "the same bit" means different things in 8 and 32 bits.

## Measures
Outcomes, sigma rules and checks are those of the [fp32 plan](2026-12-23-bitflip-f1-f4-fp32.md), with the clean **int8** model as reference. Checksum and range check run on the stored integers. Also reported:
- **Cost of int8 itself:** clean int8 event counts against clean fp32.
- **Per stored bit:** all bits of the int8 model. For fp32 only bits 20 to 31 were tested. Its rate over all 32 bits is computed as if bits 0 to 19 were harmless. That is an assumption, supported by 0 of 792 single weight flips at bits 20 to 23 changing detection.
- **Per model:** the per-bit rate times the number of stored bits, since int8 stores about a quarter as many. This assumes upsets strike every stored bit equally.
- All rates with and without G-3, which dominated the fp32 failures.

## Expected (so it can be wrong)
A weight flip can change a weight by at most 128 steps, about the size of the largest weight, so weight flips should almost never matter. High bias bits should be the main risk. The range check should do worse on weights than in fp32, because int8 values already fill the range.
