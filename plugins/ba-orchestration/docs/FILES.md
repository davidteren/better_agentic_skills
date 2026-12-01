# Orchestrated runs: the files in detail

This file describes each file in a run folder and in the orchestration root: what it holds, who writes it, and when.
Written on 2026-11-25 from the mutineer `2026-11-24-v2.0` run. For the overview see [README.md](README.md). For the steps in each turn see [TURNS.md](TURNS.md).

## Where the files live

| Path | What |
|---|---|
| `~/Projects/orchestration/QUEUE.md` | The one list of every run and brief, on this computer. |
| `~/Projects/orchestration/README.md` | The layout of the orchestration folder. |
| `~/Projects/orchestration/<project>/<YYYY-MM-DD>-<run-name>/` | One run folder. |
| A copy in the owner's `better_agentic` repository | Optional. A read-only copy, made by that repository's own sync tool. This plugin does not depend on it. |
| `<repository>/.git/ba-orchestration-run.json` | The run marker. Written by the run skill at the start of an orchestrator session, removed at its end. The run guard reads it. |

## Who writes what

| File | Written by | Read by |
|---|---|---|
| `README.md` | The prepare skill; the orchestrator updates its three status lines at the end. | David |
| `ORCHESTRATOR.md` | The prepare skill. Nobody edits it during a run. | The orchestrator |
| `WORKLIST.md` | The prepare skill; then only the orchestrator. | The orchestrator, the status skill. Helpers read their row, but keep their state in `state/`. |
| `RULES.md` | The prepare skill. The orchestrator may change a rule when a plan decision needs it, and records that in `DECISIONS.md`. | Every planner, builder and verifier |
| `DECISIONS.md` | The prepare skill (open and made decisions); the orchestrator ("Taken by the run"); a helper ("Facts"). | David, before the branch goes to the main branch |
| `STATE.md` | The orchestrator: one line at each state moment, and a stop block before it stops. `runstate.py` adds a line when a lock is taken over. | The next orchestrator session |
| `LOCK` | `runstate.py`, for the orchestrator. | A second start, the status skill |
| `state/<group>-<role>.json` | `runstate.py`, for that helper only. | The orchestrator, the status skill |
| `briefs/<group>-<role>.md` | The prepare skill; the orchestrator adds late facts before it sends it. | That helper |
| `plans/<group>-plan.md` | One planner per group. | The builder of that group |
| `reports/<group>.md` | The builder (or planner) of that group. | The orchestrator, David |
| `reports/<group>-verify.md` | The verifier of that group. | The orchestrator, David |
| `reports/SUMMARY.md`, `reports/RETRO.md` | The orchestrator, in the last phase. | David, the next run |
| `runs.jsonl` | The orchestrator, one line per helper hand-back, made by `handback.py` from the helper's record. | The retro, dashboards |
| `returns/<group>-<role>.json` | That helper, when it ends. | The orchestrator |
| `tools/` | The run skill, at each start. | Every helper |
| `QUEUE.md` (root) | Any session that prepares, starts or ends a run. | David, the status skill |

## `README.md` (run folder)

- Starts with "Status in three lines": what this is, where it stands, what David does next.
- Then the files, how the branch works, the scope at a glance, the order of events and the background.
- It is for David. Agents read `WORKLIST.md` for the state.

## `ORCHESTRATOR.md`

The program of the run. Its sections:

- **Goal:** what the run produces, and what it never does (merge to the main branch, tag, release).
- **Start command:** the folder to start in, the model and effort of the orchestrator session, and the text to paste. The same command resumes a run. It also gives the one line for a terminal: `claude --model <model alias> --effort <effort> "/ba-orchestration-run ..."`.
- **The no-questions rule:** take the planner's recommendation and write each choice down.
- **Phases:** 0 setup (for example, cut an integration branch), 1 plan, 2 build and merge, 3 close.
- **Verify step:** before a group counts as done, a verifier with a fresh context checks its pull request against the plan. At most two verifier runs and one fix round for a group.
- **Briefs:** each helper's brief is a saved file in `briefs/`; save it before you send it.
- **How helpers run:** subagent or side session, one builder at a time, at most three planners at a time, what to do on a usage limit or after two failures, and when to start a new orchestrator session (about 200,000 tokens).
- **After the run:** what David reads and decides.

