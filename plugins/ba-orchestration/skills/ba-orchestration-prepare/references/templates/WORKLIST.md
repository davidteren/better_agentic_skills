# <project> <run name>: worklist

The one status table for this run. Every run updates it. Base branch: `<base branch>`.

Status values: `todo`, `planning`, `plan-go`, `plan-no-go`, `parked`, `building`, `pr-open #N`, `verified #N`, `needs-fix #N`, `merged`, `waiting`, `blocked`, `blocked: review-loop`, `skipped`.

## Groups, in build order

One group is one branch, one worktree and one pull request. If a group needs more than one pull request, name each one in its "Status" cell, for example `pr-open #12 #13`, the lowest of the stack first.

| Order | Group | Items | Plan file (in `plans/`) | Plan: model and effort | Build: model and effort | Plan fallback | Status |
|---|---|---|---|---|---|---|---|
| 1 | <id and name> | <items> | <file, or "none (build from the items)"> | <strongest, `high`, or "none"> | <one tier lower, `medium`> | <a model one tier lower, or "wait"> | todo |

Every plan runs on the strongest model at `high`. Every build runs one tier lower at `medium`, or on the middle tier for a small fix. The run takes the planner's recommendation and does not ask. A choice that cannot be undone is the exception: when a planner parks it and it blocks the build, its group gets `parked`, unless the plan is `no-go`: then the group gets `plan-no-go`. A parked choice that does not block the build, or that a builder parks, does not stop its group. A build at `high` needs its reason in "Why each model". The config keys `model_planner` and `model_builder` replace these tiers for the whole run: the prepare step then wrote the alias into the "Plan" or "Build" cells. `model_verifier` sets the verifier line below, `model_gate` sets the gate line below, and `model_orchestrator` sets the session model in `ORCHESTRATOR.md`.

"Plan fallback" names the model that plans the group at `high` when the usage limit stops the model of the "Plan" cell. The cell holds a model name only. `wait` means that the group waits for the reset: use it for a risky group (a design with a real choice, a scoring or data risk, a public contract, a hard bug with an unknown cause). A group with no planner gets `-`. At the start, the run can ask to plan on the fallback model in place of `wait`: it then changes the "Plan" cell, and lists the plan in `PLAN-CHECKS.md` in the orchestration folder.

Planners start as the `ba-planner` agent and builders as the `ba-builder` agent of the `ba-orchestration` plugin. The model and effort in this table are passed on each call and win over the agent files. They also win over the config. A cell that you change here applies from the next helper start.

Verifier model and effort: <verifier model>, `medium`. Each verifier starts as the `ba-run-verifier` agent on this model and effort. A group whose notes say "verify on the strongest model" is the exception. The prepare step writes that note for a risky group only when `model_verifier` is not set. You can add it by hand to the entry of the group under "Notes for each group".

Gate model and effort: <gate model>, `high`. The judging reviews before each pull request (`/ce-code-review` and `/fit-review`) and the agents that they start run on this model. The value comes from `model_gate` (default `opus`). To change it for this run, change this line and the terminal line in `ORCHESTRATOR.md`, and in `HANDOFF.md` when the run folder has that file.

## Why each model

| Group | Reason |
|---|---|

## Budget

Context tokens are the size of a helper's context at its last step, as the harness reports it. They are not the billed total.

| Cap | Value | When it is passed |
|---|---|---|
| One planner | <200,000 context tokens, or the project's value> | The orchestrator does not resume that planner. It starts a new one from the plan file, or takes the plan if `handback.py plan-ready` passes. Passes means the plan is complete, not that it is a go: a `no-go` verdict still sets `plan-no-go`. |
| One builder | <250,000 context tokens, or the project's value> | The orchestrator does not resume that builder. A new builder continues from the triage file and the state file. |
| One verifier | <95,000 context tokens, or the project's value> | A valid result stands, and the retro names the overrun. A verifier that ended with `unknown` is not started again for the same head commit. A group with more than one pull request has this same cap until a run measures such a group: the retro gives its number of pull requests and its changed lines. |
| The reviews of one group | <250,000 context tokens, or the project's value> | The reviews stand, and the retro names the overrun. This row is a measure, not a stop. |
| The whole run | <(planners x 200,000 + builders x 250,000) x 1.5> | The orchestrator starts no new helper. It lets the running helpers end, writes the state, and says so in the summary. |

A helper cannot see its own count. A helper is stopped by the turn limit in its agent file, if the run uses agent files. The orchestrator checks this table after each hand-back: the helper's number is in its notice, and the run's sum is the `run total` line of `runs_cost.py`.

The row "The reviews of one group" covers the agents that the top-level reviews of one group start: the reviewer agents of `/ce-code-review` and `/fit-review`. After the reviews of a group, the orchestrator adds the `subagent_tokens` of their notices, compares the sum with this row, and writes `reviews: N context tokens`, where N is the sum, in the entry of the group under "Notes for each group". The cap for the whole run does not count them.

## Notes for each group

### <id and name>

- Review: <`routine`, or `full` with the reason; "Routine and full groups" in `RULES.md` has the rule>
- <what the items are, the code area, what to watch, a condition if the status is `waiting`>
- <one line for each default or answer of the readiness rating: "Readiness, <item>, <point>: <the default, or the owner's answer>. See row <id> of "<Open (owner) or Made>" in `DECISIONS.md`. When the two differ, the row wins.">

## Files that more than one group changes

| File | Groups |
|---|---|

Safe pairs to build at the same time: <pairs, or "none">.

## Readiness of each item

Prepare rates each item of the goal before it groups them (the prepare skill, step "Rate each item for
readiness"). A `not ready` item is in no group: its missing facts are in the last column.
`readiness.py check` reads this table.

| Item | Goal | Done when | Reproduce | Area | Decisions | Links | Verdict | Defaults | Missing facts |
|---|---|---|---|---|---|---|---|---|---|
| <item, as in the "Items" cell> | <`ok` or `missing`> | <`ok`, `default` or `missing`> | <`ok`, `default`, `missing` or `n/a`> | <`ok`, `default` or `missing`> | <`ok`, `default` or `missing`> | <`ok` or `missing`> | <`ready`, `ready with defaults` or `not ready`> | <the id of each row in "Open (owner)" of `DECISIONS.md`, for example `1, 2`, or "none"> | <each missing fact, or "none"> |

## Not in this run

- <item>: <why>
- <item>: not ready. See "Readiness of each item".

## Run log

| Date | Run | Result |
|---|---|---|
