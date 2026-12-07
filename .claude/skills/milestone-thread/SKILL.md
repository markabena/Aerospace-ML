---
name: milestone-thread
description: Draft an X (Twitter) thread of 4 to 7 posts for @MaRkabena about a Space AI Safety milestone, built around one figure or one surprising failure, numbers first, no hype and no emojis. Use when Mark finishes a milestone or write-up and says "make a thread", "draft a post", "tweet this" or "share this on X".
---

# Milestone thread

A short, factual thread that makes one point with one figure. Its job is credibility with researchers, not reach at any cost.

## When to use
- A milestone, write-up or striking result (including a clean failure) exists in the repo.
- Not before the result has an experiment log. No log, no thread.

## Steps
1. **Read the sources:** the write-up or experiment logs for the milestone, and docs/context/thread-style-guide.md (voice, banned words, Mark's sample posts if he added them).
2. **Pick the one point.** Either one figure or one surprising failure, never both as equals. State it to Mark in one line and confirm it before drafting if unclear.
3. **Draft 4 to 7 posts** following the skeleton below.
   - Post 1 carries the finding and its number. No "thread", no setup.
   - The figure is attached to post 1 or 2; write its alt text.
   - One post states a limit: what this does not show.
   - The last post links the write-up or repo and asks the next question.
4. **Check every post:**
   - at most 280 characters (count them with code, including links counted as 23); report each count
   - every number appears in a log or write-up — list the source next to each number in your notes to Mark (not in the post)
   - no emojis, no banned words from the style guide, at most one hashtag in the whole thread
   - each post makes sense if quoted alone
5. **Hand over** the thread plus a checklist line: numbers verified against <files>; character counts; figure path.
6. Never post or schedule anything. Mark posts it himself.

## Output template

```text
[1/N] <Finding with number.> (figure attached)
Alt text: <what the figure shows, with the key value>

[2/N] <Setup: data, model, what was measured, in plain words.>

[3/N] <The surprising part or the failure, concretely.>

[4/N] <Why it happens, or "We don't know yet why.">

[5/N] <What this does not show / limits.>

[6/N] <Write-up: <link>. Next question: <...>>
```

Then, for Mark only:

```text
Sources: post 1 number → experiments/<file>.md; post 3 → ...
Character counts: 1: 241, 2: 198, ...
Figure: projects/<p>/results/<file>.png
```
