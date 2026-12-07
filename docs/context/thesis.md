# Thesis

**Making ML safe enough to trust on a spacecraft.**

## The three questions
Every project answers, with numbers:
1. **When does the model fail?** The conditions, inputs and faults that break it, and how badly.
2. **Does it know it is failing?** Whether its confidence or uncertainty drops when it is wrong, measured as calibration (coverage against nominal level), not asserted.
3. **What catches it?** The independent mechanism (threshold, range check, runtime assurance, rule checker, human approval) that stops a failure from becoming a mission loss.

## Why space
- Faults are physical. Radiation flips bits in memory, so models can silently corrupt themselves.
- Humans are far away. Communication delay and contact windows mean the system must catch its own errors.
- Mistakes are irreversible. A wrong thruster command or a lost spacecraft cannot be patched later.
- The evidence base is thin. A 2024 survey of 63 on-board ML papers found only 3 that proposed robustness to space hazards (Lange et al., arXiv 2405.02642).

## Position
I am an aerospace engineer (B.Eng, AFIT Kaduna, 2026) with aviation safety and quality experience. I approach ML the way safety engineering approaches any component: assume it will fail, find out how, and design what catches it. My projects form one system: a detector (P1), corrupted by radiation (P2), protected by a shield (P3), and an agent operating the mission under flight rules (P4).

## What counts as a result
- A measured number, from a logged run, with seeds and spread.
- Compared to a baseline, including a trivial one.
- With failure cases shown, not just averages.

## What I will not claim
- Flight readiness. These are research prototypes on public data and simulators.
- Generality beyond the datasets and simulators tested.
- Any improvement that disappears under honest scoring.

## Long-term aim
Learn this work at a frontier lab, then build the capability in Africa.

<!-- YOU WRITE: two or three sentences in your own voice on why this matters to you. Applications and threads will draw on it. -->
