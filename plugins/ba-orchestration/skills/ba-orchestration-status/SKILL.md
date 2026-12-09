---
name: ba-orchestration-status
description: Give a short, high-level status of all orchestrated work, from any folder. One line per run (healthy, has a problem, needs you, done), then what is queued and what it waits for, then a few lines of detail per run. It offers more detail on one run at the end. Use when the user says "orchestration status", "what is running", "what is left", "where are we", "what do I still need to start", or "/ba-orchestration-status". Read-only.
model: haiku
effort: low
---

# ba-orchestration-status

Read-only. It changes no file, starts nothing and stops nothing. Run it on the fastest model at `low` effort.
Optional argument: a project name, to show that project only.

## Requires

This skill only reads, so it needs none of these itself. The runs it reports on need them. A `runs.jsonl` line
with a `tools_skipped` entry for `ce-code-review`, `fit-review`, `fit-plan-assist`, `fit-validate-plan` or
`cubic-loop` means a helper skipped a required review. Show it as a problem of that run,
unless the run's `DECISIONS.md` lists that lens under "Skipped review lenses": then it is a known gap, say it in
one line.

| Dependency | Kind | Used for |
|---|---|---|
| compound-engineering | plugin, required | `/ce-code-review` |
| expectation-fit | plugin, required | `/fit-plan-assist`, `/fit-validate-plan`, `/fit-review` |
| cubic | command, required | `cubic review` against the base branch |
| cubic-loop | user skill, required | `/cubic-loop` in local mode |
| Augment context retrieval | MCP server, optional | `codebase-retrieval`. Without it, use exact search (`grep`, `rg`). |

The install commands are in "Requires" in the plugin's `README.md`.

## Model for this turn

The header sets Haiku at `low` for this skill's turn only. The session's own model and effort do not change.

1. Before any other output, read the session's own settings (`mcp__ccd_session_mgmt__get_session` with
   `"self"`, loaded with ToolSearch; skip this outside the desktop app).
2. Say one line: "Using Haiku at `low` for this status check. Your session stays on <model> at <effort>."
   If the model that runs this turn is not Haiku, say the true one instead: "Running on <model>. The skill's
   Haiku setting did not apply here."
3. End the answer with one line: "Back on <model> at <effort> for your next message."

If you cannot read the session's settings (no session tool), say "Using Haiku at `low` for this status check." in
step 2, and skip step 3. The last line then comes from "With no session tool".

Do not change the session's settings with a tool. The header does the switch, and it ends with the turn.

The reader wants an overview they can take in at a glance. Do not list groups, issues or pull requests in the
first answer. Those come only when they ask for detail on one run.

## Sources

The orchestration folder is the path that `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/ba_config.py" folder` prints
(default `~/Projects/orchestration`). A project can set its own folder in its config file; then run the command
with `--cwd <that project>` too. Name the folder you read on the first line after the model line. Exit 1 means a
config file is not valid: say its message in one line, then run the command again with `--cwd ~` (it then reads
the user file only) and read that folder. If that fails too, read the default folder.

Order: the state files and the lock first, then the queue, the run folders, then the pull requests.
Sessions are an extra: use them only when the session tool exists.

**Read the state files first.** For each run folder, run:

```
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/runstate.py" status "<run folder>"
```

It is read-only. It prints the lock with the age of the last sign of life, and one line per helper with its last
moment and its age. The helpers write these files themselves, so use these lines before the worklist. A run
folder with no `LOCK` and no `state/` folder was made by an older version: use the sources below.

Say it in the user's words: a `fresh` lock means the run is running. A `stale` lock means it looks stopped.
`-> skip` means that helper finished. `-> continue` means it has not finished.

1. `<orchestration folder>/QUEUE.md`: every run and brief, its status and its start command.
2. For each run folder under `<orchestration folder>/<project>/`: the status column of
   `WORKLIST.md`, the newest change time of any file in the folder, and if `reports/SUMMARY.md` exists.
3. Sessions. In the desktop app, load `mcp__ccd_session_mgmt__list_sessions` with ToolSearch and call it. Match a
   session to a run by its title (`Orchestrator: <project> <run>`, `<project> <group>: plan` or `: build`,
   `ba-orchestration-run ...`) or its branch. If the session tool is missing, skip sources 3 and 4. The
   other sources give a full answer: see "With no session tool".

4. **The live state of each run.** The files are only as fresh as the last time the orchestrator wrote them, and
   a helper that runs inside the orchestrator session is not in the session list. So for each session that
   matches a run, read its last messages (`mcp__ccd_session_mgmt__list_events`, limit 8; a smaller limit can
   return nothing). Take from them what it does now and what it waits for.
5. **Open pull requests of each run:** one `gh pr list` call for each project, with the checks. A group that
   says `building` in the worklist and has a pull request on GitHub is in review, not in build.

Read the files with shell commands in one or two calls.

When the files and the live state disagree, trust the live state, and say so in one line: "The worklist says
X. The session says Y." Say how old each source is. Never present a file status as the current state without
its age.

## Is a run healthy? Decide with care

`isRunning: false` does NOT mean a run stopped. An orchestrator is idle between turns while its helpers work, and
the flag changes from second to second. Never report "stopped" from that flag alone.

A run is **running and healthy** when any one of these is true:

- `runstate.py status` says its lock is `fresh`.
- Its orchestrator session or one of its helper sessions has `isRunning: true`.
- Its orchestrator session has `lastActivityAt` within the last 20 minutes.
- A file in its run folder changed within the last 30 minutes.

A run is **quiet** (not "stopped") when none is true but its last activity is under 2 hours old. Say how long
it has been quiet.

