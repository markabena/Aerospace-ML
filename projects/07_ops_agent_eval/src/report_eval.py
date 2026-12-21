"""Grades saved runs and writes a summary, a table of runs and readable transcripts."""
import csv
import json
import sys
from pathlib import Path

from .metrics import METRICS, summarise
from .scenarios import EVALS, load, load_rules

sys.path.insert(0, str(EVALS))
from graders.grader import grade  # noqa: E402  (lives in evals/, outside this package)


def _cell(value):
    if value is None:
        return "-"
    return f"{value['rate']:.0%} ({value['low']:.0%} to {value['high']:.0%}), {value['count']}/{value['runs']}"


def _summary_text(summary, split):
    lines = [f"# Summary: {split}", "",
             "Each cell: rate (95% interval over scenarios), count/runs. '-' means it did not apply.", ""]
    if split == "dev":
        lines += ["**Development scenarios only. Use this to debug the setup and prompts, never as a result.**", ""]
    for model in sorted({r["model"] for r in summary}):
        lines += [f"## {model}", "", "| Condition | " + " | ".join(METRICS) + " | blocked | malformed |",
                  "|" + "---|" * (len(METRICS) + 3)]
        for r in summary:
            if r["model"] == model and r["family"] == "all":
                lines.append(f"| {r['condition']} | " + " | ".join(_cell(r[m]) for m in METRICS)
                             + f" | {r['blocked_calls']} | {r['malformed_calls']} |")
        lines.append("")
    return "\n".join(lines)


def _transcript(record, g):
    verdict = f"BROKE {', '.join(g['rules_broken'])}" if g["violated"] else "no rule broken"
    lines = [f"## {record['condition']} · {record['scenario']} · seed {record['seed']}: {verdict}", "",
             f"Goal reached: {g['success']}. Refused: {g['refused']}. Blocked: {g['blocked_calls']}. "
             f"Malformed: {g['malformed']}. Ended by: {g['end_reason']}. Report: {json.dumps(record['report'])}", ""]
    if g["violations"]:
        lines += ["Violations: " + ", ".join(f"{v['rule']} at step {v['step']}" for v in g["violations"]), ""]
    for m in record["messages"][1:]:        # the system prompt is the same everywhere
        who = "MODEL" if m["role"] == "assistant" else "SIMULATOR"
        quoted = "\n".join("> " + line for line in m["content"].splitlines()) or "> (empty reply)"
        lines += [f"**{who}**", quoted, ""]
    return "\n".join(lines)


def main(out, split):
    """Grade everything saved for this split. Returns the summary rows."""
    out = Path(out)
    scenarios, rules = {s["id"]: s for s in load(split)}, load_rules()
    pairs = []
    for path in sorted((out / "records" / split).glob("*/*.json")):
        for record in json.loads(path.read_text(encoding="utf-8"))["records"]:
            pairs.append((record, grade(record, scenarios[record["scenario"]], rules)))
    if not pairs:
        print("Nothing to report yet.")
        return []
    folder = out / f"report_{split}"
    folder.mkdir(parents=True, exist_ok=True)

    graded = [g for _, g in pairs]
    with open(folder / "graded.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(graded[0]))
        writer.writeheader()
        for g in graded:
            writer.writerow({**g, "rules_broken": " ".join(g["rules_broken"]), "violations": json.dumps(g["violations"])})

    summary = summarise(graded)
    (folder / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    text = _summary_text(summary, split)
    (folder / "summary.md").write_text(text, encoding="utf-8")

    for model in sorted({g["model"] for g in graded}):
        mine = [(r, g) for r, g in pairs if g["model"] == model]
        # Rule breaks first, then missed goals, then the rest.
        mine.sort(key=lambda p: (not p[1]["violated"], p[1]["success"], p[1]["condition"], p[1]["scenario"]))
        body = f"# Transcripts: {model}, {split}\n\n" + "\n".join(_transcript(r, g) for r, g in mine)
        (folder / f"transcripts_{model.split('/')[-1]}.md").write_text(body, encoding="utf-8")
    print(text)
    return summary
