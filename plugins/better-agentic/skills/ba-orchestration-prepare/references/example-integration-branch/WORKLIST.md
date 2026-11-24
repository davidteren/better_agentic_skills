# mutineer 2.0: worklist

This is the one status table for 2.0. Every run updates it. Base branch for every group: `integration/v2.0`.

Status values: `todo`, `planning`, `plan-go`, `plan-no-go`, `building`, `pr-open #N`, `merged`, `waiting`, `blocked`, `skipped`.

## Groups, in order

One group is one branch, one worktree and one pull request, unless the row names existing pull requests.

| Order | Group | Items | Plan file | Plan: model and effort | Build: model and effort | Status |
|---|---|---|---|---|---|---|
| 0 | 20-0 Branch setup | CI change, cut the branch, retarget #244, #245, #314, #322, #335 | none (steps below) | none | Sonnet 5.5, `medium` | merged (branch at d31f709c, 5 PRs retargeted; see reports/20-0.md) |
| 1 | 20-M Merge order for the open pull requests | #244, #245, #314, #322, #335 | `plans/20-M-merge-order-plan.md` | Fable 5.2, `high` | none | plan-go (order: 20-A, 20-B, 20-C, 20-D with #244 then #245) |
| 2 | 20-A Baseline completeness | Pull request #314 (+1319, -169, conflicts with `main`), issues #283, #343 | `plan/283-286-baseline-unverified-survivors` branch has the first plan | Fable 5.2, `high` (for #343 only) | Opus 5.5, `medium` | building (plan `plans/20-A-baseline-plan.md`, go; planner stopped by the Fable limit during a last trial suite run) |
| 3 | 20-B `ran_at_load` verdicts | Pull request #322 (draft, +109, -20), issue #286 | `plans/20-B-ran-at-load-plan.md` | Fable 5.2, `high` | Opus 5.5, `medium` | plan-go (after 20-A merges; its KTD4 replaces the 20-M steps for #322) |
| 4 | 20-C Worker databases | Pull request #335 (+2083, -88), issues #332, #337 | `plans/20-C-worker-databases-plan.md` (not written) | Fable 5.2, `high` | Opus 5.5, `medium` | planning (stopped by the Fable limit on 2026-11-24 during its trial merge and the Decision 13 probe; resets 2026-11-29 18:00 SAST; resume the same planner) |
| 5 | 20-D The 2.0 contract flip | Pull requests #244 (+1186, -885) and #245 (+503, -134) | `plans/20-D-contract-flip-plan.md`, from the 2026-10-08 readiness plans (see `README.md`, "Background") | Fable 5.2, `high` (check them against the code) | Opus 5.5, `medium` | planning (stopped by the Fable limit on 2026-11-24, resets 2026-11-29 18:00 SAST; resume the same planner) |
| 6 | 20-E Changed defaults | #553, #406, #508 | `plans/20-E-changed-defaults-plan.md` (not written) | Fable 5.2, `high` | Opus 5.5, `medium` | todo |
| 7 | 20-H1 Macro mutation on `--test-command` | #397, branch `feat/397-class-body-macros` (4 commits, last on 2026-11-10) | `docs/plans/2026-11-10-397-feat-class-body-macro-mutants-plan.md` | Fable 5.2, `high` (check the plan against the branch) | Opus 5.5, `medium` | todo |
| 8 | 20-G Full reload | #389, #479 | `docs/plans/2026-11-10-389-feat-rails-full-reload-strategy-plan.md` (unit U1 is a spike) | Fable 5.2, `high` | Opus 5.5, `medium` | waiting (for 11-A) |
| 9 | 20-H2 Macro mutation on the daemon | #397 | same plan as 20-H1 | Fable 5.2, `high` | Opus 5.5, `medium` | waiting (for 20-G) |
| 10 | 20-F Load-time code under `redefine` | #507 (and #467 if it moves here) | `~/Projects/DT/mutineer/wip/2026-11-22-v1.10.0-round2/plans/group-R-load-time-redefine-plan.md` (verdict: no-go) | Fable 5.2, `high` | Opus 5.5, `medium` | waiting (for 20-G) |
| 11 | 20-I The 2.0 checklist | #284 | the issue is the checklist | Fable 5.2, `high` | Opus 5.5, `medium` | waiting (last) |

Sizes of the open pull requests are from GitHub on 2026-11-24.

## Why each model

