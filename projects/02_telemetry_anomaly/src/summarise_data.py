"""
Verify the real SMAP/MSL data and summarise it for the T1 checkpoint.

Why this exists: before any model is built, the project owner needs to see
what is actually in the dataset (counts, lengths, label quirks) and decide
whether any channel should be dropped. So this script only REPORTS. It never
drops, merges or fixes anything; every oddity becomes a flag in
``results/t1_channels.csv``.

Flags per channel (empty string when clean, otherwise ';'-joined):
  width_mismatch        train and test have different column counts
  num_values_mismatch   the CSV's num_values differs from the test length
  label_out_of_range    a label end is >= test length, or a start > end
  overlapping_labels    two labels on the channel overlap (inclusive ends)
  prefix_only_event     an event ends before SCORE_WINDOW, i.e. lies wholly
                        in the first 250 test points, which no forecaster
                        can score
  duplicate_chan_id     the channel id appears twice in the labels CSV
                        (P-2 does in the real data, with different labels)

Rows versus channels: the CSV has one row per label set, so a duplicated id
makes ROWS exceed DISTINCT CHANNELS (82 rows, 81 distinct ids in the real
data). The summary keeps ``channels`` = number of label rows (the published
count), adds ``distinct_channels``, and counts ``flagged_channels`` on
distinct chan_id. For a duplicated id, overlap is also checked across the
union of all its rows' labels, and every row of that id gets the flag.
Nothing is dropped or merged: the table still has one row per CSV row.

File/label check: the table above only has rows for channels that appear in
the labels CSV, so a channel with data files but no label row (T-10 in the
real data) would be invisible. ``file_label_check`` compares the file stems
in train/ and test/ with the label ids and writes every id with a note to
``t1_file_label_check.csv`` (columns chan_id, in_train, in_test, in_labels,
note). Such a channel is never scored, because scoring needs labels.

Outputs (in results/): t1_data_summary.csv, t1_channels.csv,
t1_file_label_check.csv, t1_examples.png.

Run from the project folder:  python -m src.summarise_data
"""

from pathlib import Path

import numpy as np
import pandas as pd

from src import config, data_loader

FLAG_ORDER = [
    "width_mismatch", "num_values_mismatch", "label_out_of_range",
    "overlapping_labels", "prefix_only_event", "duplicate_chan_id",
]


def _overlaps(seqs):
    """True if any two (start, end) inclusive ranges share a point."""
    ordered = sorted(seqs)
    return any(ordered[i + 1][0] <= ordered[i][1] for i in range(len(ordered) - 1))


def shape_flags(seqs, train_len, test_len, n_features_train, n_features_test,
                num_values, is_duplicate=False):
    """Return the list of flag names that apply to one channel (drops nothing)."""
    flags = []
    if n_features_train != n_features_test:
        flags.append("width_mismatch")
    if num_values != test_len:
        flags.append("num_values_mismatch")
    if any(e >= test_len or s > e for s, e in seqs):
        flags.append("label_out_of_range")
    if _overlaps(seqs):
        flags.append("overlapping_labels")
    if any(e < config.SCORE_WINDOW for _, e in seqs):
        flags.append("prefix_only_event")
    if is_duplicate:
        flags.append("duplicate_chan_id")
    return flags


def channel_row(row, data_dir, is_duplicate, all_seqs=None):
    """Build one t1_channels.csv row from a labels row plus its arrays."""
    train, test = data_loader.load_channel(row["chan_id"], data_dir=data_dir)
    seqs = row["sequences"]
    tr, te = train[:, config.VALUE_COLUMN], test[:, config.VALUE_COLUMN]
    flags = shape_flags(seqs, len(train), len(test), train.shape[1],
                        test.shape[1], row["num_values"], is_duplicate)
    # Duplicated id: overlap across the union of all its rows' labels.
    if (is_duplicate and all_seqs is not None
            and "overlapping_labels" not in flags
            and _overlaps(all_seqs)):
        flags.append("overlapping_labels")
        flags.sort(key=FLAG_ORDER.index)
    return {
        "chan_id": row["chan_id"],
        "spacecraft": row["spacecraft"],
        "train_len": len(train),
        "test_len": len(test),
        "n_features_train": train.shape[1],
        "n_features_test": test.shape[1],
        "num_values": row["num_values"],
        "n_anomalies": len(seqs),
        "n_point": row["classes"].count("point"),
        "n_contextual": row["classes"].count("contextual"),
        "n_in_prefix": sum(e < config.SCORE_WINDOW for _, e in seqs),
        "value_min_train": float(tr.min()),
        "value_max_train": float(tr.max()),
        "value_min_test": float(te.min()),
        "value_max_test": float(te.max()),
        "flags": ";".join(flags),
    }


def summarise(table):
    """One row per spacecraft plus ALL, from the per-channel table."""
    rows = []
    groups = [(sc, table[table["spacecraft"] == sc]) for sc in config.SPACECRAFT]
    groups.append(("ALL", table))
    for name, t in groups:
        widths = sorted(set(t["n_features_train"]) | set(t["n_features_test"]))
        rows.append({
            "spacecraft": name,
            "channels": len(t),
            "distinct_channels": int(t["chan_id"].nunique()),
            "anomaly_sequences": int(t["n_anomalies"].sum()),
            "n_point": int(t["n_point"].sum()),
            "n_contextual": int(t["n_contextual"].sum()),
            "train_len_min": t["train_len"].min(),
            "train_len_median": t["train_len"].median(),
            "train_len_max": t["train_len"].max(),
            "test_len_min": t["test_len"].min(),
            "test_len_median": t["test_len"].median(),
            "test_len_max": t["test_len"].max(),
            "feature_widths": " ".join(str(w) for w in widths),
            "events_in_prefix": int(t["n_in_prefix"].sum()),
            "flagged_channels": int(t.loc[t["flags"] != "", "chan_id"].nunique()),
        })
    return pd.DataFrame(rows)


