---
name: journal-entry
description: Turn Mark's rough notes from the week into a dated Space AI Safety journal entry in docs/journal/ (what he tried, what broke, one figure, next step). Use when he shares weekly notes, says "journal this", "write up my week" or "log this week", or when a work session ends and he wants it recorded.
---

# Journal entry

A weekly record of the research: honest about failures, short, linked to evidence. Future write-ups, threads and applications are built from these entries.

## When to use
- Mark pastes notes, bullet points, chat fragments or a voice-note transcript about the week's work.
- A work session or week ends and he asks to record it.
- Not for single runs (use experiment-log) or finished projects (use project-writeup).

## Steps
1. **Find the date.** Use the Monday of the week the work happened (YYYY-MM-DD). If unclear, ask.
2. **Read the evidence.** List experiments/ logs dated that week and docs/context/project-ladder.md. Numbers in the entry come from those logs, never from the notes alone. If the notes mention a result with no log, write "(no log yet)" next to it and suggest running experiment-log.
3. **Sort the notes** into: tried, broke, learned, next. Keep Mark's wording where it is clear; tighten it, don't embellish it.
4. **What broke is mandatory.** If the notes list no failures, ask once: "Nothing broke or surprised you this week?" If still none, write "No failures recorded."
5. **Pick one figure** — the one that changed Mark's mind or best shows the week. Use an existing figure path from the repo. If none exists, write `Figure: none this week` and suggest which plot would be worth making.
6. **Label claims.** Mark each learned point as measured (with a log link) or hypothesis.
7. **One next step.** The single most important action for next week, plus anything blocking it.
8. **Save** to `docs/journal/YYYY-MM-DD.md`. If a file for that week exists, append a new dated section instead of overwriting.
9. Tell Mark the file path to sync into the Claude.ai Project.

## Rules
- Under 400 words.
- No hype, no emojis.
- Do not invent progress. A week of reading or nothing is a valid entry.

## Output template

```markdown
---
date: YYYY-MM-DD
week: <ISO week>
projects: [P1]
hours: <approx, if Mark gave it>
---

# Week of YYYY-MM-DD: <headline — the main thing learned>

## What I tried
- <task or experiment> → [log](../../experiments/<file>.md)

## What broke
- <failure> — cause: <measured | suspected: ...>

## One figure
![<caption>](../../projects/<p>/results/<figure>.png)
<One sentence: what it shows and why it matters.>

## What I learned
- <claim> — measured ([log](../../experiments/<file>.md)) | hypothesis

## Next step
- <single most important action>
- Blocked on: <thing, or "nothing">
```
