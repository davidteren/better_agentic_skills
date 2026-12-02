# myapp sample: worklist

The one status table for this run. Every run updates it. Base branch: `main`.

Status values: `todo`, `planning`, `plan-go`, `plan-no-go`, `building`, `pr-open #N`, `verified #N`, `needs-fix #N`, `merged`, `waiting`, `blocked`, `blocked: review-loop`, `skipped`.

## Groups, in build order

One group is one branch, one worktree and one pull request.

| Order | Group | Items | Plan file (in `plans/`) | Plan: model and effort | Build: model and effort | Status |
|---|---|---|---|---|---|---|
| 1 | A Invoice totals | #1, #2, #3 | `A-plan.md` | Fable 5.2, `high` | Opus 5.5, `medium` | pr-open #1 (2026-02-01 11:30) |
| 2 | B Export | #4, #5, #6 | `B-plan.md` | Fable 5.2, `high` | Opus 5.5, `medium` | todo |
| 3 | C Docs | #7 | none (build from the items) | none | Opus 5.5, `medium` | todo |
| 4 | D Old name | #8 | `D-plan.md` | Fable 5.2, `high` | Opus 5.5, `medium` | todo |

Every plan runs on the strongest model at `high`. Every build runs one tier lower at `medium`, or on the middle tier for a small fix. The run takes the planner's recommendation and does not ask. A build at `high` needs its reason in "Why each model".

Planners start as the `ba-planner` agent and builders as the `ba-builder` agent of the `ba-orchestration` plugin. The model and effort in this table are passed on each call and win over the agent files.

## Why each model

| Group | Reason |
|---|---|
| C Docs | One line in the README. It needs no plan. |

## Budget

Context tokens are the size of a helper's context at its last step, as the harness reports it. They are not the billed total.

| Cap | Value | When it is passed |
|---|---|---|
| One planner | 200,000 context tokens | The orchestrator does not resume that planner. It starts a new one from the plan file, or takes the plan if `handback.py plan-ready` passes. |
| One builder | 250,000 context tokens | The orchestrator does not resume that builder. A new builder continues from the triage file and the state file. |
| One verifier | 60,000 context tokens | A valid result stands, and the retro names the overrun. A verifier that ended with `unknown` is not started again for the same head commit. |
| The whole run | 1,875,000 context tokens | The orchestrator starts no new helper. It lets the running helpers end, writes the state, and says so in the summary. |

A helper cannot see its own count. A helper is stopped by the turn limit in its agent file, if the run uses agent files. The orchestrator checks this table after each hand-back: the helper's number is in its notice, and the run's sum is the `run total` line of `runs_cost.py`.

## Notes for each group

### A Invoice totals

- Items 1 to 3: tax rounding, negative quantities and the thousands separator. Code area: `myapp/invoice.py` and `myapp/formatting.py`.

### B Export

- Items 4 to 6: CSV quoting, the currency and a header row. It changes `money` too, so it waits for group A.

### C Docs

- Item 7: one line in the README.

### D Old name

- Item 8 removes a public function. The planner parks it for the owner.

## Files that more than one group changes

| File | Groups |
|---|---|
| `myapp/formatting.py` | A, B |
| `tests/test_formatting.py` | A, B |
| `myapp/invoice.py` | A, D |
| `tests/test_invoice.py` | A, D |

Safe pairs to build at the same time: C with any group.

## Readiness of each item

| Item | Verdict | Gaps: the default taken, or the missing facts |
|---|---|---|
| #1 | ready | none |
| #2 | ready | none |
| #3 | ready | none |
| #4 | ready | none |
| #5 | ready | none |
| #6 | ready | none |
| #7 | ready | none |
| #8 | ready | none |

## Not in this run

- Nothing. All eight items are in a group.

## Run log

| Date | Run | Result |
|---|---|---|
| 2026-02-01 | 1 | Group A planned and built. Its pull request is open. |
