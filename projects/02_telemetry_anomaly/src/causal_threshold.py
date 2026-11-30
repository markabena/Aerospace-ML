"""
A strictly causal version of Telemanom's dynamic threshold.

What "causal" means
-------------------
A detector is *causal* when its verdict about time k uses only data from
times <= k, exactly what a real monitoring system would have at that
moment. Nothing from the future leaks in.

Why the published threshold is not causal
-----------------------------------------
``dynamic_threshold`` (see ``dynamic_threshold.py``) looks at the whole
error series at once. A flag at index k can depend on errors up to about
70 steps later (and, inside the first 2,100-point window, up to the end of
that window). That is fine for scoring a finished recording, but a flight
system could not do it. This module removes that look-ahead so we can
measure how much the look-ahead was worth.

The definition (the single source of truth)
-------------------------------------------
    causal_flags(e, v)[k] == dynamic_threshold(e[:k+1], v[:k+1])["flags"][-1]

In words: pretend the recording ends at k. Run the unchanged published
threshold on that short recording and look only at its verdict for the
newest point. That is causal by construction, because it never sees
anything after k. Running it literally for every k is slow (thousands of
full runs), so this module computes the same answer faster.

How the fast version works
--------------------------
For a recording of length L = k + 1 the published code walks through
windows of 2,100 errors, sliding 70 at a time:

* Every window except the last one is a *full* window. Its content, and the
  anomalies it finds, do not depend on L at all, except for one small
  detail: how many initial points the first window ignores
  (``num_to_ignore``) depends on whether L is below 1,800 / 2,500. So there
  are two possible "chains" of full windows (L < 2,500 and L >= 2,500).
  Each chain is computed once and cached.
* Only the last window (the one cut off at L) changes with k. We recompute
  just that one, using the cached chain for the "anomalies found so far".
* The smoothed errors (EWMA) are causal, so one pass over the whole series
  gives the right smoothed values for every prefix. The one exception is
  the start fill (the first 250 smoothed values are replaced by a mean of
  the first 500). For L >= 500 that is the same for every prefix; for
  shorter prefixes it is recomputed on the prefix.
* The published code drops anomaly groups of a single point. For the newest
  point k that means it is flagged only if both k and k - 1 are in the
  anomaly set of the prefix run.
* A cheap exact filter skips the last-window computation when it cannot
  possibly flag k: it needs some smoothed error at least 2.5 standard
  deviations from the window mean within 100 points of k (the buffer), and
  in the first window k must be past the ignored start.

No new thresholds or settings are introduced: every window is processed by
the published ``_ErrorWindow`` code. The test script
``tests/test_causal_threshold.py`` checks the fast version against the
literal definition above at every k.

Regimes: the fast path is used for every prefix of at least ``batch_size``
points. Shorter prefixes return False directly, which is exactly what the
published code does (it returns "no anomalies" for m < batch_size). No
regime falls back to calling ``dynamic_threshold`` on the prefix.
"""

import numpy as np
import pandas as pd

from src import config
from src.dynamic_threshold import _ErrorWindow


def _window_anomalies(e_s_all, values, prior_idx, idx, window_num, m, all_i_anom,
                      l_s, batch_size, error_buffer, p):
    """Anomaly indices (full-series indices) that one window adds.

    This is the body of the published window loop, step for step:
    zero-variance guard, find_epsilon (normal and inverse), compare to
    epsilon, prune, merge. Returns an empty array when the window flags
    nothing.
    """
    none = np.array([], dtype=int)
    window = _ErrorWindow(e_s_all, values, prior_idx, idx, window_num, m, l_s,
                          batch_size, error_buffer, p)
    if window.mean_e_s == 0 or window.sd_e_s == 0:
        return none
    window.find_epsilon()
    window.find_epsilon(inverse=True)
    window.compare_to_epsilon(all_i_anom)
    window.compare_to_epsilon(all_i_anom, inverse=True)
    if len(window.i_anom) == 0 and len(window.i_anom_inv) == 0:
        return none
    window.prune_anoms()
    window.prune_anoms(inverse=True)
    if len(window.i_anom) == 0 and len(window.i_anom_inv) == 0:
        return none
    merged = np.sort(np.unique(np.append(window.i_anom, window.i_anom_inv)))
    return merged.astype(int) + prior_idx


