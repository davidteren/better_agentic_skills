# Orchestration runs

One folder for every project's planned runs on this computer. It is a plain folder outside every repository, so any agent session can write here, also a session in a git worktree. A copy into version control is optional; the owner's `better_agentic` repository has its own sync tool for it. How orchestrated runs work: `docs/README.md` in the `ba-orchestration` plugin.

## What is left

Read `QUEUE.md` in this folder. It lists every run and brief, its status and its start command.

## Layout

`~/Projects/orchestration/<project>/<YYYY-MM-DD>-<run-name>/`

- The date is the day the run was prepared. Folders sort by date, so the last one is the newest.
- The run name is free text: a version (`v1.11.0`), a goal (`ci-cost-and-gates`) or a stage name. A project needs no version numbers.
- Two runs on one day sort by name. Add `-2` if the name repeats.

- The project `global/` holds work that changes rules, skills or hooks for every project.

## Files in a run folder

| File | Use |
|---|---|
| `README.md` | Status in three lines, scope, order of events |
| `WORKLIST.md` | The one status table, with a model and effort for each group |
| `ORCHESTRATOR.md` | How the run works, and the one start command |
| `RULES.md` | Rules for planners and builders, and the hard stops |
| `DECISIONS.md` | Decisions made, open ones with defaults, choices the run took |
| `plans/`, `reports/` | Plans, group reports, `SUMMARY.md`, `RETRO.md` |
| `briefs/` | One brief per helper: objective, output, tools and sources, limits, stop rule |
| `runs.jsonl` | One line per helper hand-back: model, effort, pull request, findings, outcome and cost. Made by the orchestrator. |
| `returns/` | One hand-back record per helper, checked by a script. |
| `tools/` | The scripts and schemas this run uses. Copied by the run skill. |
| `LOCK` | The session that runs this run now. |
| `state/` | One state file per helper, written by the helper. |

## Rules

- Write only here. The copy in the better_agentic repository is made by the sync script. Do not edit that copy, and do not copy a run folder into a project's repository.
- A run folder is kept after the run. It is the record for the retrospective.
