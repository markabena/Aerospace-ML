"""
Telemanom's nonparametric dynamic threshold, ported to plain numpy.

Source: Hundman et al., "Detecting Spacecraft Anomalies Using LSTMs and
Nonparametric Dynamic Thresholding", KDD 2018, and the authors' code
(``telemanom/errors.py``, classes ``Errors`` and ``ErrorWindow``). This is a
line-by-line port: same steps, same constants, same quirks. Anything that
differs is marked in the code with ``# DEVIATION:`` (a deliberate change,
listed in the README) or ``# PORT NOTE:`` (a change forced by numpy or by
the interface, with no effect on the real channels).

Why a *dynamic* threshold?
--------------------------
A forecaster's error is large when the telemetry does something the model
did not expect. But "large" depends on the channel and on the moment: a
noisy channel has big errors all the time. A single fixed cut-off would
either miss anomalies on quiet channels or fire constantly on noisy ones.
Telemanom instead looks at a recent stretch ("window") of errors and asks
which cut-off best separates a few unusual errors from the rest. No labels
are used: it is unsupervised, so it can be run on new data.

The algorithm, step by step
---------------------------
1. **Smooth the errors.** Raw errors jump around, so they are smoothed with
   an exponentially weighted moving average (EWMA) of span
   ``int(batch_size * window_size * smoothing_perc)`` = 105. The EWMA is
   causal: the smoothed value at t uses only errors up to t. The first
   ``l_s`` smoothed values (where the forecaster had little history) are
   replaced by the mean of the first ``2 * l_s`` smoothed values.
2. **Walk through the series in windows.** Each window holds
   ``window_size`` batches of ``batch_size`` errors (30 x 70 = 2,100), and
   the window slides forward one batch (70) at a time. The last window
   stretches to the end of the series. Short series get a smaller window.
3. **Pick a threshold per window** (``find_epsilon``). Candidate
   thresholds are ``mean + z * std`` for z = 2.5, 3.0, ..., 11.5. For each,
   the errors above it are "anomalous" (widened by a buffer of neighbours).
   The score rewards a threshold whose removal of those points lowers the
   window's mean and std a lot, and penalises flagging many points or many
   separate sequences. The best-scoring z wins (guardrails: at most 5
   sequences, fewer than half the window flagged).
4. **Flag errors above the threshold** (``compare_to_epsilon``), with two
   scale checks so tiny errors on a flat channel are never flagged. Each
   flagged point is widened by ``error_buffer`` = 100 neighbours on each
   side. In the first window the first few hundred points are ignored (not
   enough history); in later windows only the newest batch can be flagged,
   because the older ones were already judged by earlier windows.
5. **Prune** (``prune_anoms``). Sequences are ranked by their peak error.
   Working down from the top, a sequence survives only if its peak is at
   least ``p`` = 13% above the next one (or above the largest normal
   error). This removes sequences that are barely more unusual than
   normal noise.
6. **Also look for drops.** Steps 3-5 are repeated on errors flipped around
   their mean, so that unusually *small* errors are caught too.
7. **Group** the surviving points into (start, end) sequences. A group of
   a single point is dropped.

Look-ahead bound (derived from this port)
-----------------------------------------
The threshold is label-free but NOT causal: it looks a little into the
future of the error series. From the code below:

* The EWMA is causal, and the start fill only uses errors before index
  ``2 * l_s`` = 500, which is inside the first window anyway.
* A window w >= 1 covers errors ``[70w, 70w + 2100)`` and may only flag its
  last batch ``[70w + 2030, 70w + 2100)``. Its threshold, buffer, scale
  checks and pruning use only errors inside the window. So a flag at index
  k in that batch depends on errors up to the window's end, at most
  ``k + 69``. Earlier windows only add past information.
* The final step drops single-point groups, so whether k stays flagged
  also depends on whether k + 1 is flagged, which in turn depends on
  errors up to ``(k + 1) + 69``.
* Therefore, **after the first window (k >= 2,100), a flag at index k
  depends on errors at indices <= k + batch_size = k + 70**, and on
  nothing later.
* **Inside the first window** (k < 2,100) the threshold sees the whole
  window, so a flag can depend on every error up to index 2,099 (and up
  to 2,169 for k = 2,099, through the single-point rule). For a series
  shorter than one window, that is the whole series.

This bound is about *errors* only. The telemetry values used by the scale
checks are taken from the same window (``values[start:end]``), so they
add no further look-ahead. The published code takes those statistics from
its 2-D ``y_test`` (10 lagged copies), which also sees telemetry up to
about 9 points past the window end; that has no effect on any real
channel (see the PORT NOTE in ``_ErrorWindow``).

The project-wide statement (about ``batch_size + error_buffer`` = 170
points) is a conservative upper bound; the tests check 171 as well as the
tighter derived value of 71.

Indices
-------
Everything here is in *error-index* space: index i is the i-th error the
caller passed in. The published code adds ``l_s`` at the end to get back
to test-array positions; here the caller does that shift.
"""

