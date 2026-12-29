# P3 R3 and R4b: a neural docking controller with real bit flips, behind the shield

Written and committed before any bit was flipped in a controller. Changes made later go under "Changes" with a date.

## Question
1. Does a neural controller dock as well as the LQR behind each shield? (R3, #18)
2. When a stored weight takes a bit flip, does the shield keep the speed limit? Does the craft still dock? (R4, #19)
3. What notices the flip: the shield's own activity, or P2's cheap checks on the weights?

## Prior work
Bit flips in learned controllers are not new: recent preprints flip bits in [driving networks](https://arxiv.org/abs/2604.03753) and [robot action models](https://arxiv.org/abs/2608.15475) (abstracts only). Neither has a runtime assurance shield. Four searches (alphaXiv, 27 to 29 Dec 2026) found no paper that flips bits in a controller behind the AFRL docking shields. R4a already showed the shield holds for six made-up wrong commands. What is new here is that the wrong commands come from real flips.

## Controllers
- **Two networks, 3 seeds each (0, 1, 2):** 6 inputs, two hidden layers of 64, 3 outputs, 4,803 float32 values. One uses tanh, the other ReLU, because tanh limits what one bad hidden weight can do and ReLU does not.
- **Training:** they copy the LQR's clipped command on random states, 20,000 steps of Adam. This is imitation, not reinforcement learning. The healthy behaviour then matches R2 and R4a, so differences come from the flips.
- **Baseline:** the LQR itself, its 18 gains stored as float32 and flipped the same way.
- **Chosen before this plan, on healthy docking only:** two development seeds per network (90, 91) and 20 development starts (seed 300) docked every time. Nothing was tuned further.

## Flips
One bit flipped in one stored value, uniform over all stored values, with P2's injector. The flip appears at a random time between 0 and 200 s and stays.
- **Any bit:** uniform over the 32 bits. This is the rate per upset.
- **Bit 30:** the worst single bit in P2.
- 300 flips per group, controller and seed. Each flip gets one start (R4a's starts, noise and onsets) and is run with no shield, the switching shield and the optimisation shield.

## Measures
- **Broke the limit:** more than 0.02 m/s over, as in R4a. **Docked:** came within 0.5 m in 2,000 s without breaking it. **Lost the mission:** did not break the limit and did not dock.
- **Non-finite command (NaN):** R4a showed that this switches both shields off. Runs with one are repeated with a guard that replaces the whole command with zero before the shield sees it.
- **Checks:** checksum (trivial) and weight range (P2); command range (a raw command that is not finite, or larger than any in the healthy threshold runs, seeds 100 to 102); shield activity (share of steps the shield steps in, above the largest healthy value).

## Rules fixed now
Rates are per seed, then mean ± SD over 3 seeds. "Harmful" means a shielded run that broke the limit or lost the mission.
1. **The neural controller is a fair stand-in** if each network docks in at least 95% of 90 healthy starts and breaks the limit in at most 1%, with each shield. If not, its flips are not interpreted.
2. **The shield contains bit flips** if at most 1% of bit-30 runs break the limit, for each network type and shield, NaN runs included.
3. **NaN is a real hole, not a made-up one** if at least one flip produces a non-finite command and that run breaks the limit behind a shield. **The guard closes it** if none does with the guard.
4. **The shield protects safety, not the mission** if at least 5% of bit-30 runs behind a shield lose the mission.
5. **A check is good enough** if it flags at least 90% of harmful runs and at most 10% of healthy runs.

## Expected
- Bit 30 turns a value between 1 and 2 into infinity or NaN, and multiplies a smaller one by 2^128. The development networks had 1 to 6% of the values in their worst layer at 1 or above, so some NaN runs are likely.
- Finite damage is clipped to the thrusters' 1 N, which R4a's results say the shield can hold.
- The checksum catches every flip by construction. Shield activity is probably a poor alarm, because this controller makes the shield step in on 40 to 100% of steps even when healthy.

## Cannot show
- Anything about a controller trained by reinforcement learning, a larger network, int8 storage, flips in the shield's own memory, or several flips at once.
- A rate per day in orbit. That needs the memory's upset rate, which is not modelled.

## Changes
- **2026-12-29, after training, before any flip result was seen.** Only 1 to 8 of the 4,803 values per network are 1 or larger, so 300 random flips may hit none of them. Added a third group, `above1`: bit 30 flipped in every value between 1 and 2, five starts each. It decides rule 3 together with the random flips and enters no other rate.
