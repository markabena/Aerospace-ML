"""
Radiation-style bit flips in stored float32 weights (P2 phase F1).

What it models: a single-event upset turns one stored bit over. The value
stays wrong until the memory is rewritten, so a fault here is applied once
and kept for a whole evaluation.

A float32 is 32 bits. Bit 0 is the lowest mantissa bit, bits 0-22 are the
mantissa, bits 23-30 the exponent and bit 31 the sign. Flipping an exponent
bit from 0 to 1 multiplies the value by a power of two (2^128 for bit 30);
from 1 to 0 it divides. That is why the high exponent bits do the damage.

Integers (int8 weights, int32 biases, see quantise.py) use two's complement:
flipping bit k moves the value by 2^k steps, up or down.

Only numpy is needed. A model is a plain dict {tensor name: array}.
"""

from dataclasses import dataclass

import numpy as np

RAW = {np.dtype(np.float32): np.uint32, np.dtype(np.int32): np.uint32, np.dtype(np.int8): np.uint8}


@dataclass(frozen=True)
class Fault:
    """Flip ``bit`` in the listed flat positions of each named tensor."""
    bit: int
    targets: dict          # {tensor name: 1-D int array of flat indices}


def flip_bit(values, indices, bit):
    """Copy of a float32, int32 or int8 array with one bit flipped at the given flat indices."""
    values = np.asarray(values)
    if values.dtype not in RAW:
        raise TypeError(f"expected float32, int32 or int8, got {values.dtype}")
    raw, n_bits = RAW[values.dtype], 8 * values.dtype.itemsize
    if not 0 <= bit < n_bits:
        raise ValueError(f"bit must be 0 to {n_bits - 1}, got {bit}")
    indices = np.asarray(indices, dtype=np.int64)
    if len(np.unique(indices)) != len(indices):
        raise ValueError("repeated index: two flips of the same bit cancel out")
    flat = values.reshape(-1).copy()
    flat.view(raw)[indices] ^= raw(1 << bit)
    return flat.reshape(values.shape)


def tensors_of_kind(state, kind):
    """Names of the "weight" (matrix) or "bias" (vector) tensors, in order."""
    if kind not in ("weight", "bias"):
        raise ValueError(f"kind must be 'weight' or 'bias', got {kind!r}")
    return [k for k in state if kind in k]


def sample_single(state, kind, bit, rng):
    """One flip, uniform over every stored value of that kind (not over tensors)."""
    names = tensors_of_kind(state, kind)
    ends = np.cumsum([state[k].size for k in names])
    pos = int(rng.integers(ends[-1]))
    t = int(np.searchsorted(ends, pos, side="right"))
    return Fault(bit, {names[t]: np.array([pos - (ends[t - 1] if t else 0)])})


def sample_dense(state, share, bit, rng, kind=None):
    """The same bit flipped in ``share`` of the values of every tensor (at least one),
    or only of the tensors of one kind."""
    names = state if kind is None else tensors_of_kind(state, kind)
    return Fault(bit, {k: rng.choice(state[k].size, max(1, round(share * state[k].size)),
                                     replace=False) for k in names})


def apply_fault(state, fault):
    """New state dict with the fault applied. Untouched tensors are shared, not copied."""
    return {k: flip_bit(v, fault.targets[k], fault.bit) if k in fault.targets else v
            for k, v in state.items()}
