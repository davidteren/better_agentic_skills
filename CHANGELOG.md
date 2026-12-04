# Changelog

Changes to the `ba-orchestration` plugin, newest first. The version is the one in `plugins/ba-orchestration/.claude-plugin/plugin.json`.

## 0.8.4 (3 Dec 2026)

The plugin's own files agree on the review gate, the end of a run, and the names a hand-back records.

- A builder subagent pushes the branch and returns. It does not open the pull request. The orchestrator runs `/ce-code-review`, then `/fit-review`, on the strongest model at `high`, and sends the findings back. The builder applies them and runs `/cubic-loop` in its own worktree. Then the orchestrator opens the pull request. This is option (a) of issue #18. The paid replay in that issue is not done.
- Do not set `CLAUDE_CODE_SUBAGENT_MODEL` to a cheaper model. The judging lenses follow the session that starts them.
- A builder line in `runs.jsonl` can carry `gate_model` and `gate_effort`. `handback.py record` takes `--gate-model` and `--gate-effort`, and drops a gate model the helper wrote itself. A finished builder record must name `cubic-loop` as well as the two reviews.
- Before the two judging reviews, the orchestrator switches its own session to the strongest model at `high`, then back to the model and effort in "Start command". The builder runs `/cubic-loop` in its own worktree, so the orchestrator does not commit. The terminal line in both orchestrator templates starts on the strongest model at `high`, so a terminal run can pass the gate. The builder's first return is `branch-pushed`, not `done`.
- `handback.py record` never tells the orchestrator to run `cubic-loop`. A subagent's first return skips `cubic-loop` with the reason "builder: runs after the orchestrator's findings", and `record` refuses that record until the builder has run it. The check refuses the subagent reason for `cubic-loop`.
- `handback.py record` still answers "already recorded" for a line in `runs.jsonl` whose file today's check would refuse, such as an older builder record with no `cubic-loop`.
- The builder schema rejects a record that sets only one of `gate_model` and `gate_effort`.
- The orchestrator runs only the reviews that carry the subagent reason, never one that `DECISIONS.md` waives, including when the session tools are missing. A complete builder line records a waived review with `--tool-skipped`, not `--tool-used`. The builder pushes the commits that apply the findings before the pull request is opened. The orchestrator then resumes the builder for CI and the review replies. It records the builder's line before it sets a group `blocked`. A replacement builder starts from a copied brief file that names the old report. `--complete` says which review saw which commits: the two reviews see the pushed head, and `/cubic-loop` sees the commits that apply their findings.
- The end of a run releases the lock, then runs the session-end skill. The release is the last write. The skill is the last step and writes nothing in the run folder.
- Every start sets the `QUEUE.md` row to `running` after the lock. Planner and builder briefs name "Helper state". The planner example record includes `tools_used` and `tools_skipped`.
- Pull requests #37 and #38 claim 0.8.2, and #39 claims 0.8.3. This version is 0.8.4 so it stays ahead of them.

## 0.8.1 (2 Dec 2026)

Fix the run pane after first use.

- The band above the prompt is gone. The status line still shows how many items need you.
- A session that starts while a run is active opens the pane by itself, without the keyboard. `/orch` now brings an open pane forward; before, it only retitled a pane that was open behind another one.
- "Needs you" holds only what stops a run or waits on you. The `## Open (David)` items of `DECISIONS.md` move to a new `open_decisions` list in the snapshot and show as one collapsed card, because the run goes on with its default for each.

## 0.8.0 (2 Dec 2026)

Add a live, read-only run pane.

