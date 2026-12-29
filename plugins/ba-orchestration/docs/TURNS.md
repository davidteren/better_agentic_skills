# Orchestrated runs: what happens in a turn

**This is a case study of one run, not the current rules.** The run was the author's mutineer `2026-11-24-v2.0` run in November 2026. Part 1 shows that run as it happened, with the newer Expectation Fit calls added. The current rules are the templates in `skills/ba-orchestration-prepare/references/templates/` and "Every start, in order" in the run skill.

This file describes the three turn types in that run, and where each step's rule came from. It was first written on 2026-11-25 and updated later. Part 1 gives the flow. Part 2 gives the inner steps, the reasoning and the source of each rule. Part 3 lists what is not yet known.

Some sources below are the private setup of the plugin's author, which this plugin does not ship. The Sources table marks them.

On 30 Nov 2026 the Expectation Fit calls in the planner and builder turns were set in the run rules. That change is tracked in the author's private repository. Those calls are in Part 1 below. The v2.0 run used `/fit-validate-plan` and `/fit-review` without `mode:agent` or `plan:` / `prior:`, and did not run `/fit-plan-assist`.

Later changes, also tracked in the author's private repository:

- A helper now writes a hand-back record, and the orchestrator makes the `runs.jsonl` line.
- Each helper gets a saved brief file.
- A run has a lock and one state file per helper.
- A verify step now follows each pull request.
- The run and status skills work outside the desktop app.
- Each start runs a dependency check.

Part 1 below does not show these steps.

## Current rules in this version

Part 1 and Part 2 stay as the November case study. They are not edited to match later templates. A run follows the files named in the first paragraph. These points are the ones a reader would otherwise take from Part 1:

- **How many planners.** Both orchestrator templates say "Run at most two planners at the same time." Part 1's "up to three" is older: the limit went down to two after a usage limit stopped four planners across two runs on one day.
- **A usage limit.** Both orchestrator templates say: write the state in `WORKLIST.md`, wait for the limit to reset, and continue the same group from its report. Do not skip the group. Treating a complete plan file as `go` after a limit stop is still not a template rule (the Part 2 row, and Part 3 item 6). That rule is tracked in issue #15.
- **Merges.** A run rule switch alone does not let an agent merge. In main-branch mode the orchestrator template never merges into the main branch: the owner merges. In integration-branch mode an agent merges into the integration branch only when the owner allowed agent merges for that run, and, on the head commit, the review gate is done, every check is green, every review thread has a reply, the labels are set, and the group is `verified #N` (or got no planner). No mode merges the integration branch into the main branch. Part 1's squash-merge was into `integration/v2.0`, which that run allowed. Since 0.8.12 an agent merge is a merge commit (`gh pr merge <N> --merge`), never a squash.
- **Fix or defer.** Since 0.8.12 a builder fixes every real finding in the pull request. It defers only an older defect in a file the pull request does not change, a large fix, a limit the plan left open or a parked choice (`RULES.md`, builder rule 10). The Part 2 row "Fix or file" shows the older rule.
- **Who writes `runs.jsonl`.** The helper writes a hand-back record. The orchestrator makes the line. Part 1's parentheticals already say this.
- **The run guard.** Removed in 0.7.0. Hard stops are rules in `RULES.md`, not a hook. The Sources table still names the old hook because that run had it.

Part 3 stays open. Items 1 to 5 and 7 need transcripts, hook lists, harness text or diagrams that this file does not invent. Item 6 stays open until the templates say it.

## Sources, with short names

| Short name | File or thing |
|---|---|
| Global rules | the author's private agent rules in `~/.claude/AGENTS.md` (not published) |
| Repo rules | the project's `AGENTS.md` (mutineer: "PR review gate", "Labels", "Score-model discipline") |
| Run file | the run folder's `ORCHESTRATOR.md` |
| Run rules | the run folder's `RULES.md` ("Rules for a planner", "Rules for a builder", "Merge rules", "Hard stops") |
| Worklist | the run folder's `WORKLIST.md` (groups, models, notes) |
| Start skill | `dt-run-orchestrator`, the author's older private skill (same job as `ba-orchestration-run`) |
| Harness | Claude Code and the desktop app: the `Agent` tool, `SendMessage`, `TaskStop`, task notifications, the system prompt |
| Gate hook | the author's local PreToolUse hook that blocks `gh pr create` and pushes without a gate record for `HEAD` (not part of this plugin) |
| Nudge hook | `augment_first_nudge.sh`, the author's local hook that flags concept-like grep patterns (not part of this plugin) |
| Plugins | compound-engineering (`ce-code-review`), expectation-fit (`fit-plan-assist`, `fit-validate-plan`, `fit-review`), cubic (`cubic-loop`) |
| Repo skill | `.claude/skills/author-self-check/` in the mutineer project |
| Run guard | a PreToolUse hook that plugin versions 0.6.0 and earlier shipped. While a run marker existed, it blocked merges into the main branch (a merge into the integration branch passed when the run allowed it), pushes to the main branch, force-pushes, tags, releases, new labels and the matching `gh api` writes, and edits to the run marker and the project config file. Version 0.7.0 removed it: the hard stops are now rules in `RULES.md`. |

