# <project> <run name>: worklist

The one status table for this run. Every run updates it. Base branch: `<base branch>`.

Status values: `todo`, `planning`, `plan-go`, `plan-no-go`, `building`, `pr-open #N`, `merged`, `waiting`, `blocked`, `blocked: review-loop`, `skipped`.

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

## Notes for each group

### <id and name>

- <what the items are, the code area, what to watch, a condition if the status is `waiting`>

## Files that more than one group changes

| File | Groups |
|---|---|

Safe pairs to build at the same time: <pairs, or "none">.

## Not in this run

- <item>: <why>

## Run log

| Date | Run | Result |
|---|---|---|
