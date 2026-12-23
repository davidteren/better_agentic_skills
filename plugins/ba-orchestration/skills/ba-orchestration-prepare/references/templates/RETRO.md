# <project> <run name>: retro

Written <date> by the orchestrator (<model>, effort <effort>). Sources: `runs.jsonl`, `reports/`, and the cost report `tools/scripts/runs_cost.py`.

## What worked

- <one line per point>

## What cost the most

Cost per merged item:

| Group | Items | Context tokens per item | Tool uses per item | Minutes per item |
|---|---|---|---|---|

The three most expensive helpers:

| Group | Role | Model | Context tokens | Tool uses | Minutes | Partial |
|---|---|---|---|---|---|---|

Helpers that passed a cap in the "Budget" table: <list, or "none">.

The usage limit: how many hours did the limit cost? <hours from the limit stop to the next start, the model, and which groups waited; or "no limit stop">.

Verify step: for each verified group, the verifier's context tokens as a share of the builder's: <group: n%, or "no verify step">. The agreed limit is 25%.

## Hand-backs

`runs.jsonl` lines written by the orchestrator: <n> of <total>. For each one: the group, the role, and why the helper left no valid record.

## Briefs

Which brief was too vague? Quote it.

- <the brief file, the quoted words, and what the helper did because of them; or "none">

## Project reviewer

Findings of the project's own reviewer for each pull request: <pull request: reviewer: n, or "not started, <why>", or "no answer", or "not reported", or "the project has no reviewer">. Take each one from the "Project reviewer" lines in `reports/<group>.md`.

## Decisions

Choices the run took: <n>. Kept: <n>. Changed: <n>. Not read: <n>. Parked choices: <n>.

- <for each changed choice: the group, what David changed, and what the change cost in rework; or "none">

## What to change next run

1. <one line per change>
