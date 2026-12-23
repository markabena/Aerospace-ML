# 05 · Radiation Bit-Flip Robustness

**Ladder:** P2. See [its section of the project ladder](../../docs/context/project-ladder.md#p2-radiation-bit-flip-robustness).

**Status:** F1 to F4 done for fp32 on 11 of 81 channels, 3 seeds. Next: int8 (F5), then the write-up.

## Purpose
Inject radiation-style bit flips into the weights of the P1 telemetry detector (fp32 and int8) and measure when it fails silently, whether its uncertainty rises when it does, and whether a cheap range check catches the damage.

## Results so far (fp32)
Full numbers and failure cases: [experiment log](../../experiments/2026-12-23_p2_f1-f4-fp32-bitflips.md).

1. **When does it fail?** Single flips rarely matter: 0.52 ± 0.14% of flips in bits 20 to 31 change the detected events. Almost all the damage from weights is at bit 30, where 6.5 ± 2.3% do. Most of those are on one fragile channel (G-3).
2. **Does it know?** No, for single flips. In all 77 bit-30 flips that changed detection, dropout uncertainty stayed flat. With 10% of values hit it rose in 157 of 334.
3. **What catches it?** A checksum catches every flip. A weight range check caught all 77, and missed 4 of the 22 failures across all 12 bits. No fault produced inf or NaN, so a NaN guard alone would catch nothing here.

![Silent failures by bit, and what sigma does](results/f2_f3_fp32.png)

## Run it
Needs P1's data and U2 weights in place first (see [`data/README.md`](data/README.md)).

```
pip install -r requirements.txt
python -m src.run_fp32_sweep                 # about 85 min on 4 CPU cores
python -m src.run_fp32_sweep --bits 30 --n-weight 36 --n-bias 0 --n-dense 0 --name f1_fp32_bit30
python -m src.summarise_fp32
```

## Layout
- `src/bitflip.py`: the fault injector; `src/checks.py`: outcomes and checks
- `src/faulted_forecast.py`: fast forecasts with corrupted weights; `src/p1.py`: imports P1's detector and scorer without changing them
- `src/run_fp32_sweep.py`, `src/summarise_fp32.py`: the runs and their tables
- `tests/`: test scripts, run from the repo root through `tests/` with pytest
- `results/`: committed result files
- `data/`: local data only, never committed (see [`data/README.md`](data/README.md))

Every run gets a log in [`experiments/`](../../experiments/README.md) before its results are discussed anywhere.
