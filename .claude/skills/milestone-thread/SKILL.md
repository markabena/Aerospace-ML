---
name: milestone-thread
description: Draft X (Twitter) posts for Mark's account @kRam_hQx about Space AI Safety work, in his own voice and without AI-sounding patterns - a results thread of 4 to 7 posts built around one figure or one surprising failure, a quote post on a paper, or a weekly progress post. Use when Mark says "make a thread", "draft a post", "tweet this", "quote this", "share this on X", or finishes a milestone or write-up.
---

# X posts in Mark's voice

Posts that are accurate enough for researchers and sound like Mark, not like a model. Read docs/context/thread-style-guide.md first, every time: it holds his voice, his real example posts and the patterns to avoid.

## When to use
- A milestone, write-up or striking result (including a clean failure) exists in the repo: results thread.
- Mark shares a paper or post to react to: quote post.
- End of a week with something that broke or worked: progress post.
- Not before a result has an experiment log. No log, no post.

## Steps
1. **Ask for Mark's own words first.** A rough line, bullet points or a voice-note transcript. If he has none, ask one question: "what surprised you most?" Build from his answer. Keep his lines as he wrote them unless a fact is wrong.
2. **Read the sources:** the experiment logs or write-up behind every number, and the style guide.
3. **Pick the one point:** one figure or one surprising failure. Confirm it with Mark in one line if unclear.
4. **Draft in his voice,** following the guide: lowercase by default, short lines, a one-line hook or closer, at most one emoji in the whole thread and only at the end of a post.
   - Results thread: 4 to 7 posts. Finding and number in post 1, figure on post 1 or 2 with alt text, one line on limits, repo link and next question at the end.
   - Vary the shapes: at least one single-line post and one question. No more than two posts with the same "statement, blank line, punchline" shape.
   - Leave a marked gap, `[your line]`, for one personal line that only Mark writes.
5. **Check every post:**
   - at most 280 characters, counted with code (links count as 23); report each count
   - every number traced to a file; list the sources for Mark, not in the posts
   - prior work credited where the finding is not new
   - none of the patterns in the guide's "Don't look AI-written" section; fix any you find and say which
   - if the humanizer skill is available, run it on the lines you wrote
6. **Hand over** the draft, the `[your line]` gap, the sources and the character counts. Remind Mark to read it aloud once.
7. **Never post, schedule or reply on Mark's behalf** unless he says so for that specific post after seeing its final text.

## Output template

```text
[1] <finding with number, in his voice> (figure attached)
Alt text: <what the figure shows, with the key values>

[2] <setup, short>

[3] <one-line post: the surprise or failure>

[4] <why it happens, or "don't know yet">  [your line]

[5] <limit, without a "limits:" label if one was used before>

[6] <repo link + next question>
```

For Mark only:

```text
Sources: post 1 → experiments/<file>.md; post 3 → ...
Characters: 1: 204, 2: 186, ...
Patterns checked: <any fixed, or "none found">
Figure: projects/<p>/results/<file>.png
```
