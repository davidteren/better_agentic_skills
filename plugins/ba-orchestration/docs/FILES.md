# Orchestrated runs: the files in detail

This file describes each file in a run folder and in the orchestration root: what it holds, who writes it, and when.
It was first written from one real run in November 2026, with plugin version 0.5.1. Later versions update the parts that they change. For the overview see [README.md](README.md). For the steps in each turn see [TURNS.md](TURNS.md).

In this file, "you" is the person who owns the run: you prepare it, start it and merge its pull requests.

Some names are fixed text that the scripts and skills look for: the heading "Decisions for the owner" and the queue status `needs owner`. These words name no person: to put a name into the text of a run, set `owner_name` in a config file.

The setting `owner_name` (default: the owner) is valid in the user config file and in the project config file, and the project file wins. The prepare skill writes it into the text of `README.md`, `RULES.md`, `DECISIONS.md` and `ORCHESTRATOR.md` of a run. A change applies to the next run you prepare. No script reads the name in a run.

## Where the files live

| Path | What |
|---|---|
| `<orchestration folder>/QUEUE.md` | The one list of every run and brief, on this computer. |
| `<orchestration folder>/README.md` | The layout of the orchestration folder. |
| `<orchestration folder>/PLAN-CLAIM` | The planning claim: the one run that may start planners now. Written by `runstate.py plan-claim`. It exists while a run holds the claim. A file that cannot be read holds for no run, and the next `plan-claim` replaces it. |
| `<orchestration folder>/PLAN-CHECKS.md` | The plans that a fallback model wrote, for all runs, until you check or dismiss them. It exists after the first such plan. |
| `<orchestration folder>/PLAN-CLAIM.mutex` | An empty file for the operating system lock on `PLAN-CLAIM`. It stays. |
| `<orchestration folder>/<project>/<YYYY-MM-DD>-<run-name>/` | One run folder. A second run with the same name on the same day gets `-2` at the end, then `-3`. |
| `<orchestration folder>/<project>/gates/` | The gate records of the head commits that were reviewed outside a run, one `<commit>.json` for each. Written by `gate_record.py write`. |
| `~/.config/ba-orchestration/config.yml` | The user config file (`$XDG_CONFIG_HOME/ba-orchestration/config.yml` when `XDG_CONFIG_HOME` is an absolute path). It names the orchestration folder, and it can hold `handoff`, `owner_name` and a model for each role (`model_planner`, `model_builder`, `model_verifier`, `model_orchestrator` and `model_gate`). Written by the setup skill. |
| `<main checkout>/.ba-orchestration.yml` | The project config file, in `.gitignore`. It must be a plain file that git does not track: the scripts refuse a tracked file or a symbolic link. Its own orchestration folder, `handoff`, `owner_name`, a model for each role (`model_planner`, `model_builder`, `model_verifier`, `model_orchestrator` and `model_gate`), `review_lenses`, `routine_lenses`, `routine_verify`, the stage skills (`stage_plan`, `stage_build`, `stage_verify`, `stage_open_pr`), the run rule switches, which relax hard stops in the next run's `RULES.md`, and `plan_dir`, the folder in the repository for a copy of each plan. Written by the setup skill. |
| A copy in a record repository | Optional. A copy you make yourself, never in the project's own repository. This plugin makes no copy. |

The orchestration folder is the path that `scripts/ba_config.py folder` prints: the project file's `orchestration_folder`, else the user file's, else `~/Projects/orchestration` (the default).

## Who writes what

| File | Written by | Read by |
|---|---|---|
| `README.md` | The prepare skill. The orchestrator updates its three status lines at the end. | You |
| `ORCHESTRATOR.md` | The prepare skill. Nobody edits it during a run. | The orchestrator |
| `WORKLIST.md` | The prepare skill; then only the orchestrator. | The orchestrator, the status skill. Helpers read their row, but keep their state in `state/`. |
| `RULES.md` | The prepare skill. The orchestrator may change a rule when a plan decision needs it, and records that in `DECISIONS.md`. | Every planner, builder and verifier |
| `DECISIONS.md` | The prepare skill (open and made decisions, skipped review lenses); the orchestrator ("Taken by the run"); a helper ("Facts", when needed). | You, before the branch goes to the main branch |
| `STATE.md` | The orchestrator: one line at each state moment, and a stop block before it stops. `runstate.py` adds a line when a lock or the planning claim is taken over, and when an unreadable claim is replaced. | The next orchestrator session |
| `HANDOFF.md` | The orchestrator: the whole file again at each state moment and before each stop, unless the setting `handoff` is `false`. | You, or the person who takes over the run. The start command does not read it. |
| `LOCK` | `runstate.py`, for the orchestrator. | A second start, the status skill |
| `LOCK.mutex` | `runstate.py`. It is empty. | The operating system lock |
| `PLAN-CLAIM` (root) | `runstate.py`, for the orchestrator that plans. | The orchestrator of every run, the status skill |
| `PLAN-CHECKS.md` (root) | The orchestrator, one row for each run folder and group whose plan a fallback model wrote: a new plan replaces the row. You, or the session that checks the plan, set the state. | You, the orchestrator of every run, the status skill |
| `PLAN-CLAIM.mutex` (root) | `runstate.py`. It is empty. | The operating system lock |
| `LIMIT` | `runstate.py limit`, for the orchestrator. | The orchestrator, the status skill |
| `state/<group>-<role>.json` | `runstate.py`, for that helper only. | The orchestrator, the status skill |
| `resources/<id>.json` | `resources.py start`, for the process that it started. | `resources.py status` and `close`, the orchestrator |
| `briefs/<group>-<role>.md` | The prepare skill. The orchestrator adds late facts before it sends it. | That helper |
| `plans/<group>-plan.md` | One planner per group. | The builder and the verifier of that group |
| `plans/<group>-plan-pointer.md` | The builder of that group, after the first push, when the project sets `plan_dir`. | You. No tool reads it. |
| `reports/<group>.md` | The builder (or planner) of that group. | The orchestrator, the verifier, you |
| `reports/<group>-verify.md` | The verifier of that group. | The orchestrator, you |
| `reports/SUMMARY.md`, `reports/RETRO.md` | The orchestrator, in the last phase. A helper may draft the text, but it does not write the files. | You, the next run |
| `runs.jsonl` | The orchestrator, one line per helper hand-back, made by `handback.py` from the helper's record. `transcript_cost.py record-orchestrator` adds the line of the orchestrator session. | The retro, the cost report |
| `runs.jsonl.lock` | `handback.py` and `transcript_cost.py`. It is empty. | The operating system lock |
| `github-writes.jsonl` | Each helper and the orchestrator, one line for each GitHub write, with `github_writes.py log`. | The retro |
| `returns/<group>-<role>.json` | That helper, when it ends. | The orchestrator |
| `gates/<commit>.json` | `gate_record.py write`, which the gate skill calls in the orchestrator session and in the builder. | `gate_record.py check`, before a pull request opens, and again when the builder returns with it open |
| `run-config.yml` | `ba_config.py write-run`, which the prepare skill calls. It holds the review lenses, the lenses and the verifier setting of a routine group (`routine_lenses`, `routine_verify`) and the stage skills of this run. When `RULES.md` has the section "Stage skills and review lenses", the run needs this file. An older run without that section and file uses the default lenses and no stage skill. A file with no `review_lenses` line is not valid. | `handback.py`, `gate_record.py`, `check_deps.py --run`, `run_snapshot.py`, the orchestrator and the gate skill |
| `learn/` | `learn.py` (the saved pull requests, the items, the groups, the log of posts) and the learn skill (the themes, the proposals, the drafts). | You, the summary, the learn step of a later run |
| `land/` | `land.py plan` (the merge order of the pull requests, when the land skill starts) and `land.py status` (when it first saw a head commit, and the commits of each `ready:` line) | The land skill, `land.py status` and `land.py verify` |
| `tools/` | The run skill, at each start. | Every helper |
| `QUEUE.md` (root) | Any session that prepares, starts or ends a run. | You, the status skill |

## `README.md` (run folder)

- Starts with "Status in three lines": what this is, where it stands, what you do next.
- Then the files, how the branch works, the scope at a glance, the order of events and the background.
- It is for you. Agents read `WORKLIST.md` for the state.

## `ORCHESTRATOR.md`

The program of the run. Its sections:

