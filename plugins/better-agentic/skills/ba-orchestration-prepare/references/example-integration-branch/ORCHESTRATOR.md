# mutineer 2.0: orchestrator

Folder: `~/Projects/orchestration/mutineer/2026-11-24-v2.0/`
This folder is outside every repository, so any session can write to it, with or without a worktree. Always use the absolute path.

## Goal

One run sets up the branch `integration/v2.0`, plans every 2.0 group, builds each one, and merges it into that branch.
It keeps going until every group that can start is merged. It never asks David a question.
It never merges into `main`, never tags and never releases.

## Start command

Paste this into a new Claude Code session in `~/Projects/DT/mutineer`.
Model for the orchestrator session: Opus 5.5, effort `medium`. It only starts helpers and tracks state.

```
Read ~/Projects/orchestration/mutineer/2026-11-24-v2.0/ORCHESTRATOR.md and run it to the end. This is my go-ahead. Do not stop to ask me anything.
```

The same command resumes a run. The orchestrator reads `WORKLIST.md` and continues from the status of each group.

## The no-questions rule

1. Never stop to ask David. Never end a turn to wait for an answer.
2. When a choice comes up, take the option the planner recommends. Planners run on Fable 5.2 at `high` for this reason.
3. For each open row in `DECISIONS.md`, take the default.
4. Write each choice down where David reads it later:
   - in the pull request body, under "Decisions for David", with the option taken, the other option, and what changes if he picks the other one;
   - in `DECISIONS.md` under "Taken by the run".
5. Uncertainty does not stop the work or the merge into `integration/v2.0`. David reads the decisions before the branch goes to `main`. A change he wants becomes a new pull request into the branch.
6. The hard stops in `RULES.md` still hold. A hard stop is never a question: skip that action, note it, and continue.

## Phase 0: branch setup (group 20-0)

Skip this phase if `origin/integration/v2.0` exists.

1. Follow "Steps for 20-0 Branch setup" in `WORKLIST.md`.
2. If CI does not start for a pull request into the branch, find the cause and fix it on the branch. Note it in the summary.

## Phase 1: plan

1. Start with 20-M. One planner reads #244, #245, #314, #322 and #335 and writes `plans/20-M-merge-order-plan.md`: the merge order, the files where they conflict, and what each rebase must keep. Reorder groups 20-A to 20-D in `WORKLIST.md` to match.
2. Start one planner for each other group whose "Plan" column names a model, also for a group with the status `waiting`. Only 20-I gets no planner yet. Every planner runs on **Fable 5.2, effort `high`**.
3. Run at most three planners at the same time. A planner changes no code.
4. Each planner's brief: the group row and its notes from `WORKLIST.md`, the path of `RULES.md` ("Rules for a planner"), and the plan path to write. A group that has a plan in `docs/plans/` gets a planner that checks that plan against the current code and updates it.
5. Set each group to `plan-go` or `plan-no-go`. A `waiting` group keeps `waiting` and gets a note "plan ready".
6. Do not wait for all plans. Start phase 2 when 20-M and the first group's plan are ready.

## Phase 2: build and merge

1. **Merge `main` forward first** if `origin/main` has commits that `origin/integration/v2.0` does not have (`RULES.md`, merge rule 5). Check this again before each group.
2. Take the first `plan-go` group in the worklist order.
3. Start one builder with the model and effort in the "Build" column. Its brief: the group row, the plan path, and the path of `RULES.md` ("Rules for a builder", "Merge rules" and "Hard stops").
4. The builder does all of it: the code or the rebase, the local gate, the pre-PR gate, the pull request, the wait for CI and the review bots, a reply on every thread, and the fixes. It returns when the pull request is green with no open thread.
5. **One builder at a time.** Each group starts from the branch as the last merge left it, so each rebase happens once.
6. Check the builder's result yourself: the checks on the head commit, the open threads and the labels. Then merge it (`RULES.md`, "Merge rules"). Set the status to `merged`.
7. A `waiting` group can start when its condition is true. Check before each group:
   - 20-G: the 1.11.0 group 11-A is merged to `main` (see `../2026-11-24-v1.11.0/WORKLIST.md` and `git log origin/main`), and `main` is merged forward.
   - 20-H2 and 20-F: 20-G is `merged`.
   - 20-I: every other group is `merged` or `skipped`.
8. When only `waiting` groups are left and no condition is true, go to phase 3. The summary says what each one waits for.

## How helpers run

- Start each helper as a subagent or as a side session. Set its model and effort from `WORKLIST.md`. Say what you set.
- A builder makes its own worktree with `git worktree add`.
- A helper writes its details to a file in `plans/` or `reports/` and returns a few lines.
- Each helper adds one line to `runs.jsonl` in this folder when it ends: group, role (planner or builder), model, effort, skills used, pull request, review findings, fix rounds, outcome.
- A helper that ran as its own session runs the `dt-session-end` skill as its last step. That skill saves memory, records the session stats, removes a merged worktree and archives the session.
- Wait for helpers. Never end a turn while one is running.
- If the usage limit stops a helper, write the state in `WORKLIST.md`, wait for the limit to reset, and continue the same group from its report. Do not skip the group. The 1.11.0 run has priority on the limit.
- If a helper fails twice on the same group, set the group to `blocked`, leave its pull request open, write the cause in the summary, and go to the next group that does not depend on it.
- If your own context passes about 200,000 tokens, write the state to `WORKLIST.md` and start one new orchestrator session with the start command above. Then end.

## Phase 3: close

1. Run the full local gate once on the head of `integration/v2.0`: `bundle exec rake test`, the load check, `bundle exec rake yard:strict` and `bundle exec rake test:daemon`. Write the result in the summary.
2. Write `reports/SUMMARY.md`: one line per group, with the pull request, the merge commit and the CI state. Add "Decisions for David" (every choice the run took), the groups that still wait and for what, and the commits on `main` that are not merged forward.
3. Add one row to "Run log" in `WORKLIST.md`.
4. Update the three status lines at the top of `README.md`.
5. Write `reports/RETRO.md` from `runs.jsonl` and the reports: what worked, what cost the most, and what to change in these files for the next run.
6. Run the `dt-session-end` skill. Then stop. Do not leave a polling loop running.

## After the run (David)

1. Read `reports/SUMMARY.md`, and "Decisions for David" in it.
2. Look at what merged (`git log origin/main..origin/integration/v2.0 --oneline`). Say which decisions you want changed. An agent changes them with a new pull request into the branch.
3. When the 1.11.0 reload group is merged to `main`, paste the start command again. The run then builds the groups that waited.
