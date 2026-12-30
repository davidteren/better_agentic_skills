---
name: ba-orchestration-run
description: Start an orchestrated run from its ORCHESTRATOR.md. Give it the path to a run folder or to an ORCHESTRATOR.md under the orchestration folder (default ~/Projects/orchestration/). It checks that the session is new and on the orchestrator model and effort (one tier below the strongest, medium, unless the file names another), then reads the file and runs it to the end. It asks at most one question, at the start: how to plan when the usage of the planning model is low or out. It works in the desktop app and in a terminal. Use when the user says "run the orchestrator", "start the run", "/ba-orchestration-run <path>", or pastes a path to an ORCHESTRATOR.md.
---

# ba-orchestration-run

One command starts or resumes an orchestrated run. Calling this skill is the user's go-ahead for that run.

## Requires

The helpers of a run call these. Check 5 of "Checks before the run" checks them at every start.

| Dependency | Kind | Used for |
|---|---|---|
| compound-engineering | plugin, required | `/ce-code-review` |
| expectation-fit | plugin, required | `/fit-plan-assist`, `/fit-validate-plan`, `/fit-review` |
| cubic | command, required | `cubic review` against the base branch |
| cubic-loop | user skill, required | `/cubic-loop` in local mode |
| Augment context retrieval | MCP server, optional | `codebase-retrieval`. Without it, use exact search (`grep`, `rg`). |

With a `review_lenses` list of your own, the run does not need the items of a default lens that is not in the
list, unless a stage of the run uses that skill. A lens in the list that is not a default lens must be an
installed skill. `check_deps.py --run` names what the run needs.

The install commands are in "Requires" in the plugin's `README.md`.

**Review gate.** A builder subagent pushes the branch and returns. It does not open the pull request. It does
not run `/ce-code-review` or `/fit-review` (they hang inside a helper) and lists them in `tools_skipped` with
the reason "subagent: the orchestrator runs it". It lists `cubic-loop` there too, with the reason "builder:
runs after the orchestrator's findings". Its helper state for this return is `branch-pushed`, not `done`. Do
not record that line yet. Run only the reviews that carry the subagent reason. A review that "Skipped review
lenses" in `DECISIONS.md` waives keeps its skip and is not run. The same holds for a review that a routine group
leaves out, but only while the group is routine: when it becomes full, run that review ("Routine and full groups" in
`RULES.md`, when the run has that section). Load `mcp__ccd_session_mgmt__set_session_model`
and `mcp__ccd_session_mgmt__set_session_effort` with ToolSearch, switch this session to the gate model and effort
("The gate model" below), and run those reviews on the builder's pushed head with the judging call of `/ba-orchestration-gate`. Builder
rule 5 in `RULES.md` gives each call in full. That skill holds the lenses and their order, and it writes the gate record.
Do not run `/cubic-loop` yourself: it edits and commits, and the builder owns every commit. Send the
builder the path of the gate report, not the findings: a finding in a message stays in this session to the end of the
run. The builder reads the report and the findings files that it names, applies the findings in its worktree, runs
the builder call of rule 5 there, and returns.
The commits that apply the findings are reviewed by `/cubic-loop` only. Then run the record check,
`gate_record.py check`, as "When a helper hands back" in `ORCHESTRATOR.md` says. When the check says that no lens looked
at the pushed head, or when the commits after the judging reviews are large, run the judging call a second time: the
bullet "The judging reviews, a second time" in that section says when. If `ORCHESTRATOR.md` has no bullet with that
name, the run was prepared before 0.11.2: run no second judging call, and follow its own rules for a check that refuses.
One exception: when its `RULES.md` has the section "Routine and full groups", the group is routine, and no lens looked at
the pushed head, make the judging call one more time on that head, with the same `skip:`.
When still no lens looked at the pushed head of such a run, write in `reports/SUMMARY.md`:
"in a session on the gate model and effort, run the gate at the top level on <head> with base:<base branch> lenses:judging run:<run folder>". Add
`skip:<lens>=<reason>` to that text for a judging lens that `DECISIONS.md` waives. When it waives each judging
lens, name no gate call: write that the owner must take back one waiver first. In a routine group, also add it for
each judging lens that the group leaves out.
No pull request opens until that check exits 0. If `RULES.md` in the run folder does not name
`/ba-orchestration-gate`, the run was prepared with an older version: follow its own rules, and run no record check.
You open the pull request, then switch this session back to the model and effort that check 3 set (the one in
"Start command", or one tier below the strongest at `medium` when it names none). When only this switch back is refused, the reviews and the pull request stand: add one
line to `STATE.md` and go on. Before the reviews: if the session tools are
missing, or refuse the switch to the gate model or the gate effort, judge here only when this session is on the gate model
and the gate effort already: run the reviews that are not waived. The terminal line in "Start command" starts on both
for this reason. `echo "$CLAUDE_EFFORT"` prints the effort. When it prints nothing, take the gate effort and write "gate effort not read" in `STATE.md`. On another model or effort,
do not judge here: record the builder's line first with `record-missing`, without `--complete`
("When a helper hands back", step 5), then set the group to `blocked` and write the terminal line `claude
--model <gate model alias> --effort <gate effort>`. When one of the two switches went through before the other was
refused, switch it back to what check 3 set. Do not set `CLAUDE_CODE_SUBAGENT_MODEL`. Before you record, put the
three gate skills in `tools_used` (in a run with its own lenses: each lens of the run), set `pr`, and pass
`--gate-model` and `--gate-effort`. Pass the same two
flags on the builder's later hand-back, after CI. A builder that runs as its own side session runs the whole
gate itself, on the gate model and effort, and then opens the pull request (with the skill of `stage_open_pr`,
when the run has one: builder rule 6 in `RULES.md`). This is option (a) of
davidteren/better_agentic_skills#18.