- **Goal:** what the run produces, and what it never does (merge to the main branch, tag, release).
- **Start command:** the folder to start in, the model and effort of the orchestrator session (the model comes from `model_orchestrator` when that key is set), and the text to paste. The same command resumes a run. It also gives the one line for a terminal: `claude --model <gate model alias> --effort <gate effort> "/ba-orchestration-run ..."`. That line starts on the gate model, because a terminal session cannot switch models for the review gate.
- **The no-questions rule:** take the planner's recommendation and write each choice down.
- **Phases:** 0 setup (for example, cut an integration branch), 1 plan, 2 build (and, in integration-branch mode, merge), 3 close.
- **Briefs:** each helper's brief is a saved file in `briefs/`. Save it before you send it.
- **How helpers run:** as a subagent or as a side session, and the limits below. It also says what to do on a usage limit or after two failures. And it says when to start a new orchestrator session (at about 200,000 tokens).
  - At most two planners at the same time, and never while another run plans. Before each planner start or resume the orchestrator takes the planning claim (`runstate.py plan-claim`).
  - A usage-limit stop: `runstate.py limit` writes the state, a finished plan stands, and the run ends its turn until the reset.
  - In main-branch mode, at most two builders at the same time, and only for a safe pair: two groups that share no file.
  - In integration-branch mode, one builder at a time.
  - Every running builder counts, also one on a fix round and one that was resumed.
  - A plan whose check says "Revise first" is checked again after the revision. A group is built only when it is `plan-go` and its last check does not say "Revise first". If the report still says so, or is still missing, after two re-checks from the orchestrator, the group gets `plan-no-go`.
- **When a helper hands back:** read the record, and run any review the builder left for the orchestrator. Record the line with `handback.py record` (or `record-missing`). Only then change `WORKLIST.md`. Then check the budget with `runs_cost.py`.
- **Verify step:** before a group counts as done, a verifier with a fresh context checks its pull request against the plan. At most two verifier runs and one fix round for a group.
- **After the run:** what you read and decide.

## `WORKLIST.md`

The one status table. If it is not in this file, the run does not know it.

### The groups table

| Column | Meaning |
|---|---|
| Order | Build order. The merge-order plan may change it. |
| Group | An id plus a title, for example `20-A Baseline completeness`. Use this id everywhere: plans, reports, pull requests, chat. |
| Items | The issues and pull requests in the group. |
| Plan file | The plan path, or "none" when the issue already states the fix. |
| Plan: model and effort | For example `Fable 5.2, high`, or the alias from the config, for example `opus, high`. |
| Build: model and effort | For example `Opus 5.5, medium`, or the alias from the config, for example `opus, medium`. |
| Plan fallback | The model that plans the group at `high` when the usage limit stops the model of the "Plan" cell. `wait`: the group waits for the reset. `-`: the group has no planner. |
| Status | One of the values below, plus a short note and a time. |

Status values:

| Status | Meaning | Next |
|---|---|---|
| `todo` | Nothing started. | Start a planner. |
| `planning` | A planner works on it. | Wait for the plan. |
| `plan-go` | The plan's verdict is go. | Start a builder when its turn comes. |
| `plan-no-go` | The plan says do not build. | Report it in the summary. |
| `parked` | The plan holds a choice that cannot be undone, and that choice blocks the build. The question is in "Parked" in `DECISIONS.md`. | The owner answers; a new start sets `plan-go` or `skipped`. |
| `building` | A builder works on it. | Wait for the builder. |
| `pr-open #N` | The pull request is open and not merged. | The verify step. Then the merge. With "final, not verified" in the row: you read the pull request, then merge it or have it verified again. With "not verified: model <model> refused" in the row: change the model that the row note names, then start the run again. |
| `verified #N` | A verifier checked the pull request against the plan: the diff holds every unit, and no hard stop is broken. It did not run the tests. | The merge: by you, or by the orchestrator on an integration branch. |
| `needs-fix #N` | The verifier found a unit that is not done, a file outside the plan with no reason, or a broken hard stop. | The builder fixes it once, then a second verify. With "final" in the row: you read the verify report, then merge it as it is or have it fixed. |
| `merged` | Merged into the run's base branch. | Nothing. |
| `waiting` | It waits for a condition (named in the row). | Check the condition before each group. |
| `blocked` | A helper failed twice. Or a helper start refused its model. | You read the cause in the summary. To continue the group, fix the cause and set it back to `building`, or to `todo` when it has no plan. For a refused model, the note in the row names the status to set. |
| `blocked: review-loop` | Round 3 ended with a thread still open, or two rounds in a row closed none of the open threads. | You read the open threads in the summary. Answer them, or set the group back to `building` for one more round. |
| `skipped` | Left out on purpose. | Nothing. |

### Other sections

- **Verifier model and effort:** one line below the table. It names the model and effort of each verifier, for example `sonnet, medium`, from `model_verifier` when that key is set. A group whose notes say "verify on the strongest model" is the exception.
- **Gate model and effort:** one line below the verifier line. It names the model and effort of the two judging reviews, from `model_gate`: `opus, high` when that key is not set. An older run folder has no such line: the run skill then takes `model_gate` at `high` ("The gate model" in that skill).
- **Review:** the first line of each group's notes. `routine` or `full`, with the reason. "Routine and full groups" in `RULES.md` has the rule.
- **Why each model:** one line per group on why it gets that model. Run-wide rules also go here, for example "Codex gives the second opinion on each plan".
- **Steps for the setup group:** a numbered list a middle model can follow.
- **Budget:** a cap in context tokens for one planner (200,000), one builder (250,000), one verifier (95,000) and the whole run. The default for the whole run is (planners x 200,000 + builders x 250,000) x 1.5. The table also says what the orchestrator does when a cap is passed. The cap of one verifier is the same for a group with more than one pull request, until a run measures such a group. A row "The reviews of one group" (250,000) measures the reviewer agents of the top-level reviews: it is a measure, not a stop.
- **Notes for each group:** facts a planner needs that are not in the issues.
- **Files that more than one group changes**, and the safe pairs that may build at the same time.
- **Readiness of each item:** one row for each item of the goal: a mark for each of six points, the verdict (`ready`, `ready with defaults` or `not ready`), the defaults in `DECISIONS.md` and the missing facts. Prepare writes it, and `readiness.py check` reads it. A run folder made before this version has no such section.
- **Not in this run:** the items left out, and why.
- **Run log:** one row per session of the run: the date, the result.

## `RULES.md`

The contract for every helper. The repository's `AGENTS.md` wins if the two differ.

The `RULES.md` template numbers its rules in its own way. Skills and agents cite those numbers, so this summary uses bullets.

**Rules for a planner:**

- Read first, and reproduce each defect.
- Check the group again for readiness gaps. Take a default for each gap and record it. Leave out an item whose goal or link is missing.
- Run `/fit-plan-assist` once before writing the plan.
- Write the plan in the repository's form. Recommend one option per choice, and list the limits left open.
- Validate with `/fit-validate-plan mode:agent` (after a second opinion if the run uses one). After "Revise first", fix the plan and run it once more. If it still says so, return: the orchestrator decides, and its re-checks have their own limit of two.
- End with a "## Verdict" section (`go`, `go without #N`, `no-go`).
- Write the hand-back record. Change no code.

**Rules for a builder:**

- Work in your own worktree. Make one commit per issue. Run the local gate before every push.
- Run the review gate once per head with `/ba-orchestration-gate`. Builder rule 5 in `RULES.md` gives each call in full: the judging call, the builder call, the later-commit call and the own-session call. That skill holds the lenses and their order, and it writes the gate record (see `gates/`). Never use default interactive mode. The judging reviews (by default `/ce-code-review` and `/fit-review`) run on the gate model and effort of `WORKLIST.md`. A builder that runs as a subagent runs the project's author self-check, if there is one, fixes what it finds, pushes the branch and returns. It does not open the pull request. The orchestrator runs the judging reviews and sends the builder the path of the gate report. The builder applies the findings and runs `/cubic-loop`, when it is a lens of the run, in its own worktree. Then the orchestrator opens the pull request. It runs the judging reviews a second time when no review looked at the pushed head, or once for each group when the fixes are large. A review that `DECISIONS.md` waives does not run again. These are the default lenses. For a run with its own lenses, "Stage skills and review lenses" in `RULES.md` says which lens takes the place of which.
- Write the pull request body: What/Why/How, "Decisions for the owner", and the "Planned by" and "Built by" lines.
- Wait for CI and the bots. Reply on every thread with the agent name in bold. On a thread that this account opened, `land.py` accepts only `**Claude:**` or `**Codex:**`, with the colon. Before a reply that names a commit, run `github_writes.py check-commit` before you post it. The reply names the commit only when the check exits 0. Log each GitHub write with `github_writes.py log`. Fix a finding in the pull request by default. Defer only an older defect in a file the pull request does not change, a large fix (more than about 50 code lines), a limit the plan left open or a parked choice. Each of the first three gets a tracking item that names the pull request and the commit. A parked choice goes in `parked_choices`.
- Write a report, the triage file at the end of review round 1, and the hand-back record.
- Do at most 3 fix rounds after the pull request opens. Stop when two rounds in a row make no progress.
- No mid-build `/fit-review`, no per-group `/fit-audit`, and no `/fit-from-pr-learnings` in the run.

**Rules for a verifier:**

