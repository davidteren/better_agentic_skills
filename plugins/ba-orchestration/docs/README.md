# Orchestrated runs

One go-ahead from you, one summary to read. An orchestrator session starts helpers that plan a batch of work and build it. The orchestrator runs `/ce-code-review` and `/fit-review` and opens the pull requests. The builders run `/cubic-loop` in their own worktrees and answer the review bots.

## What it is

A way to do a batch of work (a release, a set of issues, a stage) with little of your attention.

0. **Set up** (`/ba-orchestration-setup`), once per computer and per project: choose the orchestration folder and which hard stops the project allows. This writes the config files.
1. **Prepare** (`/ba-orchestration-prepare`): group the work by the code it changes, set the order, and give each group a model and effort. This writes a run folder.
2. **Run** (`/ba-orchestration-run`): one orchestrator session starts a planner for each group, then a builder for each one. It never stops to ask. Each head commit goes through the review gate (`/ba-orchestration-gate`, which also works outside a run) before its pull request opens. That is a run rule: no hook enforces it. A run that was prepared before version 0.8.20 keeps its old rules and writes no gate record.
3. **Watch** (`/ba-orchestration-status`): a short overview of every run, from any folder.
4. **Review:** you read one summary with "Decisions for the owner", then merge. The land skill (`/ba-orchestration-land`) does the merges with you, lowest of a stack first: it checks each pull request and merges it only on your typed yes. It is for pull requests into the main branch: a run with an integration branch merges its groups by the rules in its own `ORCHESTRATOR.md`.

Some names are fixed text that the scripts and skills look for: the plan heading "Decisions for the owner" and the queue status `needs owner`. These words name no person: to put a name into the text of a run, set `owner_name` in a config file.

## What we want from it

