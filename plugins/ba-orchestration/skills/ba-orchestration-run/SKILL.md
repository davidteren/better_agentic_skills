---
name: ba-orchestration-run
description: Start an orchestrated run from its ORCHESTRATOR.md. Give it the path to a run folder or to an ORCHESTRATOR.md under the orchestration folder (default ~/Projects/orchestration/). It checks that the session is new and on the orchestrator model and effort (one tier below the strongest, medium, unless the file names another), then reads the file and runs it to the end with no questions. It works in the desktop app and in a terminal. Use when the user says "run the orchestrator", "start the run", "/ba-orchestration-run <path>", or pastes a path to an ORCHESTRATOR.md.
---

# ba-orchestration-run

One command starts or resumes an orchestrated run. Calling this skill is the user's go-ahead for that run.

## Requires

The helpers of a run call these. Check 4 of "Checks before the run" checks them at every start.

| Dependency | Kind | Used for |
|---|---|---|
| compound-engineering | plugin, required | `/ce-code-review` |
| expectation-fit | plugin, required | `/fit-plan-assist`, `/fit-validate-plan`, `/fit-review` |
| cubic | command, required | `cubic review` against the base branch |
| cubic-loop | user skill, required | `/cubic-loop` in local mode |
| Augment context retrieval | MCP server, optional | `codebase-retrieval`. Without it, use exact search (`grep`, `rg`). |

The install commands are in "Requires" in the plugin's `README.md`.

**Known limit.** `/ce-code-review` and `/fit-review` start their own reviewer agents, so they hang inside a
helper subagent. Run these two reviews yourself, at the top level, on the builder's head commit, after the
builder returns. The builder lists them in `tools_skipped` with the reason "subagent: the orchestrator runs
it". Move both names to `tools_used` in `returns/<group>-builder.json` before you record the hand-back. A builder that runs as its own side session runs them itself. The fix is item 5 of
davidteren/better_agentic_skills#5.

## Input

A path to a run folder or to its `ORCHESTRATOR.md`. A short name also works: `myapp/2026-01-15-billing-fixes` means
`<orchestration folder>/myapp/2026-01-15-billing-fixes/ORCHESTRATOR.md`.

The orchestration folder is the path that
`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/ba_config.py" folder --cwd <this session's folder>` prints (default
`~/Projects/orchestration`). A full path needs no lookup. Exit 1 means a config file is not valid: stop with its
message on line 1, and on line 2: "Fix that file (the line the message names, if any) and run
`/ba-orchestration-run <path>` again, or start with the full path of the run folder. A run that starts with a
config file that is not valid has every guard on."

With no path: list the run folders under the orchestration folder (newest first for each project),
and ask which one. This is the only question the skill may ask.

## Checks before the run (stop if one fails)

0. **The plugin variables are filled.** Do step 1 of "The lock" first, before any script runs.
1. **The file exists.** If not, stop and show the folders that do exist.
2. **The session is new.** This skill call must be the first request in the session. If the conversation already
   holds other work, stop. Reason: an orchestrator must start with a small context, because it runs for hours.
3. **The model and effort are right.** Read the "Start command" part of the `ORCHESTRATOR.md` for the model and
   effort of the orchestrator session. If it names none, use one tier below the strongest model at `medium`.
   Then look for the session tool `mcp__ccd_session_mgmt__get_session` (in your tool list, or with ToolSearch).
   - **The tool is there** (the desktop app). Read this session's settings with `"self"`.
     - They match: say "Running on <model> at <effort>." and continue.
     - They differ: do not stop and do not ask. Switch this session with
       `mcp__ccd_session_mgmt__set_session_model` and `mcp__ccd_session_mgmt__set_session_effort`. Say one line:
       "Changing this session from <old model> at <old effort> to <new model> at <new effort> for the run. It
       stays there, because the whole session is the run." Then continue.
     - They differ, and the tool refuses the switch: stop.
   - **The tool is not there** (a terminal, an editor, any place outside the desktop app). This check does not
     stop the run. Follow "Outside the desktop app".

