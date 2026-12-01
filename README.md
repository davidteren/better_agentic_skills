# better_agentic_skills

A Claude Code plugin marketplace. It holds the skills from the better_agentic project that are ready to share. The repo is private until it is ready to be public.

## What

The first plugin is `ba-orchestration`. It runs a batch of work (a release, a set of issues, a stage) with one orchestrator session. The orchestrator plans on the strongest model, builds on a cheaper one, and opens the pull requests.

| Skill | What it does |
|---|---|
| `ba-orchestration-prepare` | Groups the work, sets the order, picks a model and effort for each group, and writes the run folder. |
| `ba-orchestration-run` | Starts or resumes a run from its `ORCHESTRATOR.md` and runs it to the end with no questions. |
| `ba-orchestration-status` | Shows every run: healthy, problem, or needs the owner. |

## Why

The skills started in the private `better_agentic` repo, mixed with personal session data. A separate repo can become public later without that data, and other plugins can join the same marketplace.

## How

Add the marketplace and install the plugin in Claude Code:

```sh
claude plugin marketplace add davidteren/better_agentic_skills
claude plugin install ba-orchestration@better-agentic-skills
```

---

## Layout

| Path | What is in it |
|---|---|
| `.claude-plugin/marketplace.json` | The marketplace and its list of plugins |
| `plugins/ba-orchestration/skills/` | The three orchestration skills and their templates |
| `plugins/ba-orchestration/docs/` | How runs work, the turns, the learnings and the open improvements |
| `plugins/ba-orchestration/hooks/` | The run guard: a PreToolUse hook that blocks the hard stops while a run marker exists |
| `plugins/ba-orchestration/scripts/` | Standard-library scripts a run uses: `run_marker.py` (the run marker), `handback.py` (hand-back records), `runstate.py` (the run lock and the helper state files), `runs_cost.py` (the cost report), `plan_coverage.py` (the file check of the verify step), `check_deps.py` (the plugins and tools a run needs) |
| `plugins/ba-orchestration/schema/` | The hand-back schemas for planners, builders and verifiers |
| `plugins/ba-orchestration/agents/` | The `ba-planner`, `ba-builder` and `ba-run-verifier` agent files for helpers |
| `evals/orchestration/` | A sample project and a fixture run folder for checks with no model |
| `tests/` | Checks for the manifests, the skills, the agents, the run guard and the rule text (standard library only) |

## Dependencies

- A run needs other plugins and tools: compound-engineering (`/ce-code-review`), expectation-fit (`/fit-plan-assist`, `/fit-validate-plan`, `/fit-review`), the `cubic` command with the `/cubic-loop` skill, and, optional, Augment context retrieval. The install commands and the check are in "Requires" in [the plugin README](plugins/ba-orchestration/README.md#requires).
- Run folders live in `~/Projects/orchestration/` on each computer, outside every repository.
- A copy of the run folders into version control is optional. The owner's `better_agentic` repository owns that sync tool. If its checkout is missing, the skills note it and continue.
- `ba-orchestration-run` and `ba-orchestration-status` use Claude desktop session tools when they exist. Without them they still work: start a run in a terminal with `claude --model <model alias> --effort <effort> "/ba-orchestration-run <project>/<run folder>"`.

## Origin

The files came from `davidteren/better_agentic` at commit `6afab8c` (30 Nov 2026), with their history. The work plan is better_agentic issue #110 (evaluation against Anthropic's orchestration plugins).
