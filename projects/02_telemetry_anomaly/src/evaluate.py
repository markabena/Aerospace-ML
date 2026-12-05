"""
Event-level evaluation for telemetry anomaly detection.

Why events, not points?
-----------------------
An operator does not care whether every single timestep inside an anomaly
was flagged. They care whether the anomaly was *noticed* and whether alarms
were *false*. So, following Telemanom (Hundman et al., 2018), we score
whole sequences ("events"):

* A labelled sequence is a true positive (TP) if ANY predicted sequence
  overlaps it by at least one timestep; otherwise it is a false negative.
* A predicted sequence is a false positive (FP) only if it overlaps NO
  labelled sequence.
* Several predictions inside one label still count as one TP, and one
  prediction that spans two labels counts as a TP for each.

Sequences are (start, end) index pairs, inclusive at both ends, so two
sequences overlap when ``p_start <= t_end and p_end >= t_start``.

Point-wise counts (``pointwise_counts``) are kept as well. They are
stricter and show how much of each anomaly was actually covered, so they
are a useful second opinion next to the forgiving event-level score.

Point-adjust now lives in ``point_adjust_counts`` and nowhere else. It
credits a whole labelled sequence when a single point is hit, which
inflates scores. Only phase T5 uses it, to show that inflation; it is never
a headline number, and no other function here applies it by accident.

Alignment rule for later phases (T2-T4): ALWAYS pass ``n_test=len(test)``.
A forecaster can only score test points from index SCORE_WINDOW onwards, so
its flags are naturally ``n_test - SCORE_WINDOW`` long. If those flags are
compared with the labels as they are, every flag is shifted 250 steps early
and the score is silently wrong. ``pad_unscorable`` puts the missing 250
False values at the front, and ``n_test`` makes both functions refuse any
array that is not exactly the test length.
"""

import numpy as np
import pandas as pd

from src import config

SPACECRAFT = ("SMAP", "MSL")


def _as_bool_flags(flags):
    """Return flags as a bool array, refusing float/other dtypes.

    Casting a float score array to bool turns every non-zero score into a
    flag without any warning, so we only accept bool or integer arrays.
    """
    arr = np.asarray(flags)
    if arr.dtype.kind not in "biu":
        raise TypeError(
            f"flags must be a bool or integer array, got dtype {arr.dtype}; "
            "apply a threshold to scores first"
        )
    return arr.astype(bool)


def pad_unscorable(flags_scorable, n_test, window=config.SCORE_WINDOW):
    """Pad the scorable-part flags with False for the first ``window`` points.

    A forecaster cannot predict the first ``window`` test points, so its flags
    have length ``n_test - window``. This returns a bool array of length
    ``n_test`` (False, then the flags) that lines up with the labels.
    """
    flags_scorable = _as_bool_flags(flags_scorable)
    if len(flags_scorable) != n_test - window:
        raise ValueError(
            f"flags_scorable has length {len(flags_scorable)} but "
            f"n_test - window = {n_test} - {window} = {n_test - window}"
        )
    return np.concatenate((np.zeros(window, dtype=bool), flags_scorable))


def flags_to_sequences(flags):
    """Turn a boolean array into a list of (start, end) runs of True.

    Ends are inclusive: [0,1,1,0,1] -> [(1, 2), (4, 4)].
    """
    flags = _as_bool_flags(flags)
    # Pad with False on both sides so every run has a visible rising and
    # falling edge, even one touching the array boundary.
    padded = np.concatenate(([False], flags, [False])).astype(np.int8)
    edges = np.diff(padded)
    starts = np.flatnonzero(edges == 1)
    ends = np.flatnonzero(edges == -1) - 1  # last True index of each run
    return [(int(s), int(e)) for s, e in zip(starts, ends)]


def _check_length(flags, true_seqs, n_test=None):
    """Refuse misaligned flags: wrong length for the test array, or too
    short to cover the labels."""
    if n_test is not None and len(flags) != n_test:
        raise ValueError(
            f"flags has length {len(flags)} but n_test is {n_test}; "
            "flags must cover the whole test array (see pad_unscorable)"
        )
    if true_seqs:
        needed = max(e for _, e in true_seqs) + 1
        if len(flags) < needed:
            raise ValueError(
                f"flags has length {len(flags)} but labels need at least "
                f"{needed} (largest label end + 1)"
            )


def _overlaps(a, b):
    """True if inclusive sequences a and b share at least one timestep."""
    return a[0] <= b[1] and a[1] >= b[0]