- With a fresh context, read only the verifier's part of `RULES.md` (one command in the brief prints it), the plan's "Units and files" table and unit sections, the diff and the output of the file check. If a unit points to another section, read that section too. If the plan has no such table, or a unit has no heading, read the whole plan. Search the builder's report only for a file outside the plan, and for the path of the plan copy when the verifier brief names one.
- Run the file check `plan_coverage.py`.
- Give each plan unit `done`, `partly` or `not done`, with a quoted line of the diff.
- List the files outside the plan and the broken hard stops. Change nothing.
- Write the report and the hand-back record.
- For a group with more than one pull request: a diff, a head commit or a label list that the verifier cannot get, or an empty diff file, makes the result `unknown` for the whole group, each unit gets one status for the whole group, and `verified` needs `prs` to name each pull request with its head commit.

**Merge rules** (integration-branch mode only, and only when you allowed agent merges for this run): merge one pull request at a time, with a merge commit and never a squash, so each item keeps its commit. Merge only when the review gate, the checks, a reply on each thread and the labels are done, and the group is `verified #N`, got no planner, or is a routine group that gets no verifier. Merge the main branch forward with a merge commit, never a squash. Never merge the integration branch into the main branch.

**Local services:** one line for each service that CI runs: the version CI uses, the version of the server that the local gate connects to, and, when the two differ or the local version is not known, the command, the port, the setting that points the local gate at that port and the stop command of a matching local server. The prepare skill fills it and installs nothing. Each local gate of the run uses that server. With no matching server, or when it does not start, the gate runs against the local version, without that setting. A builder starts it only with that command. It uses a server that already answers on the port only when that server has the version CI uses. It writes each server that it started in its report, and a "Local gate version" line when the gate ran against another version.

**Project review rules and reviewer:** the review rule files of the project and its hosted reviewer. The builder and the orchestrator read the rule files before a local review. The builder starts a hosted reviewer only when it is marked "free", after the pull request is open, and it writes the result or "no answer" in its report. A run never starts a paid bot. A reviewer that runs in the repository is one of the review steps of builder rule 5. The prepare skill fills the section.

