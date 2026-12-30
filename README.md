# better_agentic_skills

A Claude Code plugin marketplace. It holds the skills from the better_agentic project that are ready to share.

Website: [davidteren.github.io/better_agentic_skills](https://davidteren.github.io/better_agentic_skills/)

## What

The first plugin is `ba-orchestration`. It runs a batch of work (a release, a set of issues, a stage) with one orchestrator session. The orchestrator starts planner helpers on the strongest model and builder helpers on a cheaper one. The orchestrator runs `/ce-code-review` and `/fit-review` on the gate model (`model_gate`, default `opus`), each builder then runs `/cubic-loop` in its own worktree, and the orchestrator opens the pull requests. A routine group (small or medium, nothing sensitive, no risky design and no doubt) gets one review, `/ce-code-review`, unless you configure more. It becomes a full group when its real diff or a P0 or P1 finding says so. The skill `ba-orchestration-gate` runs these reviews and writes a gate record for each head commit. In a run that this version prepares, the rules tell the orchestrator to open no pull request until the check of that record passes. No hook enforces this rule. You review and merge them.

| Skill | What it does |
|---|---|
| `ba-orchestration-setup` | Chooses where run folders live, writes the config files, and sets which hard stops a project relaxes. |
| `ba-orchestration-prepare` | Groups the work, sets the order, picks a model and effort for each group, and writes the run folder. |
| `ba-orchestration-run` | Starts or resumes a run from its `ORCHESTRATOR.md` and runs it to the end. With a path, it asks at most one question, at the start, when the usage of the planning model is low or out. |
| `ba-orchestration-status` | Shows every run: healthy, problem, or needs you. |
| `ba-orchestration-gate` | Runs the review lenses on one head commit, in their fixed order, and writes one report and the gate record. With the default lenses, `/cubic-loop` commits its fixes, and the record names the new head. |
| `ba-orchestration-learn` | Collects the lessons of a run, groups the findings that repeat, and proposes a lasting change for each. It posts nothing without your yes in that session. |
| `ba-orchestration-land` | Lands the pull requests of a run in order. It checks each one, and merges it with a merge commit only on your typed yes in that session. |

The second plugin is `ba-project`. It sets up one project so agents can work in it. It does not need `ba-orchestration`. You start each skill by hand and review what it wrote. Details: [plugins/ba-project/README.md](plugins/ba-project/README.md).

| Skill | What it does |
|---|---|
| `/ba-project:ba-project-verify` | Runs the app, then writes a `verify` skill for the project from the steps that worked. |
| `/ba-project:ba-project-principles` | Drafts `docs/PRODUCT.md`, `docs/DESIGN.md` and `docs/SECURITY.md` (the threat model) from what the project already says. Each line names its source. |
| `/ba-project:ba-project-routines` | Measures the upkeep the project needs, then proposes at most three scheduled tasks. It creates one only on your typed yes for that task. |

## Why

The skills started in the author's private `better_agentic` repository, mixed with personal session data. This public repository holds the skills without that data. Other plugins can join the same marketplace.

## How

Add the marketplace and install the plugin in Claude Code:

```sh
claude plugin marketplace add davidteren/better_agentic_skills
claude plugin install ba-orchestration@better-agentic-skills
```

To set up a project for agents, install the second plugin. You can install it without the first one:

```sh
claude plugin install ba-project@better-agentic-skills
```

## Built for Claude Code

`ba-orchestration` is built for Claude Code. A run uses three things that Claude Code offers:

- It sets a model and an effort level for each helper.
- It starts each helper from an agent file.
- It resumes a helper that stopped.

Other coding agents do not offer all of these. The portable part is the scripts and the run folder, which are plain Python and Markdown. Another agent can read a run folder, or do one job from a brief file. It cannot run the orchestrator.

## Use your own reviews and skills

The default reviews are `/ce-code-review`, `/fit-review` and `/cubic-loop`. A project can choose others in its `.ba-orchestration.yml`:

- **Review lenses** (`review_lenses`): the review skills that each full group must pass. The run then needs only the plugins of the lenses in your list.
- **Stage skills** (`stage_plan`, `stage_build`, `stage_verify`, `stage_open_pr`): your own skill for the main work of a stage.

With neither, a run works as this page describes. The rules and the limits are in [Stage skills and review lenses](plugins/ba-orchestration/README.md#stage-skills-and-review-lenses).

## Before you start

This section, the setup and the first run below are for `ba-orchestration`. For `ba-project` you need Claude Code with plugin support, and `gh` for two of its skills. See its [README](plugins/ba-project/README.md).

- **Claude Code** with plugin support.
- **macOS or Linux.** The run lock uses a Unix file lock (`fcntl`), so Windows is not supported.
- **Python 3.9 or later** as `python3` on your PATH. The scripts use the standard library only.
- **git**, and the **GitHub CLI `gh`**, signed in (`gh auth login`) to the repository you run on. Builders push branches and open pull requests with `gh`.
- **Access to the models a run uses.** The planner agent asks for `fable` (the strongest tier), the builder for `opus`, the verifier for `sonnet` and the status skill for `haiku`. The orchestrator session runs one tier below the strongest. `WORKLIST.md` can set other models for each group. The `model_` keys in the config set a model for each role for every run you prepare. The judging reviews run on `opus`, unless `model_gate` names another model. The line "Gate model and effort" in `WORKLIST.md` can change it for one run.
- **Review plugins and tools.** compound-engineering, expectation-fit, cubic with `/cubic-loop`, and a context retrieval tool should be installed. See [Dependencies](#dependencies).

**Cost warning.** A run uses many tokens. Planners run on your strongest model at `high`. Two runs at the same time reached a usage limit in a few hours. cubic is a paid service with its own account, and its reviews count against a paid quota.

## Set up

Run `/ba-orchestration-setup` once on each computer, and again in each project that needs its own settings, in a Claude Code session in that project folder. It explains and asks:

1. **Where run folders go.** A run uses many sessions in many git worktrees. They all read and write one shared folder outside every repository. Default: `~/Projects/orchestration`. If you have no `~/Projects`, choose another place, such as `~/Desktop/orchestration`.
2. **What this project allows.** Every run has hard stops in its `RULES.md`: no merge into the main branch, no push to it, no force-push, no tag, no release and no new label. They are soft rules that agents follow. A project can relax some of them. Example: on a greenfield project or a proof of concept, allow pushes to main and merges into main. To enforce the branch stops for real (push, force-push, merge), use GitHub branch protection or a ruleset. Tags need a tag ruleset. Releases and labels have no such control.

Then it shows a summary, and on your yes it creates what is missing: the folder with `QUEUE.md`, the user file `~/.config/ba-orchestration/config.yml` (or `$XDG_CONFIG_HOME/ba-orchestration/config.yml` when `XDG_CONFIG_HOME` is set to an absolute path), and (only when you want one) the project file `.ba-orchestration.yml`, which it adds to `.gitignore`. The project file must be a plain file that git does not track: the scripts refuse a tracked file or a symbolic link. It keeps files that exist and tells you which line to edit. The files are short YAML with a comment on each key. Edit them by hand at any time; a change to the run rule switches applies to the next run you prepare. Both files can also hold `handoff: false`. It turns off `HANDOFF.md`, the file that the orchestrator keeps current in the run folder so that a new session can finish a run that stopped. A change to `handoff` applies at the next start of a run. Details: [Set up](plugins/ba-orchestration/README.md#set-up) and [Run rule switches](plugins/ba-orchestration/README.md#run-rule-switches) in the plugin README.

## Your first run

1. **Prepare.** Open a Claude Code session in your project folder, on your strongest model at `high`. Run `/ba-orchestration-prepare` with a goal, for example "the issues labelled release-1.2". It writes the run folder `<orchestration folder>/<project>/<date>-<run name>/` and prints the start command. If you skipped setup, it offers it first.
2. **Read the run folder.** `WORKLIST.md` shows the groups, their order and their models. `DECISIONS.md` shows the open questions and the defaults the run will take. Change what you do not want now, before the run starts.
3. **Start the run in a new session.** In the desktop app, open a new session in the project folder, one model tier below the strongest, at `medium`. Paste the start command: `/ba-orchestration-run <project>/<run folder>`. From a terminal, use the terminal line in "Start command" of `ORCHESTRATOR.md` instead: a terminal session cannot switch to the gate model and effort. The run asks at most one question, at the start: how to plan when the usage of your strongest model is low or out (outside the desktop app: only when a run recorded its limit). Check on it from any folder with `/ba-orchestration-status`.
4. **Read the summary.** When the run ends, read `reports/SUMMARY.md` in the run folder, and its "Decisions for the owner" section. That section lists every choice the run took for you.
5. **Merge.** Review the pull requests and merge them yourself, in the order the summary suggests. In a run with an integration branch where you allowed agent merges, the run merges a group into that branch only when its review gate, checks and labels are done, each review thread has a reply and none is open, and the verifier reports `verified #N` (or the group has no planner, or its row says `not verified: routine`). Groups that stop short stay open for you. You review and merge the integration branch into your main branch. Use a merge commit for that merge and for each pull request, never a squash: the run tested its merge order only with merge commits, and a squash merge drops the commit of each item.

For an example of a run folder in the middle of a run, see [`evals/orchestration/run-folders/myapp/2026-02-01-sample/`](evals/orchestration/run-folders/myapp/2026-02-01-sample/).

## Update and uninstall

To update, run the first line, then the line of each plugin that you installed:

```sh
claude plugin marketplace update better-agentic-skills
claude plugin update ba-orchestration@better-agentic-skills
claude plugin update ba-project@better-agentic-skills
```

From 0.7.0 no hook blocks the hard stops. They are rules that agents follow. To enforce the branch stops for real (push, force-push, merge), use GitHub branch protection or a ruleset. Tags need a tag ruleset. Releases and labels have no such control. A run prepared with 0.6.0 or earlier resumes as usual: the run skill skips its run-marker steps and checks the switches against `RULES.md` at the start. The old marker file `ba-orchestration-run.json` in the folder that `git rev-parse --git-common-dir` prints is harmless; you may delete it.

Restart Claude Code to load the new version.

To uninstall, run the line of each plugin that you installed. Remove the marketplace only when you want neither:

```sh
claude plugin uninstall ba-orchestration@better-agentic-skills
claude plugin uninstall ba-project@better-agentic-skills
claude plugin marketplace remove better-agentic-skills
```

Your run folders in the orchestration folder (default `~/Projects/orchestration/`) stay, and so do the config files.

## What a run will not do

A run never merges into your main branch and never pushes to it. It never force-pushes, tags, releases or creates a label. These hard stops are rules in the run's `RULES.md` that every agent follows. No hook blocks them. You merge. A project can relax some of them with run rule switches (see [Set up](#set-up)); the prepare skill writes them into `RULES.md`. To enforce the branch stops for real (push, force-push, merge), use GitHub branch protection or a ruleset. Tags need a tag ruleset. Releases and labels have no such control. The full list is in [the plugin README](plugins/ba-orchestration/README.md#hard-stops).

---

## Layout

| Path | What is in it |
|---|---|
| `.claude-plugin/marketplace.json` | The marketplace and its list of plugins |
| `plugins/ba-orchestration/skills/` | The orchestration skills and their templates |
| `plugins/ba-orchestration/docs/` | How runs work, the files of a run folder, the turns, the learnings and the open improvements |
| `plugins/ba-orchestration/scripts/` | Standard-library scripts a run uses. See the list below. |
| `plugins/ba-orchestration/schema/` | The hand-back schemas for planners, builders and verifiers |
| `plugins/ba-orchestration/agents/` | The `ba-planner`, `ba-builder` and `ba-run-verifier` agent files for helpers |
| `plugins/ba-project/` | The project setup skills, with their own README and changelog |
| `evals/orchestration/` | A sample project and a fixture run folder for checks with no model |
| `tests/` | Checks for the manifests, the skills, the agents, the config script and the rule text (standard library only) |

The scripts in `plugins/ba-orchestration/scripts/`:

- `handback.py`: checks and records the hand-back records of helpers.
- `runstate.py`: the run lock, the planning claim for all runs and the helper state files.
- `resources.py`: the record of each process that a run starts (process id, start time and a token), its state (live, exited or unknown), and the close-out that stops only the processes of the run.
- `runs_cost.py`: the cost report.
- `transcript_cost.py`: reads a helper transcript and fills turns and billed tokens on its `runs.jsonl` line.
- `run_snapshot.py`: one JSON snapshot of every run, for the run pane.
- `plan_coverage.py`: the file check of the verify step.
- `check_deps.py`: checks the plugins and tools a run needs.
- `check_checkout.py`: reports a checkout that is behind, on another branch, or dirty. It fetches and does not update the checkout.
- `worktree_cleanup.py`: removes a builder worktree only when it is clean and all its commits are in the base, and lists stale ones. A squash-merged worktree is kept.
- `github_writes.py`: checks that a commit is on the remote branch before a reply names it, logs each GitHub write of a run to `github-writes.jsonl`, and finds the comments, issues, merges and edits that the log does not hold.
- `ba_config.py`: reads the user and project config files, prints the orchestration folder, and writes the config templates.
- `gate_record.py`: writes the gate record of a head commit, and checks that a record names the commit, each lens ran or is skipped with a reason, one lens or more ran on that commit, the reviews start at the base of the pull request or at an earlier commit of it (`--base`), and no P0 or P1 finding is open.
- `learn.py`: collects the lessons of a run from the retro, the verifier records and the review threads of each pull request, groups the ones that repeat, and checks a draft for leaks before it is posted. It also checks a plan before its copy goes into your repository.
- `land.py`: checks the merge order of the pull requests of a run against the stack, says if one pull request is ready to merge, and checks a merged one. It changes nothing on GitHub.

[The plugin README](plugins/ba-orchestration/README.md#what-is-in-the-plugin) says more about each one.

## Dependencies

- **Review plugins and tools.** These should be installed:
  - [compound-engineering](https://github.com/EveryInc/compound-engineering-plugin) (`/ce-code-review`)
  - [expectation-fit](https://github.com/davidteren/expectation-fit) (`/fit-plan-assist`, `/fit-validate-plan`, `/fit-review`)
  - [cubic](https://cubic.dev), the `cubic` command with the `/cubic-loop` skill
  - a context retrieval tool: [Augment](https://www.augmentcode.com), or another MCP server that searches code by meaning
- **What happens without them.** `check_deps.py` marks every item but the context retrieval tool as required. A missing required item makes it exit 1, and the run stops at the start. To go on without one, list it under "Skipped review lenses" in the run's `DECISIONS.md`, with a reason. The run then records each missing review as skipped, with that reason. A run gives better results with all of them.
- **Install commands and the check** are in "Requires" in [the plugin README](plugins/ba-orchestration/README.md#requires).
- **Run folders** live in the orchestration folder on each computer, outside every repository. Default: `~/Projects/orchestration/`. The setup skill sets another place, and a project can set its own.
- **No copy by default.** This plugin does not copy run folders anywhere. To keep a record in git, copy a folder yourself, or name a sync step in your own rules or the project's rules: the run skill then runs it after planning, after each pull request and when the run ends. Never copy it into the project's own repository.
- **Desktop app or terminal.** `ba-orchestration-run` and `ba-orchestration-status` use Claude desktop session tools when they exist. Without them they still work: start a run in a terminal with `claude --model <gate model alias> --effort <gate effort> "/ba-orchestration-run <project>/<run folder>"`.

## Coming: a readiness check for each issue

A run never stops to ask, so everything must be known and decided up front. Before a run starts, the prepare step will rate each issue for enough context to do the work with high confidence. An issue that is not ready stays out of the run, with a list of the facts it needs. Tracked in [issue #23](https://github.com/davidteren/better_agentic_skills/issues/23).

## Recursive self-improvement

Each run learns from its own reviews. At the close of a run, the learn skill (`/ba-orchestration-learn`) reads the verifier records, the retro and the review threads of each pull request. It finds the findings that repeat and proposes a lasting fix for each: a test, a lint rule, a project rule or a CI or branch-protection check. The proposals are in the summary under "Proposed improvements" and in `learn/proposals.md` in the run folder. The proposals from the retro are only in that file, because the retro is written after the summary. You accept or reject each one, and nothing is posted or changed without your yes. After the merges, call the skill one more time: it then also reads the review threads and the fix commits that came after the close. A lesson about the plugin becomes a draft for this repository, and a script refuses a draft that holds a name of your project that it can read in the run folder. A clean check is not a proof, so read each draft before your yes. A lesson about your project stays in your project. Built for [issue #22](https://github.com/davidteren/better_agentic_skills/issues/22) and [issue #54](https://github.com/davidteren/better_agentic_skills/issues/54).

## Changes

See [CHANGELOG.md](CHANGELOG.md) for `ba-orchestration` and [plugins/ba-project/CHANGELOG.md](plugins/ba-project/CHANGELOG.md) for `ba-project`.

## Origin

The files came from the author's private `better_agentic` repository on 30 Nov 2026 (its commit `6afab8c`). Their history was imported, with new commit ids. Open work is tracked in this repository's issues. Issue [#5](https://github.com/davidteren/better_agentic_skills/issues/5) lists the open decisions from the first run.

## Licence

MIT. See [LICENSE](LICENSE).