## `WORKLIST.md`

The one status table. If it is not in this file, the run does not know it.

### The groups table

| Column | Meaning |
|---|---|
| Order | Build order. The merge-order plan may change it. |
| Group | An id plus a title, for example `20-A Baseline completeness`. Use this id everywhere: plans, reports, pull requests, chat. |
| Items | The issues and pull requests in the group. |
| Plan file | The plan path, or "none" when the issue already states the fix. |
| Plan: model and effort | For example `Fable 5.2, high`. |
| Build: model and effort | For example `Opus 5.5, medium`. |
| Status | One of the values below, plus a short note and a time. |

Status values:

| Status | Meaning | Next |
|---|---|---|
| `todo` | Nothing started. | Start a planner. |
| `planning` | A planner works on it. | Wait for the plan. |
| `plan-go` | The plan's verdict is go. | Start a builder when its turn comes. |
| `plan-no-go` | The plan says do not build. | Report it in the summary. |
| `building` | A builder works on it. | Wait for the builder. |
| `pr-open #N` | The pull request is open and not merged. | The verify step. Then the merge. With "final, not verified" in the row: David reads the pull request, then merges it or has it verified again. |
| `verified #N` | A verifier checked the pull request against the plan: the diff holds every unit, and no hard stop is broken. It did not run the tests. | The merge: David, or the orchestrator on an integration branch. |
| `needs-fix #N` | The verifier found a unit that is not done, a file outside the plan with no reason, or a broken hard stop. | The builder fixes it once, then a second verify. With "final" in the row: David reads the verify report, then merges it as it is or has it fixed. |
| `merged` | Merged into the run's base branch. | Nothing. |
| `waiting` | It waits for a condition (named in the row). | Check the condition before each group. |
| `blocked` | A helper failed twice. | David reads the cause in the summary. |
| `blocked: review-loop` | Round 3 ended with a thread still open, or two rounds in a row closed none of the open threads. | David reads the open threads in the summary. He answers them, or sets the group back to `building` for one more round. |
| `skipped` | Left out on purpose. | Nothing. |

### Other sections

- **Why each model:** one line per group on why it gets that model. Run-wide rules also go here, for example "Codex gives the second opinion on each plan".
- **Steps for the setup group:** a numbered list a middle model can follow.
- **Notes for each group:** facts a planner needs that are not in the issues.
- **Budget:** a cap for one planner, one builder and the whole run, in context tokens, and what the orchestrator does when a cap is passed.
- **Run log:** one row per session of the run: the date, the result.

## `RULES.md`

The contract for every helper. The repository's `AGENTS.md` wins if the two differ.

- **Rules for a planner:** read first, reproduce each defect, run `/fit-plan-assist` once before writing the plan, write the plan in the repo's form, recommend one option per choice, list the limits left open, validate with `/fit-validate-plan mode:agent` (after a second opinion if the run uses one), end with a "## Verdict" section (`go`, `go without #N`, `no-go`), write the hand-back record, change no code.
- **Rules for a builder:** own worktree, one commit per issue, the local gate, the pre-PR gate once per head (`/ce-code-review`, then `/fit-review mode:agent` with `plan:<path>`, then `/cubic-loop`; `prior:<last report>` on fix rounds; never default interactive mode), the pull request body ("Decisions for David", What/Why/How, labels), wait for CI and bots, reply on every thread with the agent prefix, fix or file, write a report, the triage file at the end of review round 1, and the hand-back record; at most 3 fix rounds after the pull request opens, and a stop when two rounds make no progress. No mid-build `/fit-review`, no per-group `/fit-audit`, and no `/fit-from-pr-learnings` in the run.
- **Rules for a verifier:** with a fresh context, read only the plan, the diff and the builder's report, run the file check `plan_coverage.py`, give each plan unit `done`, `partly` or `not done` with a quoted line of the diff, list files outside the plan and broken hard stops, change nothing, and write the report and the hand-back record.
- **Merge rules:** when an agent may merge into the run's branch, squash for features, a merge commit for a sync from the main branch.
- **Hard stops:** never merge to the main branch, never tag or release, never force-push, never create a label, never stop to ask. The run guard enforces merge, push to the main branch, force-push, tag, release and new label.