A run **has a problem** only when there is evidence:

- No session activity and no file change for more than 2 hours, while `QUEUE.md` says `running`.
- Its session is waiting for the user.
- A group is `blocked`.
- Its session no longer exists and the worklist is not finished.

When you are not sure, say "quiet" and give the times. Do not guess.

A `verified #N` group waits for the merge. It is not a problem. A group that needs a fix or is not verified is not
a problem while the run is running. When the run has ended with a row that says "final", the run needs the user: mark
it `YOU`.

A run that waits for the usage limit is not a problem. Its `QUEUE.md` row says `waiting (limit until <date>)`, and
`runstate.py status` prints a `limit:` line that ends with `-> wait` while the limit holds. Read the lock first. A
fresh lock wins: the run works on other groups, so say that and "<model> is limited until <date>". With no fresh
lock and a date that is not passed, mark the run `QUIET` and say "waits for the usage limit until <date>": first how
long that is from now, then the date in local time (if you do not know the local zone, give the UTC time with the
word "UTC"). When the `limit:` line holds "reset time not given", say "the reset time is not known, next check
<time>" instead. With no fresh lock and a passed date, the user can start the run again: mark it `YOU` and say "the
usage limit is reset: start the run again". A line `limit: unreadable` means the `LIMIT` file is broken: say so, and
take the date from the row.

A `parked` group is not a problem. It needs the user: mark the run `YOU`, also while the run is running. The
question and its default are in "Parked (the run waits for David)" in the run's `DECISIONS.md`. A row there with no
answer counts as parked too. `YOU` wins over `QUIET`: when a run also waits for the usage limit, name both in its
line.

### With no session tool

Outside the desktop app there is no session list. Use the rules above that need no session: the lock and helper lines of `runstate.py status`, the file times, `QUEUE.md`, and a `blocked` group. Read "session activity" as "a sign of life in `runstate.py status`".

- Skip the two rules that need a session ("waiting for the user", "session no longer exists").
- Never say that a run has a problem because you cannot see its session.
- End the answer with one line, in place of the "Back on" line: "Sessions are not visible here. This status comes from the run files, the lock and the pull requests."

## Output

### 1. Overview

One line for each run or brief that has started, in `QUEUE.md` order. No table, no heading clutter:

`<mark> <project> <run name>: <state in a few words>`

- Marks: `OK` running and healthy, `QUIET` quiet, `YOU` needs you, `PROBLEM`, `DONE`.
- State examples: "running, 3 of 6 groups have a pull request, last activity 4 minutes ago",
  "needs your answer: build the plan?", "no activity for 3 hours", "running, 2 of 4 groups verified",
  "waits for the usage limit until 7 Dec, 10:00 (in 4 days)", "needs your answer: 1 parked group".
- In the desktop app, make the run name a link to its orchestrator session: `[name](#<sessionId>)`.

### 2. Queued

One line for each `waiting` row: what it is, and what it waits for. Mark the ones that can start now with
"can start now". Give no commands here. For a row that says `waiting (limit until <date>)`, write "waits for the
usage limit until <date>", and "can start now" when that date is passed. Also write "can start now" before that
date when rule 7 of `QUEUE.md` allows it: the run's next work needs no limited model (for example a group whose
"Plan fallback" cell in its `WORKLIST.md` names a model that no limit holds), and, when that work is planning, no
other run is planning.

### 3. A little more on each

For each line in the overview, two to four short lines:

- Where it is in its work (planning, building, closing), as a count: groups done out of the total.
- Say the age of each source you used: the lock, the newest helper state, `WORKLIST.md`, the session.
- What it does now, if a session is running.
- What it needs from the user, if anything, with the exact reply or the folder to open.
- For a problem: the evidence, in one line.
- A `needs-fix #N` group: the open points from `reports/<group>-verify.md`, and what the user can do: merge it as it
  is, or tell an agent to fix the open points on the branch. A `pr-open #N` group with "not verified": the reason,
  and what the user can do: read the pull request and merge it, or (not for "no plan") tell an agent to verify it
  again.
- A `parked` group: the question, the default, how many questions have an answer, and how to answer: write
  `default`, `skip` or your own words in the "David's answer" cell of `DECISIONS.md`, then start the run again.

Leave out group names, issue numbers and pull request numbers, unless one is the thing the user must act on.

### 4. Start commands

Only for rows that can start now: the folder to run it from, the model and effort, and the command in its own
fenced block. Outside the desktop app, give the terminal line from "Start command" in the run's `ORCHESTRATOR.md`,
if it has one.

### 5. Offer more detail

End by asking which run they want more detail on. Use the question tool when the session has one, with one option
for each run, and put runs with a problem first. Otherwise ask in one line.

## When they pick a run: the detail view

Read that run's `WORKLIST.md`, `DECISIONS.md`, `reports/SUMMARY.md`, `runs.jsonl` and its open pull requests
(`gh pr list` for the project's repository). Then show:

1. One table: group, issues, status, pull request with its checks, session (only when the session tool exists).
2. Parked questions first. Then the open decisions, and the choices the run took.
3. For a problem: what the evidence is, and the smallest step to fix it.

## Never end a session from here

This skill is read-only. If a run looks finished or stuck, say so. Do not archive its session. Tell the user to
end that session from inside it (with their session-end skill, if they have one).

## Rules

- Use the run names from the folders and the group ids from `WORKLIST.md`. Invent no other labels.
- Give absolute paths.
- Say what you could not check.
- The whole first answer fits on one screen. If it does not, cut section 3 down first.
