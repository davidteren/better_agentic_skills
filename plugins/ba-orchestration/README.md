# ba-orchestration

Orchestrated runs for Claude Code. One orchestrator session plans a batch of work, starts the helpers that build it, and opens the pull requests. How a run works is in [docs/README.md](docs/README.md).

Install it from the `better-agentic-skills` marketplace:

```sh
claude plugin marketplace add davidteren/better_agentic_skills
claude plugin install ba-orchestration@better-agentic-skills
```

## Requires

A run calls review skills and tools from other plugins. Install them before the first run. `scripts/check_deps.py` checks them, and the prepare and run skills call it at the start.

| Dependency | Kind | What the run uses | Install |
|---|---|---|---|
| compound-engineering | plugin, required | `/ce-code-review` | `claude plugin marketplace add EveryInc/compound-engineering-plugin`, then `claude plugin install compound-engineering@compound-engineering-plugin` |
| expectation-fit | plugin, required | `/fit-plan-assist`, `/fit-validate-plan`, `/fit-review` | `claude plugin marketplace add davidteren/expectation-fit`, then `claude plugin install expectation-fit@expectation-fit-marketplace` |
| cubic | command, required | `cubic review` against the base branch | `curl -fsSL https://cubic.dev/install \| bash` |
| cubic-loop | user skill, required | `/cubic-loop` in local mode | `cubic setup`, or copy the skill to `~/.claude/skills/cubic-loop/` |
| Augment context retrieval | MCP server, optional | `codebase-retrieval`, to find code by meaning | `claude mcp add-json auggie --scope user '{"type":"stdio","command":"auggie","args":["--mcp"]}'`. Without it, helpers use exact search (`grep`, `rg`). |

Check them by hand:

```sh
python3 ~/.claude/plugins/cache/better-agentic-skills/ba-orchestration/<version>/scripts/check_deps.py
```

- Run it from the project folder, or pass `--cwd <project folder>`: a plugin installed for one project counts only there. With `CLAUDE_CONFIG_DIR` set, it reads that folder instead of `~/.claude`.
- A missing required item exits 1, with the install command. A plugin that is turned off exits 1 too, with the `claude plugin enable` command. Install or enable it and start a new session, so the session loads it.
- A missing optional item gives a warning only.
- A run that goes on without a required review lens records it as skipped, with a reason, in each builder's hand-back record (`tools_skipped`). The hand-back check refuses a finished builder record that names `ce-code-review` or `fit-review` in neither `skills`, `tools_used` nor `tools_skipped` with a reason.

**Known limit: two review skills hang inside a helper.** `/ce-code-review` and `/fit-review` start their own reviewer agents, and a helper subagent cannot start agents. So the orchestrator runs these two reviews itself, at the top level, on the builder's head commit. The builder lists them in `tools_skipped` with the reason "subagent: the orchestrator runs it". The orchestrator moves both names to `tools_used` in the builder's record before it records the hand-back. `handback.py record` refuses the record until it does. A builder that runs as its own side session can run them itself. The fix is item 5 of davidteren/better_agentic_skills#5.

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
| Agent | `agents/ba-run-verifier.md` | A verifier helper: checks a pull request against its plan. |

## The run guard

The run skill writes a marker file when an orchestrator session starts. It removes the file when that session ends. The file is `<repository>/.git/ba-orchestration-run.json`, in the common git folder, so every worktree of the repository sees it. It is never committed.

While the marker exists, a PreToolUse hook on Bash checks each `git` and `gh` call in that repository:

| Rule | Blocked |
|---|---|
| `merge` | `gh pr merge`. In a run with an integration branch, only a merge into that branch passes. |
| `push-main` | A push to the main branch, `--all` and `--branches` (also abbreviated, such as `--al`), a matching push (`:`, or `push.default=matching`) and a refspec with a `*` glob. A push with no branch follows `push.default` and the branch's upstream. |
| `push-unknown-branch` | A push whose target the guard cannot name: a computed refspec, a push with no branch that is not the only command in its call or that has a `GIT_*` setting in front, a `remote.<name>.push` or mirror setting, or `-c`, `--git-dir` and similar options. Name the branch instead. |
| `force-push` | `--force`, `-f`, `--force-with-lease`, `--mirror` and a `+` refspec. |
| `tag` | Creating, changing, deleting or pushing a tag. Listing tags passes. |
| `release` | `gh release` other than `list`, `view`, `download`, `verify` and `verify-asset`. |
| `label` | `gh label create` and `gh label clone`. |
| `api` | `gh api` calls that write to a merge, ref, release or label endpoint, and GraphQL mutations that do the same. Reads pass. |
| `merge-not-alone` | In a run with an integration branch: `gh pr merge` in the same Bash call as other commands, so the base branch cannot change after the check. |
| `marker` | Deleting or writing the marker file by hand (`rm`, `mv`, `cp` or a redirection onto it, `sed -i`, `find -delete`, or python or a shell that names it), and `run_marker.py clear` without the marker's own `--run-folder`. Reading it (`cat`, `grep`, `jq`, `python3 -m json.tool`) or naming it in text, such as a commit message, passes. |
| `unparseable` | A command the guard cannot read: quotes or a here-document that do not close, a here-document with an unquoted delimiter whose body holds `$( )` or backticks, `git` or `gh` inside `eval` or shell text, commands piped into a shell (`... | bash`) when they hold `git` or `gh` or come from a here-document, a command name held in a variable, a git alias set with `-c alias.*`, `git send-pack`, or a gh alias that runs a shell command. |
| `marker-unreadable` | Every call above, when the marker file cannot be read. |

Other commands pass. With no marker, every command passes. A `$( )` or backtick command inside double quotes is checked like any other command. A gh alias is expanded with `gh alias list` and checked like the command it stands for.

A block message names the rule, the run folder, the start time and the marker file.

### Clear a stale marker

A session that dies leaves its marker behind. The guard then blocks the calls above in that repository. Every block message ends with the exact command that clears it, with the real script path and repository. The owner runs it:

```sh
python3 ~/.claude/plugins/cache/better-agentic-skills/ba-orchestration/<version>/scripts/run_marker.py --cwd <repository> clear
```

`<version>` is the installed plugin version (see `/plugin`).

Or delete the marker file at the path that the block message names. In a linked worktree `.git` is a file, and the marker lives in the main repository's git folder. An agent never clears another run's marker: the run skill uses `clear --run-folder <run folder>`, which refuses a marker of another run.

## Two hooks, two jobs

- The run guard is in this plugin. It blocks the hard stops of a run, and only during a run.
- A gate hook that blocks `gh pr create` without a gate record is a local file on one computer. It is not in this repo.

## It is a guardrail, not a sandbox

The threat model: the guard stops an honest agent's mistakes during a run. It is not a sandbox against an agent that tries to get around it. It stops the common ways an agent breaks a hard stop by accident, not all of them:

- It does not read a git alias from the git config, a shell function or a script that calls `git`, or a command sent to a terminal tool.
- It reads `gh api` only for the merge, ref, release and label endpoints it knows.
- It does not follow a `cd` that fails, `pushd`, `--git-dir` or `GIT_DIR`.
- It can be led around on purpose: a command name built with `$'...'` quoting or other shell expansion, or `git update-ref` followed by a plain push.
- A folder or branch named `git` or `gh` can confuse it.
- It does not see `npm publish` and other release tools.
- A `gh` call is judged by the marker of its folder. `--repo <other>` does not change that.
- An agent can still delete the marker file with a tool other than Bash, or from inside a script.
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