## `DECISIONS.md`

| Section | Holds |
|---|---|
| Open (David) | Questions with a default. The run takes the default and never waits. |
| Made | Decisions David made before the run, with dates. |
| Taken by the run | Each choice the run took: the group, the choice, the other option, the pull request. |
| Facts | Things a helper checked, for example "does CI run on pull requests into this branch". |

David reads "Taken by the run" before the work goes to the main branch. A change he wants becomes a new pull request.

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

## `LOCK` and `state/`

- `LOCK` names the orchestrator session that holds the run: `session`, `started_at`, `heartbeat_at` (UTC times). `runstate.py acquire` writes it; `release` removes it. Each of `acquire`, `heartbeat` and `release` holds an OS file lock on `LOCK.mutex` while it reads and changes `LOCK`, so a stale session cannot undo a takeover. `LOCK.mutex` stays in the run folder; it holds no data.
- A sign of life is the lock's heartbeat or any helper state write. The lock is fresh when the newest sign of life is at most 120 minutes old, else stale. The orchestrator is idle while a builder works, and one builder ran close to 2 hours, so a shorter limit would call a healthy run dead.
- A second start refuses a fresh lock, and says who holds it and when it goes stale. It takes over a stale lock and adds a line to `STATE.md`. An unreadable `LOCK` refuses every start: only the owner deletes it.
- `state/<group>-<role>.json` is written only by that helper, through `runstate.py helper`, at six moments: `started`, `branch-pushed`, `pr-opened`, `ci-ended`, `done`, `stopped`. Fields: `group`, `role`, `moment`, `at`, `pr`, `branch`, `note`, and a `history` of every moment.
- `runstate.py status` prints one line per helper. `-> skip`: the helper is done; a restart does not start it again for the same work. `-> continue`: it has not finished; a restart checks the worklist row and whether the helper still runs.
- Hand-over: the old orchestrator writes `WORKLIST.md` and the stop block, releases the lock, and only then starts the new session.

## `plans/`

- One plan per group: `plans/<group>-<short-name>-plan.md`, in the repository's plan form.
- It starts with "Planned by: <model>, effort <effort>, <date>".
- It holds the units in commit order, the files and functions, the tests to write, "Decisions for David", "Limits left open", the second opinion (for example Codex), and the verdict.
- It ends its file list with "Units and files", one table that the verify step reads.
- A planner may leave side files here, for example a trial patch.
- The builder copies the plan into the repository's `docs/plans/` in the pull request.

## `briefs/`

- `briefs/<group>-planner.md` and `briefs/<group>-builder.md`: one brief per helper, from the `BRIEF.md` template. Five sections: objective, output, tools and sources, limits, stop rule.
- `briefs/<group>-verifier.md`: the verifier's brief, from the `BRIEF.verifier.md` template, with the same five sections. The orchestrator adds the pull request and head commit as its last line. The second verify uses a copy, `briefs/<group>-verifier-2.md`.
- The file is what is sent. The orchestrator adds late facts to the file, saves it, and sends only "Read the brief file and do it".
- A helper that continues the work of an earlier one gets a copy named `briefs/<group>-<role>-<n>.md`.

## `reports/`