**The gate model.** The line "Gate model and effort" in `WORKLIST.md` names it. The prepare skill writes the line from
the config key `model_gate` (default `opus`), at `high`. If `WORKLIST.md` has no such line, an older version prepared
the run: take the value on the `model_gate:` line of
`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/ba_config.py" show --cwd <repository>`, at `high`, and say it in one line. This
wins over "the strongest model at `high`" for the two reviews, and over the model of the terminal line, in the
`RULES.md`, `ORCHESTRATOR.md` and `HANDOFF.md` of such a run. The lenses of the two reviews inherit the session model,
so the session model at the gate is the gate model. The gate runs on the strongest model only when the config or that
line names it. One exception, for a run with no such line whose session cannot switch: when this session is on the
model and effort of that run's own terminal line, they are the gate model and effort of the session. So a run that
was started with its saved command can still finish.

## Input

A path to a run folder or to its `ORCHESTRATOR.md`. A short name also works: `myapp/2026-01-15-billing-fixes` means
`<orchestration folder>/myapp/2026-01-15-billing-fixes/ORCHESTRATOR.md`.

The orchestration folder is the path that
`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/ba_config.py" folder --cwd <this session's folder>` prints (default
`~/Projects/orchestration`). A full path needs no lookup. Exit 1 means a config file is not valid: stop with its
message on line 1, and on line 2: "Fix that file (the line the message names, if any) and run
`/ba-orchestration-run <path>` again, or start with the full path of the run folder."

With no path: list the run folders under the orchestration folder (newest first for each project),
and ask which one. Skip a folder whose name starts with `.`, and `gates/` (the gate records of reviews
outside a run). The only other question the skill may ask is in "When the planning model is low or out".

## Checks before the run (stop if check 0, 1, 2, 3 or 5 fails)

Check 4 only warns. A stale checkout does not stop a run.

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
       stays there, because the whole session is the run." Then continue. The one exception is the review
       gate ("Review gate" above): the session switches to the gate model and effort for the two judging
       reviews, then back to the model and effort this check set.
     - They differ, and the tool refuses the switch: stop. Say: "To run this run on another model, change the
       sentence "Model for the orchestrator session" in `ORCHESTRATOR.md`."
   - **The tool is not there** (a terminal, an editor, any place outside the desktop app). This check does not
     stop the run. Follow "Outside the desktop app".

4. **The checkout.** Run it before the dependency check, so a dependency stop still shows the checkout. A run
   builds in worktrees from the remote base branch, so a stale checkout does not stop the run. Run
   `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/check_checkout.py" --cwd <repository>`.
   - Exit 0: continue.
   - Exit 1: do not stop. Say each finding line, and say that a code search over the working files can return
     old results on a stale checkout. Continue. Include the lines in the first `STATE.md` note you write.
     Builders already use a worktree from the remote base branch. Planners search the checkout, so add this to
     every planner brief: read the run's base ref with `git show` and `git grep`, not the working files and not
     context retrieval, until the checkout is current. The base ref is the ref on the `main:` line in
     main-branch mode, and `origin/<integration branch>` in integration-branch mode once that branch exists.
   - Any other exit: the check did not run. Say the `error:` line. There is no `main:` line. Add the same line to every planner brief as exit 1, and take the base ref from `RULES.md`: `origin/<base branch>` in main-branch mode, and `origin/<integration branch>` in integration-branch mode once that branch exists. If that ref is not in this clone, stop: set this run's `QUEUE.md` row to `needs owner (checkout check did not run)` and start no planner. Otherwise continue.