**Hard stops:** a run never merges into or pushes to the main branch. It never tags, releases, force-pushes or creates a label. It never commits the run folder (the one exception is the plan copy, when the project sets `plan_dir`), and it never stops to ask. The full list is in [the plugin README](../README.md#hard-stops).

## `DECISIONS.md`

| Section | Holds |
|---|---|
| Open (owner) | Questions with a default. The run takes the default and never waits. |
| Parked (the run waits for the owner) | Choices that cannot be undone. The run does not take this default. "Blocks the build" says `yes` when the group waits for the answer, and `no` when the group gets its pull request without that choice. An empty cell in a planner's row counts as `yes`. The answer is `default`, `skip` or the owner's own words. |
| Made | Decisions you made before the run, with dates. |
| Taken by the run | Each choice the run took: the group, the choice, the other option, the pull request, and the outcome. |
| (column) Outcome | `kept`, `changed` or `not read`: what the owner did with the choice. The retro copies the count. |
| Skipped review lenses | Added by the prepare skill or by you. One line per missing dependency you accept: the item, the reviews it gives, the reason. The run reads it. |
| (a line) Dependency check did not run: <reason> | Added by the prepare skill or by you. It lets the run start when `check_deps.py` could not run. |
| Facts | Not in the template. A helper adds it when needed, for example "does CI run on pull requests into this branch". |

Read "Taken by the run" before the work goes to the main branch. A change you want becomes a new pull request.

## `STATE.md`

`STATE.md` is a log: the orchestrator adds one line at each state moment, and a full stop block before it stops for any reason.

The stop block holds:

- What was running and what it waited for.
- Each open pull request: branch, head commit, checks, unresolved threads.
- Commits pushed at the end, and whether their gate ran.
- Each worktree the run made, and if it has uncommitted work.
- Usage-limit facts: the model, the exact message, the reset time.
- What a resume must do first.

The next orchestrator reads `runstate.py status` first, then the last stop block, then `WORKLIST.md`.

## `HANDOFF.md`

`HANDOFF.md` lets a new session finish the run from the run folder alone, also a session on another account that cannot read the old chat.

- The orchestrator writes it one time at each start, and again in full at each state moment and before each stop. The last one says "complete" only when a new start of the run has nothing to do. A run with a parked, waiting or blocked group, a row in "Parked" with no answer or with an answer that is not used yet, or a refused merge, says "stopped". "What needs the owner" then says what must happen before the next start. A run whose only open groups are "final" says "complete", because a new start does nothing for them; "What needs the owner" names them. It writes it after `WORKLIST.md` and the stop block, and before it releases the lock.
- The form is `tools/HANDOFF.md`. First the three handoff lines: what this is, what we finished, what you do next. Then the state and the pull request of each group, the steps left with their exact commands, what needs you, the hard stops, and how to take over the run. The last line is the start prompt with the full path of the run folder.
- `WORKLIST.md` and `STATE.md` are the source. If they say something else, they are right and `HANDOFF.md` is old.
- The setting `handoff` (default `true`) turns it off. It is valid in the user config file and in the project config file, and the project file wins. The run skill reads it at each start with `ba_config.py show`. With `false`, the orchestrator writes no `HANDOFF.md`, and it marks a file that an earlier session left as not current. If the read fails, it writes the file.
- No script writes this file, and no script checks its content. It is a rule that the orchestrator follows. `runstate.py status` prints one `handoff:` line: the age of the file, or `none`, `empty` or `unreadable` when nobody can use it. It adds `-> old` when `STATE.md` changed after the file. The file times decide, so a copy that does not keep them can show a wrong mark. With `handoff: false` it prints no such line. It finds the project of the run in "Start command" of `ORCHESTRATOR.md`. The file check `plan_coverage.py` only reports one that a pull request holds.
- After a usage limit, the file `LIMIT` names the model and the reset time, not the account. So a session on another account also waits for that time before it starts a helper on the limited model.

## `LOCK` and `state/`

- `LOCK` names the orchestrator session that holds the run: `session`, `started_at`, `heartbeat_at` (UTC times). `runstate.py acquire` writes it; `release` removes it.
- Each of `acquire`, `heartbeat` and `release` holds an operating system file lock on `LOCK.mutex` while it reads and changes `LOCK`. So a stale session cannot undo a takeover. `resources.py close --session` holds it for each signal, from the check of the lock and the proof to the signal (normally about 50 ms). `LOCK.mutex` stays in the run folder; it holds no data.
- A sign of life is the lock's heartbeat or any helper state write. The lock is fresh when the newest sign of life is at most 120 minutes old, else stale.
- Why 120 minutes: the orchestrator is idle while a builder works, and one builder ran close to 2 hours. A shorter limit would call a healthy run dead.
- A second start refuses a fresh lock, and says who holds it and when it goes stale. It takes over a stale lock and adds a line to `STATE.md`. An unreadable `LOCK` refuses every start: only you delete it.
- `release` exits 1 when `LOCK` cannot be read or names another session. The file then stays as it is.
- `state/<group>-<role>.json` is written only by that helper, through `runstate.py helper`, at six moments: `started`, `branch-pushed`, `pr-opened`, `ci-ended`, `done`, `stopped`. Fields: `group`, `role`, `moment`, `at`, `pr`, `branch`, `note`, and a `history` of every moment.
- `runstate.py status` prints one line per helper. `-> skip`: the helper is done; a restart does not start it again for the same work. `-> continue`: it has not finished; a restart checks the worklist row and whether the helper still runs.
- Hand-over: the old orchestrator writes `WORKLIST.md`, the stop block and `HANDOFF.md` (unless `handoff` is `false`), releases the lock, and only then starts the new session.

`LIMIT` is written by `runstate.py limit` when the usage limit stops a helper. It holds one entry for each model. An entry holds the model, the reset time (`until`, UTC), the limit message and the time it was written. While a limit holds, `runstate.py status` prints a `limit:` line for that model that ends with `-> wait`. After the reset time it prints no `limit:` line for that model, and the entry stays as a record. A new limit on the same model replaces that entry only, so a limit on the fallback model does not hide the limit on the first model. To end one model's wait early, remove only that model's entry from the file. Deleting the file ends the wait for every model and loses the record.

## `PLAN-CLAIM` (orchestration root)

Only one run plans at a time. The planning claim keeps that rule when two runs start at the same moment.

- `PLAN-CLAIM` is one file for every run, at the top of the orchestration folder. It names the run that may start planners now: `run` (the run folder), `session`, `started_at`, `heartbeat_at` (UTC times). No file means that no run holds the claim.
- `runstate.py plan-claim <run folder> --session <session>` takes the claim in one step: it writes the full file under another name and links it to `PLAN-CLAIM`, which fails when that file exists. Only the session that holds the run's `LOCK` can take it. Exit 0: this run holds the claim. When a takeover or a replacement could not write its line to `STATE.md`, the message also gives that line, and you add it by hand. Exit 1: another run holds it, or the session does not hold the run's `LOCK`. The message says which.
- The same run can run `plan-claim` again. That renews the claim (`heartbeat_at`). The claim belongs to the run, so a new session of the same run keeps it. `runstate.py heartbeat` does not renew the claim: only `plan-claim` does, so a run that builds does not hold it.
- `runstate.py plan-release <run folder> --session <session>` removes the claim. It exits 1 and changes nothing when another run holds the claim.
- `runstate.py release` also removes the claim of its run, and says so. So a run that stops for a usage limit, hands over or ends does not keep other runs from planning.
- A sign of life of the claim is its heartbeat or a state write of a planner of that run. A builder's state write does not count. The claim is stale when the newest sign of life is more than 120 minutes old. A `plan-claim` from another run then takes it over and adds a line to that run's `STATE.md`.
- A `PLAN-CLAIM` that cannot be read holds for no run: the next `plan-claim` replaces it and adds a line to `STATE.md`. `LOCK` is different, because it waits for you. An unreadable claim would stop the planning of every run. If `plan-claim` cannot replace the file (for example it is a folder), it exits 2 and names the file. Then you remove it.
- `plan-claim` and `plan-release` hold an operating system file lock on `PLAN-CLAIM.mutex` while they read and change the claim. That file stays; it holds no data.
- While `PLAN-CLAIM` exists, `runstate.py status` on any run folder prints one `plan claim:` line: which run holds the claim, whether it is fresh, and `-> start no planner` when a fresh claim belongs to another run.
- A run prepared before plugin version 0.8.18 takes no claim. The orchestrator's read of the other runs' `WORKLIST.md` still finds such a run.
- `run_snapshot.py` and the run pane do not read these two files. They are not a run.

## `plans/`

- One plan per group: `plans/<group>-plan.md`, in the repository's plan form. The verify step calls the plan by this name.
- It starts with "Planned by: <model>, effort <effort>, <date>".
- It holds the units in commit order, the files and functions, and the tests to write. It also holds "Decisions for the owner", "Limits left open", the second opinion (for example Codex), and the verdict.
- It ends its file list with "Units and files", one table that the verify step reads. A path there can hold a digit placeholder such as `NNNN` or `YYYYMMDDHHMMSS`: the file check matches it with that many digits, and prints one line with the files that it covers.
- Each unit has its own heading that holds its unit id. The verifier reads only that table and those sections.
- A planner may leave side files here, for example a trial patch.
- With `plan_dir` in the project config file, the builder commits a copy of the plan to `<plan_dir>/<run folder>-<group>-plan.md` in the repository, as its first commit. It does not edit the copy. If a commit hook or a formatter changes the copy, the builder says so in its report. The plan here stays the one that the gate and the verify step read. The file check compares the copy with it (`plan_coverage.py --plan-copy`). The verifier gives it the whole text of the copy at the head commit of the pull request (`--plan-copy-text`), so a pull request that only edits the copy is compared too. If the verifier cannot read that text, the check compares only a copy that the diff adds as a whole file. After a failed read with a message other than "Not Found", a copy that the diff does not name gets the state `not compared`, not `missing`. A copy that the diff deletes or renames stays `missing`. The planner and the builder first run `learn.py check --plan` on the plan. With a home folder path, an email address or a token in it, the builder makes no copy and says so in its report.
- `plans/<group>-plan-pointer.md`: one line with the path of that copy and its branch. The builder writes it after the first push. No tool reads it.
- With no `plan_dir`, the run's rules do not ask for a copy. If the project's own rules ask for plans in the repository, the builder copies it there and gives the reason in its report.

## `briefs/`

- `briefs/<group>-planner.md` and `briefs/<group>-builder.md`: one brief per helper, from the `BRIEF.md` template. Five sections: objective, output, tools and sources, limits, stop rule.
- `briefs/<group>-verifier.md`: the verifier's brief, from the `BRIEF.verifier.md` template, with the same five sections. The orchestrator adds the pull request and head commit as its last line. The second verify uses a copy, `briefs/<group>-verifier-2.md`.
- The file is what is sent. The orchestrator adds late facts to the file, saves it, and sends only "Read the brief file and do it".
- A helper that continues the work of an earlier one gets a copy named `briefs/<group>-<role>-<n>.md`.
- A builder brief says when to hand back: after the local gate and the push, and after CI on the head commit has ended when the pull request is open. An early stop is the one exception. It carries the labels of the run, with "Add no other label". Each planner brief and each builder brief names the helper's own scratch folder in the temp folder.
- A builder brief points to "Local services" in `RULES.md` for the services of the local gate.
- A builder brief names the review rule files of the project as required reading.

## `reports/`

- `reports/<group>.md`: the builder's details: commits, gate results, findings and fixes, a "Deferred" list (each deferred finding with its reason and its tracking item), deviations from the plan. A file outside the plan stands there with its full path and its reason on one line.
- `reports/<group>.md` also holds "Servers started", a "Local gate version" line for each service whose local gate ran against another version than CI, and one "Project reviewer" line for each reviewer of the project.
- `reports/<group>-verify.md`: the verifier's report. It holds the verifier's model, the head commit, the result, and one line per unit with the quoted line. For a group with more than one pull request, it also holds one line for each pull request with its head commit, and one line that says how the diff file was made (whole stack, joined, from the brief, or not made). It also holds the files outside the plan, the state of the plan copy (when the verifier brief names one), the hard stops, and the claims it could not check. A second verify replaces it.
- `reports/<group>-gate.md`: the gate report. The gate skill writes it, one section for each call. It holds the range, the result of each lens with the path of its findings file, and the open findings, one line for each finding of a judging lens. An open finding of `/cubic-loop` is given in full.
- `reports/<group>-gate-<first 7 characters of the head>-<lens>.md`: the findings file of one judging lens (by default `ce-code-review` or `fit-review`), with the full text of each finding. The gate skill writes it. The file of `fit-review` ends in `.json`, and the gate sets the `status` of each fixed or declined finding in it before a later review reads it with `prior:`. The builder reads it, so the findings do not go through a message. A second review of the same head gets `-2` before the ending, the next one `-3`, and so on.
- `reports/<group>-fit-validate-plan.md`: the plan validation report from `/fit-validate-plan mode:agent`.
- `/fit-plan-assist` writes no report unless the planner asks it to. The planner may note that it ran in the plan or the hand-back.
- `reports/SUMMARY.md`: one line per group, the count of deferred findings for each group, "Decisions for the owner", what still waits, a "Models used" table.
- `reports/SUMMARY.md` also names each server that the run started, with the command that stops it, and each group whose local gate ran against another version than CI. It takes them from "Servers started" and "Local gate version" in each builder's report, and from the lines of `STATE.md` that start with "summary:" for the orchestrator's own.
- `reports/SUMMARY.md` also names each reviewer of the project that was not started or that gave no answer.
- `reports/SUMMARY.md` also holds "Proposed improvements": the table of `learn/proposals.md`, or "None.", or "Not collected: <reason>". Below it are the lines of "Not read" and of "Seen again after a decision". The retro items are only in `learn/proposals.md`: the retro is written after the summary.
- `reports/SUMMARY.md` also holds "Suggested merge order": the order that the trial merge tested in a scratch clone, each conflict with its solution, the result of the local gate on the merged result, and the merge method. The land skill reads the numbered list. In a run with an integration branch that list holds only the pull request from the integration branch into the main branch. In the other runs it also holds a merged pull request whose branch is still the base of an open one, with "already merged".
- `reports/<group>-triage.md`: the builder's triage file: open threads, what is fixed, what is next. Written at the end of review round 1, updated each round. A builder that continues the work starts from it.
- `reports/RETRO.md`: in the form of `tools/RETRO.md`: what worked, what cost the most (from `runs_cost.py` and `gate_cost.py`), the hand-backs the orchestrator wrote, what to change next time. Its lessons also go to [LEARNINGS.md](LEARNINGS.md).
- `reports/RETRO.md` also counts the findings of the project's own reviewer for each pull request. It takes them from the "Project reviewer" lines in each builder's report.
- `reports/RETRO.md` also counts the review findings that asked for a missing test, for each group. The builder brief asks for these tests before the hand-back, so the count shows if that works.
- `reports/RETRO.md` also names each write from the account of the run on GitHub, since the start of the run, that `github-writes.jsonl` does not hold: on an item of the run, and on another item, where the owner or another session can be the writer.

## `returns/`

- `returns/<group>-<role>.json`: the hand-back record of one helper. The helper writes it before it returns, also when it stops early (`partial` is then `true`).
- The helper checks it with `python3 <orchestration folder>/<project>/<run folder>/tools/scripts/handback.py check <record>`. Exit 0: good. Exit 1: the record is wrong; fix it and check again. Exit 2: the tools are at fault; the helper notes it and returns.
- The orchestrator makes the `runs.jsonl` line with `handback.py record`, and adds the cost numbers from the helper's notice. It changes no worklist row for that helper before the line is recorded. A record with the `group`, `role` and `ended_at` of a recorded line is the same hand-back: `record` answers "already recorded", or it reports the record of an earlier helper when the call gives another helper id. The exception is a record with a higher `fix_rounds`: it is a later hand-back and gets its own line. This also holds when another helper wrote the record. A second exception is a record whose content differs from the line: it is a later hand-back that kept its `ended_at`, and it gets its own full line, also when there are no cost numbers. This does not hold when the call gives another helper id than the line, or when the three cost numbers of the call and the line are the same. `pr`, `tools_used` and `tools_skipped` do not count as content here, because the orchestrator edits them in the file. A third exception is a record with the same content when the call and that line both hold a cost number (`context_tokens`, `tool_uses` or `duration_ms`) and the two differ: `record` refuses it (exit 1), because it is a second hand-back, and the orchestrator writes its line with `record-missing`. The `outcome` of that line starts with "same record:", and the verify step leaves such a line out. A second hand-back with the same content and no cost numbers cannot be told from a repeat of the call: `record` answers "already recorded", and only the count, the cost and a changed `pr`, `tools_used` or `tools_skipped` of that hand-back can be missing. When a line has the same helper id and the same number flags, or both have none, `record-missing` answers "already recorded" and writes no line. Without a helper id, it does so when a line has the same content in each field but `ended_at`. The answer says what to do when that line is not for this hand-back. `record` never replaces or removes a line.
- When a later finished builder record (`partial` is `false`) gives a first-return reason ("subagent: the orchestrator runs it", or "builder: runs after the orchestrator's findings" for `cubic-loop`) for a review that an earlier line of the same builder holds as used, `record` writes the review as used in the line. It prints a note with the helper id and the head of the earlier line. A line counts as the same builder when it has the same helper id, or when the line or the `record` call has none. The record of another helper is refused. The returns file stays as the helper wrote it. A review that is skipped for another reason stays skipped, and a partial record is recorded as the helper wrote it.
- For a verifier, the orchestrator adds `--plan <the group's plan>`. A `verified` record that leaves out a plan unit is then refused.
- A missing or bad record, or the record of an earlier helper of the same group and role: the orchestrator writes the line itself with `handback.py record-missing`. The line is marked `written_by: orchestrator`. The orchestrator does not send the helper back.
- `record-missing` flags: a planner line needs `--plan-path`, and a complete planner line also needs `--verdict`. Give each parked choice of a planner once: with `--parked-choice` when it blocks the build, or with `--parked-not-blocking` when it does not. The second flag puts the choice in `parked_choices` and in `parked_not_blocking`. A complete builder line needs `--tool-used` for each review lens of the run that ran (by default `ce-code-review`, `fit-review` and `cubic-loop`), and `--tool-skipped <lens>=<reason>` for each one that `DECISIONS.md` waives. The orchestrator also passes `--gate-model` and `--gate-effort` for the session that ran them. The script stores that pair when both are given, and a line without them stays valid. A verifier line needs `--pr`, is never complete, and gets the result `unknown`.

## `gates/`

- `gates/<full commit id>.json`: the gate record of one head commit. The gate skill (`/ba-orchestration-gate`) writes it with `gate_record.py write`. The first write makes the folder.
- The fields are `schema_version`, `repository`, `branch`, `head`, `base`, `mode` (`full` or `new-commits`), `since` (the earlier recorded commit that this record started from, or `null`), `lenses`, `open` (the open findings by priority, `P0` to `P3`), `open_by` (the model and the effort of the session that gave those counts, with the head and the time), `report` (the path of the gate report) and `time`.
- `lenses` holds one entry for each lens (`ce-code-review`, `fit-review`, `cubic-loop` by default). "Each lens" here means the lenses of `run-config.yml`, or of the project file outside a run. `result` is `ran` with `findings` by priority, or `skipped` with `reason`. Each entry also holds `head`, `model`, `effort` and `time`. For a lens that ran, they are the commit that the lens looked at and the session that ran it. For a skipped lens, they are the head at that time and the session that wrote the entry. An entry that ran also holds `merge_base`: the commit where the reviewed range starts, which is the merge base of the base branch and the head. A lens that started and did not finish has no entry (`write --unfinished`), so the check refuses.
- With the default lenses and a builder that is a subagent, two sessions add to one record: the orchestrator writes the two judging lenses, and the builder writes `cubic-loop`. A builder that runs as its own session runs every lens and writes the whole record itself. In a run with its own lenses, each judging lens of the run takes the place of those two. With no judging lens, or with no `cubic-loop`, the builder still writes the record of its head. When `/cubic-loop` or a fix adds a commit, the record of the new head starts from the entries of the earlier record. So the `head` of a lens entry can be an earlier commit than the `head` of the record.
- `gate_record.py check` passes (exit 0) only when a record names the commit, each lens is there as ran or as skipped with a reason, one lens or more ran on that commit, and no P0 or P1 finding is open. With `--base`, it also refuses when the `merge_base` of a review is neither the merge base of the pull request nor an earlier commit of it. Exit 1 is a refusal with one `refused:` line for each reason. Exit 2 is a fault of the tools. On a pass, a `note:` line names each lens that looked at another commit, with that commit. The orchestrator fetches the group branch and the base branch, and runs the check on `origin/<group branch>` with `--base "origin/<base branch>"` before it opens a pull request. It runs the check again when the builder returns with the pull request open. That is a run rule: no hook enforces it. The check writes nothing.
- A record that holds only reviews of earlier commits does not pass: the check refuses with "no lens looked at this commit". This is the case when a fix followed the judging reviews and the review of the new commits is waived. `land.py` agrees: it takes the record of the commit below a clean merge of the main branch only when that merge has no record of its own. A record that is there and fails is never set aside.
- The gate skill and the record check run `gate_record.py` from the `scripts` folder of the installed plugin, also in a run. The copy in `tools/scripts/` of the run folder is not used for the gate: each helper of the run can write there. A run that was prepared before 0.11.2 still names the copy in its rules.
- Outside a run, the records are in `<orchestration folder>/<project>/gates/`. The gate report is there too, as `<head commit at the start>.md`, unless the caller gives another path with `report:`. The findings files of the judging lenses are next to that report. A record is never inside the repository.

## `learn/`

The learn skill (`/ba-orchestration-learn`) and `learn.py` write here. The first write makes the folder. Nothing here is posted without the user's yes in that session.

- `learn/pr-<number>.json`: the answer of GitHub for one pull request: the review threads, the reviews, the comments and the commits, and `repo` (the repository). Written by `learn.py fetch`, which reads each page of each list (100 in one query, at most 50 pages of one list). A later fetch replaces it.
- `learn/items.jsonl`: one lesson item on each line. Written new by `learn.py collect`. The fields are `id` (it stays the same from one collect to the next), `source` (`retro`, `verifier`, `comment`, `review`, `thread` or `reply`), `run`, `text` (300 characters at most), `theme` and `scope`. A `verifier` item also has `group` and `pr`. An item of a pull request also has `pr`, and a thread has `path`, `author`, `resolved`, `replies` (how many), `reply_texts` (the text of each reply, 300 characters at most) and `fix_commits` (the commit ids that the replies name). A `review` item is a review with a text of its own. The `verifier` items come from the lines of `runs.jsonl` and from `returns/*-verifier.json`, and the same fact in two records is one item.
- The script sets the theme of the facts that it knows. `run:unit-not-done`, `run:file-outside-plan`, `run:hard-stop`, `run:unchecked-claim` and `run:plan-copy-not-same` come from a verifier record. The text of such an item is a fixed sentence with a count or the unit id, or one of the two sentences on the plan copy (`Unit U2 is partly done.`, `2 files changed that neither the plan nor the report names.`), because its scope is `plugin`. The evidence, the file names, the hard stops and the claims stay in the record. Each unit that is not done is one item, so two such units of one pull request make `run:unit-not-done` repeated. The files, the hard stops and the claims of one group are one item each, also when a fix round wrote a second record. A plan copy that differs from the plan or is missing, with no reason in the builder's report, is one item of the group (`The plan copy differs from the plan.` or `The plan copy is missing from the diff.`). `missing` counts only when the `RULES.md` of the run names `--plan-copy-text`: an older verifier did not read the copy, so its `missing` can be a copy that did not change. `run:reply-names-unknown-commit` is a reply that names a commit which is not a commit of that pull request. All other items have an empty `theme`.
- `learn/themes.json`: the sort, written by the model of the learn skill: `{"<id>": {"theme": "<key>", "scope": "plugin"}}`. `scope` is `plugin` or `project`. The theme `none` means no lesson. An entry wins over the theme of the item. When an item has its own scope (a retro line with a tag, a fact of the script) and the entry gives another one, the item counts as `project` and `learn.py group` prints a `note:` line. A theme with an item of the scope `project`, in this run or in another run, gets the scope `project`. When an item of another run cannot be read or is not sorted, each theme of this run gets the scope `project`, and a `note:` line names that run. Repair or sort it, and run `learn.py group` again.
- `learn/groups.json`: written by `learn.py group`. `run`, `other_runs` and `themes`. Each theme has `key`, `scope`, `seen_here`, `seen_other`, `other_runs`, `repeated` (seen two times or more over this run and the other runs), `from_retro`, `other_state`, `propose`, `items` and `sample`. Another run is each other folder beside this run folder that holds learn data, also one with a later name. When it has no `WORKLIST.md` (so it is not a run folder) or no `learn/items.jsonl` (it was fetched and not collected), its items are not counted, each theme of this run gets the scope `project`, and a `note:` line names the folder. `learn.py fetch` (also when it fails), `learn.py collect`, and a `group` that stops, remove the old file, so `learn.py post` never uses it. `group` stops when the retro, a record or a saved pull request changed after the last `collect`.
- `learn/proposals.md`: the proposals, written by the learn skill: one table with the columns Key, Scope, Finding, Seen, Target, Draft change and State. The state starts as `open`. The user changes it to `accepted`, `rejected (<reason>)` or `posted`. Another run does not propose a key again when its state does not start with `open`. When two other runs hold the key, the state of the newest day in the folder names counts. On the same day, a state that is not `open` counts. It reads the first word of the last cell of the row, and a state that starts with another word than these four counts as `open`. A key in `learn/posted.jsonl` of another run counts as `posted`, whatever its row says. Below the table: "## Not read" (each line of the script about a thing that was not read: `cut:`, `error:`, `skipped:`, `retro:`, `note:` and `other run`), "## Seen again after a decision" (each `decided:` line: a lesson that another run accepted, rejected or posted, and that this run saw again) and "## Docs to update".
- `learn/drafts/<key>.md`: the draft of one plugin lesson for the public repository of the plugin. A `:` in the key is a `_` in the file name. The first line is `# <title>`. `learn.py check` refuses a draft that holds the name of the project, of the run folder or of its repository, a login of a person, a file path or file name of a review thread or a record (`files` and `out_of_scope` in `returns/*.json` and in the lines of `runs.jsonl`), a number such as `#12`, a commit id, a web address outside the repository of the plugin, an `@name`, a home path, an email address or a token, also when a name is split or encoded. It knows only the names in the run folder, so read each draft. `learn.py check` and `learn.py post` also refuse each draft while the script cannot know that its list of names is complete. The reasons: `runs.jsonl` or `returns/` is not there; a record, or a line of `runs.jsonl`, cannot be read or has no number and no null in `pr`; a pull request that a record or the status table of `WORKLIST.md` names is not saved; a saved file cannot be read; the last fetch of a saved file failed (`stale` in that file); a saved file holds only a part of the threads, comments or reviews; a saved file names no author (an older fetch); no pull request of the project is saved. One `refused:` line gives the reasons and the numbers for `learn.py fetch`. Run that fetch first. It reads at most 50 pages of 100 for each list (the threads, the comments, the reviews and the comments of one thread, where the first page holds 50), so for a larger pull request the user posts by hand.
- `learn.py check` and `learn.py post` also compare the draft with the notes in `returns/*-verifier.json` and every verifier line of `runs.jsonl`, including earlier checks. They refuse a copied sentence and give its first line in the draft without quoting it. A single word, a part of a sentence or a paraphrase can pass. If a note says only "not checked", the check refuses "The gate was not checked." Rephrase it. The fixed sentences from `collect`, such as "2 claims not checked.", are still allowed.
- `learn/posted.jsonl`: one line for each post of `learn.py post`: `key`, `kind` (`issue` or `comment`), `url` and `at`. The line is written before the post with the `url` `unknown`, and it gets the address after the post. So `unknown` means that a post was tried and can be there. Look at the issues of the plugin, and remove the line only when the post is not there. A key in this file, or in the same file of another run of the project, is not posted again. Two posts of one project wait for each other, so two sessions on one computer cannot post one key. `learn.py post` stops when a line of one of these files is broken or when it cannot write its own file. A post also adds one line to `github-writes.jsonl`, with the `helper` value `learn`.

## `land/`

`land.py plan` writes `land/plan.json` when the land skill starts: the repository, the main branch, and one entry for each pull request in the merge order (`number`, `title`, `url`, `state`, `head_branch`, `base_branch`, `head`, which is the head commit at that time, and `below`, the number of the pull request below it in a stack). `land.py status` and `land.py verify` read it. Both stop with exit 2 when their `--repo` or `--main` is not the repository or the main branch of the plan. A new `plan` call removes it first, so a call that is refused leaves no plan. `land/seen.json` holds the time (seconds since 1970) at which `land.py plan` or `land.py status` first saw each head commit. `status` is not ready in the first 3 minutes after that time, because the checks and the review bots of a new commit do not all show at once. If you remove the file, `status` waits again. A time in the future (a wrong clock) is refused until you remove that entry. A value that is not a time (not a whole number above 0, for example `true` or `0`) stops `plan` and `status` with exit 2 until you remove the file. A whole number above 0 is taken as a time, also when it is not a real one. `land/ready.json` holds the head commit and the commit of the main branch at the last `ready:` line of each pull request. `land.py verify` gives a note when the merge has other commits. A run that never used the land skill has no such folder. Each base change, update and merge of the land skill, and each reply that it posts itself, adds a line to `github-writes.jsonl` with the `helper` value `land`. A reply of `/ce-babysit-pr` has no line. When the log command itself fails, the change on GitHub stays and has no line: the report of the skill says so.

## `resources/`

`resources/<id>.json` is the record of one process that the run started: a local server or another background command. `resources.py start` writes it when it starts the command, and again when the command ends. When the first record is written, it prints one line that starts with `recorded:` on standard error. Nothing else changes it. The command must stay in the foreground while it runs and must have no shell syntax. For a command that returns at once (a daemon start, a container), the record says `exited` while the server runs, and the close-out cannot stop it.

| Field | Meaning |
|---|---|
| `schema_version` | 1 |
| `id` | The first 8 characters of the token. It is also the file name |
| `helper` | `<group>-<role>` of the helper that started the process, or `orchestrator` |
| `label` | A short text that says what the process is |
| `command` | The command and its arguments. When a line says `unknown`, the owner compares it with the output of `ps`. A server that sets its own process title shows the title there. Do not put a secret in a command |
| `pid` | The process id of the command |
| `start` | The start time of the process, as the system gives it. On Linux: the boot id and field 22 of `/proc/<pid>/stat`. On macOS: the text of `ps -o lstart=` in UTC. `null` when it could not be read |
| `token` | 32 random hex characters. The command and its child processes carry it in the environment variable `BA_ORCHESTRATION_RESOURCE` |
| `started_at` | When the command started, in UTC |
| `run` | The path of the run folder. A record that was copied to another run folder, or a run folder that was moved, gives `unknown` |
| `host` | The name of the computer. When it is not the name of this computer, an absent process is `unknown`, not `exited`, unless the record has an `ended_at` |
| `ended_at`, `exit_status` | Written when the command ends. When the process id has no process, or another one, a record with an `ended_at` is `exited`, also when it comes from another computer. A negative status is the number of the signal that ended it. A record with no `ended_at` is a process that still runs, or one whose `start` command was stopped before it could write |

`resources.py status` prints one line for each record.

- `live`: the process id, the start time and the token all fit.
- `exited`: the process is gone, or another process has its id now. If a process of its process group still runs, the line says "Its process group still has a process", and `close` counts the record as left. That process has no proof of its own, so it gets no signal.
- `unknown`: there is no proof, and the line gives the reason. The start time or the process list cannot be read, the record has no start time, the token is not in the environment of the process, or the record names another run folder or another computer.

On macOS some processes do not show their environment, so they are always `unknown`: a program of the system (such as `/bin/sh`), and a server that sets its own process title. On Linux, a server that writes its title over its environment can lose the token in the same way (not verified). `ps -o ppid=,command= -p <pid>` shows the parent of such a process. When the parent is the `resources.py start` command of this run, SIGTERM to that parent stops the server.

`resources.py close` sends SIGTERM to each live process and its process group, waits for them to end (30 seconds, or the time of `--wait`), and prints the same lines. The time limit is for that wait only. The reads come on top: at most 2 seconds for the exit status, and at most 20 seconds for each call of `ps`, which normally takes less than one second. It sends no signal to a process that is `unknown`, and none to a process of a helper whose state is not `done` or `stopped`. It never sends SIGKILL. A process that stays after the wait is named in the output, and the owner stops it. With `--session`, it stops nothing and exits 2 when that session does not hold the `LOCK`. It reads the `LOCK`, the proof and the state of the helper again before each signal. When the session lost the lock in the meantime, it sends no more signals, names the processes that got one, and exits 2. Exit code 0 means that no recorded process is left. A server that was started without the script is not seen.

Both commands also print one line for each helper state file. That line says `not seen` when the helper has no live process record, because a helper inside the harness has no process of its own. It never says `exited`. A helper line with a live process record does not prove that the helper still works.

## `tools/`

The run skill copies the plugin's `scripts/` and `schema/` folders into `tools/` at each start, also on a resume. It also copies the retro form to `tools/RETRO.md` and the handoff form to `tools/HANDOFF.md`. The rule files of a run are plain files and cannot hold the plugin path. The exceptions: a helper gets the gate scripts from the gate skill that it loads, and the learn skill and the land skill use the scripts of the installed plugin. None of them uses `tools/scripts/`.

The scripts are `handback.py`, `runstate.py`, `runs_cost.py`, `transcript_cost.py`, `gate_cost.py` (runs, minutes and tokens for each review step of the run, from the transcripts of its sessions), `ba_config.py` (its `write-run` writes `run-config.yml`, and its `run-settings` prints the lenses and stage skills of the run), `plan_coverage.py` (the file check of the verify step), `check_deps.py`, `check_checkout.py` (the checkout preflight), `worktree_cleanup.py` (removes a builder worktree only when it is clean and its commits are in the base), `github_writes.py` (the commit check before a reply, and the log of GitHub writes), `gate_record.py` (it writes and checks the gate record of a head commit), `learn.py` (it collects the lessons of a run, groups them, and checks a draft for leaks), `land.py` (it checks the merge order of the pull requests of a run, one pull request before its merge, and one after it) and `readiness.py` (it checks the readiness table in `WORKLIST.md`). The copy also holds `resources.py` (it records each process that the run starts, says if the process is live, and stops the processes of the run at the close-out). The copy replaces older files, so a resumed run uses the installed version.

## `runs.jsonl`

One JSON object per line, one line per helper hand-back, and one line for each orchestrator session that `transcript_cost.py record-orchestrator` recorded. `handback.py record` or `handback.py record-missing` writes the line of a helper. Nobody types a line by hand. Helpers never write to it. `handback.py` and `transcript_cost.py` hold an operating system lock on `runs.jsonl.lock` from the read through the write, so a late hand-back and a transcript update cannot erase each other. The lock file stays beside `runs.jsonl` and holds no data.

| Field | Type | Filled by | Meaning |
|---|---|---|---|
| `schema_version` | integer | helper | Always 1. |
| `group` | text | helper | The group id from `WORKLIST.md`. |
| `role` | text | helper | `planner`, `builder` or `verifier`. `orchestrator` only on the line of an orchestrator session. |
| `model`, `effort` | text | helper | The model and effort named in the brief. | 
| `gate_model`, `gate_effort` | text | orchestrator, builder lines only | The model and effort that ran the review gate. Absent on a line written before this field existed. |
| `skills` | list of text | helper | The skills the helper ran. |
| `tools_used` | list of text | helper, or the orchestrator for a review it ran for the helper | The review skills, commands and MCP tools the helper used, for example `ce-code-review`, `fit-review`, `cubic-loop`, `cubic`, `codebase-retrieval`. Optional in older records. |
| `tools_skipped` | list of `{tool, reason}` | helper | Each review the helper did not run, and why. A planner lists `fit-plan-assist` and `fit-validate-plan` in `tools_used` or here. A finished builder record must name `ce-code-review`, `fit-review` and `cubic-loop` in `tools_used` or here, with a reason. |
| `verdict` | text | planner only | `go`, `go without <item>`, `no-go`, or `unknown` when no verdict was reached. |
| `plan_path` | text | planner only | The plan file. |
| `pr` | integer, or null for a planner or builder | helper | The pull request number. A verifier always has one. |
| `head` | text or null | builder and verifier | The head commit of the pull request: the builder's, or the one the verifier checked. |
| `prs` | list of `{pr, head}` | verifier only | Each pull request that was checked, with its head commit, for a group with more than one pull request. The first entry repeats `pr` and `head`. Optional. |
| `items_closed`, `items_dropped` | list of text | builder only | The items the pull request covers, and the items dropped. |
| `files` | list of text | planner and builder only | Planner: the files the group will change. Builder: the files the pull request changes. |
| `open_questions` | list of text | helper | What the helper could not settle or did not check. |
| `parked_choices` | list of text | planner and builder only | Choices from "What cannot be undone" in `RULES.md`. |
| `parked_not_blocking` | list of text (optional) | planner only | The entries of `parked_choices` that do not block the build, word for word. A choice that is not here blocks the build, and so does each choice of a record without this field. |
| `review_findings`, `fix_rounds` | integer or null | planner and builder only | Review findings, and fix rounds after the pull request opened. |
| `result` | text | verifier only | `verified`, `needs-fix`, or `unknown` when the verifier stopped early. |
| `units`, `out_of_scope` | list | verifier only | Each plan unit with `done`, `partly` or `not done` and a quoted line. Each changed file outside the plan, with `noted` and the quoted reason when the builder's report gives one. |
| `plan_copy` | object | verifier only, optional | The copy of the plan in the repository: `path`, `state` (`same`, `differs`, `missing` or `not compared`), `noted` and the quoted reason. Left out when the verifier brief names no plan copy (it says `none`). |
| `hard_stops`, `unchecked_claims` | list of text | verifier only | Broken hard stops, and claims of the report that the diff cannot show. |
| `outcome` | text | helper | One short line on how the work ended. |
| `partial` | true or false | helper | `true` when the helper stopped before its work was complete. |
| `written_by` | text | helper or orchestrator | `helper`, or `orchestrator` when the helper left no valid record. The orchestrator line does not have it. |
| `ended_at` | UTC time | helper | When the helper ended. |
| `helper_id` | text or null | orchestrator | The task id from the helper's notice, or the session id of a helper that ran as its own session. |
| `context_tokens` | integer or null | orchestrator | The helper's context size at its last step (`subagent_tokens`). It is not the billed total. |
| `tool_uses`, `duration_ms` | integer or null | orchestrator | Tool calls and wall time from the helper's notice. |
| `turns` | integer or null | `transcript_cost.py` | Assistant messages in this hand-back. Null until that script has run. The notice does not hold it. A resumed helper's line holds only the turns earlier lines do not already store. |
| `billed_input` | integer or null | `transcript_cost.py` | This hand-back's `input_tokens`. It excludes cache reads and cache writes. Absent until the script has run. |
| `cache_read_tokens` | integer or null | `transcript_cost.py` | This hand-back's `cache_read_input_tokens`. Absent until the script has run. |
| `cache_write_tokens` | integer or null | `transcript_cost.py` | This hand-back's cache writes. `cache_creation_input_tokens` is used when present. Otherwise the ephemeral 5-minute and 1-hour counts are summed, and not added on top. Absent until the script has run. |
| `output_tokens` | integer or null | `transcript_cost.py` | This hand-back's `output_tokens`. Absent until the script has run. |
| `ran_models` | list of text | `transcript_cost.py` | The model ids that the transcript holds, most turns first: the models that really ran. `model` is the model that the brief asked for. It is the list for the whole transcript, also on the line of a resumed helper. Absent when no transcript was read, when the line was filled before this field existed, or when the transcript names no model. |

```json
{"schema_version":1,"group":"A","role":"builder","model":"Opus 5.5","effort":"medium","skills":["ce-code-review","fit-review","cubic-loop"],"tools_used":["ce-code-review","fit-review","cubic-loop","cubic","codebase-retrieval"],"tools_skipped":[],"pr":12,"head":"0a1b2c3","items_closed":["#101","#102"],"items_dropped":[],"files":["lib/billing.py","tests/test_billing.py"],"open_questions":[],"parked_choices":[],"review_findings":5,"fix_rounds":2,"outcome":"pr-open, checks green","partial":false,"written_by":"helper","ended_at":"2026-01-15T14:05:00Z","helper_id":"a1b2c3d4e5f6a7b8c","context_tokens":262000,"tool_uses":140,"turns":18,"duration_ms":5400000,"billed_input":1200,"cache_read_tokens":80000,"cache_write_tokens":40000,"output_tokens":9000}
```

Lines written before plugin version 0.3.0 have fewer fields, and readers must accept them. `written_by` is `orchestrator` when the helper left no valid record. [CHANGELOG.md](../../../CHANGELOG.md) lists what each version added.

### The orchestrator line

`transcript_cost.py record-orchestrator` reads the transcript of the orchestrator session and writes the whole line, or no line. `transcript_cost.py apply` is not for this line.

```json
{"schema_version":1,"role":"orchestrator","model":"Opus 5.6","effort":"medium","pr":null,"helper_id":"11111111-2222-4333-8444-555555555555","turns":42,"billed_input":1200,"cache_read_tokens":900000,"cache_write_tokens":80000,"output_tokens":30000,"ran_models":["claude-opus-5-6"],"ended_at":"2026-01-15T18:00:00Z"}
```

- It has the fields of the example and no other field. It has no `group` and no `written_by`. `pr` is always null.
- `model` or `effort` is `unknown` when the session could not read it. The token counts are still there.
- `helper_id` is the session id. A second call for the same session writes no line.
- It counts only the transcript lines of that session id, because a transcript can start with copies of an earlier session.
- Not counted: the turns after the line was written, the child agents of the gate reviews and each other subagent, an earlier session of a resumed run, and compaction requests.

### What the cost fields mean

The orchestrator copies `context_tokens`, `tool_uses` and `duration_ms` from the notice the harness gives when a helper ends. `context_tokens` is the size of the helper's context at its last step, not the billed total. `turns` stays empty until `transcript_cost.py` reads the helper's transcript. `helper_id` is the key that script uses to join the transcript to its line. A line written before that script ran has `turns` null and no billed fields. One assistant response is several transcript lines that repeat the same message id and usage. The script counts the first line only. A resumed helper keeps one transcript, so `apply` stores on the last line only the tokens that earlier lines for that helper do not already hold. The sum of those lines is the whole transcript for that one file. A side session also writes each subagent transcript in its own file. Those files are not included. `runs_cost.py` still totals `context_tokens`. It prints the billed fields only for orchestrator sessions.

### The cost report

```sh
python3 <orchestration folder>/<project>/<run folder>/tools/scripts/runs_cost.py <orchestration folder>/<project>/<run folder>
```

- It prints one run: the helper rows, the run total, the three largest helpers, and the cost per merged item. It writes nothing.
- The `real model:` block names each helper line whose real model differs from the model of its brief. The version must be the same: "Opus 5" does not fit `claude-opus-5-6`. A name with no version, such as "Opus", fits each version. It also says for how many lines the real model is not known.
- The `orchestrator sessions:` block prints each orchestrator line with its billed fields, or "none recorded". `lines:`, `written by the orchestrator:` and the `run total:` line count helper lines only.
- Give it a project folder or a whole orchestration folder (also a copy in another repository) to print every run below it. With no folder it reads the orchestration folder from the config files (default `~/Projects/orchestration`).
- A group counts as merged only when its `WORKLIST.md` status is `merged`. In main-branch mode the run never sets it, because you merge after the run. Set it by hand after you merge, then run the report again.
- Exit 1: no `runs.jsonl` was found. Exit 2: a folder that does not exist, or a file that cannot be read.

### The review step report

`python3 <run folder>/tools/scripts/gate_cost.py <run folder>` prints the runs, minutes and tokens of each review lens of the run. It reads the transcripts of the run's sessions and writes nothing.

- The orchestrator runs it at the close of a run and copies its "retro lines" into `reports/RETRO.md`.
- Run it by hand to see the cost of the review steps. Give `--session ID` when `STATE.md` names no session, and `--root DIR` when the transcripts are in another folder.
- It works only on the computer that holds the transcripts. Else it prints "not measured".
- A review round with no new Skill call is not a step. When the records in `gates/` name more reviewed commits of a lens than it has steps, the line "partial" gives the number of these rounds for each lens.

## `github-writes.jsonl`

One JSON object per line, one line for each GitHub write of the run: a comment, a reply on a review thread, a label, a review request, a pull request, an issue, an edit or a merge. A push is not a GitHub write. `github_writes.py log` adds the line after the write. Nobody edits or deletes a line.

| Field | Type | Meaning |
|---|---|---|
| `at` | text | When the line was written, in UTC, for example `2026-12-23T10:15:00Z`. |
| `helper` | text | Who made the write: `<group>-<role>`, or `orchestrator`. |
| `kind` | text | `comment`, `reply`, `label`, `review-request`, `pull-request`, `issue`, `edit` or `merge`. |
| `target` | text | The `https://` URL of the thing that was written. For a label, a review request or a merge: the URL of the pull request or the issue. For an edit: the URL of the thing that changed. For the text of a review: the URL of the review. For a comment that starts a hosted reviewer: the URL of the comment. |
| `commit` | text | Only when given: the commit that a reply names. |
| `note` | text | Only when given: a label name, a reviewer name or a few words. |

- `github_writes.py check-commit --repo <worktree> --commit <commit> --branch <branch>` runs before a comment or a reply that names a commit. It fetches that one branch from `origin`. Exit 0: the commit is on that branch of `origin`. Exit 1: refused, with a line that starts with `refused:`. Exit 2: the check did not run, or it cannot tell (a shallow clone). On exit 1 or exit 2, nobody posts a reply that names the commit. No hook runs the check: it is a rule in `RULES.md`.
- `github_writes.py unlogged --run <run folder>` reads URLs on standard input and prints each one that is not a `target` in the file. With `--posts`, only a line of the kind `comment`, `reply` or `review-request` counts, so the line of an edit does not stand in for the post. Exit 0: the file holds them all. Exit 1: at least one is not there. A broken line of the file is left out, and a `skipped:` line on standard error names it. The orchestrator uses it for the retro, with the comments and replies that the account of the run made on each pull request.
- `github_writes.py compare --run <run folder> --repo <owner>/<repo> --since <UTC time>` reads GitHub itself. It changes nothing there. It lists the other writes of the account since that time: new issues, comments and labels on issues, new pull requests, merges, review texts and edits. It prints `unlogged: <kind> <URL>` for each one that the file does not hold with the same kind. Exit 0: the file holds each one that was read. Exit 1: at least one is not there. Exit 2: the comparison did not run. It gives one line for each text that was edited, not one for each edit, and one line for each time that a label was set. It does not cover new comments, replies, labels and review requests on a pull request, a close, a reopen, a removed label, a changed base or a resolved thread. A `cut:` line on standard error names a list that GitHub did not give in full.
- A run that was prepared before version 0.8.17 has no "GitHub writes" section in its `RULES.md`, so it writes no such file.

## `QUEUE.md` (orchestration root)

| Column | Meaning |
|---|---|
| # | Row number. Rows are never removed. |
| Project, Run | The project and the run folder name. |
| Status | `waiting`, `running`, `needs owner` or `done`, with a few words of why. |
| Start after | The condition before it may start. |
| How to start | The command and the folder. |
| Session model and effort | For the orchestrator or the session. |

The reader also accepts `needs-owner`, `needs the owner` and the status word of versions before 0.12.0. It does not read a status with any other name in it, for example `needs Sam`.

The run skill writes these status texts:

- `needs owner (missing: <items>)`: a required dependency is missing.
- `needs owner (dependency check failed)`: `check_deps.py` did not run.
- `needs owner (dependency check: config file unreadable)`: a settings file cannot be read.
- `needs owner (<n> need a fix, <m> not verified: read reports/SUMMARY.md)`: the run ended with groups that are not verified.
- `needs owner (<v> verifier model refused: do what the note in its row of WORKLIST.md says, then start the run again)`: the run ended with groups whose verifier could not start on its model.
- `needs owner (<p> parked: answer in DECISIONS.md, then start the run again)`: the run ended with a parked group or a parked question.
- `needs owner (<n> answers not used yet: start the run again)`: an answer in "Parked" came after the run could use it. A new start uses it.
- `needs owner (processes left: read reports/SUMMARY.md)`: `resources.py close` ended with exit code 1 at the end of the run: a process is left or unknown. After exit code 2 the row says `needs owner (processes not checked: read reports/SUMMARY.md)`. The exception is a session that does not hold the lock: it does not write the row.
- `needs owner (trial merge: read reports/SUMMARY.md)`: the trial merge at the end of the run found a conflict that it did not solve, a branch that did not merge, or a failed local gate, or a failed command stopped the trial or the gate.
- `needs owner (could not merge a group with a merge commit: read reports/SUMMARY.md, then start the run again)`: a run with an integration branch could not merge a group with a merge commit. It built no more groups.
- `waiting`, with "Start after" set to "now: the orchestrator's context was full": a run outside the desktop app that needs a new orchestrator session.
- `waiting (limit until <date>)`: the usage limit stopped the run. "Start after" names the model and the reset time: `<model> is limited until <date>`. The command `runstate.py limit` writes it. The row can start before that time when its next work needs no limited model, such as a builder for a `plan-go` group, or a group on a "Plan fallback" model that no limit holds. If that next work is planning, start it only once no other run is planning.

A session that ends lists every row that can start now. A session never starts another row by itself.

## Run pane

The run pane mod (`/orch`) reads the files above and writes none of them. `scripts/run_snapshot.py` reads `QUEUE.md`, and in each run folder `WORKLIST.md` (the groups table and the Budget table), `DECISIONS.md` ("Open (owner)", "Parked (the run waits for the owner)" and "Skipped review lenses"), `LOCK`, `state/*.json` and `runs.jsonl`. A run folder it cannot read, such as one whose `WORKLIST.md` has no groups table, is left out and named under "Not shown". The snapshot splits what needs the owner: `needs_you` holds blocked or `plan-no-go` groups, a `parked` group, an unanswered row in "Parked", final PRs that are not verified, PRs whose verifier model was refused (these are not final, but only the owner can change the model), and a queue `needs owner`; `open_decisions` holds the "Open (owner)" items, which never stop a run, and is empty once the run is closed (queue `done`, or every group merged or skipped). The mod keeps one value in its own store (`~/.claude`): the keys of the notifications already sent. See "Run pane" in [the plugin README](../README.md#run-pane).

## The helpers and the session files

- The orchestrator starts helpers as subagents or as side sessions. As subagents, they are the plugin's `ba-planner`, `ba-builder` and `ba-run-verifier` agents, with the model and effort from `WORKLIST.md` on the call.
- A subagent is not visible to the status skill. Only sessions and file times are. So each helper writes its own state file, and the orchestrator writes `WORKLIST.md` when a helper starts and when it reports.
- Helpers write details to files and return a few lines, so the orchestrator's context stays small.
- The notice of a finished helper holds `subagent_tokens` (its last context size), `tool_uses` and `duration_ms`. The orchestrator copies them into the `runs.jsonl` line. A helper cannot see them.
