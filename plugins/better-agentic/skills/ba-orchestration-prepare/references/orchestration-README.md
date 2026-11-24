# Orchestration runs

One folder for every project's planned runs on this computer. It is a plain folder outside every repository, so any agent session can write here, also a session in a git worktree. A copy goes into the better_agentic repository (`machines/<computer>/orchestration/`) with `python3 tools/sync_orchestration.py`. How orchestrated runs work: `orchestration/README.md` in that repository.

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
| `runs.jsonl` | One line per helper: model, effort, skills, pull request, findings, outcome |

## Rules

- Write only here. The copy in the better_agentic repository is made by the sync script. Do not edit that copy, and do not copy a run folder into a project's repository.
- A run folder is kept after the run. It is the record for the retrospective.
