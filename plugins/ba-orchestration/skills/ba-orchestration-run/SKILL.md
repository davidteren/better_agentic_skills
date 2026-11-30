---
name: ba-orchestration-run
description: Start an orchestrated run from its ORCHESTRATOR.md. Give it the path to a run folder or to an ORCHESTRATOR.md under ~/Projects/orchestration/. It checks that the session is new and on the orchestrator model and effort (one tier below the strongest, medium, unless the file names another), then reads the file and runs it to the end with no questions. Use when the user says "run the orchestrator", "start the run", "/ba-orchestration-run <path>", or pastes a path to an ORCHESTRATOR.md.
---

# ba-orchestration-run

One command starts or resumes an orchestrated run. Calling this skill is David's go-ahead for that run.

## Input

A path to a run folder or to its `ORCHESTRATOR.md`. A short name also works: `myapp/2026-01-15-billing-fixes` means
`~/Projects/orchestration/myapp/2026-01-15-billing-fixes/ORCHESTRATOR.md`.

With no path: list the run folders under `~/Projects/orchestration/` (newest first for each project),
and ask which one. This is the only question the skill may ask.

## Checks before the run (stop if one fails)

1. **The file exists.** If not, stop and show the folders that do exist.
2. **The session is new.** This skill call must be the first request in the session. If the conversation already
   holds other work, stop. Reason: an orchestrator must start with a small context, because it runs for hours.
3. **The model and effort are right.** Read the "Start command" part of the `ORCHESTRATOR.md` for the model and
   effort of the orchestrator session. If it names none, use one tier below the strongest model at `medium`. Read this session's own
   settings (`mcp__ccd_session_mgmt__get_session` with `"self"`, loaded with ToolSearch).
   - They match: say "Running on <model> at <effort>." and continue.
   - They differ, in the desktop app: do not stop and do not ask. Switch this session with
     `mcp__ccd_session_mgmt__set_session_model` and `mcp__ccd_session_mgmt__set_session_effort`. Say one line:
     "Changing this session from <old model> at <old effort> to <new model> at <new effort> for the run. It
     stays there, because the whole session is the run." Then continue.
   - They differ, and you cannot switch (outside the desktop app, or the tool refuses): stop.

When a check fails, stop with this shape and do nothing else:

- Line 1: what is wrong, in plain words.
- Line 2: what to do. Example: "Open a new session in <project folder>, set one tier below the strongest model at `medium`, and run
  `/ba-orchestration-run <path>` again."

Never fix checks 1 and 2 by yourself, and do not start another session.

## The run guard

While the run marker exists, the plugin's hook blocks a merge, a push to the main branch, a force-push, a tag, a
release and a new label, in every session in this repository and its worktrees. A block is a hard stop, not a
question: note it and continue. Never remove the marker to get past a block.

Write the marker at every start, new or resumed. Take the main branch from "Hard stops" in `RULES.md`. Run
`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/run_marker.py" write --run-folder <run folder> --main-branch <main branch>`,
and add `--merge-branch <integration branch>` only when "Merge rules" in `RULES.md` allow agent merges in this run.
If the script refuses because another run holds the repository, stop with two lines: what holds it (the run folder
and the marker file from the script's message), and that the owner clears it if that run is dead. Do not clear the
marker after a refusal. If the path still shows the text `${CLAUDE_PLUGIN_ROOT}`, or the script is missing, the
guard is not installed: add the line `Run guard: off (plugin not loaded)` to `STATE.md`, say it in one line, and
continue. On any other failure of the script, add `Run guard: off` with the script's message to `STATE.md`, and
continue.

Remove the marker before this session stops for any reason:
`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/run_marker.py" clear --run-folder <run folder>`. With `--run-folder` the
script removes only this run's marker. The marker lives only as long as one orchestrator session of the run. At a
hand-over to a new orchestrator session, remove the marker before you start that session.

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
2. Read the `ORCHESTRATOR.md` in full, then the files it names (`WORKLIST.md`, `RULES.md`, `DECISIONS.md`).
3. Write the run marker ("The run guard").
4. Run it to the end. Treat this as David's words: "This is my go-ahead. Do not stop to ask me anything."
5. Follow the file's own rules for helpers: planners and builders get the model and effort in `WORKLIST.md`.
   The orchestrator session plans nothing and builds nothing itself.
6. The file's hard stops win over this skill. A hard stop is never a question: skip that action, note it, continue.

## Say and record the model

- When you start a helper, say one line: "<group>: planning on <model> at <effort>" or "<group>: building on
  <model> at <effort>".
- Each plan starts with a line "Planned by: <model>, effort <effort>, <date>". Each report and each pull request
  body has a line "Built by: <model>, effort <effort>". Put this in the helper's brief.
- Add a "Models used" table to `reports/SUMMARY.md`: group, planned by, built by, reviewed by.

## The queue

`~/Projects/orchestration/QUEUE.md` lists every run and brief.

1. At the start: set this run's row to `running`. Add the row if it is missing.
2. At the end: set the row to `done` or `needs David`, with a few words on why.
3. In the last message: list every row that can start now (status `waiting`, and its "Start after" condition
   is true), with its start command. Do not start it yourself.

## Keep the state fresh

The status skill and a later resume read `WORKLIST.md`, not this chat. Update the group's row at each of these
moments, not only when a helper ends: a helper starts, a branch is pushed, a pull request opens, CI ends, the
review threads are answered, a helper stops for a limit. Add the time to the row. Also write one line to
`STATE.md` in the run folder each time: the time, what runs now, and what it waits for.

Before you stop for any reason, write the full state to `WORKLIST.md` and `STATE.md` first.

Remove the run marker as the last step before any stop ("The run guard").

## Ending the session

End this session with the session-end skill, run in this session, as the last step. Do not archive it from
another session or from the sidebar: a plain archive skips the close-out, the memory save, the stats record and
the worktree removal. Before the end, stop each helper only after its work is committed and pushed, and write the
state as "Keep the state fresh" says. Remove the run marker ("The run guard") after the helpers are stopped and
before the session-end skill runs.

## Version control

The run folders are plain folders outside every repository. This plugin does not copy them anywhere.

A copy into version control is optional. The owner's `better_agentic` repository has its own sync tool for that,
and owns it. If that checkout and its sync tool exist on this computer, run it after the planning phase, after
each group reaches a pull request, and when the run ends or stops. If they do not exist, or the sync fails, note
it in the summary and continue. Never edit a copy.

## Resume

The same call resumes a run. A resumed run also needs a new session. The orchestrator reads `WORKLIST.md` and
continues from the status of each group. A resumed session writes the run marker again ("The run guard").
