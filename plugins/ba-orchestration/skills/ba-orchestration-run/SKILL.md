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

## The run

1. Say in one line: the run, the file, and the model and effort of this session.
   Then name the session `Orchestrator: <project> <run folder name>`, for example
   `Orchestrator: myapp 2026-01-15-billing-fixes`. In the desktop app, set it with the session-title tool
   (`mcp__ccd_session_mgmt__set_session_title`, load it with ToolSearch). Elsewhere, print the `/rename` command.
   A session you start for a helper gets the name `<project> <group id>: plan` or `<project> <group id>: build`,
   for example `myapp A1: build`.
2. Read the `ORCHESTRATOR.md` in full, then the files it names (`WORKLIST.md`, `RULES.md`, `DECISIONS.md`).
3. Run it to the end. Treat this as David's words: "This is my go-ahead. Do not stop to ask me anything."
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

## Ending the session

End this session with the session-end skill, run in this session, as the last step. Do not archive it from
another session or from the sidebar: a plain archive skips the close-out, the memory save, the stats record and
the worktree removal. Before the end, stop each helper only after its work is committed and pushed, and write the
state as "Keep the state fresh" says.

## Version control

The run folders are plain folders outside every repository. A copy goes into the better_agentic repository, in
`machines/<name>/orchestration/`, so every computer can read the runs.

Run `python3 tools/sync_orchestration.py` in the better_agentic checkout (this skill's own files are in it): after
the planning phase, after each group reaches a pull request, and when the run ends or stops. It copies, commits
and pushes. If it fails, note it in the summary and continue. Never edit the copy in the repository.

## Resume

The same call resumes a run. A resumed run also needs a new session. The orchestrator reads `WORKLIST.md` and
continues from the status of each group.
