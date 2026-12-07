---
name: gig-scout
description: Search for currently open paid research roles, fellowships, programs and contract gigs in AI safety, aerospace ML and space autonomy that accept applicants based in Nigeria, verify each listing is open, and score it by fit, pay, deadline and effort to apply. Use when Mark asks for opportunities, gigs, fellowships, jobs, "what can I apply to", or a periodic opportunities scan.
---

# Gig scout

Find opportunities Mark can actually apply to now, verified from their own pages, ranked so the best use of his time is first.

## When to use
- Mark asks for opportunities, fellowships, programs, research roles, contract or AI-training work in AI safety, aerospace ML or space autonomy.
- A scheduled or periodic scan.

## Profile to match against
Read docs/context/thesis.md and project-ladder.md for current focus. Fixed facts: aerospace engineering graduate (B.Eng, 2026), based in Nigeria, English and French, aviation safety and quality internship, AI agent evaluation courses, solo researcher on free compute, public repo markabena/Aerospace-ML.

## Steps
1. **Search broadly, in separate searches**, covering at least:
   - AI safety fellowships and programs (for example MATS, SPAR, AI Safety Camp, BlueDot Impact courses, Anthropic and other lab fellowships)
   - AI-training and evaluation platforms hiring aerospace, physics or engineering experts
   - space-agency and industry challenges, hackathons and prizes (ESA, NASA, others)
   - remote research assistant or contract roles in aerospace ML, space autonomy, AI evaluation
2. **Verify each candidate on its own official page** (not an aggregator), checking:
   - open now, or opening with a published date; record the deadline exactly as stated
   - eligibility: remote or location rules, and whether Nigeria is allowed, excluded or not mentioned
   - pay or stipend, as stated
   - what the application needs (CV, essays, references, a work test, code)
3. **Exclude** anything closed, past its deadline, explicitly excluding Nigeria or requiring work authorisation Mark does not have. List exclusions briefly at the end with the reason.
4. **Flag uncertainty.** If eligibility for Nigeria is not stated, keep it but mark "eligibility unclear — ask the organisers". Never assume.
5. **Score each kept listing (1 to 5)**:
   - Fit: match to the thesis and Mark's background (5 = space or AI safety research directly)
   - Pay: 5 = well paid; 3 = modest stipend; 1 = unpaid (unpaid only if it is a strong credential, e.g. a selective course)
   - Deadline: 5 = rolling or more than 4 weeks; 3 = 2 to 4 weeks; 1 = under a week
   - Effort (inverse): 5 = under 1 hour to apply; 3 = essays; 1 = work test plus references
   - Total = 2×Fit + Pay + Deadline + Effort (max 25)
6. **Rank** by total, then by deadline.
7. **For the top 3**, write one line each on what to put first in the application, drawing on the ladder.
8. **Save** to `docs/opportunities/YYYY-MM-DD.md` and tell Mark.
9. Never apply, register or submit anything for Mark. Never enter his personal details into any form.

## Rules
- No listing without a verified link checked today, with the check date.
- Never invent deadlines, pay or eligibility. Unknown means "not stated".
- Pay as stated, with currency; add an approximate NGN value only if asked.

## Output template

```markdown
---
date: YYYY-MM-DD
checked: YYYY-MM-DD
---

# Opportunities scan: YYYY-MM-DD

| # | Opportunity | Type | Deadline | Pay | Nigeria | Fit | Pay | Dl | Effort | Total |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | [Name](link) | fellowship | YYYY-MM-DD | <as stated> | yes / unclear | 5 | 3 | 4 | 3 | 20 |

## Top 3: how to apply
1. **<Name>**: lead with <...>; needs <...>; deadline <...>
2. ...
3. ...

## Eligibility unclear (ask first)
- <Name>: <what to ask>

## Excluded
- <Name>: closed / excludes Nigeria / <reason>
```
