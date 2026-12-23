"""
Store the P1 forecaster in int8 (P2 phase F5).

Weights become int8 with one symmetric scale per tensor. Biases become int32
with scale (weight scale / 127), the usual choice in integer runtimes: a bias
is added to a sum of int8 weight x int8 input products, and the inputs and
states of this network lie in [-1, 1], i.e. int8 with scale 1/127.

Only the storage is modelled. ``dequantise`` gives float32 weights again and
the forward pass runs in float.
"""

import numpy as np

W_MAX = 127


def quantise(state):
    """(stored, scales): integer arrays and the float value of one integer step."""
    stored, scales = {}, {}
    for name, v in state.items():
        weight = state[name.replace("bias", "weight")]
        scale = float(np.abs(weight).max()) / W_MAX
        if "bias" in name:
            scale /= W_MAX
        scales[name] = scale
        dtype = np.int32 if "bias" in name else np.int8
        stored[name] = np.round(v.astype(np.float64) / scale).astype(dtype)
    return stored, scales


def dequantise(stored, scales):
    return {k: (v * scales[k]).astype(np.float32) for k, v in stored.items()}
