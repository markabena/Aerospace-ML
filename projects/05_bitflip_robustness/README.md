# 05 · Radiation Bit-Flip Robustness

**Ladder:** P2. See [its section of the project ladder](../../docs/context/project-ladder.md#p2-radiation-bit-flip-robustness).

**Status:** F1 to F5 done (fp32 and int8) on 11 of 81 channels, 3 seeds. Next: the write-up.

## Purpose
Inject radiation-style bit flips into the weights of the P1 telemetry detector (fp32 and int8) and measure when it fails silently, whether its uncertainty rises when it does, and whether a cheap range check catches the damage.

## Results so far (fp32)
Full numbers and failure cases: [experiment log](../../experiments/2026-12-23_p2_f1-f4-fp32-bitflips.md).

1. **When does it fail?** Single flips rarely matter: 0.52 ± 0.14% of flips in bits 20 to 31 change the detected events. Almost all the damage from weights is at bit 30, where 6.5 ± 2.3% do. Most of those are on one fragile channel (G-3).
2. **Does it know?** No, for single flips. In all 77 bit-30 flips that changed detection, dropout uncertainty stayed flat. With 10% of values hit it rose in 157 of 334.
3. **What catches it?** A checksum catches every flip. A weight range check caught all 77, and missed 4 of the 22 failures across all 12 bits. No fault produced inf or NaN, so a NaN guard alone would catch nothing here.

![Silent failures by bit, and what sigma does](results/f2_f3_fp32.png)

## Results so far (int8)
Weights stored as int8, biases as int32. Storage only: the arithmetic still runs in float. Full numbers and failure cases: [experiment log](../../experiments/2026-12-23_p2_f5-int8-bitflips.md).

1. **When does it fail?** Only through the biases. 0 of 1,584 weight flips changed detection; 76 of 2,112 bias flips did, all at bit 14 or above. 54 of the 76 are on G-3.
2. **Does it know?** No. Uncertainty stayed flat in all 76.
3. **What catches it?** A checksum or a range check on the stored values caught all 76.

Per stored bit, int8 is no safer than fp32 (about 0.2% of bits in both). Per model it has about a quarter as many dangerous bits, because it stores about a quarter as many.

![Silent failures by bit, fp32 against int8](results/f5_int8.png)

## Run it
Needs P1's data and U2 weights in place first (see [`data/README.md`](data/README.md)).

```
pip install -r requirements.txt
python -m src.run_fp32_sweep                 # about 85 min on 4 CPU cores
python -m src.run_fp32_sweep --bits 30 --n-weight 36 --n-bias 0 --n-dense 0 --name f1_fp32_bit30
python -m src.summarise_fp32
python -m src.run_int8_sweep                 # about 75 min on 4 CPU cores
python -m src.summarise_int8
```

## Layout
- `src/bitflip.py`: the fault injector; `src/checks.py`: outcomes and checks
- `src/faulted_forecast.py`: fast forecasts with corrupted weights; `src/p1.py`: imports P1's detector and scorer without changing them
- `src/quantise.py`: int8 weights and int32 biases
- `src/run_fp32_sweep.py`, `src/run_int8_sweep.py`, `src/summarise_fp32.py`, `src/summarise_int8.py`: the runs and their tables
- `tests/`: test scripts, run from the repo root through `tests/` with pytest
- `results/`: committed result files
- `data/`: local data only, never committed (see [`data/README.md`](data/README.md))

Every run gets a log in [`experiments/`](../../experiments/README.md) before its results are discussed anywhere.