- A mod in the plugin (`hooks/register.tsx`) adds `/orch`, a pane "Runs" with a tab per run, a summary (groups merged, active helpers, budget, orchestrator lock), what needs you, problems and one card per group with its helpers.
- A status line while a run is live, a band above the prompt while something needs you, and a notification when a group changes state. Each change is notified once per computer.
- A new script, `scripts/run_snapshot.py`, prints one JSON snapshot of every run. It writes nothing. The mod runs it when a run file changes.
- `runs_cost.worklist_groups` also returns each group's status text and title. The cost report does not change.
- The mod makes no GitHub calls and never changes a run. It needs a Claude Code version with mods; other tools ignore it.
- The docs and the website describe recursive self-improvement as coming: a run will learn from its pull request reviews and propose rules, tests and checks. Tracked in [issue #22](https://github.com/davidteren/better_agentic_skills/issues/22). No script changes.
- The docs and the website describe a readiness check as coming: before a run, each issue is rated for enough context to do the work without questions. Tracked in [issue #23](https://github.com/davidteren/better_agentic_skills/issues/23).

## 0.7.0 (2 Dec 2026)

Remove the run guard hook. The hard stops are soft rules now.

- The run guard hook (`hooks/run_guard.py`, `hooks/hooks.json`) and the run marker script (`scripts/run_marker.py`) are removed. A run no longer writes a marker into the repository's git folder.
- The hard stops (no merge into or push to the main branch, no force-push, no tag, no release, no new label, no deleting branches or worktrees the run did not create, no committing the run folder) are rules in each run's `RULES.md`. Every helper follows them. A helper that would need one notes it in its report and continues.
- The six switches in `.ba-orchestration.yml` stay, with the same names. They are now called run rule switches. The prepare skill writes each relaxed rule into the run's `RULES.md` and a line into `DECISIONS.md`.
- `write-project` no longer checks for an active run. `ba_config.py` still refuses a project file that git tracks, so a cloned repository cannot relax the hard stops through a commit.
- To enforce the branch stops for real (push, force-push, merge), use GitHub branch protection or a ruleset. Tags need a tag ruleset. Releases and labels have no such control. The docs say so.

## 0.6.0 (1 Dec 2026)

Set up the orchestration folder and the run guard for each project. Closes item 6 of issue #5 ("projects that push straight to main cannot use the run guard").

- A new skill, `ba-orchestration-setup`, explains why runs need one shared folder, asks where it goes (default `~/Projects/orchestration`), and asks which hard stops the project allows. It confirms, then writes the folder with `README.md` and `QUEUE.md`, and the config files. It runs the dependency check.
- A folder path may not hold a space, a tab, a quote, a backslash, `$` or a backtick (the default folder included), because run commands use it without quotes. Setup adds the `.gitignore` line when git does not ignore the file yet, and refuses a `.gitignore` that is a symbolic link.
- Two config files: the user file `~/.config/ba-orchestration/config.yml` (honours `XDG_CONFIG_HOME`) and the project file `.ba-orchestration.yml` in the main checkout, which setup adds to `.gitignore`. The project file wins over the user file. With no file, nothing changes from 0.5.1.
- `scripts/ba_config.py` reads them with a small YAML subset parser (`key: value`, comments, booleans, strings). An error names the file and the line. It prints the folder (`folder`) and every setting with its source (`show`), and writes the templates (`write-user`, `write-project`, `init-folder`). It never overwrites a file.
- Six guard switches in the project file, all off by default: `allow_push_main`, `allow_merge_main`, `allow_force_push`, `allow_tags`, `allow_releases`, `allow_new_labels`. `gh api` writes stay blocked.
- `run_marker.py write` copies the switches into the marker at the start. The guard reads them from the marker only. A config file that is not valid, tracked by git, or a symbolic link leaves every guard on, with a warning and a note in each block message.
- The guard blocks changes to the project config file and the marker while a run is active, by Bash and by the Write, Edit, MultiEdit and NotebookEdit tools. The hook now matches those tools too. A block message names the switch that would allow the command, and the file.
- The docs and the website say the plugin is built for Claude Code, and why: per-helper models and effort, agent files, resumed helpers and the guard hook. The scripts and the run folder stay portable.
- A refspec that the shell can expand into other refs (`{a,b}`, `?`, `[..]`, `~`, `$`) is blocked as one the guard cannot judge.
- The guard treats a `*` refspec that can match tags as a tag push. Each switch opens only its own rule: a tag pushed onto the main branch still needs `allow_push_main`, deleting the main branch or `--prune` needs `allow_force_push`, and a release that would create or delete a tag also needs `allow_tags`.
- The prepare skill offers setup when no config file exists, and makes the folder with `ba_config.py`. The prepare, run and status skills, the templates and `runs_cost.py` read the folder from the config instead of the fixed `~/Projects/orchestration`.

## 0.5.1 (1 Dec 2026)

Docs, licence and website. No script changes.

- The plugin and the repository have the MIT licence: a `LICENSE` file at the repository root and in the plugin, and `"license": "MIT"` in `plugin.json`.
- The run skill stops when `check_deps.py` cannot read a settings file. It checks for unfilled plugin variables before any script runs. A session-end skill runs only if the computer has one. A sync of the run folders runs only if the user's or the project's rules name one.
- The prepare skill allows at most three planners at the same time, as the `ORCHESTRATOR.md` templates do. It fills the verifier and whole-run rows of the budget table. When the dependency check exits 1, it shows each `enable:` and `warning:` line too. When a settings file cannot be read, it stops with no way to go on, because the run would stop there too.
- The builder agent's review gate starts with the project's author self-check, if it has one, as builder rule 5 in the `RULES.md` template already says. A builder that runs as a subagent still runs that self-check.
- The status skill reads the state files and the lock before the queue, as its own "Sources" section already says.
- The docs are corrected for a public reader. The root README gets a website link, "Before you start", "Your first run", "Update and uninstall" and "What a run will not do". This changelog is new.
- The templates no longer point to a private repository. The run folder README lists `STATE.md`.
- A website for the plugin is in `docs/`, for GitHub Pages.

## 0.5.0 (1 Dec 2026)

Pull request #6: name and check the plugins and tools a run needs.

- A "Requires" section in the plugin README and in each skill names the review plugins and tools a run needs.
- `scripts/check_deps.py` checks them. The prepare and run skills call it at the start, and a run stops when a required item is missing. A section "Skipped review lenses" in `DECISIONS.md` lets a run go on without one.
- A hand-back record lists the tools a helper used (`tools_used`). The check refuses a finished builder record that does not name `ce-code-review` and `fit-review`.
- A builder that runs as a subagent leaves `/ce-code-review` and `/fit-review` to the orchestrator, because the two reviews hang inside a helper.
- `handback.py plan-ready` asks for the "Units and files" table that the verify step reads.

## 0.4.1 (1 Dec 2026)

Part of pull request #3. Corrects the wording of the verifier and the status skill, and names the verifier agent in the layout.

## 0.4.0 (1 Dec 2026)

Pull request #3: verify step, terminal use and free checks.

- A verify step: after a builder opens a pull request, a `ba-run-verifier` helper with a fresh context checks it against the plan. `scripts/plan_coverage.py` compares the files of the pull request with the plan.
- The run and status skills work outside the Claude desktop app, for example in a terminal.
- A sample project and a fixture run folder in `evals/orchestration/`, with checks that start no model.

## 0.3.0 (1 Dec 2026)

Pull request #2: hand-back records, cost report, brief files, run lock and helper state.

- Each helper writes a hand-back record, checked against a schema. The orchestrator makes the `runs.jsonl` line from it with `scripts/handback.py`.
- The cost of each helper is recorded. `scripts/runs_cost.py` prints a cost report. A budget table and a triage file for long builders are added to the templates.
- Each helper gets its brief as a saved file in `briefs/`.
- A run lock (`LOCK`) allows one orchestrator per run. Each helper writes its own state file in `state/`. `scripts/runstate.py` does both.

## 0.2.0 (1 Dec 2026)

Pull request #1: guard orchestrated runs.

- A run guard hook blocks merges, pushes to the main branch, force-pushes, tags, releases and new labels while a run is active. `scripts/run_marker.py` writes and clears the marker that says a run is active.
- The `ba-planner` and `ba-builder` agent files set the model, the effort and a turn cap for each helper.
- At most 3 review fix rounds for a group, and a stop when two rounds in a row make no progress.

## 0.1.0 (30 Nov 2026)

The first version. The marketplace, the plugin manifest, the three skills `ba-orchestration-prepare`, `ba-orchestration-run` and `ba-orchestration-status`, their templates and docs, the tests and CI. The files came from the author's private `better_agentic` repository.

Pull request #4 (1 Dec 2026) changed CI only: the test job runs on Ubuntu 22.04, so Python 3.9 is available.