## Part 1: the flow of each turn

### Orchestrator turn (Opus 5.5, `medium`)

- First turn: check that the run file exists, that the session is new and that the model is right. If one check fails, stop with two lines.
- First turn: rename the session to `Orchestrator: <project> <run>` with `set_session_title`. Read the run file, `WORKLIST.md`, `RULES.md` and `DECISIONS.md`.
- If the branch is missing (`git ls-remote`), start the branch-setup builder (`Agent`, model `sonnet`, effort `medium`, `run_in_background`).
- Start planners at the same time, up to three (`Agent`, model `fable`, effort `high`). The merge-order plan goes first.
- Edit `WORKLIST.md` to set each status (`planning`, `building`). End the turn.
- A notification arrives (`task-notification`). Read the helper's report.
  - If the status is failed with "limit": edit `WORKLIST.md` (stopped, reset time). Start nothing on that model. End the turn.
  - If a planner says `go`: set `plan-go`, and add its choices to `DECISIONS.md` ("Taken by the run"). If a plan changes a rule, edit `RULES.md`. If a planner slot is free, start the next planner.
  - If a planner stopped but its plan file holds a verdict: read the file. If it is complete, treat it as `go`.
  - If the merge-order plan and the first group's plan are ready: `git fetch`, then compare `origin/integration/v2.0..origin/main`.
    - If `main` is ahead, start a sync helper first.
    - Else, start one builder (`Agent`, model `opus`, effort `medium`).
  - If a builder hands back with checks pending or threads open: send it back with `SendMessage`.
  - If a builder hands back green with no open thread: verify with `gh pr checks` and a GraphQL `reviewThreads` query. Squash-merge into the branch with `gh pr merge --squash`. Set `merged`.
- When only `waiting` groups are left, or the run is told to end: stop the helpers with `TaskStop`. Write `STATE.md`, `WORKLIST.md` and the `QUEUE.md` rows. Push local-only commits. Run the author's session-end skill (not part of this plugin), which archives the session.

### Planner turn (Fable 5.2, `high`, read-only)

- Read the run rules ("Rules for a planner"), the worklist row and notes, the repo rules, `.expectation-fit/ways-of-working.yaml` and `.expectation-fit/decisions/`.
- Run `gh issue view` and `gh pr view` with all comments. Find code with `codebase-retrieval` (Augment) first, then `grep` for exact matches.
- Reproduce each defect: `git worktree add` (scratch), write a probe or a failing test, run it, then `git worktree remove`.
- Run `/fit-plan-assist` once on the group's work, before writing the plan. Advisory only.
- Write `plans/<group>-plan.md` in the repo plan form: units in commit order, "Decisions for the owner", "Limits left open", and a verdict.
- If `codex` is available: `codex exec` on its strongest model gives a second opinion. Apply its findings, and keep the declined ones as "other option". Else: say it was skipped.
- Run `/fit-validate-plan mode:agent` on the plan path, fix its findings in the plan, and write `reports/<group>-fit-validate-plan.md`. Never use default interactive mode.
- Append a line to `runs.jsonl`. Hand back the path, the verdict, the files and the open questions. (That was the v2.0 rule. Now the planner writes the hand-back record `returns/<group>-planner.json`, and the orchestrator makes the line.)

### Builder turn (Opus 5.5, `medium`)

- `git worktree add` on the PR branch, or on a new `fix/` or `feat/` branch from `origin/integration/v2.0`.
- For an existing PR: `git merge origin/integration/v2.0` (no rebase, no force-push). Resolve conflicts as the plan says.
- One `git commit` per unit, in plan order.
- Local gate: `rake test`, the load check and `rake yard:strict`.
  - If daemon or Rails code changed: also run `rake test:daemon`.
  - If parsing or Minitest code changed: also run the Prism 2 or Minitest 6 runs.
  - If site docs changed: also run the site build, `site_test.js` and Playwright.
  - If any check is red: fix it, and run the gate again.