- Fewer stops. In November 2026, 23% of the author's typed prompts were "continue" or "yes".
- Lower cost. The strongest model plans. A cheaper model builds from the plan.
- The same quality. Every pull request still passes the review gate: each lens of the run that you did not waive in a full group, and one judging review by default in a routine group.
- A record of each run, so the next one is better.
- **Coming: a readiness check.** Before a run starts, the prepare step rates each issue: can a planner and a builder do it with high confidence, with no need to ask? An issue without enough context stays out of the run, with a list of the missing facts. A run never stops to ask, so everything must be known and decided up front. Tracked in [issue #23](https://github.com/davidteren/better_agentic_skills/issues/23).
- **Recursive self-improvement.** At the close of a run, the learn skill (`/ba-orchestration-learn`) reads the verifier records, the retro and the review threads of each pull request. It finds the findings that repeat and proposes a lasting fix for each: a test, a lint rule, a project rule or a CI or branch-protection check. You accept or reject each proposal, and the skill posts nothing without your yes in that session. Call it one more time after the merges. The files are in "`learn/`" in [FILES.md](FILES.md).

## How it works

- **Where a run lives:** `<orchestration folder>/<project>/<YYYY-MM-DD>-<run-name>/`. The orchestration folder is `orchestration_folder` in the project file (`.ba-orchestration.yml`), else in the user file, else the default `~/Projects/orchestration`. The setup skill writes these files. This is a plain folder outside every repository, so every session can write to it. A project's repository holds none of it.
- **Files in a run folder:** see the table below. [FILES.md](FILES.md) gives each file in detail.
- **`QUEUE.md`** at the top of the orchestration folder lists every run and brief, its status and its start command.
- **Models:** plan on the strongest model at `high`. Run the orchestrator and the builders one tier lower at `medium`. Use the middle tier for a small fix. Do not build on the strongest model at `high`, unless the code is truly complex. Verifiers run on the middle tier at `medium`, or on the strongest model when a group's notes say so. The two judging reviews run on the gate model (`model_gate`, default `opus`) at `high`.
- **No questions:** the run takes the planner's recommendation and writes each choice under "Decisions for the owner", in the pull request and in `reports/SUMMARY.md`. You change what you want before the merge.
- **Records:** each plan and report names the model that made it. Each helper leaves a checked hand-back record. The orchestrator makes the `runs.jsonl` line from it and adds the cost numbers. The last phase writes `reports/RETRO.md`. The summary has a "Proposed improvements" section: the learn skill writes the proposals to `learn/proposals.md`, and the orchestrator copies the table.
- **Verify step:** before a group counts as done, a verifier with a fresh context checks its pull request against the plan. A group built with no plan has nothing to check against. It ends as `pr-open #N (not verified: no plan)`. A routine group (small or medium, nothing sensitive) runs one judging review and gets no verifier. It ends as `pr-open #N (not verified: routine)`. `routine_lenses` and `routine_verify` change that.
- **One orchestrator:** the `LOCK` file stops a second orchestrator session on the same run. A lock with no sign of life for 120 minutes is stale, and a new start takes it over.
- **Handoff:** the orchestrator keeps `HANDOFF.md` in the run folder current. A new session, also on another account, can finish a run that stopped from that file and the run folder alone. After a usage limit, that session still starts no helper on the limited model before the reset time. It can continue the work that needs no limited model. The setting `handoff: false` turns it off.
- **Requires:** other plugins and tools (compound-engineering, expectation-fit, and the `cubic` command with `/cubic-loop`). A context retrieval tool such as Augment is optional: without it, helpers use exact search (`grep`, `rg`). See "Requires" in [the plugin README](../README.md#requires). The prepare and run skills check them at the start. A run stops when a required one is missing, unless `DECISIONS.md` lists it under "Skipped review lenses".
- **Your own reviews and skills:** a project can name its own review lenses (`review_lenses`) and one skill for each stage (`stage_plan`, `stage_build`, `stage_verify`, `stage_open_pr`) in `.ba-orchestration.yml`. This page describes the defaults. See "Stage skills and review lenses" in [the plugin README](../README.md#stage-skills-and-review-lenses).
- **Hard stops:** by default, a run never merges into or pushes to the main branch. It never tags, releases, force-pushes or creates a label. It never commits the run folder, and it never stops to ask you. These are rules in `RULES.md` that every helper follows, not a technical block. A project can relax some of them with run rule switches. To enforce the branch and tag stops for real, use GitHub branch protection or a ruleset. Releases and labels have no such control; limit them through the account's permissions. The full list is in [the plugin README](../README.md#hard-stops).
- **Agent files:** planners start as the plugin's `ba-planner` agent, builders as `ba-builder` and verifiers as `ba-run-verifier`. A helper that reaches `maxTurns` returns a partial result and is resumed with `SendMessage`. Plugin agents ignore `hooks`, `mcpServers` and `permissionMode`.
  - Precedence, as read in the Claude Code docs on 2026-11-30 (not tested in a run): the model comes from the call, then the agent file, then `CLAUDE_CODE_SUBAGENT_MODEL`, then the session model. The effort comes from `CLAUDE_CODE_EFFORT_LEVEL`, then the call, then the agent file.
  - Do not set `CLAUDE_CODE_SUBAGENT_MODEL` to a cheaper model. The review-gate lenses follow the session that starts them, so that variable would move the judges off the gate model (read in the docs, not tested in a run). `/ce-code-review` and `/fit-review` start the lenses themselves, so no call or agent file of this plugin sets their model: the gate's model comes from the orchestrator's switch to the gate model.
  - `omitClaudeMd` is `false` for the planner and the builder, so each still loads your `CLAUDE.md` files. It is `true` for the verifier: it checks a diff against a plan, and those files only fill its small cap.
  - `autoCompactWindow` is 200000 for all three, a starting guess until turns and tokens are recorded. `experimental` is not set yet.
  - `maxTurns` is 90 for the planner, 200 for the builder and 40 for the verifier. The planner and builder files say where their numbers come from. No run has recorded turns yet.
- **Skill model headers:** read in the [Claude Code skills docs](https://code.claude.com/docs/en/skills) on 2026-12-03 (not tested in a real session). A skill's `model` applies only when the user types `/name`. When Claude starts the skill itself, the session keeps its model, unless the skill sets `context: fork`: then the value is the forked subagent's model. `background: false` makes that subagent finish in the same turn and keeps the full tool set. The default `true` answers later, with fewer tools. Without a fork, `effort` applies for the rest of the turn. With `context: fork`, it is the fork's effort, unless `CLAUDE_CODE_EFFORT_LEVEL` is set.
  - `ba-orchestration-status` sets `context: fork`, `background: false`, `model: haiku` and `effort: low`. It only reads, and it needs no chat history, so the cheap model applies when you ask in plain words too. It leaves `agent` unset, so the fork uses `general-purpose`. The built-in Explore agent follows the parent conversation's model, which would drop the cheap header.
  - `ba-orchestration-setup` asks you questions, and `ba-orchestration-prepare` and `ba-orchestration-run` need the session and its tools. They set no `model` and stay in the session, so their model lines are advice, not a switch.
- **Expectation Fit:** a planner runs `/fit-plan-assist` once before the plan, then `/fit-validate-plan mode:agent`. A builder runs the review gate once per head with `/ba-orchestration-gate`. That skill holds the review lenses and their order.
  - A builder that runs as a subagent pushes the branch and returns. It does not open the pull request. The orchestrator runs the two judging lenses of the gate (`/ba-orchestration-gate` with `lenses:judging`) on the gate model and effort, and sends the builder the path of the gate report, not the findings. When a judging lens does not finish, the orchestrator makes the judging call again one time. When it again does not finish, the group is `blocked`. The builder applies the findings and runs the gate with `lenses:cubic-loop` in its own worktree. Then the orchestrator runs the record check (`gate_record.py check`) and opens the pull request and resumes the builder for CI, the review-bot replies and the fixes. When the record check says that no lens looked at the pushed head, the orchestrator runs the two reviews a second time. It does the same one time for each group when the builder's commits after the two reviews are large (the limit in step 3 of the gate skill). A review that `DECISIONS.md` waives does not run again, and there is no second time when both are waived. When the orchestrator passes `--gate-model` and `--gate-effort` to `handback.py record`, the builder's `runs.jsonl` line records the model and effort of the two reviews as `gate_model` and `gate_effort`. The two fields are optional: the orchestrator sets them, not the builder.
  - `/fit-review` takes `plan:<path>`. On a fix round it also takes `prior:<last report>`.
  - Never default interactive mode. No mid-build review, no per-group `/fit-audit`, and no `/fit-from-pr-learnings` in the run. The contract is in the `RULES.md` template of this plugin.

The rules a run follows are the templates in this plugin: `RULES.md` and the two `ORCHESTRATOR` templates under `skills/ba-orchestration-prepare/references/templates/`. A project's own `AGENTS.md` wins where the two differ.

### Files in a run folder

| File | What it holds |
|---|---|
| `README.md` | Status in three lines, the scope and the order of events |
| `WORKLIST.md` | The one status table |
| `ORCHESTRATOR.md` | The program of the run, and its start command |
| `RULES.md` | The rules for every helper, and the hard stops |
| `DECISIONS.md` | Open and made decisions, and the choices the run took |
| `STATE.md` | A log, with a stop block before each stop |
| `HANDOFF.md` | For a new session: the three handoff lines, the state of each group, the steps left and the start prompt |
| `LOCK` | The session that runs this run now |
| `LOCK.mutex` | An empty file for the operating system lock |
| `LIMIT` | The usage limit of each model and its reset time, written by `runstate.py limit` |
| `resources/` | One record for each process that the run started, written by `resources.py start` |
| `plans/` | One plan per group |
| `reports/` | Group reports, verify reports, `SUMMARY.md` and `RETRO.md` |
| `briefs/` | One brief per helper: objective, output, tools and sources, limits, stop rule |
| `returns/` | One hand-back record per helper |
| `state/` | One state file per helper, written by the helper |
| `tools/` | The scripts and schemas the run uses |
| `runs.jsonl` | One line per helper hand-back |
| `github-writes.jsonl` | One line per GitHub write of the run |

## Version control

The live run folders are not in a repository. This plugin does not copy them anywhere.

- To keep a record, copy a folder yourself. Never copy it into the project's own repository.
- Never edit a copy. Write in the orchestration folder.
- Why not a link: a session that works in a git worktree cannot write into the main checkout of that repository. A link would break runs on that repository (tried and reverted on 24 Nov 2026).

## Other files here

- [FILES.md](FILES.md): each file in a run folder in detail: columns, status values, sections, who writes it.
- [TURNS.md](TURNS.md): a case study of one run: what happens in a turn of the orchestrator, a planner and a builder.
- [LEARNINGS.md](LEARNINGS.md): what each run taught us, newest first.
- [IMPROVEMENTS.md](IMPROVEMENTS.md): ideas to try, and how to test them.
- [CLOUD.md](CLOUD.md): a study of what stops a run from working in a cloud session, and the trial to do next.