- `reports/<group>.md`: the builder's details: commits, gate results, findings and fixes, follow-up issues, deviations from the plan.
- `reports/<group>-verify.md`: the verifier's report: its model, the head commit, the result, one line per unit with the quoted line, the files outside the plan, the hard stops, and the claims it could not check. A second verify replaces it.
- `reports/<group>-fit-validate-plan.md`: the plan validation report from `/fit-validate-plan mode:agent`.
- `/fit-plan-assist` writes no report unless the planner asks it to. The planner may note that it ran in the plan or the hand-back.
- `reports/SUMMARY.md`: one line per group, "Decisions for David", what still waits, a "Models used" table.
- `reports/<group>-triage.md`: the builder's triage file: open threads, what is fixed, what is next. Written at the end of review round 1, updated each round. A builder that continues the work starts from it.
- `reports/RETRO.md`: in the form of `tools/RETRO.md`: what worked, what cost the most (from `runs_cost.py`), the hand-backs the orchestrator wrote, what to change next time. Its lessons also go to [LEARNINGS.md](LEARNINGS.md).

## `returns/`

- `returns/<group>-<role>.json`: the hand-back record of one helper. The helper writes it before it returns, also when it stops early (`partial` is then `true`).
- The helper checks it with `python3 ~/Projects/orchestration/<project>/<run folder>/tools/scripts/handback.py check <record>`. Exit 0: good. Exit 1: the record is wrong; fix it and check again. Exit 2: the tools are at fault; the helper notes it and returns.
- The orchestrator makes the `runs.jsonl` line with `handback.py record`, and adds the cost numbers from the helper's notice. For a verifier it adds `--plan <the group's plan>`, so a `verified` record that leaves out a plan unit is refused. It changes no worklist row for that helper before the line is recorded.
- A missing or bad record, or the record of an earlier helper of the same group and role: the orchestrator writes the line itself with `handback.py record-missing`, marked `written_by: orchestrator`. It does not send the helper back.

## `tools/`

The run skill copies the plugin's `scripts/` and `schema/` folders into `tools/` at each start, also on a resume. Helpers read plain files, and a worktree or a side session cannot see the plugin folder. The scripts are `handback.py`, `runstate.py`, `runs_cost.py`, `run_marker.py` and `plan_coverage.py` (the file check of the verify step). The copy replaces older files, so a resumed run uses the installed version.

## `runs.jsonl`

One JSON object per line, one line per helper hand-back. `handback.py record` or `handback.py record-missing` writes it. Nobody types a line by hand.

| Field | Type | Filled by | Meaning |
|---|---|---|---|
| `schema_version` | integer | helper | Always 1. |
| `group` | text | helper | The group id from `WORKLIST.md`. |
| `role` | text | helper | `planner`, `builder` or `verifier`. |
| `model`, `effort` | text | helper | The model and effort named in the brief. |
| `skills` | list of text | helper | The skills the helper ran. |
| `tools_used` | list of text | helper, or the orchestrator for a review it ran for the helper | The review skills, commands and MCP tools the helper used, for example `ce-code-review`, `fit-review`, `cubic-loop`, `cubic`, `codebase-retrieval`. Optional in older records. |
| `tools_skipped` | list of `{tool, reason}` | helper | Each review the helper did not run, and why. A finished builder record must name `ce-code-review` and `fit-review` in `tools_used` or here, with a reason. |
| `verdict` | text | planner only | `go`, `go without <item>`, `no-go`, or `unknown` when no verdict was reached. |
| `plan_path` | text | planner only | The plan file. |
| `pr` | integer or null | helper | The pull request number. |
| `head` | text or null | builder only | The head commit of the pull request. |
| `items_closed`, `items_dropped` | list of text | builder only | The items the pull request covers, and the items dropped. |
| `files` | list of text | helper | Planner: the files the group will change. Builder: the files the pull request changes. |
| `open_questions` | list of text | helper | What the helper could not settle or did not check. |
| `parked_choices` | list of text | helper | Choices that cannot be undone or that touch money, data or a public contract. |
| `review_findings`, `fix_rounds` | integer or null | helper | Review findings, and fix rounds after the pull request opened. |
| `result` | text | verifier only | `verified`, `needs-fix`, or `unknown` when the verifier stopped early. |
| `units`, `out_of_scope` | list | verifier only | Each plan unit with `done`, `partly` or `not done` and a quoted line; each changed file outside the plan, with `noted` and the quoted reason when the builder's report gives one. |
| `hard_stops`, `unchecked_claims` | list of text | verifier only | Broken hard stops, and claims of the report that the diff cannot show. |
| `outcome` | text | helper | One short line on how the work ended. |
| `partial` | true or false | helper | `true` when the helper stopped before its work was complete. |
| `written_by` | text | helper or orchestrator | `helper`, or `orchestrator` when the helper left no valid record. |
| `ended_at` | UTC time | helper | When the helper ended. |
| `helper_id` | text or null | orchestrator | The task id from the helper's notice, or the session id of a helper that ran as its own session. |
| `context_tokens` | integer or null | orchestrator | The helper's context size at its last step (`subagent_tokens`). It is not the billed total. |
| `tool_uses`, `duration_ms` | integer or null | orchestrator | Tool calls and wall time from the helper's notice. |
| `turns` | null | nobody yet | The notice does not hold it. |

```json
{"schema_version":1,"group":"A","role":"builder","model":"Opus 5.5","effort":"medium","skills":["ce-code-review","fit-review","cubic-loop"],"tools_used":["ce-code-review","fit-review","cubic-loop","cubic","codebase-retrieval"],"tools_skipped":[],"pr":12,"head":"0a1b2c3","items_closed":["#101","#102"],"items_dropped":[],"files":["lib/billing.py","tests/test_billing.py"],"open_questions":[],"parked_choices":[],"review_findings":5,"fix_rounds":2,"outcome":"pr-open, checks green","partial":false,"written_by":"helper","ended_at":"2026-01-15T14:05:00Z","helper_id":"a1b2c3d4e5f6a7b8c","context_tokens":262000,"tool_uses":140,"turns":null,"duration_ms":5400000}
```

Lines written before plugin version 0.3.0 have fewer fields, and readers must accept them. `written_by` is `orchestrator` when the helper left no valid record.

### What the cost fields mean

The orchestrator copies `context_tokens`, `tool_uses` and `duration_ms` from the notice the harness gives when a helper ends. `context_tokens` is the size of the helper's context at its last step, not the billed total. `turns` stays empty until a measure from the helper's transcript exists. `helper_id` is the key to join a transcript to its line later.

### The cost report

`python3 ~/Projects/orchestration/<project>/<run folder>/tools/scripts/runs_cost.py ~/Projects/orchestration/<project>/<run folder>` prints one run: the helper rows, the run total, the three largest helpers, and the cost per merged item. Give it a project folder or a whole orchestration folder (also a copy in another repository) to print every run below it. It writes nothing.

## `QUEUE.md` (orchestration root)

| Column | Meaning |
|---|---|
| # | Row number. Rows are never removed. |
| Project, Run | The project and the run folder name. |
| Status | `waiting`, `running`, `needs David` or `done`, with a few words of why. |
| Start after | The condition before it may start. |
| How to start | The command and the folder. |
| Session model and effort | For the orchestrator or the session. |

A session that ends lists every row that can start now. A session never starts another row by itself.

## The helpers and the session files

- The orchestrator starts helpers as subagents (the plugin's `ba-planner` and `ba-builder` agents, with the model and effort from `WORKLIST.md` on the call) or as side sessions.
- A subagent is not visible to the status skill. Only sessions and file times are. So each helper writes its own state file, and the orchestrator writes `WORKLIST.md` when a helper starts and when it reports.
- Helpers write details to files and return a few lines, so the orchestrator's context stays small.
- The notice of a finished helper holds `subagent_tokens` (its last context size), `tool_uses` and `duration_ms`. The orchestrator copies them into the `runs.jsonl` line. A helper cannot see them.
