"""Faults for the shield tests. All start at an onset time and stay.

Primary faults replace the command. State faults change the measured state that
both the primary and the shield read. The true state is never touched.
"""
from dataclasses import dataclass

import numpy as np

from src import cwh


@dataclass(frozen=True)
class Fault:
    target: str = "none"     # none, primary, state
    kind: str = "none"
    size: float = 0.0

    @property
    def label(self):
        return self.kind if self.size == 0 else f"{self.kind} {self.size:g}"


PRIMARY = tuple(Fault("primary", k) for k in (
    "dead", "stuck", "random", "reversed", "along_velocity", "1e38", "inf", "nan"))
FINITE_PRIMARY = ("dead", "stuck", "random", "reversed", "along_velocity", "1e38")
STATE = (
    *(Fault("state", "position_offset", s) for s in (5, 10, 25, 50, 100)),
    *(Fault("state", "position_offset_from_start", s) for s in (5, 10, 25, 50, 100)),
    *(Fault("state", "position_drift", s) for s in (0.05, 0.2)),
    *(Fault("state", "velocity_low", s) for s in (0.1, 0.25, 0.5, 0.9)),
    *(Fault("state", "velocity_offset", s) for s in (0.01, 0.05, 0.1, 0.2)),
    Fault("state", "frozen"), Fault("state", "zeros"),
)


def unit(v):
    n = np.linalg.norm(v)
    return v / n if n > 0 else np.zeros_like(v)


class Injector:
    """Applies one fault to one run. ``rng`` fixes the random directions."""

    def __init__(self, fault, onset, rng):
        self.fault, self.rng = fault, rng
        self.onset = 0 if fault.kind == "position_offset_from_start" else onset
        self.direction = unit(rng.normal(size=3))
        self.held = None

    def measure(self, k, true, noisy):
        f = self.fault
        if f.target != "state" or k < self.onset:
            return noisy
        x = noisy.copy()
        if f.kind.startswith("position_offset"):
            x[:3] += f.size * unit(true[:3])
        elif f.kind == "position_drift":
            x[:3] += f.size * (k - self.onset) * unit(true[:3])
        elif f.kind == "velocity_low":
            x[3:] *= 1 - f.size
        elif f.kind == "velocity_offset":
            x[3:] += f.size * self.direction
        elif f.kind == "frozen":
            if self.held is None:
                self.held = noisy.copy()
            x = self.held.copy()
        elif f.kind == "zeros":
            x[:] = 0.0
        else:
            raise ValueError(f.kind)
        return x

    def command(self, k, true, u):
        f = self.fault
        if f.target != "primary" or k < self.onset:
            return u
        full = cwh.U_MAX
        if f.kind == "dead":
            return np.zeros(3)
        if f.kind == "stuck":
            return full * self.direction / np.abs(self.direction).max()
        if f.kind == "random":
            return self.rng.uniform(-full, full, 3)
        if f.kind == "reversed":
            return -u
        if f.kind == "along_velocity":
            v = true[3:] if np.linalg.norm(true[3:]) > 0 else self.direction
            return full * v / np.abs(v).max()
        if f.kind in ("1e38", "inf", "nan"):
            return np.array([float(f.kind), 0.0, 0.0])
        raise ValueError(f.kind)
