# P3 R5: does a learned detector catch the wrong sensor readings that beat the shield?

Written and committed before any detector was trained. Changes made later go under "Changes" with a date.

## Why now
[R4a](../../../experiments/2026-12-27_p3_r4a-fault-map.md) showed that a wrong state breaks both shields. R5 now comes before the neural controller (R3). The project coordinator, a Claude session, picked that order while Mark was away; Mark can reverse it. The neural controller stays in the plan.

## Question
1. Does P1's detector, retrained on simulated docking runs, warn before the speed limit is broken, and more often than checks that need no learning?
2. Does its dropout uncertainty warn?
3. When its stored weights take a bit flip (P2), does it go quiet without anyone noticing?

## What this can and cannot show
**Can show**
- Whether learning adds anything over the known orbital dynamics when both see the same data.
- Which faults leave no trace in one consistent stream of position, velocity and commands.
- How a bit flip changes a detector that is the only thing watching the shield's input.

**Cannot show**
- How it would do on a real sensor. The noise is Gaussian, independent and of a size I chose; the faults are ones I invented.
- That it beats physics in flight. The physics check here knows the exact dynamics, which flatters it. The training runs come from the same simulator as the tests, which flatters the detector.
- Any result about the P1 detector trained on SMAP/MSL. This is the same network and training recipe with new data.
- What the craft should do after an alarm. Only detection is scored.

One limit can be worked out in advance. The controller and the shield read the same wrong state, so the commands agree with it. A constant offset of b metres then shows up only as a velocity change of at most 3n²b per second: about 0.00003 m/s each second for 10 m, against noise of 0.002 m/s. Any detector on this data has to wait minutes to see it. An independent sensor would not, and is not modelled here.

## Prior work
Learned fault detection on spacecraft is an active field, and [an honest benchmark of learned and classical fault-tolerant control, 2026](https://arxiv.org/abs/2606.25374) (abstract only) already warns that learned gains often come from simulation and narrow fault sets. No claim of a new detector is made here. One search (alphaXiv, 27 Dec 2026) found no paper that puts bit flips into the monitor that guards a docking shield's state.

## Data
- Same simulator, noise, starts and faults as R4a, both shields.
- **Training:** fault-free runs, seeds 200 to 204. **Thresholds:** fault-free runs, seeds 100 to 102. **Test:** seeds 0, 1, 2, the R4a runs themselves. 30 starts per seed and shield.
- **Test conditions:** fault-free, the 22 state faults, and the 6 finite command faults. In the command faults the sensors are right, so every alarm there is false.
- **Mismatch runs, fault-free:** sensor noise doubled; thrusters 10% weaker than commanded. A stand-in for the gap between simulation and flight.

## Detectors
Each has two time scales, fast (one step) and slow (60 s), and separate position and velocity parts. Any part over its threshold raises the alarm. **Every threshold is the largest value on the threshold runs**, so all detectors get the same rule.

| Detector | Signal |
|---|---|
| Jump check (trivial) | change in the measured state over 1 s and over 60 s |
| Envelope check (trivial) | measured distance or speed above anything in the threshold runs |
| Physics check | 1 s and 60 s prediction error, as in R4a |
| Learned forecaster | error of P1's network, raw and averaged with a 60 s exponential window |
| Dropout spread | standard deviation over 20 dropout passes of the same network, raw and averaged the same way |

**The network** is P1's: two LSTM layers of 80, dropout 0.3, one linear layer, Adam, mean squared error, last 20% of runs held out, early stopping. Three networks, seeds 0, 1, 2.

**Differences from P1, all needed for docking and most in the network's favour:** one network for all six state values, not one per channel; it sees the three thrust commands; it predicts the change over the next second, not the value; it reads the whole run so far, not a 250-step window; errors are averaged with their sign; batches of 16 runs, up to 300 epochs, patience 20; and the threshold is fixed and causal, because P1's dynamic threshold looks at later data.

## Bit flips
Single flips in the stored fp32 weights, position uniform over all stored values, using P2's injector: 100 flips per network at bit 30 and 100 with the bit uniform over 20 to 31. Thresholds stay as they were. Each faulty network is scored on 30 fault-free test runs and on 30 runs of each of three faults: velocity 25% low, drift 0.2 m/s, position offset 25 m at onset (switching shield, 10 starts per seed).
- **Silenced:** it now misses at least half of the fault runs the clean network caught in time, and does not raise false alarms as below.
- **Crying wolf:** it alarms on at least half of the fault-free runs the clean network left alone.
- **Unaffected:** neither.
- Checks compared: checksum (trivial) and weight range, both from P2.

## Scoring
- **In time:** the first alarm is at or after the fault begins and before the speed limit is broken. An alarm before the fault begins is a false alarm. (R4a did not make that distinction, so its counts can differ slightly.)
- Rates are over runs that broke the limit, per network seed, then mean ± SD over the 3 networks. The checks without learning have one value.

## Rules fixed now
1. **The learned detector adds something** if, on at least one state fault with 20 or more violating runs, it warns in time at least 10 points more often than the physics check and both trivial checks, with false alarms on at most 10% of fault-free runs.
2. **The hole stays open** if every detector warns in time in fewer than half of the violating runs for an offset present from the start of 5, 10 and 25 m.
3. **Dropout spread is useful** if it meets rule 1 in place of the learned detector.
4. **A bit flip can silence the detector unseen** if any flip silences it. The rate is reported per flip and per bit group.

## Changes
- **2026-12-27, before scoring finished.** State-fault runs are cut at the violation, since a later alarm is late anyway, to save time. No rule changed.
- **2026-12-27, after the results.** Added a post hoc check of the physics thresholds raised by 10 to 100%, to see whether its lead came from alarming more often.