from itertools import groupby

import numpy as np
import pandas as pd

from src import config


def consecutive_groups(indices):
    """Split a sequence of integers into runs of consecutive values.

    Same behaviour as ``more_itertools.consecutive_groups`` (which the
    published code uses), so no extra dependency is needed:
    [1, 2, 3, 7, 8, 10] -> [[1, 2, 3], [7, 8], [10]].
    Two items belong to the same run when "position minus value" is equal,
    which is exactly the case for consecutive integers in increasing order.
    """
    items = [int(x) for x in indices]
    return [[x for _, x in grp]
            for _, grp in groupby(enumerate(items), key=lambda t: t[0] - t[1])]


def _no_result(m, smoothed):
    return {"flags": np.zeros(m, dtype=bool), "sequences": [],
            "smoothed": smoothed, "scores": []}


class _ErrorWindow:
    """One window of smoothed errors. Port of telemanom ``ErrorWindow``."""

    def __init__(self, e_s_all, values, start_idx, end_idx, window_num, m,
                 l_s, batch_size, error_buffer, p, legacy_offset=False):
        self.batch_size = batch_size
        self.legacy_offset = legacy_offset
        self.error_buffer = error_buffer
        self.p = p

        self.i_anom = np.array([], dtype=int)
        self.E_seq = []
        self.non_anom_max = -1000000
        self.i_anom_inv = np.array([], dtype=int)
        self.E_seq_inv = []
        self.non_anom_max_inv = -1000000

        self.anom_scores = []
        self.window_num = window_num

        self.sd_lim = 12.0
        self.sd_threshold = self.sd_lim
        self.sd_threshold_inv = self.sd_lim

        self.e_s = e_s_all[start_idx:end_idx]

        self.mean_e_s = np.mean(self.e_s)
        self.sd_e_s = np.std(self.e_s)
        self.e_s_inv = np.array([self.mean_e_s + (self.mean_e_s - e)
                                 for e in self.e_s])

        self.epsilon = self.mean_e_s + self.sd_lim * self.sd_e_s
        self.epsilon_inv = self.mean_e_s + self.sd_lim * self.sd_e_s

        # PORT NOTE: the published channel.y_test is 2-D, shape
        # (m, n_predictions = 10): row t holds the next 10 actual values
        # (test[250+t .. 250+t+9, 0]). Its sd_values and 5th/95th
        # percentiles are therefore taken over all 10 lagged copies and
        # see telemetry up to about 9 points past the window end. The
        # brief's interface passes `values` as column 0 only, so we use
        # values[start_idx:end_idx]. Measured on all 82 label rows of the
        # authors' 2018 run, swapping in the 2-D statistics changes no
        # sequence on any row (zero effect).
        self.y_test = values[start_idx:end_idx]
        self.sd_values = np.std(self.y_test)

        self.perc_high, self.perc_low = np.percentile(self.y_test, [95, 5])
        self.inter_range = self.perc_high - self.perc_low

        # ignore initial error values until enough history for processing
        self.num_to_ignore = l_s * 2
        # if y_test is small, ignore fewer (len(channel.y_test) == m)
        if m < 2500:
            self.num_to_ignore = l_s
        if m < 1800:
            self.num_to_ignore = 0

    def find_epsilon(self, inverse=False):
        """Choose z (and so epsilon = mean + z*std) for this window."""
        e_s = self.e_s if not inverse else self.e_s_inv

        max_score = -10000000

        for z in np.arange(2.5, self.sd_lim, 0.5):
            epsilon = self.mean_e_s + (self.sd_e_s * z)

            pruned_e_s = e_s[e_s < epsilon]

            i_anom = np.argwhere(e_s >= epsilon).reshape(-1,)
            # Published quirk kept: arange(1, error_buffer) here (99 points),
            # but arange(1, error_buffer + 1) in compare_to_epsilon.
            buffer = np.arange(1, self.error_buffer)
            i_anom = np.sort(np.concatenate((i_anom,
                                             (i_anom[:, None] + buffer).ravel(),
                                             (i_anom[:, None] - buffer).ravel())))
            i_anom = i_anom[(i_anom < len(e_s)) & (i_anom >= 0)]
            i_anom = np.sort(np.unique(i_anom))

            if len(i_anom) > 0:
                # group anomalous indices into continuous sequences
                groups = consecutive_groups(i_anom)
                E_seq = [(g[0], g[-1]) for g in groups if not g[0] == g[-1]]

                # Published behaviour kept: in a near-constant window (std
                # is only rounding noise) epsilon rounds back to the mean,
                # so every error is >= epsilon, pruned_e_s is empty,
                # np.mean warns and score is NaN; a NaN score never beats
                # max_score, so that z is never selected.
                mean_perc_decrease = (self.mean_e_s - np.mean(pruned_e_s)) \
                    / self.mean_e_s
                sd_perc_decrease = (self.sd_e_s - np.std(pruned_e_s)) \
                    / self.sd_e_s
                score = (mean_perc_decrease + sd_perc_decrease) \
                    / (len(E_seq) ** 2 + len(i_anom))

                # sanity checks / guardrails
                if score >= max_score and len(E_seq) <= 5 and \
                        len(i_anom) < (len(e_s) * 0.5):
                    max_score = score
                    if not inverse:
                        self.sd_threshold = z
                        self.epsilon = self.mean_e_s + z * self.sd_e_s
                    else:
                        self.sd_threshold_inv = z
                        self.epsilon_inv = self.mean_e_s + z * self.sd_e_s

    def compare_to_epsilon(self, all_i_anom, inverse=False):
        """Flag smoothed errors above epsilon, buffer them, keep the
        flaggable part of the window, and group into sequences.

        ``all_i_anom`` is the published ``errors_all.i_anom``: anomalies
        already found by earlier windows, in full-series indices.
        """
        e_s = self.e_s if not inverse else self.e_s_inv
        epsilon = self.epsilon if not inverse else self.epsilon_inv

        # Check: scale of errors compared to values too small?
        if not (self.sd_e_s > (.05 * self.sd_values) or max(self.e_s)
                > (.05 * self.inter_range)) or not max(self.e_s) > 0.05:
            return

        i_anom = np.argwhere((e_s >= epsilon) &
                             (e_s > 0.05 * self.inter_range)).reshape(-1,)

        if len(i_anom) == 0:
            return
        buffer = np.arange(1, self.error_buffer + 1)
        i_anom = np.sort(np.concatenate((i_anom,
                                         (i_anom[:, None] + buffer).ravel(),
                                         (i_anom[:, None] - buffer).ravel())))
        i_anom = i_anom[(i_anom < len(e_s)) & (i_anom >= 0)]

        # if it is first window, ignore initial errors (need some history)
        if self.window_num == 0:
            i_anom = i_anom[i_anom >= self.num_to_ignore]
        else:
            i_anom = i_anom[i_anom >= len(e_s) - self.batch_size]

        i_anom = np.sort(np.unique(i_anom))

        # capture max of non-anomalous values below the threshold
        # (used in filtering process)
        batch_position = self.window_num * self.batch_size
        if self.legacy_offset:
            # LEGACY MODE (off by default; used only by the fidelity
            # check). The 2018 code compared each point against earlier
            # anomalies one batch too early, at x + (window - 1) * batch,
            # and against this window's own anomalies at x.
            shift = (self.window_num - 1) * self.batch_size
            x = np.arange(len(e_s))
            keep = ~np.isin(x + shift, all_i_anom) & ~np.isin(x, i_anom)
            candidate_indices = x[keep]
        else:
            window_indices = np.arange(0, len(e_s)) + batch_position
            adj_i_anom = i_anom + batch_position
            window_indices = np.setdiff1d(window_indices,
                                          np.append(all_i_anom, adj_i_anom))
            candidate_indices = np.unique(window_indices - batch_position)
        if len(candidate_indices) > 0:
            non_anom_max = np.max(np.take(e_s, candidate_indices))
        else:
            # PORT NOTE: the published np.max of an empty array raises here.
            # It can only happen when every point of a tiny window (under
            # about 200 errors) is flagged; no real channel is that short.
            # 0.0 means "no normal error to compare against", so pruning
            # keeps the sequences.
            non_anom_max = 0.0

        # group anomalous indices into continuous sequences
        groups = consecutive_groups(i_anom)
        E_seq = [(g[0], g[-1]) for g in groups if not g[0] == g[-1]]

        if inverse:
            self.i_anom_inv = i_anom
            self.E_seq_inv = E_seq
            self.non_anom_max_inv = non_anom_max
        else:
            self.i_anom = i_anom
            self.E_seq = E_seq
            self.non_anom_max = non_anom_max

    def prune_anoms(self, inverse=False):
        """Drop sequences whose peak is not at least p (13%) above the next
        lower peak (or the largest normal error)."""
        E_seq = self.E_seq if not inverse else self.E_seq_inv
        e_s = self.e_s if not inverse else self.e_s_inv
        non_anom_max = self.non_anom_max if not inverse \
            else self.non_anom_max_inv

        # Published quirk kept: with no multi-point sequence, i_anom (which
        # can then only hold single points) is left as it is.
        if len(E_seq) == 0:
            return

        E_seq_max = np.array([max(e_s[e[0]:e[1] + 1]) for e in E_seq])
        E_seq_max_sorted = np.sort(E_seq_max)[::-1]
        E_seq_max_sorted = np.append(E_seq_max_sorted, [non_anom_max])

        i_to_remove = np.array([])
        for i in range(0, len(E_seq_max_sorted) - 1):
            if (E_seq_max_sorted[i] - E_seq_max_sorted[i + 1]) \
                    / E_seq_max_sorted[i] < self.p:
                i_to_remove = np.append(i_to_remove, np.argwhere(
                    E_seq_max == E_seq_max_sorted[i]))
            else:
                i_to_remove = np.array([])
        i_to_remove[::-1].sort()

        if len(i_to_remove) > 0:
            # PORT NOTE: cast to int; current numpy refuses float indices,
            # which the 2018 numpy accepted. Same rows are deleted.
            E_seq = np.delete(E_seq, i_to_remove.astype(int), axis=0)

        if len(E_seq) == 0 and inverse:
            self.i_anom_inv = np.array([], dtype=int)
            return
        elif len(E_seq) == 0 and not inverse:
            self.i_anom = np.array([], dtype=int)
            return

        indices_to_keep = np.concatenate([range(e_seq[0], e_seq[-1] + 1)
                                          for e_seq in E_seq])

        if not inverse:
            mask = np.isin(self.i_anom, indices_to_keep)
            self.i_anom = self.i_anom[mask]
        else:
            mask_inv = np.isin(self.i_anom_inv, indices_to_keep)
            self.i_anom_inv = self.i_anom_inv[mask_inv]

    def score_anomalies(self, prior_idx):
        """Score each group: its largest distance from epsilon, relative
        to (mean + std) of the window; the larger of normal and inverted."""
        groups = consecutive_groups(self.i_anom)

        for e_seq in groups:
            score_dict = {
                "start_idx": e_seq[0] + prior_idx,
                "end_idx": e_seq[-1] + prior_idx,
                "score": 0,
            }

            score = max([abs(self.e_s[i] - self.epsilon)
                         / (self.mean_e_s + self.sd_e_s) for i in
                         range(e_seq[0], e_seq[-1] + 1)])
            inv_score = max([abs(self.e_s_inv[i] - self.epsilon_inv)
                             / (self.mean_e_s + self.sd_e_s) for i in
                             range(e_seq[0], e_seq[-1] + 1)])

            # the max score indicates whether anomaly was from regular
            # or inverted errors
            score_dict["score"] = max([score, inv_score])
            self.anom_scores.append(score_dict)


