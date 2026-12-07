---
name: project-writeup
description: Turn a finished (or deliberately stopped) Space AI Safety project into its README in the project's folder under projects/ and a GitHub Pages post in docs/writeups/, covering problem, method, results, failure cases and limitations. Use when Mark says a project or milestone is done, asks for a write-up, README, blog post or Pages post, or wants a project ready to show in an application.
---

# Project write-up

The public record of a project. It must survive a skeptical reader: every number traceable, every failure shown, every limit stated.

## When to use
- A rung of the ladder (P1 to P4) is finished, or stopped with a result worth reporting, including negative results.
- Mark wants a project presentable for an application or a portfolio.
- Not for weekly progress (journal-entry) or single runs (experiment-log).

## Steps
1. **Gather the evidence.** Read docs/context/project-ladder.md (the project's question, baselines, done condition), all experiments/ logs for this project, the journal entries that mention it, and docs/context/reading-list.md for prior work.
2. **Check the done condition.** Compare what the logs show with the ladder's "Done when". If it is not met, set `status: partial` and say what is missing at the top. Never present partial work as finished.
3. **Choose the headline claim.** The single strongest statement the logs support, with its number. Make the title claim-shaped. If the main result is negative, the title says so.
4. **Write the results table only from logs.** Mean ± SD over seeds, baselines alongside, each row linking to its log. If a number is not in a log, it does not go in.
5. **Failure cases: at least two**, concrete (IDs, figures, traces), with cause if known or "cause unknown".
6. **Limitations: at least three.** Data (public, simulated, small), scope (what was not tested), and what the result does not show. Never claim flight readiness.
7. **Prior work:** 3 to 5 papers from the reading list, each with a DOI or arXiv link, saying what they solved and what was left open. Say plainly where this project reproduces rather than extends.
8. **Reproduce:** one command or notebook path that runs on free compute, with data download steps.
9. **Write two files:**
   - `projects/<p>/README.md`: the template below without the "Why it matters" section.
   - `docs/writeups/<p>-<slug>.md`: the full template with Jekyll front matter for GitHub Pages. Figures are referenced by repo-relative paths.
10. **Self-check before handing over:** every number has a log link; no point-adjusted scores; failure cases present; limitations present; no hype words.
11. Tell Mark the two file paths to sync, and offer a milestone-thread.

## Output template

```markdown
---
layout: post
title: "<claim-shaped title>"
project: P1
date: YYYY-MM-DD
status: finished | partial
---

# <Title>

**TL;DR:** <Two sentences: what was measured, the key number, the key failure.>

## Why it matters
<For the Pages post only: the spacecraft consequence, in 2–3 sentences, tied to the thesis question it answers.>

## Problem
<Question; which thesis question (fail / know / catch) it answers.>

## Prior work
- [Author Year](https://doi.org/...) — solved: ...; left open: ...

## Method
- Data: <name, version, split, download>
- Models: <...>
- Baselines: <including the trivial one>
- Metrics: <and why>
- Compute: <hardware, runtime>
- Reproduce: `<command>`

## Results
| Method | <Metric> | <Metric> | Seeds | Log |
|---|---|---|---|---|

![<caption>](<path>)

## Failure cases
1. <ID>: <what happened> — <cause or "cause unknown">
2. ...

## Limitations
- ...

## What's next
<Next rung and how this result changes it.>

## References
- ...
```