| Work | Reason |
|---|---|
| 20-0 | Mechanical steps from a complete list. A middle model is enough. |
| 20-M | One wrong order means every later rebase is harder. It reads five large diffs and finds the conflicts. Strongest model. |
| Rebase and gate of an open pull request (20-A to 20-D) | The design is done. The risk is a bad conflict fix in score or exit-code logic, so the plan and the gates carry the risk, and the build runs at `medium`. |
| 20-B, 20-C, 20-E plans | Each has a real design choice with score or data risk: which mutants get a verdict (#286), the database isolation contract (#337), saved `ignore:` ids (#508). Strongest model. |
| 20-G, 20-H, 20-F | New strategy and new mutant kinds. A mistake gives silent wrong verdicts. Strongest model for each plan and spike. |
| 20-I | Parity across three strategies and three reference apps. It decides if 2.0 is ready. |

Every plan runs on Fable 5.2 at `high`, and every build on Opus 5.5 at `medium` or lower (David, 2026-11-24). Standard flow: each group gets the full review gate. The batch-branch experiment is not used here. The run takes the planner's recommendation and does not ask David.

The orchestrator session itself: Opus 5.5, `medium`.

Use `xhigh` for one case only: the 20-G spike (unit U1 of the #389 plan), if a first try at `high` leaves a spike question open.

Codex gives the second opinion on each plan and on the 20-M merge order, on its strongest model. David picks the model name if the default is wrong.

## Steps for 20-0 Branch setup

1. Look at the old branches `integration/010-v2-deps` and `integration/011-rails-deps`. Write in the report what each holds and if it is merged. Do not delete them.
2. The CI and `AGENTS.md` change is one local commit, `402fb97e`, on branch `ci/integration-v2-branch`. It adds `integration/v2.0` to the `push` and `pull_request` branch lists in `.github/workflows/ci.yml`, and adds the section "The 2.0 integration branch" to `AGENTS.md`.
3. Cut `integration/v2.0` from the latest `origin/main`.
4. If `ci.yml` on `origin/main` does not list `integration/v2.0` yet, cherry-pick `402fb97e` as the first commit on the branch. Run the local gate, then push the branch. CI then runs for pull requests into the branch, because GitHub reads the workflow from the merge of the pull request and its base. Do not wait for a merge to `main`: the same commit also travels to `main` in the CI cost pull request (`~/Projects/orchestration/mutineer/2026-11-24-ci-cost-and-gates/mutineer-ci-brief.md`), and a later sync merges it cleanly.
5. Retarget #244, #245, #314, #322 and #335 to `integration/v2.0` (`gh pr edit <N> --base integration/v2.0`).
6. Open one small test pull request into `integration/v2.0`, or use the first retargeted one. Check that CI starts. Check if cubic and Qodo review it. Write the result in `DECISIONS.md` under "Facts".

## Notes for each group

### 20-M Merge order

- Output: the order to merge #244, #245, #314, #322 and #335, the files where they conflict, and what each rebase must keep.
- All five were last updated between 2026-10-26 and 2026-11-10. `main` has two releases since then (1.9.0, 1.10.0).
- #314 conflicts with `main` today. #335 was stacked on #327, which is merged.
- Earlier work of this kind: `~/Projects/DT/mutineer/wip/pr-integration-plan-2026-10-25/`.

### 20-A Baseline completeness

- #314 makes `--baseline` fail an incomplete run. It changes an exit code, so it is a 2.0 change.
- #343 lists four limits that #314 leaves. Plan them after #314 is merged.

### 20-B `ran_at_load` verdicts

- #322 counts the `ran_at_load` mutants whose covering tests ran and passed. It is a draft.
- #286 asks for more than #322 gives. The plan says what 2.0 needs.

### 20-C Worker databases

- #337 asks for the isolation contract and its proof before more code. Codex wrote it on 2026-10-25. Do #337 first.
- #335 copies every SQLite database per daemon worker. It is the largest open pull request.
- PostgreSQL and MySQL service containers run only in CI. Plan for that.

### 20-D The 2.0 contract flip

- #244 flips the 2.0 contract. #245 runs Minitest `--rails` on the daemon by default.
- Both change defaults for every user. They are the core of 2.0.
- #244's body says not to tag v2.0.0 before its plan merges. No agent tags anything.

### 20-E Changed defaults

- #553: make `since_paired_tests` the default.
- #406: Action globs in `test` and `extra-args` match more than one directory level. This changes the GitHub Action.
- #508: mutant ids shift when an operator starts or stops declining a swap. David decided on 2026-11-23 to fix it in 2.0. It changes saved `ignore:` entries, so the plan needs a migration path.

### 20-H1 and 20-H2 Macro mutation

- #397 is the main gap in the Fizzy report.
- Part 1 needs no reload work: a `--test-command` run gives each mutant a fresh class body.
- The issue says to narrow the two reload guards from pull request #391 before macros are mutated on the daemon. That is part 2.

### 20-G Full reload

- Wait for 1.11.0 group 11-A (#529, #533, #528, #543). It changes the same reload code.
- Vladimir's prototype: 0 errors and the same survivors, at about 0.6 to 0.9 s more per mutant.
- The plan's first unit is a spike that merges no code.

### 20-I The 2.0 checklist

- #284 lists: strategy parity, lazy and eager loading parity, three reference apps (one on PostgreSQL), a release candidate tag, the temp-file sweep, and a decision on included-block methods under reload.
- A release candidate tag is a release step. Only David starts it.

## Run log

| Date | Run | Result |
|---|---|---|
| 2026-11-24 | Setup | Folder written. #473 closed with the decision "2.0 only". The CI change is a local commit, not pushed. |