5. **The plugins and tools are there.** Run
   `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/check_deps.py" --cwd <repository> --run "<run folder>"`. A missing
   prerequisite is not a question: the run never asks about it.
   - Exit 0: continue. Say each `warning:` line in one line. Without Augment, helpers use exact search.
   - Exit 1 with a line that starts with `warning: cannot read a config file`, whatever else it prints: a
     settings file cannot be read. Stop: set this run's
     `QUEUE.md` row to `needs owner (dependency check: config file unreadable)`, and show the `warning:` line. Then say:
     "Fix the file named above, start a new session, and run `/ba-orchestration-run <path>` again."
   - Exit 1: read the section "Skipped review lenses" in `DECISIONS.md`. If it names every missing item with a
     reason, say one line per item and continue. Add to every planner and builder brief: "Record `<lens>` in
     `tools_skipped` with the reason: <reason>." `<lens>` is the review the item gives, not the plugin name.
     compound-engineering gives `ce-code-review`. expectation-fit gives `fit-plan-assist` and
     `fit-validate-plan` (a planner records these) and `fit-review` (a builder records this). cubic and
     cubic-loop give `cubic-loop`. The hand-back check requires `ce-code-review`, `fit-review` and
     `cubic-loop` (or the lenses of `run-config.yml`) on a finished builder record.
     Else stop: set this run's `QUEUE.md` row to `needs owner (missing: <items>)` (the one write this stop makes), and show each `missing:` line with its
     `install:` or `enable:` line. Line 2 of the stop names both ways on: install or enable each item, start a
     new session and run `/ba-orchestration-run <path>` again; or add a section "Skipped review lenses" to
     `DECISIONS.md` with one line per item: the item, the reviews it gives, and the reason.
     A missing lens of your own can be waived in the same way, by its name. A missing stage skill cannot be waived:
     stop with `needs owner (dependency check: stage skill missing)`, and tell the owner to install it or to take the
     line out of `run-config.yml`.
   - Any other exit with an `error:` line that names `run-config.yml`: the run settings are not valid. Stop with
     `needs owner (dependency check: run settings not valid)`, and name the file to fix. A line "Dependency check
     did not run" in `DECISIONS.md` does not waive it. If `RULES.md` has the section "Stage skills and review lenses"
     and `run-config.yml` is missing, tell the owner to restore the copy from when this run was prepared.
     With no copy, give them the way out in the `error:` line. Give the same advice if the file has no `review_lenses` line.
   - Any other exit: the check did not run, so the required reviews are not known. Go on only when
     `DECISIONS.md` has a line "Dependency check did not run: <reason>" that the owner wrote; then say it in one
     line and continue. Else stop with the shape below, like exit 1: set the `QUEUE.md` row to
     `needs owner (dependency check failed)`, and name the message on line 1.

When a check fails, stop with this shape and do nothing else (check 5 also sets the queue row):

- Line 1: what is wrong, in plain words.
- Line 2: what to do. Example: "Open a new session in <project folder>, set one tier below the strongest model at `medium`, and run
  `/ba-orchestration-run <path>` again."

Never fix checks 1 and 2 by yourself, and do not start another session.

## Outside the desktop app

The session tools (`mcp__ccd_session_mgmt__*`) exist only in the desktop app. A run does not depend on them. When they are missing:

1. **Do not stop for the model.** Helpers get their model and effort from their agent file or from your call. Only your own model is not pinned. A run that opens pull requests needs the review gate on the gate model ("The gate model"). With no session tools, the session cannot switch, so start it on that model (`claude --model <gate model alias> --effort <gate effort>`). The terminal line in "Start command" does this. A session on another model cannot run the gate, so it cannot open those pull requests.
2. **Say what you know, in one line.** If the harness names the model of this session: "No session tools here. Running on <model> at <effort>. I cannot change them." `echo "$CLAUDE_EFFORT"` prints the effort. When it prints nothing, say "effort not known". If the harness names no model: "No session tools here. I cannot read the model of this session."
3. **If the model and the effort are the gate model and effort ("The gate model"):** continue. **If one differs, or you do not know the model:** say that this session cannot run the review gate, so each group will stop as `blocked` before its pull request. Print the terminal line from "Start command" in `ORCHESTRATOR.md`, in its own fenced block, with the words "To start on the right model next time, use this in a terminal." Then continue. Ask nothing. If the file has no terminal line (an older run folder), or its line names another model or effort than the gate model and effort, build it with the alias and the effort of the gate model:

```
claude --model <model alias> --effort <effort> "/ba-orchestration-run <project>/<run folder>"
```

   The model alias is the family name in lower case (`opus` for Opus 5.5; also `sonnet`, `fable`, `haiku`), or a full model name. The effort is `low`, `medium`, `high`, `xhigh` or `max`.
4. **Record it.** In your first `STATE.md` line, write `orchestrator model: <model>, effort <effort>` (`effort unknown` when you cannot read it), or `orchestrator model unknown`.
5. **Helpers:** start each helper as a subagent. There are no side sessions here.
6. **A new orchestrator session** (your context is large): you cannot start one here. Write `WORKLIST.md` and the stop block. Set this run's `QUEUE.md` row to `waiting`, with the "Start after" cell "now: the orchestrator's context was full". Release the lock, print the terminal line, and end.

## Hard stops

The hard stops in `RULES.md` are rules. Every helper follows them. The orchestrator does too. They are soft
rules: no hook blocks them. A project relaxes one only through its config file (`.ba-orchestration.yml`), and the
prepare skill already wrote the result into `RULES.md`. A helper that would need a hard stop does not do that
action. It notes the action in its report and continues. Never try another route around a hard stop. Where a
repository wants real enforcement of the branch stops, the owner uses GitHub branch protection or a ruleset.

A run prepared with 0.6.0 or earlier may still name the run marker in `ORCHESTRATOR.md` (write it, or remove it
at a hand-over). Skip those steps: the marker no longer exists. Do every other step as written. Such a run
also took its switches again at each start. So at the start of such a run, run
`python3 "${CLAUDE_PLUGIN_ROOT}/scripts/ba_config.py" show --cwd <repository>`. If it fails, stop with its message and set this run's `QUEUE.md` row to
`needs owner (config: <message>)`. Otherwise make each clause in "Hard stops" of `RULES.md` match its switch:
relax a stop only where its switch prints `true`, and restore the stop where it prints `false`. Change no other
line. Note each change in `DECISIONS.md`.

## When the planning model is low or out

Planning needs the strongest model, and its usage can end before the run does. So ask the user once, at the start,
and never stop in the middle for it. The fallback model is one tier below the strongest. This section applies only
while a plan is left to write (a group with no finished plan, or the merge order of an integration run) and its
model is stronger than the fallback. It wins over a
"Plan fallback" cell that says `wait`, over "every planner runs on the strongest model", and over `high` as the
effort of the fallback, also in a run folder that an older version prepared.

1. **Look,** after the checks and before the lock. The planning model is out when `runstate.py status` prints a
   `limit:` line for it that ends with `-> wait`, on this run folder or on another run folder that `QUEUE.md` names,
   or when `mcp__ccd_session_mgmt__get_usage` (load it with
   ToolSearch) shows its own weekly window at 100%. It is low from 80%. With no such tool, only the `limit:` line
   counts. Not low and not out: ask nothing.
2. **Ask one question** with AskUserQuestion, with the percent used and the reset time in it. Do not ask when "Made"
   in `DECISIONS.md` has a "Planning fallback:" row, unless that row says `wait`. The options:
   - "<fallback model> at high" (recommended when the model is out): every plan that is left, from now on.
   - "<fallback model> at extra high" (`xhigh`): the same, at more cost.
   - "<planning model> until it runs out", then the fallback at `high` (recommended when the model is low; leave it
     out when the model is out).
   - "Wait for the reset": the "Plan fallback" cells apply as they are written.
3. **Write the answer** after you hold the lock, as a row in "Made" of `DECISIONS.md`: "Planning fallback:" and one of
   `now, high`, `now, xhigh`, `when out, high` or `wait`. A new answer replaces the old row. If the question tool is
   missing, or the user gives no choice, remove an old `wait` row, write no row and continue: the run then acts as
   with `when out, high`.
4. **Use it before each planner start,** also when a limit stops a planner in the middle of the run. Unless the row
   says `wait`: when it says `now`, or the planning model is out, set the "Plan" cell of
   this group to the fallback model and the effort of the row (else `high`). The planner for the merge order has no
   row in `WORKLIST.md`: change only the model line of its brief. Then start the planner from that
   cell, with a copy of its brief that names the same model and effort. Do not ask and do not stop. When the
   fallback model is out too, the group waits for the reset. The planning claim and the rules for parked choices do
   not change.
5. **Keep a note.** For each plan that the fallback wrote, add one row to `<orchestration folder>/PLAN-CHECKS.md`
   when the planner hands back. If the file is missing, create it with these first lines:

```
# Plans to check on the strongest model

State: `open`, `checked` or `dismissed`. Only the user, or a session that did the check for the user, closes a row.

| Run folder | Group | Plan | Planned by | Check with | Check after (UTC) | State |
|---|---|---|---|---|---|---|
```

   Use full paths. "Planned by" holds the model and the effort, "Check with" the planning model, and "Check after"
   its reset time, or `not known`. One row for each run folder and group: a new plan replaces the row and opens it again.
6. **Remind the user** in the first message of every start and in the last message of the run, also when the run
   stops early. Read `PLAN-CHECKS.md` for all runs. Name each `open` row whose "Check after" time has passed or is
   `not known`, and in the last message also the rows of this run that must still wait, with their time. For the rows
   that can be checked, give this prompt to paste into a new session on the "Check with" model at `high`, once for each
   different "Check with" model:

```
Check the open plans in <orchestration folder>/PLAN-CHECKS.md whose "Check with" is <model> and whose "Check after" time has passed or is not known. For each one, read the plan, its issues and its pull request. Run /fit-validate-plan mode:agent on the plan. Write what you would change, and why, to reports/<group>-plan-check.md in its run folder. Change no code and no plan. Set the row to checked. Then tell me what needs a fix, and if the code is already merged.
```

   The reminder is no question and stops nothing. If the user says that a plan needs no check, set its row to
   `dismissed`.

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
9. Hand-over to a new orchestrator session: write `WORKLIST.md` and the stop block,
   release the lock, and only then start the new session. A new session that starts while you hold the lock is
   refused.

## The run tools

The rule files of a run are plain files and cannot hold the plugin path. So copy the plugin's scripts and schemas into
the run folder at each start, also on a resume. The exceptions: a helper gets the gate scripts from the gate skill
that it loads, and the learn skill and the land skill use the scripts of the installed plugin.

```
mkdir -p "<run folder>/tools"
cp -R "${CLAUDE_PLUGIN_ROOT}/scripts" "${CLAUDE_PLUGIN_ROOT}/schema" "<run folder>/tools/"
cp "${CLAUDE_PLUGIN_ROOT}/skills/ba-orchestration-prepare/references/templates/RETRO.md" "<run folder>/tools/RETRO.md"
cp "${CLAUDE_PLUGIN_ROOT}/skills/ba-orchestration-prepare/references/templates/HANDOFF.md" "<run folder>/tools/HANDOFF.md"
```

- The copy replaces older files, so a resumed run uses the scripts of the installed plugin.
  A run folder that an older version prepared holds older fixed words in its own files. The scripts read both
  forms. Follow the words of the run's own `RULES.md` and `ORCHESTRATOR.md`.
- `tools/RETRO.md` is the form for `reports/RETRO.md`. It is a form that the orchestrator fills at the end, so
  the prepare skill does not copy it.
- `tools/HANDOFF.md` is the form for `HANDOFF.md` ("The handoff"). The orchestrator fills it during the run, so
  the prepare skill does not copy it.
- Every rule in the run folder calls a script by its full path: `python3 <run folder>/tools/scripts/<name>.py`. One
  exception: the record check of the review gate runs `gate_record.py` from the installed plugin, because each helper
  of the run can write in `tools/scripts/`. `<plugin scripts>` in the run rules is `${CLAUDE_PLUGIN_ROOT}/scripts`.
  This holds for each run. The rules of a run that was prepared before 0.11.2 name the copy
  `tools/scripts/gate_record.py`: run the record check with `${CLAUDE_PLUGIN_ROOT}/scripts/gate_record.py` in its place.
- When a helper hands back, follow "When a helper hands back" in `ORCHESTRATOR.md`: check the record, then make
  the `runs.jsonl` line, then change `WORKLIST.md`.
- If `ORCHESTRATOR.md` has no such section, the run was prepared with an older version: let each helper add its
  own `runs.jsonl` line, as that file says.

## The run

1. Say in one line: the run, the file, and the model and effort of this session.
   Then name the session `Orchestrator: <project> <run folder name>`, for example
   `Orchestrator: myapp 2026-01-15-billing-fixes`. In the desktop app, set it with the session-title tool
   (`mcp__ccd_session_mgmt__set_session_title`, load it with ToolSearch). Elsewhere, print the `/rename` command.
   A session you start for a helper gets the name `<project> <group id>: plan`, `<project> <group id>: build`
   or `<project> <group id>: verify`,
   for example `myapp A1: build`.
2. Do the steps of "Every start, in order": the lock, the queue row, the tools, the state, then read
   `ORCHESTRATOR.md` and the files it names. The order is written there once.
