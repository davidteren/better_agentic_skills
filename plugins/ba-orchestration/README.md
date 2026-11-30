# ba-orchestration

Orchestrated runs for Claude Code. One orchestrator session plans a batch of work, starts the helpers that build it, and opens the pull requests. How a run works is in [docs/README.md](docs/README.md).

Install it from the `better-agentic-skills` marketplace:

```sh
claude plugin marketplace add davidteren/better_agentic_skills
claude plugin install ba-orchestration@better-agentic-skills
```

## What is in the plugin

| Part | Path | What it does |
|---|---|---|
| Skill | `skills/ba-orchestration-prepare/` | Groups the work and writes the run folder. |
| Skill | `skills/ba-orchestration-run/` | Starts or resumes a run and runs it to the end. |
| Skill | `skills/ba-orchestration-status/` | Shows the state of every run. |
| Hook | `hooks/run_guard.py`, `hooks/hooks.json` | The run guard. It blocks the hard stops while a run marker exists. |
| Script | `scripts/run_marker.py` | Writes and clears the run marker. The run skill calls it. |
| Agent | `agents/ba-planner.md` | A planner helper: model, effort and a turn cap. It has no Edit tool. |
| Agent | `agents/ba-builder.md` | A builder helper: model, effort and a turn cap. |

## The run guard

The run skill writes a marker file when an orchestrator session starts. It removes the file when that session ends. The file is `<repository>/.git/ba-orchestration-run.json`, in the common git folder, so every worktree of the repository sees it. It is never committed.

While the marker exists, a PreToolUse hook on Bash checks each `git` and `gh` call in that repository:

| Rule | Blocked |
|---|---|
| `merge` | `gh pr merge`. In a run with an integration branch, only a merge into that branch passes. |
| `push-main` | A push to the main branch, `--all` and `--branches`. |
| `force-push` | `--force`, `-f`, `--force-with-lease`, `--mirror` and a `+` refspec. |
| `tag` | Creating, changing, deleting or pushing a tag. Listing tags passes. |
| `release` | `gh release` other than `list` and `view`. |
| `label` | `gh label create` and `gh label clone`. |
| `unparseable` | A command the guard cannot read: quotes that do not match, `git` or `gh` inside `eval` or shell text, or a command name held in a variable. |
| `marker-unreadable` | Every call above, when the marker file cannot be read. |

Other commands pass. With no marker, every command passes.

A block message names the rule, the run folder, the start time and the marker file.

### Clear a stale marker

A session that dies leaves its marker behind. The guard then blocks the calls above in that repository. The owner clears it:

```sh
python3 <plugin folder>/scripts/run_marker.py --cwd <repository> clear
```

Or delete the file `<repository>/.git/ba-orchestration-run.json`. An agent never clears another run's marker: the run skill uses `clear --run-folder <run folder>`, which refuses a marker of another run.

## Two hooks, two jobs

- The run guard is in this plugin. It blocks the hard stops of a run, and only during a run.
- A gate hook that blocks `gh pr create` without a gate record is a local file on one computer. It is not in this repo.

## It is a guardrail, not a sandbox

The guard stops the common ways an agent breaks a hard stop. It does not stop all of them:

- It does not read `gh api`, a git alias, a shell function or a script that calls `git`, or a command sent to a terminal tool.
- It does not follow a `cd` that fails, `pushd` or `--git-dir`.
- A folder or branch named `git` or `gh` can confuse it.
- It does not see `npm publish` and other release tools.
- A `gh` call is judged by the marker of its folder. `--repo <other>` does not change that.
- An agent can delete the marker file.
- A helper that runs as a side session can outlive the orchestrator session. After the marker is removed, the guard is off for that helper.
- A project whose rule is "push straight to the main branch" cannot use the guard as it is.

Deny rules in the settings are the second layer.

## Checks after install (owner)

These checks need a model session with the plugin installed. The build did not run them.

1. **The guard fires inside a subagent.** In a scratch repository with a marker, ask a subagent to run `gh pr merge 1`.
   - Expected: a block with `(merge)`.
   - If it passes: add deny rules in the settings, and note it on davidteren/better_agentic#111.
2. **A helper stops at its turn cap and resumes.** Start a copy of `ba-planner` with `maxTurns: 3`.
   - Expected: a partial result, which a `SendMessage` resumes.
   - Note if the resumed helper gets a new turn count, on davidteren/better_agentic#112.
3. **`isolation: worktree` for a builder.** Add `isolation: worktree` to a copy of `ba-builder`.
   - Note the base branch of its worktree, if it can write to the run folder, and if the worktree is removed.
   - If the base is wrong, keep the manual worktree rule. Note it on davidteren/better_agentic#112.