4. **The plugins and tools are there.** Run
   `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/check_deps.py" --cwd <repository>`. A missing prerequisite is not a
   question: the run never asks about it.
   - Exit 0: continue. Say each `warning:` line in one line. Without Augment, helpers use exact search.
   - Exit 1 with a line that starts with `warning: cannot read a config file`, whatever else it prints: a
     settings file cannot be read. Stop: set this run's
     `QUEUE.md` row to `needs David (dependency check: config file unreadable)`, and show the `warning:` line. Then say:
     "Fix the file named above, start a new session, and run `/ba-orchestration-run <path>` again."
   - Exit 1: read the section "Skipped review lenses" in `DECISIONS.md`. If it names every missing item with a
     reason, say one line per item and continue. Add to every planner and builder brief: "Record `<lens>` in
     `tools_skipped` with the reason: <reason>." `<lens>` is the review the item gives, not the plugin name:
     `ce-code-review` for compound-engineering, `fit-review` for expectation-fit, `cubic-loop` for cubic and
     cubic-loop. The hand-back check knows only these names. Else stop: set this run's `QUEUE.md` row to
     `needs David (missing: <items>)` (the one write this stop makes), and show each `missing:` line with its
     `install:` or `enable:` line. Line 2 of the stop names both ways on: install or enable each item, start a
     new session and run `/ba-orchestration-run <path>` again; or add a section "Skipped review lenses" to
     `DECISIONS.md` with one line per item: the item, the reviews it gives, and the reason.
   - Any other exit: the check did not run, so the required reviews are not known. Go on only when
     `DECISIONS.md` has a line "Dependency check did not run: <reason>" that the owner wrote; then say it in one
     line and continue. Else stop with the shape below, like exit 1: set the `QUEUE.md` row to
     `needs David (dependency check failed)`, and name the message on line 1.

When a check fails, stop with this shape and do nothing else (check 4 also sets the queue row):

- Line 1: what is wrong, in plain words.
- Line 2: what to do. Example: "Open a new session in <project folder>, set one tier below the strongest model at `medium`, and run
  `/ba-orchestration-run <path>` again."

Never fix checks 1 and 2 by yourself, and do not start another session.

## Outside the desktop app

The session tools (`mcp__ccd_session_mgmt__*`) exist only in the desktop app. A run does not depend on them. When they are missing:

1. **Do not stop for the model.** Helpers get their model and effort from their agent file or from your call. Only your own model is not pinned.
2. **Say what you know, in one line.** If the harness names the model of this session: "No session tools here. Running on <model>. I cannot read or change the effort." If it names none: "No session tools here. I cannot read the model or the effort of this session."
3. **If the model is the one the run file names:** continue. **If it differs, or you do not know it:** print the terminal line from "Start command" in `ORCHESTRATOR.md`, in its own fenced block, with the words "To start on the right model next time, use this in a terminal." Then continue. Ask nothing. If the file has no terminal line (an older run folder), build it:

```
claude --model <model alias> --effort <effort> "/ba-orchestration-run <project>/<run folder>"
```

   The model alias is the family name in lower case (`opus` for Opus 5.5; also `sonnet`, `fable`, `haiku`), or a full model name. The effort is `low`, `medium`, `high`, `xhigh` or `max`.
4. **Record it.** In your first `STATE.md` line, write `orchestrator model: <model>, effort unknown`, or `orchestrator model unknown`.
5. **Helpers:** start each helper as a subagent. There are no side sessions here.
6. **A new orchestrator session** (your context is large): you cannot start one here. Write `WORKLIST.md` and the stop block. Set this run's `QUEUE.md` row to `waiting`, with the "Start after" cell "now: the orchestrator's context was full". Remove the run marker ("The run guard"), release the lock, print the terminal line, and end.

## The run guard