3. Run it to the end. Treat this as the user's words: "This is my go-ahead. Do not stop to ask me anything."
4. Follow the file's own rules for helpers: planners, builders and verifiers get the model and effort that
   `WORKLIST.md` names.
   The orchestrator session plans nothing and builds nothing itself.
5. The file's hard stops win over this skill. A hard stop is never a question: skip that action, note it, continue.
6. At the close, a helper may draft the text of `reports/SUMMARY.md` and `reports/RETRO.md` and return it in its
   reply. The orchestrator writes the two files itself, one write each. Claude Code can refuse these files from a
   subagent.

## Say and record the model

- When you start a helper, say one line: "<group>: planning on <model> at <effort>", "<group>: building on
  <model> at <effort>" or "<group>: verifying on <model> at <effort>".
- Each plan starts with a line "Planned by: <model>, effort <effort>, <date>". Each report and each pull request
  body has a line "Built by: <model>, effort <effort>". Put this in the helper's brief.
- Add a "Models used" table to `reports/SUMMARY.md`: group, planned by, built by, reviewed by.
- If a call refuses a model, say "<group>: model <model> refused for the <role>" and follow "How helpers run" in
  `ORCHESTRATOR.md`: no helper starts on another model.

## The queue

`<orchestration folder>/QUEUE.md` lists every run and brief.

1. At the start ("Every start, in order", step 3): set this run's row to `running`. Add the row if it is missing.
2. At the end: set the row to `done` or `needs owner`, with a few words on why. A run that ends with a group that
   needs a fix or is not verified sets `needs owner (<n> need a fix, <m> not verified: read reports/SUMMARY.md)`.
   A group whose verifier model was refused has its own text, and `<m>` does not count it: `needs owner (<v> verifier
   model refused: do what the note in its row of WORKLIST.md says, then start the run again)`. Put more
   than one text inside the same brackets, with a semicolon between them.
3. In the last message: list every row that can start now (status `waiting`, and its "Start after" condition
   is true), with its start command. Do not start it yourself.
4. A run that the usage limit stopped has the row `waiting (limit until <date>)`, with the model and the reset
   time in "Start after". The command `runstate.py limit` writes both. Item 1 sets the row to `running` at each start. If the run
   then ends its turn while the limit still holds, set the row back to `waiting (limit until <date>)` first.

## Keep the state fresh

The status skill and a later resume read `WORKLIST.md`, not this chat. Update the group's row at each of these
moments, not only when a helper ends: a helper starts, a branch is pushed, a pull request opens, CI ends, the
review threads are answered, a helper stops for a limit. Add the time to the row.

