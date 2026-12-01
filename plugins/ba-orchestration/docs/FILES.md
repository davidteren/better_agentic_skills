# Orchestrated runs: the files in detail

This file describes each file in a run folder and in the orchestration root: what it holds, who writes it, and when.
Written on 2026-11-25 from the mutineer `2026-11-24-v2.0` run. For the overview see [README.md](README.md). For the steps in each turn see [TURNS.md](TURNS.md).

## Where the files live

| Path | What |
|---|---|
| `~/Projects/orchestration/QUEUE.md` | The one list of every run and brief, on this computer. |
| `~/Projects/orchestration/README.md` | The layout of the orchestration folder. |
| `~/Projects/orchestration/<project>/<YYYY-MM-DD>-<run-name>/` | One run folder. |
| `machines/<computer>/orchestration/` in this repo | A read-only copy, made by `tools/sync_orchestration.py`. |
| `<repository>/.git/ba-orchestration-run.json` | The run marker. Written by the run skill at the start of an orchestrator session, removed at its end. The run guard reads it. |

## Who writes what

| File | Written by | Read by |
|---|---|---|
| `README.md` | The prepare skill; the orchestrator updates its three status lines at the end. | David |
| `ORCHESTRATOR.md` | The prepare skill. Nobody edits it during a run. | The orchestrator |
| `WORKLIST.md` | The prepare skill; then only the orchestrator. | The orchestrator, the status skill, every helper (its own row) |
| `RULES.md` | The prepare skill. The orchestrator may change a rule when a plan decision needs it, and records that in `DECISIONS.md`. | Every planner and builder |
| `DECISIONS.md` | The prepare skill (open and made decisions); the orchestrator ("Taken by the run"); a helper ("Facts"). | David, before the branch goes to the main branch |
| `STATE.md` | The orchestrator, when a session ends before the run is done. | The next orchestrator session |
| `plans/<group>-plan.md` | One planner per group. | The builder of that group |
| `reports/<group>.md` | The builder (or planner) of that group. | The orchestrator, David |
| `reports/SUMMARY.md`, `reports/RETRO.md` | The orchestrator, in the last phase. | David, the next run |
| `runs.jsonl` | Every helper, one line when it ends. | The retro, dashboards |
| `QUEUE.md` (root) | Any session that prepares, starts or ends a run. | David, the status skill |

## `README.md` (run folder)

- Starts with "Status in three lines": what this is, where it stands, what David does next.
- Then the files, how the branch works, the scope at a glance, the order of events and the background.
- It is for David. Agents read `WORKLIST.md` for the state.

## `ORCHESTRATOR.md`

The program of the run. Its sections:

- **Goal:** what the run produces, and what it never does (merge to the main branch, tag, release).
- **Start command:** the folder to start in, the model and effort of the orchestrator session, and the text to paste. The same command resumes a run.
- **The no-questions rule:** take the planner's recommendation and write each choice down.
- **Phases:** 0 setup (for example, cut an integration branch), 1 plan, 2 build and merge, 3 close.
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
| `pr-open #N` | The pull request is open and not merged. | Check checks and threads, then merge. |
| `merged` | Merged into the run's base branch. | Nothing. |
| `waiting` | It waits for a condition (named in the row). | Check the condition before each group. |
| `blocked` | A helper failed twice. | David reads the cause in the summary. |
| `blocked: review-loop` | Round 3 ended with a thread still open, or two rounds in a row closed none of the open threads. | David reads the open threads in the summary. He answers them, or sets the group back to `building` for one more round. |
| `skipped` | Left out on purpose. | Nothing. |

### Other sections

- **Why each model:** one line per group on why it gets that model. Run-wide rules also go here, for example "Codex gives the second opinion on each plan".
- **Steps for the setup group:** a numbered list a middle model can follow.
- **Notes for each group:** facts a planner needs that are not in the issues.
- **Run log:** one row per session of the run: the date, the result.

## `RULES.md`

The contract for every helper. The repository's `AGENTS.md` wins if the two differ.

- **Rules for a planner:** read first, reproduce each defect, run `/fit-plan-assist` once before writing the plan, write the plan in the repo's form, recommend one option per choice, list the limits left open, validate with `/fit-validate-plan mode:agent` (after a second opinion if the run uses one), end with a verdict (`go`, `go without #N`, `no-go`), change no code.
- **Rules for a builder:** own worktree, one commit per issue, the local gate, the pre-PR gate once per head (`/ce-code-review`, then `/fit-review mode:agent` with `plan:<path>`, then `/cubic-loop`; `prior:<last report>` on fix rounds; never default interactive mode), the pull request body ("Decisions for David", What/Why/How, labels), wait for CI and bots, reply on every thread with the agent prefix, fix or file, write a report; at most 3 fix rounds after the pull request opens, and a stop when two rounds make no progress. No mid-build `/fit-review`, no per-group `/fit-audit`, and no `/fit-from-pr-learnings` in the run.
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

Written only when a session ends before the run is done (for example, David ends all sessions). It holds:

- What was running and what it waited for.
- Each open pull request: branch, head commit, checks, unresolved threads.
- Commits pushed at the end, and whether their gate ran.
- Each worktree the run made, and if it has uncommitted work.
- Usage-limit facts: the model, the exact message, the reset time.
- What a resume must do first.

The next orchestrator reads it before `WORKLIST.md`.

## `plans/`

- One plan per group: `plans/<group>-<short-name>-plan.md`, in the repository's plan form.
- It starts with "Planned by: <model>, effort <effort>, <date>".
- It holds the units in commit order, the files and functions, the tests to write, "Decisions for David", "Limits left open", the second opinion (for example Codex), and the verdict.
- A planner may leave side files here, for example a trial patch.
- The builder copies the plan into the repository's `docs/plans/` in the pull request.

## `reports/`

- `reports/<group>.md`: the builder's details: commits, gate results, findings and fixes, follow-up issues, deviations from the plan.
- `reports/<group>-fit-validate-plan.md`: the plan validation report from `/fit-validate-plan mode:agent`.
- `/fit-plan-assist` writes no report unless the planner asks it to. The planner may note that it ran in the plan or the hand-back.
- `reports/SUMMARY.md`: one line per group, "Decisions for David", what still waits, a "Models used" table.
- `reports/RETRO.md`: what worked, what cost the most, what to change next time. Its lessons also go to [LEARNINGS.md](LEARNINGS.md).

## `runs.jsonl`

One JSON object per line, one line per helper run:

```json
{"group":"20-A","role":"builder","model":"opus-5.5","effort":"medium","skills":["ce-code-review","fit-review"],"pr":314,"review_findings":5,"fix_rounds":2,"outcome":"pr-open, checks green"}
```

`role` is `planner` or `builder`. A planner leaves `pr` as `null`. `fix_rounds` counts the fix rounds after the pull request opened.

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
- A subagent is not visible to the status skill. Only sessions and file times are. So the orchestrator must write `WORKLIST.md` when a helper starts and when it reports.
- Helpers write details to files and return a few lines, so the orchestrator's context stays small.
