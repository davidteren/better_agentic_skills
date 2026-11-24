# mutineer 2.0: decisions

## Open (David)

No row blocks the run. The run takes the default and writes it under "Taken by the run". David can change any of them later.

| # | Question | Default if David does not answer | Group |
|---|---|---|---|
| 1 | The branch name is `integration/v2.0`. It follows the old `integration/010-v2-deps` pattern. It is not `v2`, because Action users will pin the tag `v2`. Keep this name? | Yes. | 20-0 |
| 2 | Two old branches exist: `integration/010-v2-deps` and `integration/011-rails-deps`. Delete them if phase 0 finds them merged or empty? | No. Report only. | 20-0 |
| 3 | Run the 2.0 run at the same time as the 1.11.0 run, or only after 1.11.0 ships? Both use one usage limit. On 2026-11-22 the limit stopped some review helpers. | At the same time. The 1.11.0 run has priority on the limit. | all |

## Made

| # | Decision | Date |
|---|---|---|
| D1 | All 2.0 work goes to one long-lived branch, cut from `main`. 1.11.0 ships from `main` in the meantime. | 2026-11-24 |
| D2 | An agent may merge a pull request into the 2.0 branch when CI is green and every review thread has a reply. An agent never merges into `main`. | 2026-11-24 |
| D3 | #473: full reload (#389) and macro mutation (#397) are built for 2.0 only. #473 is closed. | 2026-11-24 |
| D4 | Tracking lives in this folder, not in a GitHub issue. Issues #562 and #563 were opened for tracking and closed the same day. | 2026-11-24 |
| D5 | No work starts before David pastes the start command. That is the go-ahead. | 2026-11-24 |
| D9 | The run never stops to ask. It takes the planner's recommendation (Fable 5.2, `high`). Open points go in the pull request body and are raised before the branch goes to `main`. | 2026-11-24 |
| D6 | From the 1.10.0 run: #508 (mutant ids shift) is fixed in 2.0, not in 1.x. | 2026-11-23 |
| D7 | From the 1.10.0 run: `since_paired_tests` stays opt-in in 1.x. #553 makes it the default in 2.0. | 2026-11-23 |
| D8 | From the 1.10.0 run: #507 moved to `v2.0`. | 2026-11-23 |

## Taken by the run

| Group | Choice taken | Other option | Pull request |
|---|---|---|---|
| 20-M | Update each open PR by merging `integration/v2.0` into its branch, no force-push (plan Decision 2) | Rebase and force-push each PR branch | #244, #245, #314, #322, #335 |
| 20-M | Merge order 20-A (#314), 20-B (#322), 20-C (#335), then 20-D (#244, then #245) | 20-D earlier, converting exit codes per PR | all five |
| 20-M | #244/#245: start from the `integration/v2.0` tree and re-apply behaviours as new commits (Decision 3) | Resolve 85 conflict hunks in a plain merge | #244, #245 |
| 20-M | Merge #245 after a by-id parity check of `--jobs 1` vs `--jobs N` (Decision 5) | Hold #245 until the three-app proof in #284 (Codex) | #245 |
| 20-B | No `ran_at_load` mutant gets a verdict in a coverage-guided run; report marks and counts tested survivors (`summary.ran_at_load_tested`), all join the unrun warning; no exit-code change | Give them a fixed verdict (wrong for some: 9 of 10 probed were kills) | #322 |
| 20-B | Fresh-process verdict path filed as `backlog` (plan D7) | Label it `v2.0` | #322 |
| 20-B | #322 updated by its own KTD4 recipe (take the branch tree, re-write in three commits), not the 20-M steps | 20-M four-step merge | #322 |

## Facts (phase 0 fills these in)

| Question | Answer |
|---|---|
| Does CI start for a pull request into `integration/v2.0`? | Partly verified. CI starts on the push to `integration/v2.0` (run in progress at d31f709c). All five retargeted PRs are CONFLICTING with the new base, so GitHub builds no merge ref and no `pull_request` CI starts on them until they are rebased. A clean test PR could not be opened: the global pre-PR-gate hook refuses `gh pr create` without a gate record. The first clean PR (a rebased 20-M/20-A PR) is the real check. ci.yml lists `integration/v2.0` for push and pull_request. |
| Does cubic review a pull request into `integration/v2.0`? | Config allows it: `cubic.yaml` has no base-branch filter. cubic already reviewed #244, #245, #314, #335 (under their old bases). Not yet seen on a PR whose base is `integration/v2.0`. |
| Does Qodo review a pull request into `integration/v2.0`? | Config allows it: `.pr_agent.toml` has no base-branch filter. Qodo commented on #244, #245, #314, #335 earlier. Not yet seen on a PR into the new base. (On 2026-11-22 Qodo skipped reviews for lack of credits.) |
| What do `integration/010-v2-deps` and `integration/011-rails-deps` hold? | Neither is merged into main, neither has a PR. 010 is 2 merge commits ahead of main (437 behind): merges of feat/migrate-command and feat/equivalent-mutant-noise. 011 is 5 ahead (434 behind): 010 plus feat/rails-fork-hygiene and feat/v2-breaking-flip (9a2ad130 flip the 2.0 contract). They are the old stack bases of #244 and #245. Kept, not deleted. |
