---
name: ba-session-end
description: End-of-session wrap-up for Claude Code and Grok. First closes out the work (lists unfinished items and files follow-up issues, commits changes that belong in the repo, removes a merged worktree and branch), then persists what matters to memory (MemPalace when it is set up, and the project's memory files), records the session's cost, tokens, models, skills, plugins and MCP use to ~/.agent-stats/sessions.jsonl, names the session, and archives it in the Claude desktop app when nothing is left open. Use when the user says "end session", "wrap up", "close out", "we're done here", "archive this session", "clean up and finish", "/ba-session-end", or is about to exit, even if they only ask for one part such as "anything left before I close this?".
model: sonnet
effort: high
---

# ba-session-end

Model for this turn: the header sets Sonnet at `high`. The model setting applies when the user types the
command. When you start the skill yourself, the session keeps its model. The session's own model and effort
do not change. Say so in one line when you start: "Using Sonnet 5.6 at `high`
for the session end. Your session stays on <model> at <effort>." If the model that runs this turn is another one,
say the true one.

Use Opus only for a session with real value to save. That is one of these:

- A long session: many hours of work, or a context that feels past about 200,000 tokens (the exact count comes later, in step 5).
- A session with commits or a pull request that are not merged yet.
- A session that belongs to an orchestrated run.
- A large or unclear uncommitted diff (more than about 200 changed lines, or changes you cannot explain in one sentence).

Then start one `general-purpose` subagent with `model: opus` at `medium`. It cannot see this conversation, so
pass it a written brief: what the session did, `git status` and `git diff --stat`, the open items, and the
names of the memory files. It returns text only: a draft memory recap, the list of unfinished work and a short verdict. It writes no
files and saves no memory. The Sonnet turn keeps all actions: it saves the memory from the draft, makes the commits, removes the worktree and branch, writes the stats record and does the
archive. Say in one line that you started the helper. A short session with nothing to save (a quick test, a
lookup, a command run) stays on Sonnet from start to end. In Grok, or where a subagent cannot pick a model,
skip the helper and do the work on the session's own model.

The clean shutdown for a working session. Works in Claude Code and in Grok (Grok can load it
from a link to this skill folder). Four jobs, in order:

1. **Close out the work**: nothing unfinished is lost, nothing worth keeping stays
   uncommitted, and a merged worktree or branch does not linger.
2. **Save the session's durable knowledge to memory**, by the user's own memory rules when they have some.
3. **Record session stats** to the shared stats file, for later dashboards.
4. **Name the session and end it**: archive it in the Claude desktop app, or hand the user
   the `/rename` command elsewhere.

Close-out comes first because it can change what gets recorded (new issues, new commits).
Cleanup and archive come last because they can remove the folder this session runs in.

## Trigger

- `/ba-session-end`
- Natural language: "end session", "wrap up the session", "close this out", "save and name
  this session", "I'm done for the day", "archive this", "anything left before I close?".

## Where it runs

| Step | Claude desktop app | Claude Code terminal | Grok |
|---|---|---|---|
| Close-out checks | yes | yes | yes |
| Remove worktree and branch | yes | yes | yes |
| Set the session title | `set_session_title` tool | user runs `/rename` | user renames |
| Archive the session | `archive_session` tool | user exits | user exits |

Load the desktop tools with ToolSearch (`select:mcp__ccd_session_mgmt__archive_session,mcp__ccd_session_mgmt__set_session_title`). If they are not there, you are not in the desktop app.

## Procedure

### Before step 0: a session that belongs to an orchestrated run

Do this first if this session is an orchestrator, or a planner, builder or verifier that a run started. The
signs: the title starts with "Orchestrator:", the session was started with a run skill, or it works from a run
folder in the orchestration folder (default `~/Projects/orchestration/`).

**A helper (planner, builder or verifier).** The run still belongs to its orchestrator. Write only what the
run's `RULES.md` gives your role: your branch, your hand-back record and your state file. Never change
`WORKLIST.md`, `STATE.md` or `QUEUE.md`, never stop another helper and never release the run lock. Then go to
step 0.

**The orchestrator.** If the run's close-out already ran and its lock is released, write nothing in the run
folder: go to step 0. Otherwise, ending this session stops the run. Change nothing yet. Add "Stop the run" to
the list of step 0, and name each branch that would get a commit or a push. When the user approves it, do these
in order. On "Keep session open", do none of them.

1. **Check that you hold the lock:** `python3 <run folder>/tools/scripts/runstate.py heartbeat <run folder>
   --session <the session text you took the lock with>`. On exit 1, write nothing in the run folder.
2. **Stop helpers safely.** Each helper that still runs commits its work (a "wip:" commit is fine) and pushes
   its branch. Open no pull request for unfinished work. Never end the session while a helper has unsaved work.
3. **Write the true state** to `WORKLIST.md` and `STATE.md`: for each group the status, the branch, the pull
   request with its checks and open threads, what is done, and the exact next step for a resume. Add the time.
   List each worktree the run made, and if it has uncommitted work.
4. **Update the run's row** in `QUEUE.md` in the orchestration folder: stopped, and the command to resume.
5. **Check it.** Read `STATE.md` as a new session would. If a step is not clear without this chat, fix it.
   When the run folder has `HANDOFF.md`, write it again.
6. **Release the lock:** the same command as in item 1, with `release` in place of `heartbeat`. It is the last
   write in the run folder. Without it, a new session cannot resume the run until the lock goes stale.
7. **Copy the run folders**, when the user's rules or the project's rules name a sync step for them.

### 0. Close out the work

Gather all four checks first, then ask the user **one** question that covers everything
found. One question, because a string of small stops is the thing the user wants to avoid.
If nothing needs an action (every item is clean or already tracked in a named issue), say so in one line and go on to step 1 without asking.

**a. Unfinished work.** List anything this session started and did not finish:

- Open threads in the conversation: promised steps not done, questions not answered,
  "later" or "follow-up" items, tasks still pending on the task list.
- Open pull requests from this branch: `gh pr list --head "$(git branch --show-current)" --state open`.
- Background work still running: subagents, background shell jobs, linked sessions started
  from this one (in the desktop app, load `mcp__ccd_session_mgmt__list_sessions` with
  ToolSearch and call it with `{"linked": true}`; it lists only sessions this one started).

For each item, propose one of: **file an issue**, **already tracked** (name the issue), or
**drop** (say why). Before you file, list the repo's issues (`gh issue list --state all --limit 500`)
and follow the repo's own linking rules in its `AGENTS.md` (parent issue, "Joins with").
Each new issue gets a plain What, Why, How body and enough detail to start cold.

**b. Uncommitted and unpushed work.** Always do this step, even when the user did not ask.
Run these in the session's folder, and in every other checkout the session edited:
find those from the paths of this session's file edits and `cd` commands. A session in one
project that wrote into another repo (for example a shared notes repo) counts.

- `git status --short` (changed and untracked files)
- `git diff --stat` and `git diff` (what each change does)
- `git log origin/<default>..HEAD --oneline` (commits not on the remote's default branch)
- `git stash list` (stashes this session made)

Read each diff and each untracked file. Do not judge by the file name alone. For each one,
tell the user in one line what it does and what it is worth:

- **keep**: real work. Propose **commit** (and say which commit message).
- **scratch**: notes, debug output or generated junk. Propose **leave** or **delete**.
- **unclear**: you cannot tell. Say why and ask.

Name any unpushed commit and any stash the same way. If nothing is uncommitted or unpushed,
say so in one line. Never propose to commit secrets, `.env` files or files under `private/`.
Commit only on the user's yes, on the current branch, with the attribution line the session
uses. Do not push unless the user says so in that answer.

**c. Worktree and branch.** If the session runs in a git worktree or on its own branch,
it can be removed only when **all** of these hold:

- No uncommitted or unpushed work (after step b). Check unpushed commits against the
  default branch, not the upstream, because a worktree branch often has no upstream:
  `git log origin/<default>..HEAD` must print nothing.
- The branch is merged into the default branch: `git merge-base --is-ancestor HEAD origin/<default>`
  after `git fetch`, or its pull request shows as merged.
- No open pull request from the branch.
- No linked session still uses the worktree.

A squash merge leaves the branch's commits out of the default branch, so the ancestor check
fails. Then the branch counts as merged when its pull request shows as merged and
`git diff HEAD origin/<default> -- $(git diff --name-only $(git merge-base HEAD origin/<default>) HEAD)`
prints nothing.

If the session runs in the main checkout (not a worktree) on a merged branch, the action is:
switch that checkout back to the default branch and pull it. If another worktree holds the
default branch, name that worktree and ask the user before you touch it. A main checkout
left on an old branch blocks the next pull on this computer.

Removing a worktree also deletes its ignored files, which `git status --short` does not list. So run
`git status --short --ignored` in the worktree. Name each ignored file that is not build output or an installed
dependency (for example `.env.local`), and propose to copy it out or to keep the worktree.

If any fails, keep it and say which condition failed. If the project keeps a database or
other data per worktree (for example a Rails dev database named after the branch), list it
and ask before dropping it. Never use bare `git stash`: the stash stack is shared by every
worktree.

**d. The one question.** Show the items from a to c as a short list, each with its
proposed action, and ask once: "Do these actions?" Offer **Yes, do all**, **Let me pick**,
and **Keep session open**. On "keep open", stop here and do not archive.

Do the approved actions now, except removing the worktree: that waits for step 7.

## Then record the session

### 1. Recap the session

Skim the conversation and write a short internal recap: you'll route pieces of it to the
right memory system in the next steps. Identify:

- **What was done** (shipped changes, files touched, decisions locked in)
- **Decisions & why**: anything chosen deliberately over an alternative
- **Discoveries**: non-obvious things learned that aren't already in the code/git
- **Open threads**: unfinished work, blockers, "next time start here"
- **Feedback**: corrections the user gave about *how* to work
- **Facts that changed**: anything that invalidates a previously-true fact

### 2. Save to long-term memory

Skip any tool that this computer does not have. Do not fake a save.

**MemPalace, when its MCP tools are there.** It holds diary content, "remember this" notes, preferences that
apply in every project, and facts that change over time.

- **Check first:** `mempalace_check_duplicate` (or `mempalace_search`) before you add, so you update rather than
  duplicate.
- **Session summary:** `mempalace_diary_write` (what happened and the open threads).
- **Decisions, reminders and discoveries:** `mempalace_add_drawer`, with the project as the wing.
- **Facts:** `mempalace_kg_add`. For a fact that changed, `mempalace_kg_invalidate` on the old one first.
- **Never** run `mempalace mine` on project files. Only conversation content goes in.

Without MemPalace, say so, and name what you would have saved there.

### 3. Update the project's memory files

Claude Code keeps a memory folder for each project (`~/.claude/projects/<folder>/memory/`). `MEMORY.md` is the
index that loads at the start of a session.

- Save only what a new session must be able to find: a changed project phase, a new convention, a pointer to
  where more knowledge is, or a correction the user gave.
- Keep each file short. Add one line to `MEMORY.md` for a new file, and name its topics in that line.
- Do not put conversation text, diaries or code there.
- Follow the user's own rules for these files (allowed names, size limits), when they have some.

### 4. Generate the session name

Compose the name `YYYYMMDD-Topic_Description`:

- The date is the day the session started.
- The topic has 3 to 5 words in Title_Case, with underscores, from the main work of the session.
- A session that continues an earlier one gets `_s2`, `_s3` and so on. Example:
  `20260516-Web_Search_Plugin_Migration_s2`.

### 5. Record session stats

This is the only thing that writes `~/.agent-stats/sessions.jsonl`. It runs only when this
skill runs, never in the background. Each line carries a `written_by` field that says so.
Cost is an estimate from a price table, not a bill. The folder is safe to delete.

Run the stats script with the name from step 4 and a one-line summary from step 1.
Use `--agent claude` in Claude Code and `--agent grok` in Grok:

```
python3 "${CLAUDE_PLUGIN_ROOT}/skills/ba-session-end/scripts/session_stats.py" \
  --agent claude --session-id "${CLAUDE_SESSION_ID}" --name "YYYYMMDD-Topic_Description" --summary "One plain sentence."
```

- In Grok, run `scripts/session_stats.py` from the folder of this skill.
- When `CLAUDE_CONFIG_DIR` is set, the script reads the Claude transcripts from that folder.
- In Grok, leave out `--session-id`: the script reads `~/.grok/active_sessions.json` for the current
  folder. If it cannot find the session, pass `--session-id`.
- It appends one JSON line to `~/.agent-stats/sessions.jsonl`: cost in USD, tokens, models,
  tools, skills, plugins, MCP servers, subagents, prompts, start and end time, folder, branch.
  Re-running is safe: readers keep the last line for each agent and session id.
- Claude cost is computed from a price table in the script. Grok cost comes from Grok's own
  log and can be partial (`usage_incomplete: true`). Models missing from the price table are
  listed in `unpriced_models`.
- If the script fails, say so and show the error. Do not invent numbers.

### 6. Present the exit handoff

Output, in this order:

1. **Close-out summary**: issues filed (number and title), commits made (short SHA),
   items dropped, and anything kept open with the reason.
2. **Memory summary**: a few bullets: what was saved to MemPalace, what was updated in the
   project's memory files, and anything skipped (e.g. MemPalace unavailable).
3. **Stats line**: session cost in USD, total tokens, and models used, from the script output.
4. **The name.** In the desktop app, set it with `set_session_title` and say so. Elsewhere,
   give the rename command, ready to copy:
   ```
   /rename YYYYMMDD-Topic_Description
   ```
5. The project's three-line handoff, if the user's rules ask for one.

Never run `/rename` yourself (it is interactive and user-only).

### 7. Clean up and archive (last)

Only if step 0 found nothing kept open, or the user approved closing anyway. An open pull
request on a pushed branch does not count as kept open:

1. **Remove the worktree and branch** if step 0c cleared them. Run `git status --short --ignored` again first:
   a new ignored file worth keeping stops the removal. In the desktop app, a
   worktree session's folder is removed when the session is archived, so skip the manual
   removal there. Elsewhere, from the main checkout (never from inside the worktree):
   `git worktree remove <path>` and then `git branch -d <branch>`. Use `-d`, not `-D`:
   it refuses an unmerged branch, which is the safety net. Use `-D` only for a branch that
   step 0c showed is squash-merged with no file difference.
   In the main checkout: `git switch <default>`, `git pull --ff-only origin <default>`, then
   delete the branch the same way.
2. **Archive the session** in the desktop app with `archive_session`. Do this as the very
   last call, after the handoff is written, because archiving ends the session's view.
   Do not archive when a linked session is still running: say so instead.
   An open pull request does not block the archive. Archive when the
   branch is pushed and a new session can take over from the record: the diary entry, the
   pull request body, and the `STATUS.md` or `QUEUE.md` row. Keep the branch on origin.
   First copy any git-ignored file worth keeping out of the worktree: the archive removes it.
3. Outside the desktop app, end with a one-line "safe to exit".

## Done when

Nothing unfinished is lost (each item is filed, tracked or knowingly dropped), changes
worth keeping are committed, the session's durable knowledge is saved to the
memory systems that exist (or its unavailability noted), the stats line is written to
`~/.agent-stats/sessions.jsonl`, the session is named, and either the session is archived
with its merged worktree gone, or the user knows exactly what is still open and why.
