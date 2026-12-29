# <project> <run name>: handoff

- **What this is:** <one sentence: the run and its goal>
- **What we finished:** <one concrete result, with the pull request numbers>
- **What you do next:** <one action that a new session or the owner can start now>

Run state at the time below: <running, or stopped with the reason, or complete. Write complete only when a new start of the run has nothing to do>. If it says running and that time is more than 120 minutes ago, the session is probably gone: see "Take over the run".

Written <UTC time> by the orchestrator session <session> (<model>, effort <effort>). The orchestrator writes this file again at each state moment and before each stop. `WORKLIST.md` and `STATE.md` are the source: if they say something else, they are right and this file is old.

## State of each group

| Group | State | Branch | Pull request | Next step |
|---|---|---|---|---|
| <group> | <the state from `WORKLIST.md`> | <branch, or "none"> | <number and link, or "none"> | <one step> |

## Steps left

These are the steps that this session saw as left. The orchestrator of a new session takes its steps from `WORKLIST.md` and `STATE.md` after it holds the lock, so its order can differ. Do not run them by hand. First do each line under "What needs the owner" that starts with "Before the next start:". Then start the run with the last line of this file.

1. <step, with its exact command when the step is a command. Or "None: the run is complete.">

## What needs the owner

- <a decision, a merge, a parked choice, or a group that is waiting, blocked or final, and the file that holds it. Start the line with "Before the next start:" when a group, or the run, can continue only after it. Or "Nothing.">

## Hard stops

`RULES.md` in this folder holds the hard stops ("Hard stops"). They apply to every session of this run, also to a new one. If this list and `RULES.md` differ, `RULES.md` is right.

- <one line for each hard stop of this run, from `RULES.md`>

## Take over the run

Everything a new session needs is in this folder. It does not need the old session, its chat or its account. It needs this computer, with this folder and the project folder `<project folder>`. It needs the ba-orchestration plugin and each required item under "Requires" in the `README.md` of that plugin (plugins, a command with its sign-in, and a skill). It needs a `gh` login that can push to the repository.

The start command checks the lock by itself. So the steps below are only for a reader who wants to see the state first. Run the command in a terminal, not in the new session: there the start prompt must be the first message.

1. See who holds the run: `python3 <orchestration folder>/<project>/<run folder>/tools/scripts/runstate.py status <orchestration folder>/<project>/<run folder>`
2. `lock: none`, or a lock that is `stale`: start the run with the prompt below. The start command takes over a stale lock by itself and adds a line to `STATE.md`.
3. A lock that is `fresh`: its newest sign of life (a heartbeat or a helper state write) is at most 120 minutes old. A refused start says when the lock goes stale. Wait until then. Never delete `LOCK` from a session: only the owner deletes it, when the owner knows that the old session is closed.
4. `lock: unreadable`: only the owner deletes `LOCK`.
5. A line `limit:` that ends with `-> wait`: a usage limit stopped the run. The file `LIMIT` names the model and the reset time, not the account. So a session on another account also starts no helper on that model before that time.
6. A line `plan claim:`: it says which run holds the planning claim. It does not stop the start: the orchestrator of the new session takes the claim by itself when it can, and it starts no planner while another run holds a fresh claim. Never edit `PLAN-CLAIM` from a session. If `plan-claim` exits 2 because it cannot replace the file (for example it is a folder), only the owner removes it.

## Start a new session

If "Run state" says complete, start no session: what is still open is under "What needs the owner". If it says running and the time above is at most 120 minutes ago, start no session: the old session still holds the run, and the start is refused ("Take over the run", step 3). Else first do each line under "What needs the owner" that starts with "Before the next start:". A start without it does no harm, but the run then leaves that group as it is. Then open a new Claude Code session in `<project folder>`, on <orchestrator model> at effort <effort>, and paste the last line of this file as the first message. A terminal session cannot change its model, and the review gate needs the gate model (the line "Gate model and effort" in `WORKLIST.md`). So from a terminal, start on that model: `claude --model <gate model alias> --effort <gate effort> "/ba-orchestration-run <orchestration folder>/<project>/<run folder>"`.

/ba-orchestration-run <orchestration folder>/<project>/<run folder>
