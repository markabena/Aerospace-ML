# 06 · Runtime Assurance Shield

**Ladder:** P3. See [its section of the project ladder](../../docs/context/project-ladder.md#p3-runtime-assurance-shield).

**Status:** all experiments (R1 to R5, plus R5b) done, 3 seeds. The write-up (R6) is next.

## Purpose
Wrap a docking controller in a runtime assurance shield, using AFRL's library, and test whether it still keeps docking safe when the controller is corrupted (P2 faults) or the state is anomalous (P1).

## Results so far
Full numbers and failure cases: [neural controller with bit flips](../../experiments/2026-12-29_p3_r3-r4b-neural-bitflips.md), [second sensor](../../experiments/2026-12-29_p3_r5b-second-sensor.md), [wrong-sensor detector](../../experiments/2026-12-27_p3_r5-wrong-sensor-detector.md), [shield reproduction](../../experiments/2026-12-27_p3_r2-dunlap-explicit-shields.md) and [fault map](../../experiments/2026-12-27_p3_r4a-fault-map.md).

1. **When does it fail?** When the state is wrong. A 10 m position offset, or a velocity reading 10% low, broke the speed limit in every run with either shield. Finite wrong commands did not break the switching shield (0 of 540 runs); optimisation went 0.003 m/s over the allowance in 3 of 540. A NaN command switches both off, and a single bit flip in a neural controller can produce one. Other flips rarely broke the limit but often stopped the craft docking.
2. **Does it know?** No. With a 100 m offset the shields kept intervening, on 65% and 99% of steps, and every run still broke the limit.
3. **What catches it?** A check against the known dynamics sees sudden faults and drifts in time. It mostly misses a constant offset that was there from the start. P1's network, retrained on docking runs, beat the checks that need no learning on no fault, and missed slow drift. A second, independent position sensor closes the hole, by comparison or by letting the shield read whichever sensor says the target is nearer. Neither works if both sensors share the fault. For bit flips, a checksum on the weights and a NaN check before the shield.

![Runs that broke the speed limit, by fault](results/r4a_violations.png)

## Run it
**Python 3.10.** `safe-autonomy-sims` requires Python >=3.10,<3.11, so this project uses its own Python 3.10 environment, not the repo's 3.11 one. CI runs its tests in a separate Python 3.10 job that installs only this folder's `requirements.txt`.

```
pip install -r requirements.txt
python -m src.run_r2                       # under a minute on 4 CPU cores
python -m src.run_fault_map                # about 9 min
python -m src.run_fault_map --noise-free   # about 3 min
python -m src.summarise

# R5, needs torch (see requirements.txt)
python -m src.make_runs                    # about 7 min
python -m src.run_detectors --part plain
python -m src.run_detectors --part fit --seed 0     # then net and flips; repeat for seeds 1 and 2
python -m src.run_detectors --part merge
python -m src.run_detectors --part posthoc
python -m src.summarise_detectors

# R5b, second sensor
python -m src.run_second_sensor --part detect   # about 18 min on 4 CPU cores
python -m src.run_second_sensor --part loop     # about 13 min
python -m src.summarise_second_sensor

# R3 and R4b, neural controller; only train needs torch
python -m src.run_neural --part train      # about 2 min
python -m src.run_neural --part healthy    # about 5 min
python -m src.run_neural --part flips      # about 45 min
python -m src.run_neural --part above1     # about 6 min
python -m src.summarise_neural
```

## Layout
- `src/cwh.py`: dynamics, limits and the LQR controller; `src/shields.py`: wrappers around AFRL's shields
- `src/faults.py`, `src/monitors.py`, `src/simulate.py`: faults, physics checks and one docking run
- `src/run_r2.py`, `src/run_fault_map.py`, `src/summarise.py`: the runs and their tables
- `src/make_runs.py`, `src/detectors.py`, `src/forecaster.py`, `src/run_detectors.py`, `src/summarise_detectors.py`: the wrong-sensor detectors (R5); `src/siblings.py` loads P1's network and P2's injector
- `src/second_sensor.py`, `src/run_second_sensor.py`, `src/summarise_second_sensor.py`: the second sensor (R5b)
- `src/policy.py`, `src/run_neural.py`, `src/summarise_neural.py`: the neural controller and its bit flips (R3, R4b)
- `tests/`: test scripts, run from the repo root through `tests/` with pytest
- `results/`: committed result files
- `data/`: local data only, never committed (see [`data/README.md`](data/README.md)); this project needs no dataset

Every run gets a log in [`experiments/`](../../experiments/README.md) before its results are discussed anywhere.
