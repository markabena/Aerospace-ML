# Write-up template

Used for both the project README (`projects/<p>/README.md`) and the GitHub Pages post (`docs/writeups/<p>.md`). The post is the README plus the "Why it matters" framing and a short abstract.

```markdown
---
title: <claim-shaped title, e.g. "MC dropout intervals on SMAP undercover by 20 points">
project: P1
date: YYYY-MM-DD
status: finished | partial
repo_path: projects/<p>/
---

# <Title>

**TL;DR:** <two sentences: what was measured, the main number, the main failure.>

## Problem
<What question, why it matters for a spacecraft, which thesis question it answers.>

## Prior work
<3 to 5 cited papers: what they solved, what they left open. Link by DOI or arXiv.>

## Method
- Data: <dataset, version, split, how to download>
- Models: <architecture, size>
- Baselines: <including the trivial one>
- Metrics: <and why these, e.g. event-level scoring, not point-adjust>
- Compute: <hardware, runtime>
- Reproduce: `<one command or notebook link>`

## Results
| Method | Metric 1 | Metric 2 | Seeds |
|---|---|---|---|
| Baseline | | | |
| Ours | | | |

<Figure with caption. Every number links to its experiment log.>

## Failure cases
<At least two concrete examples where the method fails, with a figure or trace. What the model did, why (if known).>

## Limitations
- <Data limits: public, simulated or small>
- <What was not tested>
- <What this does not show>

## What's next
<The next rung, and what this result changes about it.>

## References
<Full list, DOI links.>
```