def causal_flags(errors, values, l_s=config.L_S, batch_size=config.BATCH_SIZE,
                 window_size=config.WINDOW_SIZE,
                 smoothing_perc=config.SMOOTHING_PERC,
                 error_buffer=config.ERROR_BUFFER, p=config.P):
    """Strictly causal flags: flag k is what the published threshold says
    about its newest point when it only sees ``errors[:k+1]``.

    Args and settings are the same as ``dynamic_threshold`` (published
    values by default). Returns a bool array of length m.
    """
    errors = np.asarray(errors, dtype=float).reshape(-1)
    values = np.asarray(values, dtype=float).reshape(-1)
    m = len(errors)
    if len(values) != m:
        raise ValueError(f"len(errors) != len(values): {m}, {len(values)}")

    flags = np.zeros(m, dtype=bool)
    if m < batch_size:
        return flags

    full = batch_size * window_size
    span = int(batch_size * window_size * smoothing_perc)
    # EWMA is causal, so its first L values are the same for every prefix
    # that is at least L long.
    e_raw = pd.DataFrame(errors).ewm(span=span).mean().values.flatten()
    e_full = e_raw.copy()
    e_full[:l_s] = [np.mean(e_raw[:l_s * 2])] * len(e_raw[:l_s])

    chains = {}  # regime -> list of cumulative all_i_anom after window j

    def chain_upto(regime, m_rep, count):
        """Cumulative anomalies after full windows 0..count-1 (count >= 1)."""
        chain = chains.setdefault(regime, [])
        while len(chain) < count:
            j = len(chain)
            prev = chain[-1] if chain else np.array([], dtype=int)
            found = _window_anomalies(e_full, values, j * batch_size,
                                      full + j * batch_size, j, m_rep, prev,
                                      l_s, batch_size, error_buffer, p)
            chain.append(np.append(prev, found))
        return chain[count - 1]

    for k in range(batch_size - 1, m):
        L = k + 1
        n_w = (L - full) // batch_size if L >= full else 0
        prior_idx = n_w * batch_size

        if L >= l_s * 2:
            e_s = e_full
        else:
            e_s = e_raw[:L].copy()
            e_s[:l_s] = [np.mean(e_s[:l_s * 2])] * len(e_s[:l_s])

        if n_w == 0:
            # Single window [0, L), numbered 0: the first window.
            num_to_ignore = l_s * 2
            if L < 2500:
                num_to_ignore = l_s
            if L < 1800:
                num_to_ignore = 0
            if k < num_to_ignore:
                continue
            all_i_anom = np.array([], dtype=int)
        else:
            regime = (L < 1800, L < 2500)
            all_i_anom = chain_upto(regime, L, n_w)

        # Cheap exact filter: k can only be anomalous if some smoothed
        # error within `error_buffer` points is at least 2.5 sd away from
        # the window mean (2.5 is the smallest z that find_epsilon tries).
        w = e_s[prior_idx:L]
        mean_w, sd_w = np.mean(w), np.std(w)
        if mean_w == 0 or sd_w == 0:
            continue
        tail = w[-(error_buffer + 1):]
        slack = 1e-9 * (abs(mean_w) + sd_w)
        if not (np.any(tail >= mean_w + 2.5 * sd_w - slack)
                or np.any(tail <= mean_w - 2.5 * sd_w + slack)):
            continue

        found = _window_anomalies(e_s, values, prior_idx, L, n_w, L,
                                  all_i_anom, l_s, batch_size, error_buffer, p)
        # Earlier windows only flag indices at least 71 before k, so k and
        # k - 1 can only come from this last window. A group of one point is
        # dropped, so both must be present.
        if k - 1 >= 0 and len(found) > 1:
            pos = np.searchsorted(found, k)
            if pos > 0 and pos < len(found) and found[pos] == k \
                    and found[pos - 1] == k - 1:
                flags[k] = True
    return flags