`STATE.md` is a log: the orchestrator adds one line at each state moment, and a full stop block before it stops for any reason.
One line holds the time, what runs now, and what it waits for. At the same moments, write the heartbeat ("The
lock"). At the same moments, write `HANDOFF.md` again ("The handoff").

The stop block holds: what was running and what it waited for, each open pull request (branch, head commit,
checks, open threads), each worktree and if it has unsaved work, usage-limit facts, and what a resume must do
first. Write `WORKLIST.md` first, then the stop block, then `HANDOFF.md` ("The handoff"), then release the lock.

## The handoff

`HANDOFF.md` in the run folder lets a new session finish the run from the files alone, also a session on another
account that cannot read this chat. This section applies to every run, also to a run that was prepared with an
older version, whose `ORCHESTRATOR.md` does not name the file.

1. The setting. At each start, after the tools are copied, run
   `python3 <run folder>/tools/scripts/ba_config.py show --cwd "<project folder>"` and read the line that starts
   with `handoff:`. `<project folder>` is the project folder that `ORCHESTRATOR.md` names. Say that line in the
   chat, so the reader sees if the file is on or off.
   - `handoff: true`: write the file. This is the default.
   - `handoff: false`: write no `HANDOFF.md`. If the run folder holds one from an earlier session, put this line
     first in it, one time: "Not current: the `handoff` setting is off since <time>. Read `WORKLIST.md` and the
     last stop block of `STATE.md`." Delete nothing.
   - Any other result (exit 1 means that a config file is not valid; also an output with no `handoff:` line):
     add one line to `STATE.md` with the message, say in the chat that the setting could not be read, and
     write the file. A read that fails does not turn the handoff off, and it does not stop the run.
2. When. Write `HANDOFF.md` one time at each start (step 6 of "Every start, in order"), so it does not keep the
   name of the old session. Write it again, in full, at each moment in "Keep the state fresh" and before each stop: a
   usage limit, a hand-over to a new orchestrator session, the end of the run.
3. The form. `tools/HANDOFF.md` is the form. Fill each part in angle brackets. Keep the order of its sections.
   The first lines are the three handoff lines. The last line is the start prompt with the full path of the run
   folder. Keep the file short: one row for each group, one line for each step.
4. The source. Take each fact from `WORKLIST.md`, `STATE.md`, `DECISIONS.md` and `RULES.md`. Write those files
   first, so `HANDOFF.md` never holds a newer fact than they do. Give each step left its exact command. Take the
   orchestrator model, the effort and the project folder from "Start command" in `ORCHESTRATOR.md`.
5. The order at every stop: `WORKLIST.md`, the stop block, `HANDOFF.md`, then the release of the lock. Where a
   step in this file or in `ORCHESTRATOR.md` says to write the stop block and release the lock, write
   `HANDOFF.md` between the two, also when the step does not name the file. Add no line to `STATE.md` after that:
   `runstate.py status` shows a `HANDOFF.md` that is older than `STATE.md` as old. If you must add one, write
   `HANDOFF.md` again, unless the setting `handoff` is `false`.
6. If a heartbeat says that you do not hold the lock, do not write `HANDOFF.md`. The session that holds the lock
   writes it.

## Ending the session

First stop each helper, only after its work is committed and pushed, and write the state as "Keep the state
fresh" says.

Then stop the processes that the run started:
`python3 <run folder>/tools/scripts/resources.py close <run folder> --session <session>`,
with your own session text ("The lock", item 6), never a text that you read from `LOCK`.
It can run again: at the end of a run, `ORCHESTRATOR.md` ran it before the summary.

- If a new orchestrator session takes over now, do not run it: the helpers still work, and the new session reads
  the same records.
- If you do not hold the lock (a heartbeat said so, or you never took it), do not run it. The session that holds
  the lock closes the run.
- Exit code 0 means that no recorded process of the run is left. A server that was started without the script is
  not in that answer: read "Servers started" in the reports.
- Exit code 1 means that a process of the run is left or unknown. Copy each line that starts with `process:` and
  says live, unknown, unreadable, "Its process group still has a process" or "Other processes" into the stop block
  of `STATE.md` and into your last message, and do not say that the run is closed. Do not copy the lines that start
  with `helper process:`. Do not stop a process of a copied line yourself: the owner does that.
- A line that says unknown is no proof. It gives the reason and, when there is one, the next step for the owner:
  copy both. Add for the owner: compare the command of `ps -o command= -p <pid>` with the `command` in
  `resources/<id>.json` before you stop that process. A server that sets its own process title shows the title
  there, so the commands differ: then its parent is the proof.
- If a line says that a helper has not said done or stopped, and that helper is gone, check that its work is
  committed and pushed, write its state (`python3 <run folder>/tools/scripts/runstate.py helper <run folder>
  <group> <role> stopped --note "the close-out: the helper is gone"`), and run the command again.
- Exit code 2 means that the check did not run. Write "Processes left: not checked" and the message into the stop
  block and into your last message, do not say that the run is closed, and go on to the release. But if the
  message says that you do not hold the lock, do only what "The lock" says for a heartbeat that exits 1.
- After exit code 1 or 2 with the lock in your hands, write `HANDOFF.md` again, unless the `handoff` setting is
  `false` ("The handoff"): put "Processes left: see reports/SUMMARY.md" under "What needs the owner", or the lines
  themselves when there is no summary. With each `handoff` setting: where the `QUEUE.md` row would say `done`, set
  it to `needs owner (processes left: read reports/SUMMARY.md)`. After exit code 2, write "processes not checked"
  in both places, not "processes left".

The release of the lock does not prove that the processes ended.

Then release the lock. The release is the last write in the run folder ("The lock"). If this
computer has a session-end skill, run it after that release: it is the last step, and it writes nothing in the
run folder. This plugin ships none. Do not archive the session from another session or from the sidebar: a
plain archive skips the close-out.

## Version control

The run folders are plain folders outside every repository. This plugin does not copy them anywhere.

A copy into version control is optional. If the user's own rules or the project's rules name a sync step for the
run folders, run it after the planning phase, after each group reaches a pull request, and when the run ends or
stops. If the step does not exist or fails, note it in the summary and continue. Never edit a copy.

## Every start, in order

The same call starts and resumes a run. A resumed run also needs a new session. Every start does these steps in
this order:

1. The checks ("Checks before the run"), including the checkout warning. A stale checkout does not stop the run.
   Then "When the planning model is low or out", items 1, 2 and 6.
2. The lock ("The lock").
3. The queue row: set this run's row in `<orchestration folder>/QUEUE.md` to `running`. Add the row if it is missing.
4. The tools ("The run tools"), then the `handoff` setting ("The handoff").
5. The state: `python3 <run folder>/tools/scripts/runstate.py status <run folder>`.
   - A `limit:` line that ends with `-> wait`: the usage limit still holds for the model it names. Start no helper on
     that model. First do "When the planning model is low or out": it can move a planner to the fallback model. For
     what still waits, do steps 3 to 6 of "If the usage limit stops a helper" in `ORCHESTRATOR.md`. No `limit:` line means
     no limit holds.
   - A line `limit: unreadable`: the `LIMIT` file is broken. Add one line to `STATE.md` that says so, and continue as
     if no limit holds.
   - A `handoff:` line needs no action here: step 6 writes the file again.
   - A `helper:` line that ends with `-> skip`: that helper finished its work. Do not start it again for the same
     work. If `runs.jsonl` has no line for it, record its hand-back now ("When a helper hands back"; a second
     `record` call adds nothing). `WORKLIST.md` decides if the group needs new work.
   - A `helper:` line that ends with `-> continue`: read the group's row in `WORKLIST.md` first. If it says
     `blocked`, `parked`, `waiting`, `merged`, `verified #N`, `skipped` or `plan-no-go`, start nothing for this line:
     the helper stopped on purpose, or its work is over. Else do not start that work from zero. First find out if the helper
     still runs (a side session, or new pushes on its branch). A helper whose state is more than 120 minutes old,
     with no push in that time, is gone. If it runs, wait for it. If it is gone, start one helper with a copy of
     its brief ("Briefs" in `ORCHESTRATOR.md`), and add to the copy: "Continue from `<moment>`. Read
     `state/<group>-<role>.json`, the triage file and the report first." For a planner's line, first run
     `handback.py plan-ready` on its plan. If it exits 0, and the verdict is `no-go` or the plan check does not say
     "Revise first" (phase 1 in `ORCHESTRATOR.md`), the plan is finished (step 4 of "If the usage limit stops a
     helper" there): take its verdict, record the hand-back and pass each "(parked)" row as `--parked-choice` and each
     "(parked, does not block the build)" row as `--parked-not-blocking`, then do "Parked groups", and
     start no planner. A parked group is not set to `plan-go`. A planner's line whose group row says `plan-go`
     starts no planner.
   - At every start, read the processes of the run too: `python3 <run folder>/tools/scripts/resources.py status
     <run folder>`. Do not start a second server for a service that has a live process there. A live process
     record of a helper does not prove that the helper still works, because a helper leaves its server running for
     a later group. A helper line that says "not seen" proves nothing, because the script cannot see a helper
     inside the harness.
   - A `needs-fix #N` row, or a `pr-open #N` row whose builder is done: "Verify step" in `ORCHESTRATOR.md` says
     what may start, from the count of verifier lines in `runs.jsonl` and the head commit. A row that says "final"
     starts nothing.
   - A `parked` row: do item 5 of "Parked groups" in `ORCHESTRATOR.md`. The group stays `parked` until every row
     of it in "Parked" that blocks the build has the owner's answer. A planner's row with no "Blocks the build" cell
     counts too: an older run has no such column. Then the answers set it to `plan-go` or `skipped`. Until then, start
     nothing for the group.
   - A group with no `helper:` line: the state files do not know this group. Take its state from `WORKLIST.md`.
     If the row says `planning`, `building`, `pr-open #N` or `needs-fix #N`, treat it as `-> continue`. A `verified #N`
     row starts nothing. Only a `todo` or
     `plan-go` row has not started.
   - A run folder whose `RULES.md` has no section "Helper state" was prepared with an older version: its helpers
     write no state files. Use `WORKLIST.md` for every group.
   - Start no helper in this step. Use these readings in step 7.
6. Read `ORCHESTRATOR.md` in full, then the last stop block of `STATE.md`, `WORKLIST.md`, `RULES.md` and
   `DECISIONS.md`. Then write `HANDOFF.md` one time, unless the `handoff` setting is `false` ("The handoff").
7. Run the file's phases. When a group's pull request has merged, run the worktree commands in `ORCHESTRATOR.md` ("When a pull request has merged"): `git -C "<project folder>" fetch origin`, then `python3 "<run folder>/tools/scripts/worktree_cleanup.py" remove --repo "<project folder>" --branch "<group branch>" --base "origin/<base branch>"`, with the base that `ORCHESTRATOR.md` names (`origin/<integration branch>` in an integration run). It removes a worktree only when that worktree is clean (no changed, untracked or ignored file) and its commits are already in the base. It never uses `--force`. On a resume, this is how pull requests that the owner merged after the run stopped get their worktrees removed.
