"""
Wrong-sensor detectors for the docking shield (R5), without the network.

Every detector turns a run into an (T+1, n) array of signals, one row per
measured state, using nothing later than that state. A threshold per column is
the largest value on fault-free threshold runs; any column above it alarms.
"""
import numpy as np

from src import cwh, monitors

SLOW = 60
PHI, GAMMA = cwh.discretise()


def norms(v):
    """Position and velocity norms of (..., 6) vectors."""
    return np.stack([np.linalg.norm(v[..., :3], axis=-1), np.linalg.norm(v[..., 3:], axis=-1)], -1)


def ewma(v, span=SLOW):
    """Exponential average along axis 0, starting from zero."""
    a, out, acc = 2 / (span + 1), np.empty_like(v), np.zeros(v.shape[1:])
    for k in range(len(v)):
        acc = acc + a * (v[k] - acc)
        out[k] = acc
    return out


def after(rows, first, total):
    """Pad with zeros (no alarm possible) before step ``first``."""
    out = np.zeros((total, rows.shape[1]))
    out[first:first + len(rows)] = rows
    return out


def jump(run):
    z = run["measured"]
    slow = norms(z[SLOW:] - z[:-SLOW]) if len(z) > SLOW else np.zeros((0, 2))
    return np.hstack([after(norms(np.diff(z, axis=0)), 1, len(z)), after(slow, SLOW, len(z))])


def envelope(run):
    return norms(run["measured"])


def physics(run):
    z = run["measured"]
    return np.hstack([after(monitors.prediction_error(z, run["applied"], w, PHI, GAMMA), w, len(z))
                      for w in monitors.WINDOWS])


def fast_and_slow(errors):
    """Signals from (T, 6) signed errors of the states 1..T: raw and averaged."""
    return after(np.hstack([norms(errors), norms(ewma(errors))]), 1, len(errors) + 1)


def thresholds(signals):
    return np.max([s.max(axis=0) for s in signals], axis=0)


def first_alarm(signal, limit):
    """Step of the first alarm or -1. A value that is not a number counts as an alarm."""
    hit = np.flatnonzero(~(signal <= limit).all(axis=1))
    return int(hit[0]) if len(hit) else -1


def verdict(alarm, onset, violation):
    """'false' before the fault, 'in_time', 'late' or 'none'."""
    if alarm < 0:
        return "none"
    if alarm < onset:
        return "false"
    return "in_time" if violation < 0 or alarm < violation else "late"