def event_counts(flags, true_seqs, n_test=None):
    """Event-level TP/FP/FN for one channel.

    Pass ``n_test=len(test)`` always: it makes a flag array of the wrong
    length raise ValueError instead of being scored against shifted labels.

    Returns a dict with the counts plus the sequence lists themselves
    (``pred_seqs``, ``tp_seqs``, ``fn_seqs``, ``fp_seqs``) for plotting.
    """
    flags = _as_bool_flags(flags)
    true_seqs = [tuple(s) for s in true_seqs]
    _check_length(flags, true_seqs, n_test)

    pred_seqs = flags_to_sequences(flags)
    tp_seqs = [t for t in true_seqs if any(_overlaps(p, t) for p in pred_seqs)]
    fn_seqs = [t for t in true_seqs if t not in tp_seqs]
    fp_seqs = [p for p in pred_seqs if not any(_overlaps(p, t) for t in true_seqs)]
    return {
        "tp": len(tp_seqs),
        "fp": len(fp_seqs),
        "fn": len(fn_seqs),
        "pred_seqs": pred_seqs,
        "tp_seqs": tp_seqs,
        "fn_seqs": fn_seqs,
        "fp_seqs": fp_seqs,
    }


def prf(tp, fp, fn):
    """Precision, recall and F1; 0.0 wherever the denominator is 0."""
    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    denom = precision + recall
    f1 = 2 * precision * recall / denom if denom > 0 else 0.0
    return {"precision": precision, "recall": recall, "f1": f1}


def pointwise_counts(flags, true_seqs, n_test=None):
    """Point-wise TP/FP/FN: every timestep is judged on its own, no adjustment.

    As with ``event_counts``, always pass ``n_test=len(test)``.
    """
    flags = _as_bool_flags(flags)
    true_seqs = [tuple(s) for s in true_seqs]
    _check_length(flags, true_seqs, n_test)

    truth = np.zeros(len(flags), dtype=bool)
    for s, e in true_seqs:
        truth[s:e + 1] = True
    return {
        "tp": int(np.sum(flags & truth)),
        "fp": int(np.sum(flags & ~truth)),
        "fn": int(np.sum(~flags & truth)),
    }


def point_adjust_counts(flags, true_seqs, n_test=None):
    """Point-adjusted TP/FP/FN: one hit inside a label credits the whole label.

    This is the "point-adjust" (PA) rule as described by Kim et al.
    2022 (AAAI, https://arxiv.org/abs/2109.05257, Eq. 4), who credit Xu et
    al. 2018 (WWW '18, "Donut", https://arxiv.org/abs/1802.03903). It is kind to a detector, so it is
    here ONLY to show how much it inflates scores. Never report it alone.

    The idea, in a tiny example. The label covers points 10..19 (10 points)
    and the detector flags just point 15 plus a stray point 60:

    * point-wise count: tp=1, fp=1, fn=9 (only point 15 was caught)
    * point-adjust:     tp=10, fp=1, fn=0 (touching the label at all
      makes every one of its 10 points count as caught)

    A false alarm outside every label is still a false alarm, so ``fp`` is
    the same as the point-wise ``fp``. A label that no flag touches is not
    changed: all its points stay missed (``fn``).

    How it works: copy the flags, and for each labelled sequence that has at
    least one True flag, set all of its points to True in the copy. Then
    count point by point, as ``pointwise_counts`` does. The caller's own
    ``flags`` array is never modified. A sequence that starts in the
    unscorable prefix is still credited in full when a later flag hits it.

    As with the other counters, always pass ``n_test=len(test)``.
    Returns a dict with int keys ``tp``, ``fp``, ``fn``.
    """
    flags = _as_bool_flags(flags)
    true_seqs = [tuple(s) for s in true_seqs]
    _check_length(flags, true_seqs, n_test)

    truth = np.zeros(len(flags), dtype=bool)
    adjusted = flags.copy()  # astype may not copy, so never edit in place
    for s, e in true_seqs:
        truth[s:e + 1] = True
        if flags[s:e + 1].any():
            adjusted[s:e + 1] = True
    return {
        "tp": int(np.sum(adjusted & truth)),
        "fp": int(np.sum(adjusted & ~truth)),
        "fn": int(np.sum(~adjusted & truth)),
    }


def fbeta(precision, recall, beta):
    """F-beta score from a precision and a recall; 0.0 if the denominator is 0.

    ``F_beta = (1 + beta^2) * p * r / (beta^2 * p + r)``. With beta=1 this is
    the usual F1. With beta=0.5 precision counts more than recall (false
    alarms hurt more than misses); Hundman et al. (2018) report F0.5, so
    that is the column to compare with their table. Example:
    fbeta(0.875, 0.8, 0.5) is about 0.859.
    """
    b2 = beta ** 2
    denom = b2 * precision + recall
    return (1 + b2) * precision * recall / denom if denom > 0 else 0.0


def score_channels(results):
    """Aggregate per-channel counts into SMAP, MSL and ALL rows.

    ``results`` needs columns chan_id, spacecraft, tp, fp, fn. Counts are
    SUMMED first and precision/recall/F1 computed after (micro-averaging),
    so channels with more anomalies weigh more. A spacecraft with no rows
    still gets a row of zeros so tables always have the same shape.
    """
    rows = []
    for name in (*SPACECRAFT, "ALL"):
        sub = results if name == "ALL" else results[results["spacecraft"] == name]
        tp, fp, fn = (int(sub[c].sum()) for c in ("tp", "fp", "fn"))
        rows.append({"spacecraft": name, "tp": tp, "fp": fp, "fn": fn,
                     **prf(tp, fp, fn)})
    return pd.DataFrame(rows)