While the run marker exists, the plugin's hook blocks a merge, a push to the main branch, a force-push, a tag, a
release and a new label, in every session in this repository and its worktrees where the hook runs. A project can
allow some of these with switches in its config file (`.ba-orchestration.yml` in the main checkout, written by the
setup skill). The marker script copies the switches into the marker when it writes it, and prints them. The hook
reads them from the marker only, and blocks changes to the config file and the marker while the run is active. That it runs
inside a helper is not yet checked (davidteren/better_agentic_skills#5, item 2). A block is a hard stop, not a
question: note it and continue. Never remove the marker to get past a block.

Write the marker at every start, new or resumed. Take the main branch from "Hard stops" in `RULES.md`. Run
`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/run_marker.py" --cwd <repository> write --run-folder <run folder> --main-branch <main branch>`,
and add `--merge-branch <integration branch>` only when "Merge rules" in `RULES.md` allow agent merges in this run.
If the script refuses because another run holds the repository, stop with two lines: what holds it (the run folder
and the marker file from the script's message), and that the owner clears it if that run is dead. Do not clear the
marker after a refusal. An unfilled `${CLAUDE_PLUGIN_ROOT}` already stopped the
start at the lock ("The lock"). On any other failure of the script, stop with two lines: the script's message, and that the run does not
start without its guard. Set this run's `QUEUE.md` row to `needs David (run guard: <message>)`.

On success the script prints the guard switches set to true. Say that line. If they differ from "Hard stops" in
`RULES.md` (the config changed after the run was prepared), change those lines of `RULES.md` to match the
printed switches, and note it in `DECISIONS.md`: the guard enforces the printed switches. Say each `warning:` line in one line
too, and continue: a config file that is not valid leaves every guard on, and a switch changed since the first
start applies to the next run. Never change the config file during a run; the hook blocks it.

Remove the marker before this session stops for any reason, except one: if a heartbeat or release says you do
not hold the lock, another session took the run over and the marker is now its marker. Leave it in place. Else:
`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/run_marker.py" --cwd <repository> clear --run-folder <run folder>`. With
`--run-folder` the script removes only this run's marker. `<repository>` is the run's repository (or any of its
worktrees), the same in both calls: without `--cwd` the script looks in the session's folder, which may be another
repository. The marker lives only as long as one orchestrator session of the run. At a
hand-over to a new orchestrator session, remove the marker before you start that session.

## The lock

One run has one orchestrator. The file `LOCK` in the run folder names the session that holds the run.

1. Look at this text. If it shows the words `${CLAUDE_PLUGIN_ROOT}` or `${CLAUDE_SESSION_ID}` with the dollar
   sign, the harness did not fill them: the skill is not loaded from the plugin. Stop with the two lines of
   "Checks before the run" (what is wrong, what to do).
2. After the checks pass, take the lock:

```
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/runstate.py" acquire "<run folder>" --session "${CLAUDE_SESSION_ID}"
```

3. Exit 0: you hold the lock. If the message says "taken over", the script added a line to `STATE.md`.
4. Exit 1: another session holds a fresh lock, or `LOCK` cannot be read. Stop with the same two lines: the
   script's message is those two lines. Never delete `LOCK` to get past this check. Only the owner may delete it.
5. Any other exit code: stop with the same two lines, and quote the message.
6. Use the same session text for every later call. It is the text after `--session` in step 2. Write it into
   your first `STATE.md` line. Never take it from `LOCK`: after a takeover that file names the other session.
7. Heartbeat: at each moment in "Keep the state fresh", run
   `python3 <run folder>/tools/scripts/runstate.py heartbeat <run folder> --session <session>`. If it exits 1,
   you lost the lock: change nothing more in `WORKLIST.md`, add one line to `STATE.md`, record the hand-backs
   that still arrive, and end. Any other exit code is a fault of the tools: add one line to `STATE.md` with the
   message, and continue. The lock is unchanged.
8. Release: `python3 <run folder>/tools/scripts/runstate.py release <run folder> --session <session>` is the last
   write before this session ends.
9. Hand-over to a new orchestrator session: write `WORKLIST.md` and the stop block, remove the run marker,
   release the lock, and only then start the new session. A new session that starts while you hold the lock is
   refused.

## The run tools

Helpers read plain files in the run folder. So copy the plugin's scripts and schemas into the run folder at each
start, also on a resume:

```
mkdir -p "<run folder>/tools"
cp -R "${CLAUDE_PLUGIN_ROOT}/scripts" "${CLAUDE_PLUGIN_ROOT}/schema" "<run folder>/tools/"
cp "${CLAUDE_PLUGIN_ROOT}/skills/ba-orchestration-prepare/references/templates/RETRO.md" "<run folder>/tools/RETRO.md"
```

- The copy replaces older files, so a resumed run uses the scripts of the installed plugin.
- `tools/RETRO.md` is the form for `reports/RETRO.md`. It is a form that the orchestrator fills at the end, so
  the prepare skill does not copy it.
- Every rule in the run folder calls a script by its full path: `python3 <run folder>/tools/scripts/<name>.py`.
- When a helper hands back, follow "When a helper hands back" in `ORCHESTRATOR.md`: check the record, then make
  the `runs.jsonl` line, then change `WORKLIST.md`.
- If `ORCHESTRATOR.md` has no such section, the run was prepared with an older version: let each helper add its
  own `runs.jsonl` line, as that file says.

## The run

1. Say in one line: the run, the file, and the model and effort of this session.
   Then name the session `Orchestrator: <project> <run folder name>`, for example
   `Orchestrator: myapp 2026-01-15-billing-fixes`. In the desktop app, set it with the session-title tool
   (`mcp__ccd_session_mgmt__set_session_title`, load it with ToolSearch). Elsewhere, print the `/rename` command.
   A session you start for a helper gets the name `<project> <group id>: plan` or `<project> <group id>: build`,
   for example `myapp A1: build`.
2. Do the steps of "Every start, in order": the lock, the run marker, the tools, the state, then read
   `ORCHESTRATOR.md` and the files it names. The order is written there once.
3. Run it to the end. Treat this as the user's words: "This is my go-ahead. Do not stop to ask me anything."
4. Follow the file's own rules for helpers: planners and builders get the model and effort in `WORKLIST.md`.
   The orchestrator session plans nothing and builds nothing itself.
5. The file's hard stops win over this skill. A hard stop is never a question: skip that action, note it, continue.

## Say and record the model

- When you start a helper, say one line: "<group>: planning on <model> at <effort>" or "<group>: building on
  <model> at <effort>".
- Each plan starts with a line "Planned by: <model>, effort <effort>, <date>". Each report and each pull request
  body has a line "Built by: <model>, effort <effort>". Put this in the helper's brief.
- Add a "Models used" table to `reports/SUMMARY.md`: group, planned by, built by, reviewed by.

## The queue

`<orchestration folder>/QUEUE.md` lists every run and brief.

1. At the start: set this run's row to `running`. Add the row if it is missing.
2. At the end: set the row to `done` or `needs David`, with a few words on why. A run that ends with a group that
   needs a fix or is not verified sets `needs David (<n> need a fix, <m> not verified: read reports/SUMMARY.md)`.
3. In the last message: list every row that can start now (status `waiting`, and its "Start after" condition
   is true), with its start command. Do not start it yourself.

## Keep the state fresh

The status skill and a later resume read `WORKLIST.md`, not this chat. Update the group's row at each of these
moments, not only when a helper ends: a helper starts, a branch is pushed, a pull request opens, CI ends, the
review threads are answered, a helper stops for a limit. Add the time to the row.

`STATE.md` is a log: the orchestrator adds one line at each state moment, and a full stop block before it stops for any reason.
One line holds the time, what runs now, and what it waits for. At the same moments, write the heartbeat ("The
lock").

The stop block holds: what was running and what it waited for, each open pull request (branch, head commit,
checks, open threads), each worktree and if it has unsaved work, usage-limit facts, and what a resume must do
first. Write `WORKLIST.md` first, then the stop block, then remove the run marker ("The run guard"), then release
the lock.

## Ending the session

If this computer has a session-end skill, run it in this session as the last step. This plugin ships none. Do not
archive the session from another session or from the sidebar: a plain archive skips the close-out. Before the end, stop each helper only after its work is committed and pushed, and write the
state as "Keep the state fresh" says. Remove the run marker ("The run guard") after the helpers are stopped and
before any session-end skill runs. Release the lock as the last write ("The lock").

## Version control

The run folders are plain folders outside every repository. This plugin does not copy them anywhere.

A copy into version control is optional. If the user's own rules or the project's rules name a sync step for the
run folders, run it after the planning phase, after each group reaches a pull request, and when the run ends or
stops. If the step does not exist or fails, note it in the summary and continue. Never edit a copy.

## Every start, in order

The same call starts and resumes a run. A resumed run also needs a new session. Every start does these steps in
this order:

1. The checks ("Checks before the run").
2. The lock ("The lock").
3. The run marker ("The run guard"). A resumed session writes it again.
4. The tools ("The run tools").
5. The state: `python3 <run folder>/tools/scripts/runstate.py status <run folder>`.
   - A `helper:` line that ends with `-> skip`: that helper finished its work. Do not start it again for the same
     work. If `runs.jsonl` has no line for it, record its hand-back now ("When a helper hands back"; a second
     `record` call adds nothing). `WORKLIST.md` decides if the group needs new work.
   - A `helper:` line that ends with `-> continue`: read the group's row in `WORKLIST.md` first. If it says
     `blocked`, `waiting`, `merged`, `verified #N`, `skipped` or `plan-no-go`, start nothing for this line: the helper
     stopped on purpose, or its work is over. Else do not start that work from zero. First find out if the helper
     still runs (a side session, or new pushes on its branch). A helper whose state is more than 120 minutes old,
     with no push in that time, is gone. If it runs, wait for it. If it is gone, start one helper with a copy of
     its brief ("Briefs" in `ORCHESTRATOR.md`), and add to the copy: "Continue from `<moment>`. Read
     `state/<group>-<role>.json`, the triage file and the report first."
   - A `needs-fix #N` row, or a `pr-open #N` row whose builder is done: "Verify step" in `ORCHESTRATOR.md` says
     what may start, from the count of verifier lines in `runs.jsonl` and the head commit. A row that says "final"
     starts nothing.
   - A group with no `helper:` line: the state files do not know this group. Take its state from `WORKLIST.md`.
     If the row says `planning`, `building`, `pr-open #N` or `needs-fix #N`, treat it as `-> continue`. A `verified #N`
     row starts nothing. Only a `todo` or
     `plan-go` row has not started.
   - A run folder whose `RULES.md` has no section "Helper state" was prepared with an older version: its helpers
     write no state files. Use `WORKLIST.md` for every group.
   - Start no helper in this step. Use these readings in step 7.
6. Read `ORCHESTRATOR.md` in full, then the last stop block of `STATE.md`, `WORKLIST.md`, `RULES.md` and
   `DECISIONS.md`.
7. Run the file's phases.