- Pre-PR gate, once per head: `author-self-check`, then `/ce-code-review`, then `/fit-review mode:agent` with `plan:<path>` set to the group's plan file, then `/cubic-loop` (local, against the branch). Fix the findings. The builder owns every commit: never run `/fit-review` in default interactive mode. Do not run it mid-build, and do not run `/fit-audit` or `/fit-from-pr-learnings` in the run. `dt-ship-pre-pr-gate` writes the gate record.
- `git push` (never force). Update the PR with `gh pr edit`: body, labels, ready for review. Copy the plan to `docs/plans/`. Add the change to the CHANGELOG, and to `STABILITY.md` if a contract changes.
- Wait for CI, cubic and Qodo.
  - If no cubic review starts: post `@cubic-dev-ai incremental review` once.
- For each thread: fix, commit, gate, push. On a `/fit-review` fix round, pass `prior:<path to the last report>`. Then reply inline with `**Claude:**` and the commit SHA. Or decline with a reason, or defer to an issue filed with `gh issue create` and four labels.
- Write `reports/<group>.md` and a `runs.jsonl` line. Run `git worktree remove`. Hand back the PR, the head SHA, the checks and the open questions. (That was the v2.0 rule. Now the builder writes the hand-back record `returns/<group>-builder.json`, and the orchestrator makes the line.)

## Part 2: inner steps, reasoning and source

Rule numbers refer to the `RULES.md` of the v2.0 run. The current template numbers its rules differently. "Global rules", the gate hook and the nudge hook are the author's private setup.

### Orchestrator

| Step | Why | Source |
|---|---|---|
| Check that the session is new and the model is right | An orchestrator runs for hours, so it must start with a small context and the planned model. | Start skill, "Checks before the run" |
| Name the session | So the status skill and the owner can find it. | Start skill, step 1 |
| Never ask; take the planner's recommendation | The owner gives one go-ahead and reads one summary. | Run file, "The no-questions rule"; Global rules, "Orchestrated runs" |
| Helpers as background subagents | Keeps tool output out of the orchestrator's context. The harness wakes it on each finish. | Harness (`Agent` with `run_in_background`); Global rules, "Small main session" |
| Set the model and effort per helper | The strongest model plans; cheaper ones build. | Worklist, "Why each model"; Global rules, "Model and effort" table |
| At most three planners at a time (two since 0.8.10) | Limits load and usage. | Run file, phase 1 step 3 |
| One builder at a time (integration-branch mode) | Each group starts from the branch as the last merge left it, so each conflict is fixed once. | Run file, phase 2 step 5 |
| Merge `main` forward first | Later conflicts stay small. A sync uses a merge commit, never a squash. | Run rules, merge rules 5 and 6 |
| Verify the builder's result myself | A helper's report is a claim, not proof. | Run file, phase 2 step 6; Harness ("a note is that session's report, not proof") |
| Verify each pull request against its plan with a fresh helper | A report is a claim, not proof. | Run file, "Verify step" |
| Squash-merge into the branch only | The owner allowed merges into `integration/v2.0`, never into `main`. | Run rules, merge rules 1 to 4, and "Hard stops"; Run guard |
| Usage limit: note it and wait, do not skip | The group keeps its place. | Run file, "How helpers run" |
| Treat a complete plan file as `go` after a limit stop | The plan held a verdict and a Codex review. Waiting 5 days would block the build. | My own judgment in this run. Not written in a rule yet. |
| Send an unfinished builder back with `SendMessage` | It keeps the builder's context; a new agent would start cold. | Harness (`SendMessage` resumes a subagent) |
| End: `STATE.md`, queue rows, push local commits | The owner asked to end all sessions; a resume needs the true state. | A message from another session acting for the owner; `QUEUE.md` rules 2 and 3 |

### Planner

