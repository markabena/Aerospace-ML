---
date: 2026-12-30
project: P4
question: Why did the development run on Kaggle run out of GPU memory on a single conversation, and does the fix make the longest possible conversation fit?
commit: 480f6d59a55b36aed9cf5a50c297a59530ab5ff2
compute: Kaggle GPU, 2 x Tesla T4, 656.5 s
seeds: none (memory measurement on random tokens, one pass per length)
status: complete
verdict: Cause found and fixed. Without the fix both models run out of memory at 8,000 tokens; with it 18,500 tokens needs at most 3.55 GB extra per GPU. Says nothing about how the models behave.
---

# P4 / A5: GPU memory for one long conversation

A technical check, not a result about the agents. It covers two failed development runs that saved nothing.

## The failed runs
| Run | Code | Stopped after | Cause |
|---|---|---|---|
| 1 (2026-12-29) | main after PR 54 | 26.8 s | Kaggle also has the `google.colab` package, so the notebook tried to open Google Drive. Fixed in PR 56 |
| 2 (2026-12-29) | 1034fb3 | 1,365.6 s | Granite 8B: "Out of GPU memory on a single conversation". No group had finished. The length of that conversation is MISSING (the code did not print it; it does now) |

## Cause
A conversation that runs alone has no padding mask. transformers 5.27.1 then asks PyTorch for grouped-query
attention. In PyTorch 2.10 to 2.13 the memory-efficient code refuses that request, and the fast alternatives need a
newer GPU than a T4, so the plain "math" code runs. Its memory grows with the square of the length. (Read in the
PyTorch and transformers source. Kaggle had PyTorch 2.11.0.) Padded batches do have a mask, so they never hit it.

## Setup
- **Fix:** `avoid_slow_attention` in `src/hf_model.py`: on GPUs older than capability 8.0, a lone conversation takes the same route as a batch.
- **Input:** random token ids, one conversation, 20 new tokens, float16. 18,500 tokens was chosen as a bound: 40 turns of 400 tokens plus the prompt and tool results. That bound is an estimate, not a measurement.
- **Measure:** highest extra memory on either GPU.
- **Reproduce:** `notebooks/p4_memory_check.ipynb` on Kaggle, GPU T4 x2.

## Results
Extra GB on the fuller GPU. "Does not fit" means the GPU ran out of memory.

| Tokens | Granite 8B, before | Granite 8B, fixed | Qwen 9B, before | Qwen 9B, fixed |
|---|---|---|---|---|
| 4,000 | 5.43 | 0.77 | 2.92 | 0.61 |
| 8,000 | does not fit | 1.54 | does not fit | 1.19 |
| 12,000 | does not fit | 2.31 | does not fit | 1.76 |
| 18,500 | does not fit | 3.55 | does not fit | 2.70 |

Free after loading: 6.1 and 6.3 GB (Granite), 4.5 and 6.4 GB (Qwen).

Full numbers: [`p4_memory_check.json`](../projects/07_ops_agent_eval/results/p4_memory_check.json), copied from the run's log.

## Failure cases and limits
- Batches of several long conversations were not measured. If one does not fit, the code splits it, down to single conversations, which now fit.
- That the outputs are unchanged was checked on a tiny random model on CPU (`tests/test_hf_model.py`), not on the real models.
- One pass per length, so no spread.
