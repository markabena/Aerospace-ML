---
name: paper-digest
description: Read one paper (PDF, arXiv ID, DOI or link) and produce a digest for the Space AI Safety research — its claim, method, what it means for Mark's projects P1 to P4, and what it does not show. Use when Mark shares a paper, asks "what does this paper say", "digest this", "is this relevant", or wants to add a paper to the reading list.
---

# Paper digest

A one-page, skeptical reading of a single paper, aimed at one decision: does this change what Mark builds or claims?

## When to use
- Mark attaches a paper, or gives an arXiv ID, DOI or URL.
- One paper at a time. For a survey of many papers, use the Claude Science literature-review skill instead.

## Steps
1. **Get the full text.** Use the attached PDF, or open the paper by its DOI or arXiv ID (for arXiv, try the ar5iv HTML page first). Read the methods and results, not just the abstract. If only the abstract is reachable, say so at the top and mark the digest "(abstract only)".
2. **Resolve the citation.** Confirm the DOI or arXiv ID resolves to this exact title, first author and year. Note if it is a preprint, and check for retractions or corrections.
3. **Extract, in your own words:**
   - the main claim, with its key number and the conditions it holds under
   - the method: data, model, baselines, metrics, scoring rule, compute
   - the evidence strength: seeds or repeats, dataset size, whether code and data are public
4. **Check against known pitfalls:**
   - time-series anomaly detection: point-adjusted scoring? SMAP/MSL/Yahoo/NAB only (see Wu & Keogh critique)?
   - uncertainty: are intervals or probabilities actually tested for calibration, or only reported?
   - fault injection: realistic fault model? fp32 only? mitigation tested?
   - agents: real tools or emulated? safety judged by rules, humans or an LLM?
5. **Map to the ladder** (docs/context/project-ladder.md): which project it touches, and whether it is a baseline to reproduce, a competitor that already did the idea, a method to borrow, or background.
6. **Say what it does not show.** Limits the authors state, plus ones they do not.
7. **Recommend one action:** add to reading-list.md (and in which section), reproduce, borrow a method, change a project's gap claim, or ignore.
8. If Mark agrees, add a one-paragraph entry to docs/context/reading-list.md under the right project, with the DOI link.

## Rules
- Paraphrase. Quote at most one short phrase.
- Never infer numbers the paper does not give.
- If the paper weakens one of Mark's planned gap claims, say so first.

## Output template

```markdown
# Digest: <Title> (<First author> <Year>)
<DOI or arXiv link> · <venue or "preprint"> · read: full text | abstract only

## Verdict for Mark
<One or two lines: what this means for P1–P4, and the recommended action.>

## Claim
<Main claim, with key number and conditions.>

## Method
- Data: ...
- Model: ...
- Baselines: ...
- Metrics / scoring: ...
- Code/data public: yes / no

## Strength of evidence
<Seeds, dataset size, pitfalls found.>

## What it means for my projects
- P<n>: baseline to reproduce | competitor | method to borrow | background — <why>

## What it doesn't show
- ...
```
