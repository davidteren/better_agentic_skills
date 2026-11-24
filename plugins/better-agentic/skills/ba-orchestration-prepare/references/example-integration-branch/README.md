# mutineer 2.0: tracking folder

Folder: `~/Projects/orchestration/mutineer/2026-11-24-v2.0/`
This folder is outside every repository, so any session can write to it, with or without a worktree. Always use the absolute path.

## Status in three lines

- **What this is:** The plan and tracker for the 2.0 work. All of it goes to one long-lived branch, `integration/v2.0`.
- **Where it stands:** 13 issues and 5 open pull requests are in 12 groups. The branch does not exist yet.
- **What David does next:** Paste the start command from `ORCHESTRATOR.md` into a new session. That is the go-ahead.

## Files in this folder

| File | Use |
|---|---|
| `WORKLIST.md` | The one status table. Groups, issues, models, plan state, pull requests. Runs update it. |
| `ORCHESTRATOR.md` | How the run works, and the one start command to paste. |
| `RULES.md` | The rules for every group, the merge rules for the branch, and the hard stops. |
| `DECISIONS.md` | Decisions David made, open ones with their defaults, and choices the run took. |
| `plans/` | One plan per group. The planning stage writes them. |
| `reports/` | One report per group, and `SUMMARY.md` after each run. |

## How the branch works

1. `integration/v2.0` is cut from `main`.
2. Every 2.0 pull request targets `integration/v2.0`, never `main`.
3. An agent may merge a pull request into `integration/v2.0` when CI is green on the head commit and every review thread has a reply (David, 2026-11-24). An agent never merges into `main`.
4. After each merge to `main`, an agent merges `main` into `integration/v2.0` with a merge commit.
5. `integration/v2.0` goes to `main` in one pull request, after the checklist in #284 is complete. David merges it.
6. Nothing is released from `integration/v2.0`.

## Scope at a glance

| Group | Items | Can start |
|---|---|---|
| 20-0 Branch setup | The CI change, the branch, 5 retargets | First |
| 20-M Merge order | A plan for the order of the 5 open pull requests | Now, first plan |
| 20-A Baseline completeness | Pull request #314, issues #283, #343 | Now |
| 20-B `ran_at_load` verdicts | Pull request #322, issue #286 | Now |
| 20-C Worker databases | Pull request #335, issues #332, #337 | Now |
| 20-D The 2.0 contract flip | Pull requests #244, #245 | Now |
| 20-E Changed defaults | #553, #406, #508 | Now |
| 20-H Macro mutation, part 1 (`--test-command`) | #397, branch `feat/397-class-body-macros` | Now |
| 20-G Full reload | #389, #479 | After 1.11.0 group 11-A is merged to `main` and merged forward |
| 20-H Macro mutation, part 2 (daemon) | #397 | After 20-G |
| 20-F Load-time code under `redefine` | #507 | After 20-G (full reload may fix it) |
| 20-I The 2.0 checklist | #284 | Last |

## Order of events

1. David pastes the start command. The run asks no questions.
2. The run makes the branch (group 20-0, about 30 minutes).
3. The run plans every group on Fable 5.2 at `high`. One plan gives the merge order for the 5 open pull requests.
4. The run builds one group at a time: rebase or build, gate, pull request, bot replies, then the merge into `integration/v2.0`.
5. The run stops when only the groups that wait for 1.11.0 are left. It writes `reports/SUMMARY.md` with "Decisions for David".
6. 1.11.0 ships from `main` in the meantime (see `../2026-11-24-v1.11.0/`). After its reload group is merged, David pastes the start command again and the run builds the rest.
7. David looks at `integration/v2.0` and decides if 2.0 is ready. #284 is the gate.

## Background

- Vladimir Dementyev's Fizzy report led to #389 and #397. #474 tracks that report.
- #473 is decided: #389 and #397 are built for 2.0 only.
- The eleven 2.0 readiness plans from 2026-10-08 are untracked files in `~/Projects/DT/mutineer/docs/plans/` (`2026-10-08-000-production-readiness-2-0-index.md` is the index). #284 has copies in its comments. Source: `~/Projects/DT/mutineer/wip/Mutineer Production-Readiness PRD.md`. These plans are 7 weeks old, written for v1.6.0. Check each one against current `main` before use.
