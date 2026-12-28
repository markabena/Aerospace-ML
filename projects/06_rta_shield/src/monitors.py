"""Trivial state monitors built on the known dynamics.

The w-step prediction error compares a measured state with the state measured
w steps earlier, carried forward with the commands that were applied. Position
and velocity parts have separate thresholds; either one raises the alarm.
"""
import numpy as np

from src import cwh

WINDOWS = (1, 60)


def prediction_error(measured, applied, w, phi, gamma):
    """(T+1-w, 2) array of position and velocity error norms, for steps w..T.

    measured has T+1 states, applied has the T commands between them.
    """
    if len(measured) <= w:
        return np.zeros((0, 2))
    one = measured[1:] - measured[:-1] @ phi.T - applied @ gamma.T
    err = np.zeros((len(one) - w + 1, 6))
    for j in range(w):                     # err = sum_j Phi^(w-1-j) one[k+j]
        err = err @ phi.T + one[j:len(one) - w + 1 + j]
    return np.stack([np.linalg.norm(err[:, :3], axis=1), np.linalg.norm(err[:, 3:], axis=1)], 1)


def first_alarm(errors, threshold, w):
    """Step of the first alarm, or -1."""
    hit = np.flatnonzero((errors > threshold).any(axis=1))
    return int(hit[0]) + w if len(hit) else -1
