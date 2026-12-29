# P3 R4c: does reloading the weights bring the mission back?

Written and committed before the run. Changes made later go under "Changes" with a date.

## Question
[R4b](../../../experiments/2026-12-29_p3_r3-r4b-neural-bitflips.md) found that a flipped weight often stops the craft docking, and that a checksum notices every flip. If the checksum runs on a timer and the stored weights are reloaded from a good copy when it fails, does the craft dock again?

## Setup
- **Same flips as R4b:** the first 100 bit-30 flips of each controller and seed (tanh, ReLU and LQR gains; 900 flips), with the same starts, noise, flip times and both shields. R4b's runs of those flips are the "no reload" comparison.
- **Repair:** the checksum runs every 10 s or every 100 s. The first check after the flip fails, and the clean weights are used from that step on. The NaN guard is on.
- **Baseline:** the healthy runs of R4b.

## Rules fixed now
Per controller type and shield, mean over 3 seeds.
1. **Reloading restores the mission** if at least 99% of runs dock with the 10 s check.
2. **It stays safe** if at most 1% of runs break the speed limit, for both check intervals.

**Expected:** both hold. The shield keeps the craft inside the limit until the reload, and the healthy controller docks from anywhere inside it.

## Cannot show
Whether the good copy or the checksum code is itself hit, how long a reload takes on real hardware (here it is instant), or what happens when a flip comes back at once, as with a permanently damaged memory cell.

## Changes
None yet.
