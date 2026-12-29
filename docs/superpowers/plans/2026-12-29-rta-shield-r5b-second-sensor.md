# P3 R5b: does a second, independent sensor catch the offset nothing else caught?

Written and committed before any run. Changes made later go under "Changes" with a date.

## Why now
[R5](../../../experiments/2026-12-27_p3_r5-wrong-sensor-detector.md) found that no detector reading one sensor reliably catches a 5 or 10 m position offset that is there from the start, while a 10 m offset breaks the speed limit in every run. The project coordinator, a Claude session, picked this step; Mark can reverse it. The neural controller (R3, #18) stays in the plan.

## Question
1. Does comparing the main sensor with a second position sensor warn before the speed limit is broken?
2. How good does the second sensor have to be, and what happens when both sensors share the fault?
3. Is an alarm needed at all, or can the shield simply use whichever sensor says the target is nearer?

## Prior work
Comparing independent sensors is standard fault detection, not a new idea. NASA's DART (2005) is the flight case: its main GPS receiver read velocity about 0.6 m/s wrong, its collision avoidance used the same navigation data, and it hit its target. The [public summary](https://www.nasa.gov/pdf/148072main_DART_mishap_overview.pdf) recommends collision-avoidance sensing independent of the main navigation sensors (read through an automatic summary, not word for word). [Zongo & Wei 2026](https://arxiv.org/abs/2607.10014) showed for drones that correcting the state helps where filtering the command does not. Two searches (alphaXiv, 29 Dec 2026) found no test of either on the AFRL docking shields. The part that may be new is small: how good the second sensor must be for this shield's limit.

## What this can and cannot show
**Can show:** the size of offset a comparison can see for a given quality of second sensor, and whether that is soon enough for this shield.

**Cannot show**
- That any real sensor is this good. The noise and bias levels are my choice, not taken from a data sheet.
- That two real sensors are independent. Independence is assumed, then deliberately broken in the shared-fault runs.
- Which sensor is wrong. Two sensors can disagree but cannot vote.

## Worked out in advance
- The limit grows by 4n = 0.0041 m/s per metre, and a violation is scored above 0.02 m/s. So reading the distance 4.9 m too long is about the most the scoring tolerates. 5 m is just over it.
- With both sensors sharing the fault fully, the difference between them holds no trace of it. The comparison must fail there.
- Every offset fault points along the true position, so a second sensor that measures only distance sees it fully. That flatters the distance-only comparison. A sideways offset would not show in it, but would also barely change the speed limit.

## Second sensor
Position only, one reading a second, on the same runs as R4a. Independent Gaussian noise per axis, plus a constant bias drawn once per run (Gaussian per axis). It takes no part in control.
- **Reference sensor:** noise 1 m, bias 0.5 m per axis. The main sensor has 0.1 m noise and no bias.
- **Quality grid:** noise 0.1, 0.5, 1, 2, 5 m by bias 0, 0.5, 1, 2 m.
- **Shared fault:** the second sensor also gets 50%, 90% or 100% of the main sensor's position offset or drift.

## Detectors
Same rule as R5: thresholds are the largest values on fault-free threshold runs (seeds 100 to 102), redrawn for each sensor quality.

| Detector | Signal |
|---|---|
| Physics check (R5, best single-sensor check) | 1 s and 60 s prediction error of the main sensor |
| Distance comparison (trivial) | difference in distance between the sensors, raw and 60 s average |
| Position comparison | length of the position difference, raw and of its 60 s average |
| Physics or position comparison | either alarms |

## Runs
- **Detection:** R4a's test runs, seeds 0, 1, 2, 30 starts, both shields: fault-free, 22 state faults, 6 finite command faults, noise doubled on both sensors, thrust 10% weak. The quality grid uses fault-free and offsets from the start of 5, 10 and 25 m.
- **In the loop:** the shield's position comes from (a) the main sensor, (b) the second sensor, (c) the mean of both, (d) the nearer of the two. Velocity and the controller always use the main sensor. Faults: none; main sensor offset from start by 5, 10, 25, 100 m outward and 10 m inward; drift 0.2 m/s; second sensor offset from start by 10 m outward and inward with the main sensor right; and 10 m outward on both. Reference sensor.

## Rules fixed now
Rates pool both shields and are given per seed, then mean ± SD over 3 seeds.
1. **The comparison closes the hole** if, with the reference sensor, it warns in time in at least 95% of violating runs at 5 m and at 10 m from the start, with false alarms on at most 10% of fault-free runs.
2. **It adds something** if it beats the physics check by at least 10 points on either of those faults.
3. **Independence is what matters** if, with the fault fully shared, it warns in time in at most 10% of violating runs at 10 m from the start.
4. **The nearer-of-two shield works without an alarm** if it breaks the limit in at most 1% of runs in every single-sensor fault above, and still docks in at least 90% of fault-free runs.

**Expected:** 10 m passes rule 1 and 5 m is borderline, because the raw threshold should land near 6 m and the average needs some seconds to respond. Rule 3 holds by construction.

## Changes
- **2026-12-29, after the results.** Added a table of how long before the violation each alarm came. No rule changed.
