# Orchestration runs

One folder for every project's planned runs on this computer. It is a plain folder outside every repository, so any agent session can write here, also a session in a git worktree. A copy into version control is optional and is not part of this plugin. How orchestrated runs work: `docs/README.md` in the `ba-orchestration` plugin.

## What is left

Read `QUEUE.md` in this folder. It lists every run and brief, its status and its start command.

`PLAN-CLAIM` and `PLAN-CLAIM.mutex` in this folder belong to `runstate.py`. `PLAN-CLAIM` names the run that may plan now. Do not edit them.

## Layout

`<this folder>/<project>/<YYYY-MM-DD>-<run-name>/`

The folder comes from `orchestration_folder` in the project file (`.ba-orchestration.yml`), else in the user file (`~/.config/ba-orchestration/config.yml`, or under `$XDG_CONFIG_HOME` when it is an absolute path), else the default `~/Projects/orchestration`. The setup skill (`/ba-orchestration-setup`) writes these files.

- The date is the day the run was prepared. Folders sort by date, so the last one is the newest.
- The run name comes from a version (`v1.11.0`), a goal (`ci-cost-and-gates`) or a stage. A project needs no version numbers.
- The names of the project folder and the run folder hold only letters, digits, `.`, `_` and `-`. The prepare skill replaces each other character with `-`.
- Two runs on one day sort by name. Add `-2` if the name repeats.

- A project folder named `global/` can hold runs that change rules, skills or hooks for every project.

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
| `STATE.md` | A log of the run's state, and a stop block before a session stops. The next session resumes from it. |
| `HANDOFF.md` | For a new session: where the run is, the steps left and the start prompt. The orchestrator keeps it current, unless the `handoff` setting is `false`. |
| `state/` | One state file per helper, written by the helper. |

## Rules

- Write only here. A copy in version control is optional. If your rules ask for one, make it with the sync step those rules name. Do not edit a copy, and do not copy a run folder into a project's repository.
- A run folder is kept after the run. It is the record for the retrospective.
