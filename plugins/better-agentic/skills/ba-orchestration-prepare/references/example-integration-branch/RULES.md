# mutineer 2.0: rules for every group

Every planner and builder reads this file first. `AGENTS.md` in the repository wins if the two differ.

Base branch: `integration/v2.0`. Version label: `v2.0`. Add `breaking change` when the change is one.

## Rules for a planner

1. **Read first.** `AGENTS.md`, `.expectation-fit/ways-of-working.yaml`, the matching file in `.expectation-fit/decisions/`, each issue in the group with all its comments, and the group's notes in `WORKLIST.md`.
2. **Read the code.** Name each function and file the change reaches: callers, tests, fixtures, docs and the CHANGELOG. Find functions by name, not by line number.
3. **Reproduce each defect** with a failing test or a probe before you plan its fix. If you cannot reproduce it, say so in the plan and write what you found on the issue.
4. **Write the plan** to `plans/<group>-plan.md` in this folder. Use the repository's plan form (see any file in `docs/plans/`). One unit per issue, in commit order.
4a. **Record the model.** The plan's first line after the title is "Planned by: <model>, effort <effort>, <date>".
5. **End the plan with a verdict:** `go`, `go without #N`, or `no-go`, with one sentence of why.
6. **Recommend one option for every choice.** Say why in one sentence, and name the other option. The run takes your recommendation and never asks David. List the choices under "Decisions for David" in the plan.
7. **List "Limits left open".** Each limit names the follow-up issue the builder files.
8. **Validate the plan** with `/fit-validate-plan`. Fix what it finds.
9. **Return only:** the plan path, the verdict, the files the group changes, and the open questions. Put details in the plan.
10. A planner changes no code and opens no pull request.

## Rules for a builder

1. **Worktree.** Create a fresh worktree from the latest `origin/integration/v2.0`. Branch name: `fix/<issue>-<short-name>` or `feat/<issue>-<short-name>`. Never work in the main checkout. Remove only worktrees you created.
2. **Read first.** `AGENTS.md`, `.expectation-fit/ways-of-working.yaml`, the matching file in `.expectation-fit/decisions/`, the issue text, and the plan file. The plan is the scope. Do not add features it does not name.
3. **One commit per issue.** Follow the commit order in the plan. A fix from review goes in a new commit that names the issue.
4. **A group can drop an issue.** If one issue is blocked or too large, ship the others. Say so in the pull request body and in the report.
5. **Local gate before every push** (`AGENTS.md`, "Before every commit"):
   - `bundle exec rake test`
   - `ruby -Ilib -e 'require "mutineer"'`
   - `bundle exec rake yard:strict`
   - `bundle exec rake test:daemon` when the change touches the daemon, reload or Rails code.
   - The Minitest 6 and Prism 2 runs when the change touches those areas.
   - The website checks when the change touches docs that the site builds.
6. **Pre-PR gate on the exact head commit:** the author self-check skill, `/ce-code-review`, `/fit-review`, then `/cubic-loop` in local mode. Fix findings. After a later commit, run the tests in full and review only the new commits, as `AGENTS.md` says.
7. **Open the pull request** against `integration/v2.0`. Open it as a draft (`gh pr create --draft`): a draft starts no cubic review, and no CI job once the CI cost pull request is merged. Mark it ready (`gh pr ready`) when the pre-PR gate in rule 6 passes on the head commit. CI and cubic start then. After that, fix the findings of one review round in one push. For an existing pull request (#244, #245, #314, #322, #335): keep it, merge `integration/v2.0` into its branch (no rebase, no force-push; 20-M Decision 2), and update its body. For #244 and #245 follow the recipe in `plans/20-M-merge-order-plan.md` (Decision 3). Add "Decisions for David" to the body: each choice taken, the other option, and what is uncertain. Body in What, Why, How form. `Closes #N` for each issue fully fixed, `Refs #N` for a partly fixed one. Labels: a type label, `v2.0`, `breaking change` when it is one, and matching priority and risk labels. End the body with the attribution line.
8. **After it is open:** wait for CI, cubic and Qodo on the head commit. Reply on every review thread, and start each reply with `**Claude:**`. Fixed: say what changed and the commit. Declined: say why. Deferred: name the GitHub issue, and file it with all four labels if it does not exist.
9. **Cubic cost rule.** Never ask cubic for a full review or an ultrareview. A push starts an incremental review.
10. **Fix or file.** New code in this pull request that gives a silent wrong result is fixed in this pull request, or taken out. An older defect gets an issue.
11. **Every known limit gets an issue** ("Track every limitation"). Label a new follow-up `v2.0` if 2.0 must not ship without it. Otherwise label it `backlog`.
12. **Score-model discipline.** Excluded statuses stay out of the denominator. A mutant that could not run is counted in the report. The exact-survivor oracle stays green.
13. **CHANGELOG.** Add each change under the unreleased heading, and mark a breaking change as breaking. Do not change `lib/mutineer/version.rb`. Update `STABILITY.md` when a public contract changes.
14. **Plan copy.** Copy the plan file into `docs/plans/` in the pull request, with the repository's file name pattern.
14a. **Record the model.** The report and the pull request body carry the line "Built by: <model>, effort <effort>", and "Planned by: ..." copied from the plan.
15. **Report.** Write details to `reports/<group>.md` in this folder. Return only: the pull request URL, the issues closed, the issues dropped, and the open questions.

## Merge rules for `integration/v2.0`

David allowed these merges on 2026-11-24. They apply to `integration/v2.0` only.

1. An agent may merge a pull request into `integration/v2.0` when all of these are true on the head commit:
   - The pre-PR gate is done.
   - Every GitHub check is green.
   - Every review thread has a reply, and no real finding is open.
   - The pull request has its labels.
2. Wait for the review bots before the merge. If cubic or Qodo does not review pull requests into this branch (see "Facts" in `DECISIONS.md`), the local `cubic review` against `integration/v2.0` is that lens.
3. Use a squash merge for a feature or a fix. The title starts with `feat:`, `fix:` or `feat!:`.
4. Merge one pull request at a time. After each merge, the next group starts from the new `origin/integration/v2.0`.
5. **Merge `main` forward** after each merge to `main`: branch `sync/main-<date>` from `integration/v2.0`, run `git merge origin/main`, fix conflicts, run the local gate, open a pull request into `integration/v2.0`, and merge it with a **merge commit**. Never squash a sync, because a squash loses the link to `main` and every later sync conflicts.
6. If a sync conflict changes score, exit-code or lock logic, give it to a helper on Fable 5.2 at `high`. Keep both behaviours the tests assert. Write the conflict and the fix under "Decisions for David" in the sync pull request.
7. Never merge `integration/v2.0` into `main`. Never open that pull request before David asks.

## Hard stops

- Never merge a pull request into `main`. Never push to `main`.
- Never tag, publish, run a release workflow, or move the `v1` tag. A release candidate tag is a release step: only David starts it.
- Never force-push to `main` or to `integration/v2.0`, and never delete a branch or worktree you did not create.
- Never commit `STATUS.md` or anything under `wip/`. Never copy this folder into a repository.
- Never create a new GitHub label.
- Never add a runtime dependency. Never use `eval`.
- Never stop to ask David. Take the plan's recommendation, build it, and write the choice under "Decisions for David" in the pull request body.
