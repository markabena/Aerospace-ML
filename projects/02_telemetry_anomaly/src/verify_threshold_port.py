"""
Fidelity check: does our dynamic threshold port reproduce the authors' run?

The Telemanom authors published the predictions of their 2018 run
(``y_hat/<chan>.npy``) and its log (``params.log``) with per-channel TP/FP/FN.
If we feed THEIR predictions through OUR port of the threshold, we should
get THEIR counts back. Any difference is either a deliberate deviation
(C-2, see dynamic_threshold.py) or a bug in the port.

The authors' predictions are used ONLY for this check. Nothing else in the
project reads them, and the folder is never copied into the repo. It is
downloaded, untrusted data, so:
  * .npy files are loaded with allow_pickle=False (no code can run);
  * params.log is parsed as plain text with a regular expression.

Alignment: their y_hat has length n_test - 260 (l_s = 250 points of
history at the start, n_predictions = 10 dropped at the end) and lines up
with test[250:250 + len(y_hat), 0]. Our port returns sequences in
error-index space, so we shift them by +250 into test indices and score
them with evaluate.event_counts, which uses the same rule as the authors:
a label overlapped by any predicted sequence is a TP, a predicted
sequence overlapping no label is an FP.

Extra columns (see main): smoothed_match, legacy_* (the 2018 non_anom_max
offset bug switched on), pubfill_* (the published C-2 special case).

Run:  python -m src.verify_threshold_port <authors run dir>
e.g.  python -m src.verify_threshold_port \\
        ~/.cache/kagglehub/.../data/data/2018-05-19_15.00.10
"""

import re
import sys
from pathlib import Path

import numpy as np
import pandas as pd

from src import config, data_loader, evaluate
from src.dynamic_threshold import dynamic_threshold

_STREAM = re.compile(r"Stream # (\d+): (\S+)")
_COUNTS = re.compile(r"TP: (\d+)\s+FP: (\d+)\s+FN: (\d+)")


def parse_params_log(path):
    """Return a list of (chan_id, tp, fp, fn), one per stream, in log order.

    Each stream is a line "Stream # n: <chan>" followed later by a line
    "TP: a  FP: b  FN: c". Text only: nothing in the file is executed.
    """
    rows, current = [], None
    for line in Path(path).read_text().splitlines():
        s = _STREAM.search(line)
        if s:
            if current is not None:
                raise ValueError(f"stream {current} has no TP/FP/FN line")
            current = s.group(2)
            continue
        c = _COUNTS.search(line)
        if c and current is not None:
            rows.append((current, *(int(x) for x in c.groups())))
            current = None
    return rows


def _score(res, test, lab, start, n_errors):
    """Event counts (tp, fp, fn) for one dynamic_threshold result."""
    flags = np.zeros(len(test), dtype=bool)
    flags[start:start + n_errors] = res["flags"]
    c = evaluate.event_counts(flags, lab.sequences, n_test=len(test))
    return (c["tp"], c["fp"], c["fn"])


def main(run_dir, out_dir=None, data_dir=None):
    run_dir = Path(run_dir).expanduser()
    out_dir = Path(out_dir) if out_dir is not None else config.RESULTS_DIR
    labels = data_loader.load_labels()
    published = parse_params_log(run_dir / "params.log")
    if [p[0] for p in published] != list(labels["chan_id"]):
        raise ValueError("params.log streams are not in labeled_anomalies.csv "
                         "row order; refusing to compare")

    rows = []
    for label_row, (lab, pub) in enumerate(zip(labels.itertuples(), published)):
        chan = lab.chan_id
        _, test = data_loader.load_channel(chan, data_dir)
        y_hat = np.load(run_dir / "y_hat" / f"{chan}.npy", allow_pickle=False)
        y_hat = np.asarray(y_hat, dtype=float).reshape(-1)
        start = config.L_S
        values = test[start:start + len(y_hat), config.VALUE_COLUMN]
        if len(values) != len(y_hat):
            raise ValueError(f"{chan}: y_hat longer than test[{start}:]")
        errors = np.abs(y_hat - values)

        res = dynamic_threshold(errors, values)
        ours = _score(res, test, lab, start, len(errors))

        # Extra checks (added columns; the columns above are unchanged).
        # (a) our smoothed errors against the authors' saved ones.
        saved = np.load(run_dir / "smoothed_errors" / f"{chan}.npy",
                        allow_pickle=False)
        saved = np.asarray(saved, dtype=float).reshape(-1)
        smoothed_match = bool(len(saved) == len(res["smoothed"]) and
                              np.allclose(res["smoothed"], saved,
                                          rtol=0, atol=1e-9))
        # (b) the 2018 non_anom_max offset bug switched on.
        leg = _score(dynamic_threshold(errors, values, legacy_offset=True),
                     test, lab, start, len(errors))
        # (c) the published C-2 special case (no start fill), C-2 only.
        # Other rows are unchanged, so they repeat the normal result.
        if chan == "C-2":
            pf = _score(dynamic_threshold(errors, values,
                                          skip_start_fill=True),
                        test, lab, start, len(errors))
            leg_pf = _score(dynamic_threshold(errors, values,
                                              skip_start_fill=True,
                                              legacy_offset=True),
                            test, lab, start, len(errors))
        else:
            pf, leg_pf = ours, leg
        pub_t = tuple(pub[1:])
        rows.append({
            "chan_id": chan, "label_row": label_row,
            "ours_tp": ours[0], "ours_fp": ours[1], "ours_fn": ours[2],
            "published_tp": pub[1], "published_fp": pub[2], "published_fn": pub[3],
            "match": ours == pub_t,
            "smoothed_match": smoothed_match,
            "legacy_tp": leg[0], "legacy_fp": leg[1], "legacy_fn": leg[2],
            "legacy_match": leg == pub_t,
            "pubfill_tp": pf[0], "pubfill_fp": pf[1], "pubfill_fn": pf[2],
            "pubfill_match": pf == pub_t,
            "legacy_pubfill_match": leg_pf == pub_t,
        })

    df = pd.DataFrame(rows)
    out_dir.mkdir(parents=True, exist_ok=True)
    df.to_csv(out_dir / "t3_threshold_port_check.csv", index=False)

    for who in ("ours", "published"):
        tp, fp, fn = (int(df[f"{who}_{c}"].sum()) for c in ("tp", "fp", "fn"))
        print(f"{who:>9}: TP {tp}  FP {fp}  FN {fn}")
    print(f"smoothed errors match saved: {int(df['smoothed_match'].sum())} "
          f"/ {len(df)}")
    print(f"legacy-bug mode matches:     {int(df['legacy_match'].sum())} "
          f"/ {len(df)}")
    print(f"C-2 published fill matches:  {int(df['pubfill_match'].sum())} "
          f"/ {len(df)}")
    print(f"legacy + published fill:     "
          f"{int(df['legacy_pubfill_match'].sum())} / {len(df)}")
    bad = df[~df["match"]]
    print(f"channels matching: {int(df['match'].sum())} / {len(df)}")
    if len(bad):
        print("mismatches:")
        print(bad.to_string(index=False))
    return df


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("usage: python -m src.verify_threshold_port <authors run dir>")
    main(sys.argv[1])