| Step | Why | Source |
|---|---|---|
| Read the rules, ways-of-working and decisions first | The plan must match the repo's rules and past decisions. | Run rules, planner rule 1; Repo rules, "Shift-left rules" |
| Augment first, then grep | Semantic search finds the flow; grep finds every match. | Global rules, "Code Search"; Nudge hook |
| Reproduce before planning a fix | A plan for a defect nobody saw can fix the wrong thing. | Run rules, planner rule 3; Repo rules, "Repro becomes fixture" |
| Scratch worktree, removed after | Never change the main checkout; remove only what you made. | Run rules, builder rule 1; mutineer memory "Worktree cleanup" |
| One option per choice, with the other option | The run never asks, so the plan must decide. | Run rules, planner rule 6 |
| "Limits left open" with issues | Every known limit is tracked. | Repo rules, "Track every limitation" |
| Codex second opinion | A second model family catches shared blind spots before code exists. | Worklist ("Codex gives the second opinion on each plan…"), copied into each brief by the orchestrator. This is a run rule, not a global one. |
| `/fit-plan-assist` | Advisory principle checklist before the plan is written. | Run rules, planner rule 4; expectation-fit plugin |
| `/fit-validate-plan mode:agent` | Checks the finished plan for surprise, convention, simplicity and UX gaps. | Run rules, planner rule 9; expectation-fit plugin |
| Short hand-back, details in files | Keeps the orchestrator's context small. | Run rules, planner rule 9; Global rules, "Small main session" |

### Builder

| Step | Why | Source |
|---|---|---|
| Own worktree from the branch | Isolation; other sessions share the main checkout. | Run rules, builder rule 1 |
| Merge, not rebase, for an existing PR | No force-push; review threads keep their place. | 20-M plan, Decision 2, which the orchestrator wrote into run rule 7 |
| One commit per issue | A clean history per issue. | Run rules, builder rule 3 |
| Local gate before every push | Never push a red suite. | Repo rules, "Before every commit"; Global rules, "PR workflow" step 4 |
| `LANG=en_US.UTF-8` for tests | Without it, about 80 false encoding errors appear. | mutineer memory, `context_pointers.md` |
| Pre-PR gate: self-check, `ce-code-review`, `fit-review mode:agent` with `plan:` (and `prior:` on fix rounds), `cubic-loop` | Three review lenses on the exact head commit, once per head. Never default interactive mode. | Global rules, "PR workflow" and "Expectation Fit in a run"; Repo rules, "PR review gate"; Run rules, builder rule 5 |
| Gate record before push | The gate hook blocks the push without it. | Gate hook (local); `dt-ship-pre-pr-gate` writes the record |
| PR body: What/Why/How, "Decisions for the owner", labels | The owner reads the choices before `main`; labels are required. | Run rules, builder rule 7; Repo rules, "Labels" |
| Cubic: incremental only | A full review re-meters every line against the paid quota. | Global rules, "Cubic cost rule"; Run rules, builder rule 9 |
| Reply on every thread with `**Claude:**` | `gh` posts as the owner, so each agent must sign its comments. | Global rules, "Agent attribution"; Repo rules, "After the pull request is open" |
| Fix or file | A silent wrong result from new code is fixed now; an older defect gets an issue. | Repo rules, "Fix it in the pull request, or file an issue?"; Run rules, builder rule 10 |
| Do not merge | The orchestrator verifies and merges. | Orchestrator brief for the builder |

## Part 3: what is not yet known (dig deeper later)

1. **Inside each skill.** This file names `ce-code-review`, `fit-plan-assist`, `fit-validate-plan`, `fit-review`, `cubic-loop`, `author-self-check` and `dt-ship-pre-pr-gate`, but not their inner steps. Source to read: each `SKILL.md` and the plugin agents it starts.
2. **What the helpers really did.** Part 1 shows the planner and builder turns as their briefs and reports describe them. Their transcripts (the subagent output files) were not read. One example: the 20-A builder handed back before CI finished, which the brief did not expect.
3. **Codex details.** Which model `codex exec` picked (reports name `gpt-6.2-astra` and `gpt-6.2-sol`), with which settings, and what it cost.
4. **Hooks.** The full list of hooks that fire in a turn (memory guard, nudges, gate, Stop-hook checkpoint), and where each is defined.
5. **Harness rules.** Which steps come from the Claude Code system prompt, not from our files: task lists, wrap-up, session cards, auto-mode checks.
6. **Rules not yet written.** Using a complete plan file after a limit stop, and budgeting Fable planners against the usage limit. The current template waits and continues the same group (see "Current rules in this version"). The complete-plan rule, and a planner budget tighter than three, are not in this version. Both are candidates for `IMPROVEMENTS.md`. Tracked in issue #15.
7. **Diagrams.** A flow diagram for each turn and one for the whole run. Not tracked yet.
