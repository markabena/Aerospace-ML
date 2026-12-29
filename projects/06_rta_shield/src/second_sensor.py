"""A second, position-only sensor and the checks that compare it with the main one (R5b)."""
from dataclasses import dataclass

import numpy as np
from scipy.signal import lfilter

from src import detectors

MODES = ("main", "second", "mean", "nearer")


@dataclass(frozen=True)
class Quality:
    noise: float = 1.0       # m, per axis, new every second
    bias: float = 0.5        # m, per axis, drawn once per run


REFERENCE = Quality()


def radial(true):
    """Unit vectors from the target to the true positions."""
    p = np.asarray(true, float)[..., :3]
    return p / np.maximum(np.linalg.norm(p, axis=-1, keepdims=True), 1e-300)


def fault_offset(fault, onset, true):
    """(T+1, 3) position error of a position fault, as faults.Injector adds it. Zero for other faults."""
    k = np.arange(len(true))
    if fault.kind.startswith("position_offset"):
        size = np.where(k >= onset, fault.size, 0.0)
    elif fault.kind == "position_drift":
        size = fault.size * np.maximum(k - onset, 0)
    else:
        size = np.zeros(len(true))
    return size[:, None] * radial(true)


def errors(quality, rng, total, factor=1.0):
    """(total, 3) reading errors of a healthy second sensor. ``factor`` scales the noise only."""
    unit_bias, unit_noise = rng.normal(size=3), rng.normal(size=(total, 3))
    return quality.bias * unit_bias + factor * quality.noise * unit_noise


def average(v):
    """Same exponential average as detectors.ewma, without the Python loop."""
    a = 2 / (detectors.SLOW + 1)
    return lfilter([a], [1, a - 1], v, axis=0)


def compare_position(main, second):
    d = main[:, :3] - second
    return np.stack([np.linalg.norm(d, axis=1), np.linalg.norm(average(d), axis=1)], 1)


def compare_distance(main, second):
    d = np.linalg.norm(main[:, :3], axis=1) - np.linalg.norm(second, axis=1)
    return np.abs(np.stack([d, average(d)], 1))


class ShieldView:
    """State the shield reads: position chosen from two sensors, velocity from the main one."""

    def __init__(self, mode, error, offset=0.0):
        if mode not in MODES:
            raise ValueError(mode)
        self.mode, self.error, self.offset = mode, error, offset

    def __call__(self, k, true, measured):
        second = true[:3] + self.error[k] + self.offset * radial(true)
        main, out = measured[:3], measured.copy()
        if self.mode == "second":
            out[:3] = second
        elif self.mode == "mean":
            out[:3] = (main + second) / 2
        elif self.mode == "nearer" and np.linalg.norm(second) < np.linalg.norm(main):
            out[:3] = second
        return out
