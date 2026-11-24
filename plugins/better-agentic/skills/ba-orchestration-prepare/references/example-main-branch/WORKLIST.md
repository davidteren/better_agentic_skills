# mutineer 1.11.0: worklist

This is the one status table for 1.11.0. Every run updates it. Base branch for every group: `main`.

Status values: `todo`, `planning`, `plan-go`, `plan-no-go`, `building`, `pr-open #N`, `merged`, `blocked`, `skipped`.

## Groups, in build order

One group is one branch, one worktree and one pull request. One issue is one commit.

| Order | Group | Issues | Plan file (in `plans/`) | Plan: model and effort | Build: model and effort | Status |
|---|---|---|---|---|---|---|
| 1 | 11-A Reload class bodies | #529, #533, #528, #543 | `11-A-reload-class-bodies-plan.md` (not written) | Fable 5.2, `high` | Opus 5.5, `medium` | planning |
| 2 | 11-C Bad input | #538, #546, #532 | none (build from the issues) | none | Sonnet 5.5, `medium` | building |
| 3 | 11-B Run lock | #556, #416 (unit U3 only if David says yes) | `11-B-run-lock-plan.md` (go). #416 has `docs/plans/2026-11-22-416-fix-run-lock-gaps-plan.md` | Fable 5.2, `high` | Opus 5.5, `medium` | building |
| 4 | 11-D Load-path follow-ups | #535, #537, #548 | `11-D-load-path-followups-plan.md` (go without #548) | Fable 5.2, `high` | Opus 5.5, `medium` | plan-go |
| 5 | 11-E Known limits | #501, #552, #554, #467 | `11-E-known-limits-plan.md` (partial: Fable limit hit 2026-11-24, resets 2026-11-29 18:00 SAST; resume the same planner) | Fable 5.2, `high` | Opus 5.5, `medium` | planning |
| 6 | 11-F Coverage cache | #558, #421 | `11-F-coverage-cache-plan.md` (not written). #421 has units U4 to U6 in the #398 plan on branch `claude/vladimir-issues-planning-21adcb` | Fable 5.2, `high` | Opus 5.5, `medium` | todo |

## Why each model

| Group | Reason |
|---|---|
| 11-A | A wrong fix gives a silent false survivor or a false kill. The plan has real design choices, so it gets the strongest model. The build follows the detailed plan on a cheaper model. |
| 11-C | Three small fixes with a clear cause and a fix in each issue. They need no plan. A middle model builds them from the issue text. |
| 11-B | Lock code. A mistake lets two runs damage each other's databases, and tests rarely show it. Strongest model for the plan. |
| 11-D | New behaviour for `--test-command` (#535) and a cache key change (#548). The choices are small. |
| 11-E | The plan is a triage: build, keep as documented, or move each item. That needs judgement. The builds are small. |
| 11-F | The hardest item. The last plan for #421 said no-go until a one-day measurement. The plan stage does that measurement. |

Every plan runs on Fable 5.2 at `high`, and every build on Opus 5.5 at `medium` or lower (David, 2026-11-24). Standard flow: each group gets the full review gate. The batch-branch experiment is not used here. The run takes the planner's recommendation and does not ask David.

The orchestrator session itself: Opus 5.5, `medium`. It only starts helpers and updates this file.

Review helpers: `/ce-code-review` and `/fit-review` use their own defaults. Codex gives the second opinion on each plan, on its strongest model. David picks the model name if the default is wrong.

## Notes for each group

### 11-A Reload class bodies

- All four issues are false survivors or doubled callbacks under `--strategy reload` and `--daemon`.
- Code area: `lib/mutineer/reload_guards.rb`, `lib/mutineer/concern_blocks.rb`, and the reload text in `lib/mutineer/job_plan.rb`. The plan confirms the list.
- #528 and #543 came from `backlog` on 2026-11-24, because they change the same code.
- Run `bundle exec rake test:daemon`.
- Fix-or-file rule: a case the fix cannot place must error or score `unplaceable`. It must not score `survived`.
- Left in `backlog` on purpose: #527 and #530 (rare shapes, low value now).

### 11-C Bad input

- #538: an invalid byte in a UTF-8 source stops the run in `JobPlan.suppress_map` (`lib/mutineer/job_plan.rb`).
- #546: `apply_cache` takes a hand-edited timing with no shape check. Make it a cache miss.
- #532: a source path that is not UTF-8 cannot be applied from the JSON diff. Item 2 (`working-tree-encoding`) is easy to drop. Drop it if it is not clean, and leave #532 open.

### 11-B Run lock

- #556: `RailsWorkerDb.provision_postgres` (`lib/mutineer/rails_worker_db.rb`) frees the lock for a moment between exclusive and shared.
- #416: units U1 and U2 shipped in 1.10.0 (pull request #555). Unit U3 (the early SQLite lock) is `DECISIONS.md`, decision 1. The default is no: build #556 only and use `Refs #416`.

### 11-D Load-path follow-ups

- #535: `--test-command` ignores `load_path` and drops `RUBYOPT` and `RUBYLIB` with no note (`lib/mutineer/external_backend.rb`).
- #537: show the load-variable note without `--verbose` under `--daemon`.
- #548: the coverage cache key leaves out non-Ruby files in `load_path` folders.
- All three came from `backlog` on 2026-11-24.

### 11-E Known limits

- Each issue is a list of limits left on purpose. The plan decides for each item: build now, keep as documented, or move.
- #467 shares its cause with #507. The last plan for that pair said no-go, and #507 moved to 2.0. The plan checks if #467 moves too. See `DECISIONS.md`, decision 2.
- #552 item 2 depends on #421 (group 11-F). Do not build it here.
- #552 and #554 came from `backlog` on 2026-11-24.

### 11-F Coverage cache

- The planner does the measurement first. The build starts only if the plan then says `go`. Build it last and alone.
- #558 has the bigger gain: a pull request run reuses the coverage map from `main` and captures only the tests the change affects.
- The measurement uses the fixture app and the pinned Fizzy clone (`rake/fizzy_sample.json`). Every partial map must equal the full map.
- If the plan says no-go again, the group moves to 1.12.0 and 1.11.0 ships without it. See `DECISIONS.md`, decision 3.

## Files that more than one group changes

From the issue text. The plans confirm it.

| File | Groups |
|---|---|
| `CHANGELOG.md` | All |
| `lib/mutineer/job_plan.rb` | 11-A, 11-C |
| `lib/mutineer/coverage_map.rb` and `lib/mutineer/coverage_map/` | 11-C (#546), 11-D (#548), 11-F |
| `lib/mutineer/daemon_backend.rb` | 11-B, 11-D |

Safe pairs to build at the same time: 11-A with 11-B. 11-C with 11-B. Build 11-D after 11-C. Build 11-F last and alone.

## Not in 1.11.0

- #527, #530, #531, #549: `backlog`, low value now.
- #489: a discussion, no work item.
- #355: repository settings that only David can apply.
- #474: the Fizzy tracking issue. It closes when #389, #397 and #421 close.

## Run log

| Date | Run | Result |
|---|---|---|
| 2026-11-24 | Setup | Folder written. Labels moved: #528, #543, #548, #532, #535, #537, #552, #554 from `backlog` to `v1.11.0`. |
