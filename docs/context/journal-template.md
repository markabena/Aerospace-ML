# Journal entry template

File name: `docs/journal/YYYY-MM-DD.md` (date of the Monday of that week)

```markdown
---
date: YYYY-MM-DD
week: <ISO week number>
projects: [P1]            # which rungs this week touched
hours: <approx hours>
---

# Week of YYYY-MM-DD: <one-line headline: the main thing learned>

## What I tried
- <experiment or task> → link to experiments/<log>.md
- ...

## What broke
- <failure, bug or negative result>, and what I think caused it (measured or guessed: say which)
- ...

## One figure
![<caption>](../../projects/<p>/results/<figure>.png)
<one sentence: what the figure shows and why it matters>

## What I learned
- <a claim, with the number behind it>

## Next step
- <the single most important thing for next week>
- Blocked on: <anything, or "nothing">
```

Rules:
- Failures go in even when nothing worked. A week with only failures is still a valid entry.
- Numbers come from experiment logs, not memory.
- One figure, not five. Pick the one that changed your mind.
