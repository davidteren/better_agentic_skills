# <project> <run name>: worklist

The one status table for this run. Every run updates it. Base branch: `<base branch>`.

Status values: `todo`, `planning`, `plan-go`, `plan-no-go`, `building`, `pr-open #N`, `verified #N`, `needs-fix #N`, `merged`, `waiting`, `blocked`, `blocked: review-loop`, `skipped`.

## Groups, in build order

One group is one branch, one worktree and one pull request.

| Order | Group | Items | Plan file (in `plans/`) | Plan: model and effort | Build: model and effort | Status |
|---|---|---|---|---|---|---|
| 1 | <id and name> | <items> | <file, or "none (build from the items)"> | <strongest, `high`, or "none"> | <one tier lower, `medium`> | todo |

Every plan runs on the strongest model at `high`. Every build runs one tier lower at `medium`, or on the middle tier for a small fix. The run takes the planner's recommendation and does not ask. A build at `high` needs its reason in "Why each model".

Planners start as the `ba-planner` agent and builders as the `ba-builder` agent of the `ba-orchestration` plugin. The model and effort in this table are passed on each call and win over the agent files.

## Why each model

| Group | Reason |
|---|---|

## Budget

Context tokens are the size of a helper's context at its last step, as the harness reports it. They are not the billed total.

| Cap | Value | When it is passed |
|---|---|---|
| One planner | <200,000 context tokens, or the project's value> | The orchestrator does not resume that planner. It starts a new one from the plan file, or takes the plan if `handback.py plan-ready` passes. Passes means the plan is complete, not that it is a go: a `no-go` verdict still sets `plan-no-go`. |
| One builder | <250,000 context tokens, or the project's value> | The orchestrator does not resume that builder. A new builder continues from the triage file and the state file. |
| One verifier | <60,000 context tokens, or the project's value> | A valid result stands, and the retro names the overrun. A verifier that ended with `unknown` is not started again for the same head commit. |
| The whole run | <(planners x 200,000 + builders x 250,000) x 1.5> | The orchestrator starts no new helper. It lets the running helpers end, writes the state, and says so in the summary. |

A helper cannot see its own count. A helper is stopped by the turn limit in its agent file, if the run uses agent files. The orchestrator checks this table after each hand-back: the helper's number is in its notice, and the run's sum is the `run total` line of `runs_cost.py`.

## Notes for each group

### <id and name>

- <what the items are, the code area, what to watch, a condition if the status is `waiting`>

## Files that more than one group changes

| File | Groups |
|---|---|

Safe pairs to build at the same time: <pairs, or "none">.

## Readiness of each item

The prepare skill rates each item before it groups the work. Each item in a group has one row. Each item that is not ready has one row. The verdict is `ready`, `ready with defaults` or `not ready`. `readiness.py check` reads this table.

| Item | Verdict | Gaps: the default taken, or the missing facts |
|---|---|---|

A row with `ready with defaults` names the id of each default in `DECISIONS.md`, for example D1. An item that is `not ready` is in no group, and "Not in this run" lists it. In the groups table, write the item ids in "Items" with a comma between them: `readiness.py` reads them.

## Not in this run

- <item>: <why>

## Run log

| Date | Run | Result |
|---|---|---|
