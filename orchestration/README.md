# Orchestrated runs

One go-ahead from the owner, one summary to read. An orchestrator plans a batch of work, builds it, opens the pull requests and answers the review bots.

## What it is

A way to do a batch of work (a release, a set of issues, a stage) with little attention from the owner.

1. **Prepare** (`/ba-orchestration-prepare`): group the work by the code it changes, set the order, and give each group a model and effort. This writes a run folder.
2. **Run** (`/ba-orchestration-run`): one orchestrator session plans each group, then starts a builder for each one. It never stops to ask.
3. **Watch** (`/ba-orchestration-status`): a short overview of every run, from any folder.
4. **Review:** the owner reads one summary with "Decisions for David", then merges.

## What we want from it

- Fewer stops. In November 2026, 23% of the owner's typed prompts were "continue" or "yes".
- Lower cost. The strongest model plans. A cheaper model builds from the plan.
- The same quality. Every pull request into the main branch still passes the full review gate.
- A record of each run, so the next one is better.

## How it works

- **Where a run lives:** `machines/<computer>/orchestration/<project>/<YYYY-MM-DD>-<run-name>/` in this repository. `~/Projects/orchestration` is a link to that folder, so every tool uses one short path. A project's repository holds none of it.
- **Files in a run folder:** `README.md`, `WORKLIST.md` (the one status table), `ORCHESTRATOR.md`, `RULES.md`, `DECISIONS.md`, `plans/`, `reports/`, `runs.jsonl`.
- **`QUEUE.md`** at the top of the orchestration folder lists every run and brief, its status and its start command.
- **Models:** plan on the strongest model at `high`. Run the orchestrator and the builders one tier lower at `medium`. Use the middle tier for a small fix. Do not build on the strongest model at `high`, unless the code is truly complex.
- **No questions:** the run takes the planner's recommendation and writes each choice under "Decisions for David", in the pull request and in `reports/SUMMARY.md`. The owner changes what he wants before the merge.
- **Records:** each plan and report names the model that made it. Each helper adds a line to `runs.jsonl`. The last phase writes `reports/RETRO.md`.
- **Hard stops:** no merge into the main branch, no release, no force-push, no new labels.

The rule text for agents is in the "Orchestrated runs" section of the owner's global `AGENTS.md` (a copy is in `machines/<computer>/global/AGENTS.md`).

## Version control

Run folders are in this repository, so every computer can read every run and compare them.

- A session that ends a run commits its run folder and pushes: `git pull --ff-only origin main`, commit, push.
- A computer writes only in its own `machines/<name>/` folder.
- A session that works in a git worktree of **this** repository cannot write to the run folders in the main checkout. Start an orchestrator for this repository without worktree isolation.

## Other files here

- [LEARNINGS.md](LEARNINGS.md): what each run taught us, newest first.
- [IMPROVEMENTS.md](IMPROVEMENTS.md): ideas to try, and how to test them.
