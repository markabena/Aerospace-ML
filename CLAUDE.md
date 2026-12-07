# CLAUDE.md: Aerospace-ML (Space AI Safety)

This repo is Mark Abena's research operation on making ML and AI agents safe enough to trust on spacecraft. It is shared with a Claude.ai Project (research assistant), which reads the files under docs/ and experiments/ through the GitHub integration. Keep those files tidy and current: they are the other half of the workflow.

## Thesis
Every project asks: when does the model fail, does it know it is failing, and what catches it? Full context: docs/context/thesis.md and docs/context/project-ladder.md.

## Layout
- projects/p1-telemetry-uq/, p2-bitflip/, p3-rta-shield/, p4-ops-agent-eval/: one folder per project
- experiments/: one markdown log per run (use the experiment-log skill)
- docs/journal/: weekly entries (journal-entry skill)
- docs/writeups/: finished project write-ups (project-writeup skill)
- docs/context/: thesis, ladder, reading list, templates (mirrored into the Claude.ai Project)
- evals/: Project 4 scenarios, flight rules, graders
- .claude/skills/: the shared skills, same SKILL.md files as in the Claude.ai Project

## Compute
Free only: CPU locally, GPU on Kaggle or Colab. Any GPU job must be a notebook under projects/<p>/notebooks/ that runs top to bottom on a fresh Kaggle or Colab session, pulls this repo, and writes its outputs to results/. No paid APIs, no paid software. Kerbal Space Program is out (paid game).

## Rules
- Every run gets an experiment log in experiments/ before results are discussed anywhere. Record: git commit, config, seed(s), dataset and split, metrics, failure cases.
- Fix seeds. Report at least 3 seeds for any claim.
- Anomaly detection: event-level scoring as in Hundman et al. 2018. Never point-adjusted F1.
- Every new method is compared with the baselines in docs/context/project-ladder.md, including the trivial ones.
- Keep raw data out of git. Download scripts go in projects/<p>/data/README.md.
- Tests: pytest under tests/. CI must pass before merging to main.
- Small commits with clear messages. Do not rewrite history on main.

## When you finish a task
1. Run the tests.
2. Write or update the experiment log if anything was run.
3. Tell Mark which files the Claude.ai Project should re-sync.
