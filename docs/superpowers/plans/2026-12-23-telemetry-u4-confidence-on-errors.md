# Telemetry U4: does confidence drop when the detector is wrong? (issue #8)

**Goal:** For each missed event and each false alarm of the P1 detector, measure
whether the dropout spread was higher than usual. No retraining: uses U2's saved
arrays (81 channels, seeds 0, 1, 2).

**Why:** this is question 2 of the thesis ("does it know it is failing?"), asked per
event. P2 and P3 want to use uncertainty as a warning signal; U4 says if it is one.

**Code (new files only):** `src/event_confidence.py` (pure functions),
`src/run_event_confidence.py` (runner), and a test script for each. No torch.

## Fixed before any U4 result exists
Known already: U2 and U3's coverage results, and that `cp-mc` helped flat channels.

- **Detector:** dropout-off errors through the published dynamic threshold, as in U3.
  Its event counts must equal U3's committed `dynamic` counts for every row, or stop.
- **Events, per label row and seed:** detected labels, missed labels, true alarms
  (flagged runs that touch a label), false alarms (runs that touch none). Labels wholly
  inside the unscorable first 250 points are dropped and counted.
- **Signals compared:**
  - `dropout`: dropout sigma. The question.
  - `volatility` (trivial): standard deviation of the previous 50 values. "The signal is
    moving" needs no model. If dropout is no better, it added nothing.
  - `error`: absolute forecast error. A reference, since the detector already uses it.
  - A constant-width interval says the same thing everywhere, so it scores 0.5 by design.
    `cp-mc` widths are dropout sigma times a constant, so they rank events the same way.
- **Score per event, its rank:** the mean signal over the event, ranked among all windows
  of the same length in the same channel made only of normal, unflagged points (ties
  count half). 0.5 is an ordinary stretch, 1 is higher than every ordinary stretch. This
  removes channel scale and event length. If fewer than 20 windows fit, the event is
  dropped and counted.
- **Primary questions:**
  1. **Missed events:** mean rank of `dropout`. "Confidence drops" if the 95% interval is
     above 0.5. "Useful" only if it also beats `volatility` in all 3 seeds.
  2. **False alarms:** AUROC of the rank, false against true alarms. "Tells them apart" if
     the 95% interval is above 0.5. There are only 10 to 15 false alarms per seed, so an
     inconclusive answer is likely and will be called that.
- **Secondary:** share of missed events with rank above 0.95 (what a warning at a 5%
  window false-alarm rate would catch); mean rank of detected events; Spearman
  correlation of sigma with error on normal points, per channel.
- **Uncertainty:** per seed, mean and SD. The 95% interval resamples channels (2,000
  draws, seed 0) with all seeds of a channel kept together, because events in a channel
  and seeds of a channel are not independent.