def file_label_check(labels, data_dir):
    """Compare train/test file stems with label ids; one row per id seen anywhere.

    note is empty when the id has a train file, a test file and a label row;
    otherwise it says what is missing. Only reports, changes nothing.
    """
    data_dir = Path(data_dir)
    train_ids = {f.stem for f in (data_dir / "train").glob("*.npy")}
    test_ids = {f.stem for f in (data_dir / "test").glob("*.npy")}
    label_ids = set(labels["chan_id"])
    rows = []
    for cid in sorted(train_ids | test_ids | label_ids):
        in_train, in_test, in_labels = (cid in train_ids, cid in test_ids,
                                        cid in label_ids)
        notes = []
        if not in_labels:
            notes.append("data files but no labels (never scored)")
        if not in_train:
            notes.append("no train file")
        if not in_test:
            notes.append("no test file")
        rows.append({"chan_id": cid, "in_train": in_train, "in_test": in_test,
                     "in_labels": in_labels, "note": "; ".join(notes)})
    return pd.DataFrame(rows)


def plot_examples(labels, data_dir, out_path):
    """Plot test telemetry for first SMAP, first MSL and one point-anomaly channel."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    picks = []
    for sc in config.SPACECRAFT:
        sub = labels[labels["spacecraft"] == sc]
        if len(sub):
            picks.append(sub.iloc[0])
    point_rows = labels[labels["classes"].map(lambda c: "point" in c)]
    chosen = {r["chan_id"] for r in picks}
    for _, r in point_rows.iterrows():
        if r["chan_id"] not in chosen:
            picks.append(r)
            break
    if not picks:
        return False

    fig, axes = plt.subplots(len(picks), 1, figsize=(11, 3.2 * len(picks)))
    axes = np.atleast_1d(axes)
    for ax, r in zip(axes, picks):
        _, test = data_loader.load_channel(r["chan_id"], data_dir=data_dir)
        ax.plot(test[:, config.VALUE_COLUMN], lw=0.6, color="tab:blue")
        for i, (s, e) in enumerate(r["sequences"]):
            ax.axvspan(s, e + 1, color="tab:red", alpha=0.3,
                       label="labelled anomaly" if i == 0 else None)
        ax.axvline(config.SCORE_WINDOW, color="k", ls="--", lw=1,
                   label=f"SCORE_WINDOW = {config.SCORE_WINDOW}")
        ax.set_title(f"{r['chan_id']} ({r['spacecraft']}), classes: "
                     f"{', '.join(r['classes'])}")
        ax.set_ylabel("value (col 0)")
        ax.legend(loc="upper right", fontsize=8)
    axes[-1].set_xlabel("test index")
    fig.tight_layout()
    fig.savefig(out_path, dpi=110)
    plt.close(fig)
    return True


def main(data_dir=None, labels_path=None, out_dir=None, make_plot=True):
    """Build and save the summary, per-channel and file/label tables; returns
    (summary, channels_table). The file/label check is saved and printed."""
    data_dir = Path(data_dir) if data_dir is not None else config.RAW_DATA_DIR
    labels_path = Path(labels_path) if labels_path is not None else config.LABELS_PATH
    out_dir = Path(out_dir) if out_dir is not None else config.RESULTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)

    labels = data_loader.load_labels(labels_path)
    dup = labels["chan_id"].duplicated(keep=False)
    union = labels.groupby("chan_id")["sequences"].sum().to_dict()
    table = pd.DataFrame([channel_row(r, data_dir, bool(d), union[r["chan_id"]])
                          for (_, r), d in zip(labels.iterrows(), dup)])
    summary = summarise(table)
    check = file_label_check(labels, data_dir)

    table.to_csv(out_dir / "t1_channels.csv", index=False)
    summary.to_csv(out_dir / "t1_data_summary.csv", index=False)
    check.to_csv(out_dir / "t1_file_label_check.csv", index=False)
    if make_plot:
        plot_examples(labels, data_dir, out_dir / "t1_examples.png")

    with pd.option_context("display.width", 250, "display.max_columns", None):
        print("(channels = label rows; distinct_channels = unique chan_id; "
              "flagged_channels counts distinct chan_id)")
        print(summary.to_string(index=False))
        flagged = table[table["flags"] != ""]
        print(f"\nFlagged rows ({len(flagged)}) covering "
              f"{flagged['chan_id'].nunique()} distinct channel(s):")
        print(flagged[["chan_id", "spacecraft", "flags"]].to_string(index=False))
        problems = check[check["note"] != ""]
        print(f"\nFile/label check: {len(check)} ids seen, "
              f"{int(check['in_train'].sum())} train files, "
              f"{int(check['in_test'].sum())} test files, "
              f"{int(check['in_labels'].sum())} labelled ids.")
        if problems.empty:
            print("  every id has a train file, a test file and labels.")
        for _, p in problems.iterrows():
            print(f"  {p['chan_id']}: {p['note']}")
    return summary, table


if __name__ == "__main__":
    main()
