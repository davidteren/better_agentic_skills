# mutineer 1.11.0: decisions

## Open (David)

No row blocks the run. The run takes the default and writes it under "Taken by the run". David can change any of them before the merge.

| # | Question | Default if David does not answer | Group |
|---|---|---|---|
| 1 | Build unit U3 of #416 (the early SQLite lock) in 1.11.0? On 2026-11-23 the answer was "later, not in 1.10.0". | No. Build #556 only, and keep U3 tracked on #416. | 11-B |
| 2 | #467 shares its cause with #507, which moved to 2.0. Move #467 to 2.0 too, if the plan confirms it cannot be fixed in 1.x? | Yes. Move the label and say why on the issue. | 11-E |
| 3 | If the #421 and #558 measurement says no-go again, ship 1.11.0 without group 11-F and move it to 1.12.0? | Yes. 1.11.0 does not wait for it. | 11-F |

## Made

| # | Decision | Date |
|---|---|---|
| D1 | `main` is the 1.11.0 line. There is no separate 1.11.0 branch. Each group is one pull request against `main`. | 2026-11-24 |
| D2 | Tracking lives in this folder, not in a GitHub issue. Issues #562 and #563 were opened for tracking and closed the same day. | 2026-11-24 |
| D3 | #528, #543, #548, #532, #535, #537, #552 and #554 moved from `backlog` to `v1.11.0`, because each changes the same code as a labelled issue. | 2026-11-24 |
| D4 | No work starts before David pastes the start command. That is the go-ahead. | 2026-11-24 |
| D7 | The run never stops to ask. It takes the planner's recommendation (Fable 5.2, `high`). Open points go in the pull request body and are raised before the merge. | 2026-11-24 |
| D5 | From the 1.10.0 run: #556 (PostgreSQL lock gap) is for the release after 1.10.0. | 2026-11-23 |
| D6 | From the 1.10.0 run: #508 (mutant ids shift) is fixed in 2.0, not in 1.x. | 2026-11-23 |

## Taken by the run

| Group | Choice taken | Other option | Pull request |
|---|---|---|---|
| 11-B | U3 of #416 not built; PR uses `Refs #416` (decision 1 default) | Add U3 as a second commit | pending |
| 11-B | Take the PostgreSQL shared lock before releasing the exclusive lock, same session, inside the `begin` block (plan rows 2, 2a) | A guard key, as MySQL has | pending |
| 11-B | Do not check the result of `pg_advisory_unlock` (row 3) | Raise `could not provision <base>` when not `t` | pending |
| 11-B | New limits L8 to L10 go as a comment on #416 (row 6); `v1.11.0` label stays on #416 (row 8) | New `backlog` issues; move the label now | pending |
| 11-D | #548: keep the coverage cache key unchanged; docs-only commit (`Refs #548`), #548 moves to `backlog` (plan D5) | Hash every file under `load_path` folders (turns the verdict into `go`, touches `Cache#extra_load_dirs_key`) | pending |
| 11-D | A `load_path` entry that `--test-command` cannot use warns and is skipped in 1.11.0; exit 2 planned for 2.0 (plan D2) | Exit 2 now | pending |
| 11-D | Without `--verbose`, the failed-capture line shows the error class and first message line, no "re-run with --verbose" pointer (plan D4) | Keep the pointer | pending |

D3 is easy to undo. To move an issue back: `gh issue edit <N> --add-label backlog --remove-label v1.11.0`.
