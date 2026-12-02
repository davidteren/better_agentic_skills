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
| `readiness/` | Three item texts (ready, ready with defaults, not ready), the expected verdicts, and the run folder that a correct prepare step writes for them. |
| `expected.json` | The gate, and the files that two groups share. For each item: its group, its files, and its value before and after the fix. |
| `probe.py` | `probe.py <path to a copy of sample-repo>` prints the value of each item now, as JSON. It changes no file. |
| `run-folders/` | One fixture run folder, `myapp/2026-02-01-sample`: group A has an open pull request. |
| `seeded/` | Six saved diffs of group A's pull request: one clean, and five with a known fault. `seeded/expected.json` says what the file check and a verifier must find. `skipped-shared-unit.diff` shows what the file check cannot see: the files of a skipped unit changed for another unit. |

## Free checks

Run them at the top of the repository. The checks are in `tests/test_eval_orchestration.py`. They start no model.

```sh
python3 -m unittest tests.test_eval_orchestration -v
```

This checks `readiness.py` on the run folder in `readiness/`:

```sh
python3 -m unittest tests.test_readiness -v
```

To see the value of each item in the sample, before any fix:

```sh
python3 evals/orchestration/probe.py evals/orchestration/sample-repo
```

## Paid run

Not run yet. It runs a real model and costs usage, so the owner decides when. Its plan and cost cap are not published in this repository. The decision to run it is item 3 of [issue #5](https://github.com/davidteren/better_agentic_skills/issues/5). The model rating of the three items in `readiness/items/`, compared with `readiness/expected.json`, is tracked in [issue #30](https://github.com/davidteren/better_agentic_skills/issues/30).

## To use the sample as a repository

Copy `sample-repo/` to a new folder and make it a repository. Never run a model on the copy inside this repository.

```sh
cp -R evals/orchestration/sample-repo /tmp/myapp-sample
cd /tmp/myapp-sample && git init -q -b main && git add -A && git commit -q -m "sample"
python3 -m unittest discover tests
```
