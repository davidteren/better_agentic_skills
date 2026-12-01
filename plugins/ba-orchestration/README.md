# ba-orchestration

Orchestrated runs for Claude Code. One orchestrator session starts planner helpers for a batch of work, then builder helpers that build it and open the pull requests. You review and merge. How a run works is in [docs/README.md](docs/README.md).

Install it from the `better-agentic-skills` marketplace:

```sh
claude plugin marketplace add davidteren/better_agentic_skills
claude plugin install ba-orchestration@better-agentic-skills
```

The basics a run needs (operating system, Python, git, gh, models) and a first-run walkthrough are in [the root README](../../README.md#before-you-start).

## Built for Claude Code

A run sets a model and an effort level for each helper, starts helpers from agent files, resumes them, and enforces the hard stops with a hook. These are Claude Code features, so the orchestrator runs only in Claude Code. The scripts and the run folder are plain Python and Markdown, and another agent can read them. See [Built for Claude Code](../../README.md#built-for-claude-code) in the root README.

## Set up

Run `/ba-orchestration-setup` once on each computer, and again in a project that needs its own settings. It asks questions, confirms, and then writes:

- **The orchestration folder.** Every run folder lives here, with `QUEUE.md` at the top. A run uses many sessions in many git worktrees, and they all read and write the same files, so the folder is outside every repository. Default: `~/Projects/orchestration`. Choose another place, such as `~/Desktop/orchestration`, if you have no `~/Projects`.
- **The user file** `~/.config/ba-orchestration/config.yml` (or `$XDG_CONFIG_HOME/ba-orchestration/config.yml`). It holds `orchestration_folder`.
- **The project file** `.ba-orchestration.yml` in the root of the project's main checkout, only when you want one. It can hold its own `orchestration_folder` (that folder then has its own `QUEUE.md`, and the status skill sees it only from this project), and the run guard switches (see "Guard switches"). The skill adds `/.ba-orchestration.yml` to the project's `.gitignore`. Every git worktree of the project reads the one file in the main checkout.

The project file wins over the user file, and the user file wins over the defaults. With no file, the folder is `~/Projects/orchestration` and every guard is on, as in version 0.5.1. The prepare skill offers setup when no file exists.

The files use a small part of YAML: one `key: value` per line, comments with `#`, `true` or `false`, and strings with or without quotes. No nesting and no lists. A wrong line stops the scripts with a message that names the file and the line. One script goes on: `run_marker.py write` starts the run with every guard on and prints a warning, so a run is never left without its guard. A folder path may not hold a space, a tab, a quote, a backslash, `$` or a backtick, because run commands use it without quotes. The templates explain each key: `skills/ba-orchestration-setup/references/config.user.yml` and `config.project.yml`.

To see the settings and where each comes from:

```sh
python3 ~/.claude/plugins/cache/better-agentic-skills/ba-orchestration/<version>/scripts/ba_config.py show
```

## Requires

A run calls review skills and tools from other plugins. These should be installed before the first run. `scripts/check_deps.py` checks them, and the prepare and run skills call it at the start.

| Dependency | Kind | What the run uses | Install |
|---|---|---|---|
| [compound-engineering](https://github.com/EveryInc/compound-engineering-plugin) | plugin, required | `/ce-code-review` | `claude plugin marketplace add EveryInc/compound-engineering-plugin`, then `claude plugin install compound-engineering@compound-engineering-plugin` |
| [expectation-fit](https://github.com/davidteren/expectation-fit) | plugin, required | `/fit-plan-assist`, `/fit-validate-plan`, `/fit-review` | `claude plugin marketplace add davidteren/expectation-fit`, then `claude plugin install expectation-fit@expectation-fit-marketplace` |
| [cubic](https://cubic.dev) | command, required | `cubic review` against the base branch | `curl -fsSL https://cubic.dev/install \| bash`, then sign in with `cubic auth`. cubic is a paid service. |
| cubic-loop | user skill, required | `/cubic-loop` in local mode | `cubic setup`, after the cubic command is installed and signed in. |
| Context retrieval: [Augment](https://www.augmentcode.com), or another MCP server that searches code by meaning | MCP server, optional | `codebase-retrieval`, to find code by meaning | For Augment: install its CLI (`auggie`) and sign in, as Augment's docs say. Then run `claude mcp add-json auggie --scope user '{"type":"stdio","command":"auggie","args":["--mcp"]}'`. Without a context retrieval tool, helpers use exact search (`grep`, `rg`). |

A run can go on without a required item, as "Run without a dependency" below says. It then records each missing review as skipped, with a reason. A run gives better results with every item installed.

The check does not look for `git`, `gh` or `python3`. Check them yourself (see [Before you start](../../README.md#before-you-start)).

### Check by hand

```sh
python3 ~/.claude/plugins/cache/better-agentic-skills/ba-orchestration/<version>/scripts/check_deps.py --cwd <project folder>
```

- Run it from the project folder, or pass `--cwd <project folder>`. A plugin installed for one project counts only there.
- With `CLAUDE_CONFIG_DIR` set, it reads that folder instead of `~/.claude`, and `$CLAUDE_CONFIG_DIR/.claude.json` instead of `~/.claude.json`.
- Each item prints one line: `found:`, `missing:` (a required item) or `warning: missing:` (an optional item).
- A missing item adds an `install:` line. A plugin that is turned off adds an `enable:` line with the `claude plugin enable` command. Install or enable it, then start a new session, so the session loads it.
- The cubic-loop skill counts when it is in `~/.claude/skills/`, in the project's `.claude/skills/`, or in any enabled plugin.
- The context retrieval check looks for an MCP server named `auggie`, `augment` or `auggie-mcp`, in `~/.claude.json` or the project's `.mcp.json`. With another server, the check prints a warning. You can ignore it.
- Exit 0: every required item is found. A missing optional item gives a warning only.
- Exit 1: a required item is missing or turned off, or a plugin settings file (`installed_plugins.json` or a `settings.json`) cannot be read. For a file that cannot be read, fix the file and run the check again. An MCP file (`~/.claude.json` or `.mcp.json`) that cannot be read does not change the exit code: it adds a note to the context retrieval line.
- Exit 2: wrong use, or the script failed.
- Other flags, used by the tests: `--claude-dir`, `--claude-json`, `--path`.

### Run without a dependency

A missing required item stops the run at the start. To run without it on purpose, add this section to the run's `DECISIONS.md`, with one line for each missing item: the item, the reviews it gives, and your reason.

```
## Skipped review lenses

- cubic and cubic-loop: gives cubic-loop. Reason: no cubic account for this project.
```

The run then tells each helper to record that review in `tools_skipped`, with your reason. The review names are `ce-code-review` (from compound-engineering), `fit-review` (from expectation-fit) and `cubic-loop` (from cubic and cubic-loop). The hand-back check enforces only `ce-code-review` and `fit-review`: it does not check `cubic-loop`. It refuses a finished builder record that names `ce-code-review` or `fit-review` in neither `skills`, `tools_used` nor `tools_skipped` with a reason.

### Known limit: two review skills hang inside a helper

`/ce-code-review` and `/fit-review` start their own reviewer agents, and a helper subagent cannot start agents. So the orchestrator runs these two reviews itself, at the top level, on the builder's head commit.

- The builder lists them in `tools_skipped` with the reason "subagent: the orchestrator runs it".
- The orchestrator moves both names to `tools_used` in the builder's record before it records the hand-back. `handback.py record` refuses the record until it does.
- A builder that runs as its own side session can run them itself.

The fix is item 5 of [issue #5](https://github.com/davidteren/better_agentic_skills/issues/5).

## What is in the plugin

| Part | Path | What it does |
|---|---|---|
| Skill | `skills/ba-orchestration-setup/` | Chooses the orchestration folder and the project's guard switches, and writes the config files. Its templates are in `references/`. |
| Skill | `skills/ba-orchestration-prepare/` | Groups the work and writes the run folder. Its templates are in `references/templates/`. |
| Skill | `skills/ba-orchestration-run/` | Starts or resumes a run and runs it to the end. |
| Skill | `skills/ba-orchestration-status/` | Shows the state of every run. |
| Hook | `hooks/run_guard.py`, `hooks/hooks.json` | The run guard. It blocks the hard stops while a run marker exists. |
| Script | `scripts/run_marker.py` | Writes and clears the run marker, with the project's guard switches in it. The run skill calls it. |
| Script | `scripts/ba_config.py` | Reads the config files. Prints the orchestration folder (`folder`) and every setting with its source (`show`). Writes the config templates and the folder (`write-user`, `write-project`, `init-folder`). |
| Script | `scripts/check_deps.py` | Checks the plugins and tools a run needs. The prepare and run skills call it first. |
| Script | `scripts/runstate.py` | The run lock (`acquire`, `heartbeat`, `release`), the helper state files (`helper`) and a read-only `status`. |
| Script | `scripts/handback.py` | Checks a helper's hand-back record (`check`). Writes the `runs.jsonl` line (`record`, `record-missing`). Checks that a plan is complete (`plan-ready`). |
| Script | `scripts/plan_coverage.py` | The file check of the verify step. It compares the files of a pull request with the plan's "Units and files" table. |
| Script | `scripts/runs_cost.py` | Prints the cost of one run or many, from their `runs.jsonl` files. It writes nothing. |
| Schemas | `schema/*-return.schema.json` | The form of the hand-back record of each helper role. |
| Agent | `agents/ba-planner.md` | A planner helper: model, effort and a turn cap. It has no Edit tool. |
| Agent | `agents/ba-builder.md` | A builder helper: model, effort and a turn cap. |
| Agent | `agents/ba-run-verifier.md` | A verifier helper: checks a pull request against its plan. |
| Docs | `docs/` | How runs work, each file of a run folder, the turns, the learnings and the open ideas. |

### Fixed names

Some text in a run is fixed, because the scripts and skills look for it:

- The heading "Decisions for David" in a plan. `handback.py plan-ready` refuses a plan without it.
- The queue status `needs David`.

David is the author of this plugin. In this version, the text stays the same on your own runs. Read "David" there as "the person who owns the run".

## Hard stops

The `RULES.md` template of every run holds this list. Every planner, builder and verifier follows it.

- Never merge a pull request into the main branch. Never push to it.
- Never tag, publish or release.
- Never force-push, and never delete a branch or worktree you did not create.
- Never commit the run folder or any file from it.
- Never create a new label.
- Never stop to ask. Take the plan's recommendation, build it, and write the choice under "Decisions for David".

The run guard hook enforces six kinds of command: merge, push to the main branch, force-push, tag, release and new label. It also blocks `gh api` writes to those endpoints, and edits of the marker file and the project config file. The other stops are rules that the helpers keep.

A project can allow some of the six with a guard switch in its config file. The prepare skill then changes the matching line in "Hard stops" of the run's `RULES.md`, so the helpers know.

## The run guard

The run guard is the only hook in this plugin. Your own setup may add hooks of its own.

The run skill writes a marker file when an orchestrator session starts. It removes the file when that session ends. The file is `<repository>/.git/ba-orchestration-run.json`, in the common git folder, so every worktree of the repository sees it. It is never committed.

While the marker exists, a PreToolUse hook checks each `git` and `gh` call in that repository, and each change to the marker or the project config file by Bash or by the Write, Edit, MultiEdit and NotebookEdit tools:

| Rule | Blocked |
|---|---|
| `merge` | `gh pr merge`. In a run with an integration branch, only a merge into that branch passes. |
| `merge-not-alone` | In a run with an integration branch: `gh pr merge` in the same Bash call as other commands. The base branch could change after the check. |
| `merge-base-unknown` | In a run with an integration branch: `gh pr merge` when the guard cannot read the pull request's base branch. |
| `push-main` | A push that updates the main branch. This covers a named main branch, and `--all` and `--branches` with their short forms (such as `--al`). It also covers a matching push (`:` or `push.default=matching`) and a refspec with a `*` glob. A push with no branch follows `push.default` and the branch's upstream. |
| `push-unknown-branch` | A push whose target the guard cannot name. Name the branch instead. Examples: a computed refspec (with `$`), or a `HEAD` that it cannot resolve. A push with no branch that is not the only command in its call, or that has a `GIT_*`, `HOME` or `XDG_CONFIG_HOME` setting in front. A push with a `GIT_CONFIG*`, `GIT_DIR`, `GIT_COMMON_DIR`, `HOME` or `XDG_CONFIG_HOME` setting in front. A `remote.<name>.push` or mirror setting. A `-c` or `--config-env` setting of a `push.*`, `remote.*`, `branch.*` or `include*` key. `--git-dir`, `--work-tree`, `--namespace` or `--bare`. |
| `force-push` | `--force`, `--force-with-lease`, `--force-if-includes` and `--mirror`, also abbreviated. Any short flag group with `f`, such as `-f` or `-uf`. A `+` refspec. |
| `tag` | Creating, changing, deleting or pushing a tag. Listing tags passes. With the git setting `push.followTags` on, every push is blocked unless it has `--no-follow-tags`. |
| `release` | `gh release` other than `list`, `view`, `download`, `verify` and `verify-asset`. |
| `label` | `gh label create` and `gh label clone`. |
| `api` | `gh api` calls that write to a merge, git ref, release or repository label endpoint. GraphQL mutations that do the same. Reads pass. |
| `marker` | Deleting or writing the marker file by hand: `rm`, `mv`, `cp` or a redirection onto it, `sed -i`, `find -delete`, or python or a shell that names it. Also `run_marker.py clear` without the marker's own `--run-folder`. Reading the marker passes (`cat`, `grep`, `jq`, `python3 -m json.tool`). Naming it in text, such as a commit message, passes too. |
| `config` | Changing the project config file `.ba-orchestration.yml` (any case of the name) during a run, by Bash, by a file tool, or by `ba_config.py write-project`. Reading it passes. A file tool on a symbolic link is judged by the file it points to. A file tool on the marker file is blocked as `marker`. The match is on the name, so during a run a `sed -i` or a script that names the file in its text, or a file of that name in a subfolder, is blocked too. |
| `unparseable` | A command the guard cannot read. Examples: quotes or a here-document that do not close. A here-document with an unquoted delimiter whose body holds `$( )` or backticks. `git` or `gh` inside `eval` or shell text. Commands piped into a shell (`... \| bash`) when they hold `git` or `gh` or come from a here-document. A command name held in a variable. A git alias set with `-c alias.*`, `git send-pack`, or a gh alias that runs a shell command. |
| `marker-unreadable` | Every call above, when the marker file cannot be read. |

Other commands pass. With no marker, every command passes. A `$( )` or backtick command inside double quotes is checked like any other command. A gh alias is expanded with `gh alias list` and checked like the command it stands for.

When the guard itself fails, it blocks the command inside a run. Outside a run it lets the command pass, with a notice. The same holds when its git and gh lookups take more than 45 seconds for one command. Hook input that is not JSON is not checked: the command goes ahead.

### Guard switches

Each switch in the project file `.ba-orchestration.yml` allows one rule. All are `false` by default.

| Switch | Allows rule | What passes |
|---|---|---|
| `allow_push_main` | `push-main` | A push that updates the main branch: a named main branch, `--all`, `--branches`, a matching push, a `*` refspec of branches. Deleting the main branch and `--prune` also need `allow_force_push`. |
| `allow_merge_main` | `merge` | `gh pr merge` of a pull request into the main branch. The checks of `merge-not-alone` and `merge-base-unknown` still apply. |
| `allow_force_push` | `force-push` | `--force`, `--force-with-lease`, `--force-if-includes`, `-f`, a `+` refspec, `--prune`. A force-push to the main branch also needs `allow_push_main`. `--mirror` needs `allow_push_main` and `allow_tags` too. |
| `allow_tags` | `tag` | Creating, changing, deleting and pushing tags. |
| `allow_releases` | `release` | `gh release create`, `edit`, `delete`, `upload`. Without `allow_tags`, `gh release create` needs `--verify-tag` (the tag must exist), and any release command that can create, move or delete a tag stays blocked: `delete --cleanup-tag`, and `edit` with `--tag`, `--draft` or `--target`. `upload` and `delete-asset` pass. |
| `allow_new_labels` | `label` | `gh label create`, `gh label clone`. |

- A greenfield project that lets agents push to main and merge their own pull requests sets `allow_push_main: true` and `allow_merge_main: true`.
- The `api`, `marker`, `config`, `unparseable` and `push-unknown-branch` rules have no switch. A `gh api` write stays blocked with every switch, because its path does not say which branch it changes. Use `gh pr merge`, `gh release` or `gh label` instead.
- `run_marker.py write` copies the switches into the marker when the orchestrator session starts, and prints the switches that are on. The guard reads them from the marker only. A change to the config file applies to the next orchestrator session that writes a new marker. A resumed write warns about a changed switch and keeps the old value.
- A config file that is not valid, a project file that git tracks, and a project file that is a symbolic link each give every switch `false`: every guard stays on. The marker script prints a warning, and every block message names the error.
- Guard switches belong in the project file only. A switch in the user file is an error.

### Block messages

A block message names the rule, the reason, the run folder, the start time and the marker file.

- For a rule with a switch, a line names the switch and the full path of the project file. It says that the owner sets it before a run starts. After a config file that was not valid, that line names the error instead.
- A line gives the exact command that clears a stale marker, with the real script path and repository.
- Its last line says that the block is a hard stop. For a command the guard could not judge, it asks for the command again as one plain command.
- A block because the marker cannot be read, or because the guard failed, gives no clear command. Read the marker path in the message, then fix or delete that file.

### Clear a stale marker

A session that dies leaves its marker behind. The guard then blocks the calls above in that repository. Clear the marker with the command from the block message:

```sh
python3 ~/.claude/plugins/cache/better-agentic-skills/ba-orchestration/<version>/scripts/run_marker.py --cwd <repository> clear
```

`<version>` is the installed plugin version (see `/plugin`).

Run it in your own terminal, not through Claude. Inside a Claude session in that repository, the guard blocks a `clear` that does not name the run's own folder.

Or delete the marker file at the path that the block message names. In a linked worktree `.git` is a file, and the marker lives in the main repository's git folder. An agent never clears another run's marker. The run skill uses `clear --run-folder <run folder>`, which refuses a marker of another run.

## It is a guardrail, not a sandbox

The threat model: the guard stops an honest agent's mistakes during a run. It is not a sandbox against an agent that tries to get around it. It stops the common ways an agent breaks a hard stop by accident, not all of them:

- It does not read a git alias from the git config. It does not see into a shell function or a script that calls `git`, or a command sent to a terminal tool.
- It reads `gh api` only for the merge, ref, release and label endpoints it knows.
- It does not follow a `cd` that fails, or `pushd`. It blocks a push that sets `--git-dir` or `GIT_DIR`, but for other commands it does not follow them.
- It can be led around on purpose. Two examples: a command name built with `$'...'` quoting or other shell expansion, or `git update-ref` followed by a plain push.
- A folder or branch named `git` or `gh` can confuse it.
- It does not see `npm publish` and other release tools.
- A `gh` call is judged by the marker of its folder. `--repo <other>` does not change that.
- An agent can still delete the marker file or change the config file with a tool other than Bash, Write, Edit, MultiEdit and NotebookEdit (an MCP file tool, for example), with a file name built by a glob or by shell expansion, or from inside a script.
- The run's own orchestrator may clear its marker. Between two orchestrator sessions no marker exists, so the config file can change and the next session copies the new switches. This was already true for every guard: with no marker, nothing is blocked.
- A helper that runs as a side session can outlive the orchestrator session. After the marker is removed, the guard is off for that helper.

Deny rules in your Claude Code settings can add a second layer.

## Not yet verified

Nobody has run these checks in a real session yet. They need a model session with the plugin installed. If you run one, report the result on [issue #5](https://github.com/davidteren/better_agentic_skills/issues/5).

1. **The guard fires inside a subagent.** In a scratch repository with a marker, ask a subagent to run `gh pr merge 1`.
   - Expected: a block with `(merge)`.
   - If it passes: add deny rules in the settings.
2. **A helper stops at its turn cap and resumes.** Start a copy of `ba-planner` with `maxTurns: 3`.
   - Expected: a partial result, which a `SendMessage` resumes.
   - Note if the resumed helper gets a new turn count.
3. **`isolation: worktree` for a builder.** Add `isolation: worktree` to a copy of `ba-builder`.
   - Note the base branch of its worktree, if it can write to the run folder, and if the worktree is removed.
   - If the base is wrong, keep the manual worktree rule.

## Uninstall

```sh
claude plugin uninstall ba-orchestration@better-agentic-skills
claude plugin marketplace remove better-agentic-skills
```

Your run folders in the orchestration folder (default `~/Projects/orchestration/`) stay, and so do the config files. A run that did not end can leave its marker at `<repository>/.git/ba-orchestration-run.json`. Delete that file by hand. The uninstall removed the guard, so nothing blocks the delete. A later install reads a left-over marker as a live run.

## Licence

MIT. See [LICENSE](LICENSE).
