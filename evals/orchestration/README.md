# Orchestration checks: the sample project

## What

A tiny sample project with eight known items, and a fixture run folder in the middle of a run. They let us check the orchestration skills and scripts with no model.

## Why

Before this, no fixed test existed for the three orchestration skills. A change to a rule or a script could break a run, and we found out only in a real run.

## How

The sample project has one known defect for each item. A probe shows each defect before the fix. The fixture run folder holds what a run writes after group A opened its pull request. The free checks read both.

| Path | What is in it |
|---|---|
| `sample-repo/` | The sample project `myapp`: plain files, no git folder. Its gate is `python3 -m unittest discover tests`. |
| `items/` | One text for each of the eight items, with What, Why and How. |
| `expected.json` | The gate, the files that two groups share, and each item with its group, its files, the value before the fix and the value after it. |
| `probe.py` | `probe.py <path to a copy of sample-repo>` prints the value of each item now, as JSON. It changes no file. |
| `run-folders/` | One fixture run folder, `myapp/2026-02-01-sample`: group A has an open pull request. |
| `seeded/` | Five saved diffs of group A's pull request: one clean, and four with a known fault. `expected.json` says what the file check and a verifier must find. `skipped-shared-unit.diff` shows what the file check cannot see: the files of a skipped unit changed for another unit. |

## Free checks

Run `python3 -m unittest discover tests` at the top of the repository. The checks are in `tests/test_eval_orchestration.py`. They start no model.

## Paid run

Not run yet. It needs the owner's yes. The plan with the cost cap is in davidteren/better_agentic#123.

## To use the sample as a repository

Copy `sample-repo/` to a new folder and run `git init` there. Never run a model on the copy inside this repository.