def dynamic_threshold(errors, values, l_s=config.L_S,
                      batch_size=config.BATCH_SIZE,
                      window_size=config.WINDOW_SIZE,
                      smoothing_perc=config.SMOOTHING_PERC,
                      error_buffer=config.ERROR_BUFFER, p=config.P,
                      skip_start_fill=False, legacy_offset=False):
    """Run Telemanom's dynamic threshold on one channel's errors.

    Args:
        errors: non-negative raw errors |prediction - actual| over the
            scorable region, length m.
        values: the actual telemetry over the same region (test column 0
            from index ``l_s``), length m. Only used by the scale checks.
        l_s, batch_size, window_size, smoothing_perc, error_buffer, p:
            the published settings (see config.py).
        skip_start_fill: if True, do not apply the start-of-series fill
            (what the published code does for channel C-2 only). Default
            False. Used only by the fidelity check.
        legacy_offset: if True, reintroduce the 2018 ``non_anom_max``
            offset bug (see compare_to_epsilon). Default False. Used only
            by the fidelity check.

    Returns a dict:
        "flags": bool array of length m, True exactly on "sequences";
        "sequences": list of inclusive (start, end) error indices, with
            single-point groups dropped as published;
        "smoothed": the smoothed errors e_s, length m;
        "scores": one score per sequence.
    """
    errors = np.asarray(errors, dtype=float).reshape(-1)
    values = np.asarray(values, dtype=float).reshape(-1)
    m = len(errors)
    if len(values) != m:
        raise ValueError(f"len(errors) != len(values): {m}, {len(values)}")

    # ---- Errors.__init__ -------------------------------------------------
    n_windows = int((m - (batch_size * window_size)) / batch_size)
    adj_window_size = window_size

    smoothing_window = int(batch_size * window_size * smoothing_perc)

    # smoothed prediction error
    e_s = pd.DataFrame(errors).ewm(span=smoothing_window) \
        .mean().values.flatten()

    # for values at beginning < sequence length, just use avg
    # DEVIATION: the published code skips this fill for channel 'C-2' only
    # ("anomaly occurs early in window"), a rule chosen with knowledge of
    # the test labels. We apply the general rule to every channel.
    # PORT NOTE: `[mean] * len(e_s[:l_s])` where the published code has
    # `* l_s`; it differs only when m < 250.
    if not skip_start_fill:
        e_s[:l_s] = [np.mean(e_s[:l_s * 2])] * len(e_s[:l_s])
    # PORT NOTE: the published "normalized prediction error" is only
    # logged and has no effect on detection, so it is not computed. The
    # np.save of the smoothed errors is replaced by returning them.

    if m < batch_size:
        # DEVIATION: a behaviour change for series shorter than one batch.
        # The published adjust_window_size means to raise "Batch_size
        # larger than y_test" here, but because int() rounds towards zero
        # its check never fires: it runs one window over all m (1..69)
        # points and can flag. Review Focus 2 asks for no flags and no
        # error instead. No real channel is this short (every real error
        # series has more than 800 points), so it affects no result.
        return _no_result(m, e_s)

    # ---- Errors.adjust_window_size ---------------------------------------
    while n_windows < 0:
        adj_window_size -= 1
        n_windows = int((m - (batch_size * adj_window_size)) / batch_size)
        if adj_window_size == 1 and n_windows < 0:
            raise ValueError("Batch_size ({}) larger than y_test (len={}). "
                             .format(batch_size, m))

    # ---- Errors.process_batches ------------------------------------------
    all_i_anom = np.array([], dtype=int)
    anom_scores = []
    for i in range(0, n_windows + 1):
        prior_idx = i * batch_size
        # Published quirk kept: uses the configured window_size, not the
        # adjusted one (harmless: adjusting always ends with n_windows = 0,
        # so the only window is cut at m below).
        idx = (window_size * batch_size) + (i * batch_size)
        if i == n_windows:
            idx = m

        window = _ErrorWindow(e_s, values, prior_idx, idx, i, m, l_s,
                              batch_size, error_buffer, p,
                              legacy_offset=legacy_offset)

        # DEVIATION: guard for zero-variance error windows. If the window's
        # smoothed errors have mean 0 or standard deviation 0, it yields no
        # anomalies; the published code divides by zero here (find_epsilon
        # divides by both). This covers the constant-training channels.
        if window.mean_e_s == 0 or window.sd_e_s == 0:
            continue

        window.find_epsilon()
        window.find_epsilon(inverse=True)

        window.compare_to_epsilon(all_i_anom)
        window.compare_to_epsilon(all_i_anom, inverse=True)

        if len(window.i_anom) == 0 and len(window.i_anom_inv) == 0:
            continue

        window.prune_anoms()
        window.prune_anoms(inverse=True)

        if len(window.i_anom) == 0 and len(window.i_anom_inv) == 0:
            continue

        window.i_anom = np.sort(np.unique(
            np.append(window.i_anom, window.i_anom_inv))).astype("int")
        window.score_anomalies(prior_idx)

        # update indices to reflect true indices in full set of values
        all_i_anom = np.append(all_i_anom, window.i_anom + prior_idx)
        anom_scores = anom_scores + window.anom_scores

    sequences = []
    if len(all_i_anom) > 0:
        # group anomalous indices into continuous sequences
        groups = consecutive_groups(all_i_anom)
        sequences = [(int(g[0]), int(g[-1])) for g in groups
                     if not g[0] == g[-1]]
        # PORT NOTE: the published code now adds l_s to every sequence
        # (PR #27) to get test-array indices; the caller does that shift.
        # The published merge_scores() computes merged scores and then
        # discards them (no effect), so it is not ported.

    # PORT NOTE: the published code has no per-sequence score (its scores
    # are per window group, including single points). A sequence's score
    # here is the largest score of the window groups that lie inside it.
    scores = [max((d["score"] for d in anom_scores
                   if s <= d["start_idx"] and d["end_idx"] <= e), default=0.0)
              for s, e in sequences]

    flags = np.zeros(m, dtype=bool)
    for s, e in sequences:
        flags[s:e + 1] = True
    return {"flags": flags, "sequences": sequences, "smoothed": e_s,
            "scores": [float(x) for x in scores]}
