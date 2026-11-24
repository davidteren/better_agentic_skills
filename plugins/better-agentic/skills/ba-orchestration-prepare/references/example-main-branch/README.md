# mutineer 1.11.0: tracking folder

Folder: `~/Projects/orchestration/mutineer/2026-11-24-v1.11.0/`
This folder is outside every repository, so any session can write to it, with or without a worktree. Always use the absolute path.

## Status in three lines

- **What this is:** The plan and tracker for the 1.11.0 release. It ships from `main`.
- **Where it stands:** 18 issues are in 6 groups. No plan is written and no code is built.
- **What David does next:** Paste the start command from `ORCHESTRATOR.md` into a new session. That is the go-ahead.

## Files in this folder

| File | Use |
|---|---|
| `WORKLIST.md` | The one status table. Groups, issues, models, plan state, pull requests. Runs update it. |
| `ORCHESTRATOR.md` | How the run works, and the one start command to paste. |
| `RULES.md` | The rules for every group, and the hard stops. Each builder reads it. |
| `DECISIONS.md` | Decisions David made, open ones with their defaults, and choices the run took. |
| `plans/` | One plan per group. The planning stage writes them. |
| `reports/` | One report per group, and `SUMMARY.md` after each run. |

## Scope at a glance

| Group | Issues | Value | Size |
|---|---|---|---|
| 11-A Reload class bodies | #529, #533, #528, #543 | Stops silent false survivors under `--daemon` | Medium |
| 11-B Run lock | #556, #416 | Stops two runs from sharing worker databases | Small to medium |
| 11-C Bad input | #538, #546, #532 | A bad byte or a bad cache file no longer stops a run | Small |
| 11-D Load-path follow-ups | #535, #537, #548 | Completes the `load_path` work from 1.10.0 | Small to medium |
| 11-E Known limits | #501, #552, #554, #467 | Closes or shrinks four "limits left" issues | Unknown until planned |
| 11-F Coverage cache | #558, #421 | Large CI time saving (capture is about 98% of a 10 to 15 minute job in #558) | Large, starts with a measurement |

The sizes are estimates from the issue text. The plans replace them.

## Order of events

1. David pastes the start command. The run asks no questions.
2. The run plans each group on Fable 5.2 at `high`, then builds each group and opens its pull request. It answers the review bots and fixes what they find.
3. The run writes `reports/SUMMARY.md` with "Decisions for David": every choice it took.
4. David reviews and merges the pull requests. He raises anything he wants changed before the merge.
5. After each merge to `main`, an agent merges `main` into `integration/v2.0` (see `../2026-11-24-v2.0/`).
6. `bundle exec rake fizzy:sample` on a clean `main`. David says yes to the release. Only then does an agent do steps 1 to 4 of the release procedure in `AGENTS.md`.

## Links to the 2.0 track

- Group 11-A changes the reload code. The 2.0 groups 20-G (#389, full reload) and 20-H part 2 (#397 on the daemon) start only after 11-A is merged to `main` and merged forward.
- #507 moved to 2.0 on 2026-11-23. #467 shares its cause. See group 11-E.
