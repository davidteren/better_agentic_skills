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

- **Where a run lives:** `~/Projects/orchestration/<project>/<YYYY-MM-DD>-<run-name>/`. This is a plain folder outside every repository, so every session can write to it. A project's repository holds none of it.
- **Files in a run folder:** `README.md`, `WORKLIST.md` (the one status table), `ORCHESTRATOR.md`, `RULES.md`, `DECISIONS.md`, `plans/`, `reports/`, `briefs/` (one brief per helper: objective, output, tools and sources, limits, stop rule), `returns/` (one hand-back record per helper), `tools/` (the scripts the run uses), `LOCK` (the session that runs this run now), `state/` (one state file per helper, written by the helper), `runs.jsonl`.
- **`QUEUE.md`** at the top of the orchestration folder lists every run and brief, its status and its start command.
- **Models:** plan on the strongest model at `high`. Run the orchestrator and the builders one tier lower at `medium`. Use the middle tier for a small fix. Do not build on the strongest model at `high`, unless the code is truly complex.
- **No questions:** the run takes the planner's recommendation and writes each choice under "Decisions for David", in the pull request and in `reports/SUMMARY.md`. The owner changes what he wants before the merge.
- **Records:** each plan and report names the model that made it. Each helper leaves a checked hand-back record. The orchestrator makes the `runs.jsonl` line from it and adds the cost numbers. The last phase writes `reports/RETRO.md`.
- **Verify step:** before a group counts as done, a verifier with a fresh context checks its pull request against the plan.
- **Requires:** other plugins and tools (compound-engineering, expectation-fit, the `cubic` command with `/cubic-loop`, and, optional, Augment). See "Requires" in the plugin's [README](../README.md#requires). The prepare and run skills check them at the start.
- **Hard stops:** no merge into the main branch, no release, no force-push, no new labels.
- **Agent files:** planners start as the plugin's `ba-planner` agent and builders as its `ba-builder` agent. Precedence, as read in the Claude Code docs on 2026-11-30 (not run): the model comes from the call, then the agent file, then `CLAUDE_CODE_SUBAGENT_MODEL`, then the session model. The effort comes from `CLAUDE_CODE_EFFORT_LEVEL`, then the call, then the agent file. A helper that reaches `maxTurns` returns a partial result and is resumed with `SendMessage`. Plugin agents ignore `hooks`, `mcpServers` and `permissionMode`. `omitClaudeMd` is `false` for both agents: a brief does not yet carry the owner's global rules. `autoCompactWindow` is 200000 for both, a starting guess until turns and tokens are recorded. `experimental` is not set, by choice, until the measurement in davidteren/better_agentic#127 is done.
- **Expectation Fit:** a planner runs `/fit-plan-assist` once before the plan, then `/fit-validate-plan mode:agent`. A builder runs `/fit-review mode:agent` once per head, after `/ce-code-review` and before `/cubic-loop`; a builder that runs as a subagent leaves `/ce-code-review` and `/fit-review` to the orchestrator, which runs them at the top level on the builder's head. The reviews take `plan:<path>` and with `prior:<last report>` on fix rounds. Never default interactive mode. No mid-build review, no per-group `/fit-audit`, and no `/fit-from-pr-learnings` in the run. The contract is in the `RULES.md` template of this plugin.

The rules a run follows are the templates in this plugin: `RULES.md` and the two `ORCHESTRATOR` templates under `skills/ba-orchestration-prepare/references/templates/`. A project's own `AGENTS.md` wins where the two differ.

## Version control

The live run folders are not in a repository. This plugin does not copy them anywhere.

- A copy into version control is optional. The owner's `better_agentic` repository has its own sync tool for that, and owns it. The run skill calls it only when that checkout and tool exist, and continues if they do not.
- Never edit a copy. Write in `~/Projects/orchestration/` and sync.
- Why not a link: a session that works in a git worktree cannot write into the main checkout of that repository. A link would break runs on that repository (tried and reverted on 24 Nov 2026).

## Other files here

- [FILES.md](FILES.md): each file in a run folder in detail: columns, status values, sections, who writes it.
- [TURNS.md](TURNS.md): what happens in a turn of the orchestrator, a planner and a builder.
- [LEARNINGS.md](LEARNINGS.md): what each run taught us, newest first.
- [IMPROVEMENTS.md](IMPROVEMENTS.md): ideas to try, and how to test them.
