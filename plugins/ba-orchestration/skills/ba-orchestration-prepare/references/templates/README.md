# <project> <run name>: tracking folder

Folder: `<orchestration folder>/<project>/<run folder>/`
This folder is outside every repository, so any session can write to it. Always use the absolute path.

## Status in three lines

- **What this is:** <one sentence>
- **Where it stands:** <items> items are in <groups> groups. No plan is written and no code is built.
- **What <owner name> does next:** Run `/ba-orchestration-run <project>/<run folder>` in a new session.

## Files in this folder

| File | Use |
|---|---|
| `WORKLIST.md` | The one status table. Groups, items, models, plan state, pull requests. |
| `ORCHESTRATOR.md` | How the run works, and the one start command. |
| `RULES.md` | The rules for every group, and the hard stops. |
| `DECISIONS.md` | Decisions made, open ones with their defaults, and choices the run took. |
| `plans/`, `reports/` | Plans, group reports, `SUMMARY.md`, `RETRO.md`. |
| `briefs/` | One brief per helper: objective, output, tools and sources, limits, stop rule. |
| `runs.jsonl` | One line per helper hand-back: model, effort, pull request, findings, outcome and cost. Made by the orchestrator. |
| `github-writes.jsonl` | One line per GitHub write of the run (comment, reply, label, review request, pull request, issue, edit, merge). Written with `tools/scripts/github_writes.py log`. |
| `returns/` | One hand-back record per helper, checked by a script. |
| `gates/` | One gate record per reviewed head commit. Written and checked with `gate_record.py` of the installed plugin, not with the copy in `tools/scripts/`. |
| `run-config.yml` | The review lenses and stage skills of this run. Written by `ba_config.py write-run` at prepare. If the file is missing or has no `review_lenses` line, restore the copy from when you prepared this run. With no copy, follow the message of `ba_config.py run-settings`. |
| `tools/` | The scripts and schemas this run uses. Copied by the run skill. |
| `LOCK` | The session that runs this run now. |
| `HANDOFF.md` | For a new session: where the run is, the steps left and the start prompt. The orchestrator keeps it current, unless the `handoff` setting is `false`. |
| `state/` | One state file per helper, written by the helper. |

## Scope at a glance

| Group | Items | Value | Size |
|---|---|---|---|

## Order of events

1. <owner name> starts the run. The run asks no questions.
2. The run plans each group, then builds each group and opens its pull request. It answers the review bots.
3. The run writes `reports/SUMMARY.md` with "Decisions for the owner".
4. <owner name> reviews and merges. Before the merge, <owner name> raises anything to change.
