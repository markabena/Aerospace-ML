# CLAUDE.md: Aerospace-ML (Space AI Safety)

This repo is Mark Abena's research operation on making ML and AI agents safe enough to trust on spacecraft. It is shared with a Claude.ai Project (research assistant), which reads the files under docs/ and experiments/ through the GitHub integration. Keep those files tidy and current: they are the other half of the workflow.

## Thesis
Every project asks: when does the model fail, does it know it is failing, and what catches it? Full context: docs/context/thesis.md and docs/context/project-ladder.md.

## Layout
- projects/02_telemetry_anomaly/: P1 (Telemanom reproduction T1-T5 done; uncertainty phases U1-U5 go in new files under its src/, existing files unchanged)
- projects/05_bitflip_robustness/: P2
- projects/06_rta_shield/: P3 (Python 3.10, see below)
- projects/07_ops_agent_eval/: P4
- projects/01_turbofan_rul/: earlier work, not on the ladder. Do not move or edit it, projects/02_telemetry_anomaly/src/, projects/02_telemetry_anomaly/results/ or foundations/: they are referenced from Mark's CV
- projects/03_cfd_icing_surrogate/, projects/04_aviation_rag/: parked ideas, kept as stubs
- Each project is self-contained: its own src/ package, tests/ scripts, results/, data/README.md, requirements.txt and .gitignore
- experiments/: one markdown log per run (use the experiment-log skill)
- docs/journal/: weekly entries (journal-entry skill)
- docs/writeups/: finished project write-ups (project-writeup skill)
- docs/context/: thesis, ladder, reading list, templates (mirrored into the Claude.ai Project)
- evals/: Project 4 scenarios, flight rules, graders
- .claude/skills/: the shared skills, same SKILL.md files as in the Claude.ai Project

## Tests
Each project's tests are plain scripts in projects/<p>/tests/ that print PASSED. A root runner, tests/test_<project>.py, calls each script by subprocess from the project folder (see tests/test_telemetry.py) and skips cleanly while a project has no tests. tests/test_docs.py checks experiment-log front matter, skill front matter and relative markdown links.

## Python versions
Python 3.11 for the repo. Exception: P3 (projects/06_rta_shield/) uses Python 3.10, because safe-autonomy-sims requires >=3.10,<3.11. CI runs its tests in a separate 3.10 job that installs only projects/06_rta_shield/requirements.txt.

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
