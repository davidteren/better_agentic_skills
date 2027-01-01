# ba-orchestration

Orchestrated runs for Claude Code. One orchestrator session starts planner helpers for a batch of work, then builder helpers that build it. By default, the orchestrator runs `/ce-code-review` and `/fit-review`, and each builder runs `/cubic-loop` in its own worktree. A project can name other review lenses ("Stage skills and review lenses"). After the reviews, the orchestrator opens the pull requests. You review and merge. How a run works is in [docs/README.md](docs/README.md).

Install it from the `better-agentic-skills` marketplace:

```sh
claude plugin marketplace add davidteren/better_agentic_skills
claude plugin install ba-orchestration@better-agentic-skills
```

The basics a run needs (operating system, Python, git, gh, models) and a first-run walkthrough are in [the orchestration guide](../../ORCHESTRATION.md#before-you-start).

## Built for Claude Code

A run sets a model and an effort level for each helper, starts helpers from agent files, and resumes them. These are Claude Code features, so the orchestrator runs only in Claude Code. The scripts and the run folder are plain Python and Markdown, and another agent can read them. See [Built for Claude Code](../../ORCHESTRATION.md#built-for-claude-code) in the orchestration guide.

Do not set `CLAUDE_CODE_SUBAGENT_MODEL` to a cheaper model. The review-gate lenses follow the session that starts them, so that variable would move the judges off the gate model. This precedence is read from the Claude Code docs and is not tested in a run. `/ce-code-review` and `/fit-review` start the lenses themselves, so no call or agent file of this plugin sets their model. The gate's model comes from the orchestrator, which switches its session to the gate model (`model_gate`, default `opus`) at `high` for the two reviews.

## Set up

Run `/ba-orchestration-setup` once on each computer, and again in a project that needs its own settings. It asks questions, confirms, and then writes:

- **The orchestration folder.** Every run folder lives here, with `QUEUE.md` at the top. A run uses many sessions in many git worktrees, and they all read and write the same files, so the folder is outside every repository. Default: `~/Projects/orchestration`. Choose another place, such as `~/Desktop/orchestration`, if you have no `~/Projects`.
- **The user file** `~/.config/ba-orchestration/config.yml` (or `$XDG_CONFIG_HOME/ba-orchestration/config.yml`). It holds `orchestration_folder`, and it can hold `handoff`, `owner_name` and the `model_` keys.
- **The project file** `.ba-orchestration.yml` in the root of the project's main checkout, only when you want one. It can hold its own `orchestration_folder` (that folder then has its own `QUEUE.md`, and the status skill sees it only from this project), and the run rule switches (see "Run rule switches"). It can also hold `plan_dir`, a folder in the repository where the builder commits a copy of each group's plan. The skill adds `/.ba-orchestration.yml` to the project's `.gitignore`. Every git worktree of the project reads the one file in the main checkout.

The project file wins over the user file, and the user file wins over the defaults. With no file, the folder is `~/Projects/orchestration` and every hard stop applies. The prepare skill offers setup when no file exists.

Both files can hold `handoff` (`true` or `false`, default `true`). With `true`, the orchestrator keeps `HANDOFF.md` in the run folder current: where the run is, the steps left, and the line to paste into a new session. A new session, also on another account, can finish a run that stopped from that file and the run folder alone. After a usage limit, that session still starts no helper on the limited model before the reset time. It can continue the work that needs no limited model. Set `handoff: false` to turn it off: the orchestrator then writes no `HANDOFF.md`, and it marks one from an earlier session as not current. Read `WORKLIST.md` and the last stop block of `STATE.md` instead. A run reads the setting at each start.

Both files can hold `owner_name`, for example `owner_name: Sam` (default: the owner). The prepare skill writes the name into the text of `README.md`, `RULES.md`, `DECISIONS.md` and `ORCHESTRATOR.md` of a run, for example "Sam merges". A change applies to the next run you prepare. No script reads the name in a run, and the words that the scripts look for never hold it (see "Fixed names").

Both files can also hold a model for each role: `model_planner`, `model_builder`, `model_verifier`, `model_orchestrator` and `model_gate`. Each takes `fable`, `opus`, `sonnet` or `haiku`. The prepare skill writes the planner, builder and verifier models into the run's `WORKLIST.md`. The run passes them on each helper start, and `runs.jsonl` records them. `model_orchestrator` sets the session model that "Start command" in `ORCHESTRATOR.md` names. `model_gate` sets the model of the judging reviews before each pull request, at `high`, and of the terminal line. Its default is `opus`. Set `model_gate: fable` to judge on the strongest model: each review starts many agents on it, so it uses much more of your limit. A key that is not set keeps the default tiers. A key that is set applies to every group that has a helper for that role: a group with no planner keeps "none" in its "Plan" cell. With `model_verifier` set, the prepare skill adds the note "verify on the strongest model" to no group. You can still add it by hand. To change a model for one run, change it in the run folder: the "Plan", "Plan fallback" and "Build" cells and the lines "Verifier model and effort" and "Gate model and effort" in `WORKLIST.md`, and the terminal line and the sentence "Model for the orchestrator session" in `ORCHESTRATOR.md`. If a helper start refuses a model, the orchestrator does not pick another model itself. A planner or builder group becomes `blocked`, and a refused verifier leaves the group at `pr-open #N (not verified: model <model> refused)`. The note in the row names the model and the way back. If the app itself changes the model of a helper, no file shows it yet.

The project file can hold `plan_dir`, for example `plan_dir: docs/plans`. The builder then commits a copy of each group's plan to that folder, in the pull request of the group. The run folder keeps the plan and a pointer to the copy. The key has no default: with no `plan_dir`, the run's rules ask for no copy, but the project's own rules can still ask for one. Everyone who can read the repository can read the copy. A check stops the copy when the plan holds a home folder path, an email address or a token. It cannot find the name of a client or a person. The builder adds the file also when git ignores the folder. A change applies to the next run you prepare.

The files use a small part of YAML: one `key: value` per line, comments with `#`, `true` or `false`, and strings with or without quotes. No nesting and no lists. `review_lenses` takes names with commas on one line. A wrong line stops the scripts with a message that names the file and the line. A folder path may not hold a space, a tab, a quote, a backslash, `$` or a backtick, because run commands use it without quotes. The templates explain each key: `skills/ba-orchestration-setup/references/config.user.yml` and `config.project.yml`.

To see the settings and where each comes from:

```sh
python3 ~/.claude/plugins/cache/better-agentic-skills/ba-orchestration/<version>/scripts/ba_config.py show
```

## Requires

A run calls review skills and tools from other plugins. These should be installed before the first run. `scripts/check_deps.py` checks them, and the prepare and run skills call it at the start.

| Dependency | Kind | What the run uses | Install |
|---|---|---|---|
| [compound-engineering](https://github.com/EveryInc/compound-engineering-plugin) | plugin, required | `/ce-code-review`, `/ce-babysit-pr` (optional: the land skill waits for the checks and the review bots of a pull request with it), and `/ce-compound` (optional: the learn skill records an accepted project lesson with it) | `claude plugin marketplace add EveryInc/compound-engineering-plugin`, then `claude plugin install compound-engineering@compound-engineering-plugin` |
| [expectation-fit](https://github.com/davidteren/expectation-fit) | plugin, required | `/fit-plan-assist`, `/fit-validate-plan`, `/fit-review` | `claude plugin marketplace add davidteren/expectation-fit`, then `claude plugin install expectation-fit@expectation-fit-marketplace` |
| [cubic](https://cubic.dev) | command, required | `cubic review` against the base branch | `curl -fsSL https://cubic.dev/install \| bash`, then sign in with `cubic auth`. cubic is a paid service. |
| cubic-loop | user skill, required | `/cubic-loop` in local mode | `cubic setup`, after the cubic command is installed and signed in. |
| Context retrieval: [Augment](https://www.augmentcode.com), or another MCP server that searches code by meaning | MCP server, optional | `codebase-retrieval`, to find code by meaning | For Augment: install its CLI (`auggie`) and sign in, as Augment's docs say. Then run `claude mcp add-json auggie --scope user '{"type":"stdio","command":"auggie","args":["--mcp"]}'`. Without a context retrieval tool, helpers use exact search (`grep`, `rg`). |

The four required items serve the default lenses. With a `review_lenses` list of your own, only the items of the lenses in the list are required (see "Stage skills and review lenses").

A run can go on without a required item, as "Run without a dependency" below says. It then records each missing review as skipped, with a reason. A run gives better results with every item installed.

The check does not look for `git`, `gh` or `python3`. Check them yourself (see [Before you start](../../ORCHESTRATION.md#before-you-start)).

### Check by hand

```sh
python3 ~/.claude/plugins/cache/better-agentic-skills/ba-orchestration/<version>/scripts/check_deps.py --cwd <project folder>
```

- Run it from the project folder, or pass `--cwd <project folder>`. A plugin installed for one project counts only there.
- With `CLAUDE_CONFIG_DIR` set, it reads that folder instead of `~/.claude`, and `$CLAUDE_CONFIG_DIR/.claude.json` instead of `~/.claude.json`.
- Each item prints one line: `found:`, `missing:` (a required item), `warning: missing:` (an optional item) or `not needed:` (no lens and no stage skill in use needs it).
- `--run <run folder>` checks the lenses and stage skills of that run. Without it, the check reads the project file.
- A missing item adds an `install:` line. A plugin that is turned off adds an `enable:` line with the `claude plugin enable` command. Install or enable it, then start a new session, so the session loads it.
- The cubic-loop skill counts when it is in `~/.claude/skills/`, in the project's `.claude/skills/`, or in any enabled plugin.
- The context retrieval check looks for an MCP server named `auggie`, `augment` or `auggie-mcp`, in `~/.claude.json` or the project's `.mcp.json`. With another server, the check prints a warning. You can ignore it.
- Exit 0: every required item is found. A missing optional item gives a warning only.
- Exit 1: a required item is missing or turned off, or a plugin settings file (`installed_plugins.json` or a `settings.json`) cannot be read. For a file that cannot be read, fix the file and run the check again. An MCP file (`~/.claude.json` or `.mcp.json`) that cannot be read does not change the exit code: it adds a note to the context retrieval line.
- Exit 2: wrong use, a config file that is not valid (an `error:` line names it), or the script failed.
- Other flags, used by the tests: `--claude-dir`, `--claude-json`, `--path`.

### Run without a dependency

A missing required item stops the run at the start. To run without it on purpose, add this section to the run's `DECISIONS.md`, with one line for each missing item: the item, the reviews it gives, and your reason.

```
## Skipped review lenses

- cubic and cubic-loop: gives cubic-loop. Reason: no cubic account for this project.
```

The run then tells each helper to record that review in `tools_skipped`, with your reason. The review names are `ce-code-review` (from compound-engineering), `fit-review` (from expectation-fit) and `cubic-loop` (from cubic and cubic-loop). The hand-back check refuses a finished builder record that names `ce-code-review`, `fit-review` or `cubic-loop` (or the lenses of the run, see "Stage skills and review lenses") in neither `skills`, `tools_used` nor `tools_skipped` with a reason.

### Stage skills and review lenses

A project can name its own review lenses, and one skill for each stage of a run. Put the keys in the project file `.ba-orchestration.yml`. They are valid in that file only. With no key set, a run uses the default lenses and the built-in stages.

```yaml
review_lenses: gr-verify
stage_plan: gr-spec
stage_build: gr-build
stage_verify: gr-verify
stage_open_pr: gr-docs
```

- **`review_lenses`** holds bare skill names with commas on one line. The list replaces the default list (`ce-code-review`, `fit-review`, `cubic-loop`). It does not add to it.
- **`routine_lenses`** holds the lenses of a routine group. Default: `ce-code-review`. Each name must be in `review_lenses`. `cubic-loop` alone is refused when `review_lenses` has a judging lens (any other lens). With a `review_lenses` list of your own and no `routine_lenses`, each group runs that whole list.
- **`routine_verify`** (`true` or `false`, default `false`) says if a routine group gets a verifier.
- `cubic-loop` is the builder's lens: the builder runs it, and it can commit fixes. Each other lens is a judging lens: the orchestrator runs it, and it only reports.
- With no `cubic-loop` in the list, no lens reviews the commits that fix the findings. The record check then refuses the new head with "no lens looked at this commit", so a judging lens must run again on that head. In a run, the orchestrator does that. A P0 or P1 finding of that second review blocks the group, because no lens looks at its fix.
- A lens or a stage skill must have a `SKILL.md` in your skills, in the skills of the project or in a plugin that is on. The dependency check shows a skill that is built into Claude Code as missing.
- With no `fit-review` in the list, a planner makes no Expectation Fit call. It writes a "Second opinion" section in the plan instead.
- **`stage_plan`, `stage_build`, `stage_verify` and `stage_open_pr`** name one skill each. That skill does the main work of its stage. The rules of the run still hold, and they win where the skill differs.
- The skill of `stage_build` cannot be a review lens of the run. The builder records both calls in `tools_used`, so the build alone could look like a review.
- A `stage_open_pr` skill writes the body and opens the pull request. It may also add commits to the branch first, for example docs. For that, the skill must commit them in the builder's worktree, push nothing, and open no pull request in that call. The run reviews those commits with the gate call for later commits, checks the gate record of the new head, and opens the pull request itself, with the body that the run writes. When `cubic-loop` does not run for the group (it is not in the list, is waived, or a routine group leaves it out), the review of those commits is one more run of the judging lenses. A skill that opens the pull request with its commits anyway gets the same review after, and the summary names that pull request.
- A missing lens can be skipped with a reason ("Run without a dependency"). A missing stage skill cannot be skipped: install it, or take its line out.
- The prepare skill copies the settings into `run-config.yml` in the run folder. A later change of the project file does not reach that run. If the file goes missing or has no `review_lenses` line, restore the copy from when you prepared the run. With no copy, follow the message of `ba_config.py run-settings`.
- `ba_config.py show` prints the lenses and the stage skills of the project. `ba_config.py run-settings --run <run folder>` prints those of a run.

### Routine and full groups

A **full** group runs every review lens and gets a verifier. By default, a **routine** group runs one judging review (`ce-code-review`) and gets no `/fit-review`, no `/cubic-loop` and no verifier. `routine_lenses` and `routine_verify` change that.

A group is full when it is large (more than 400 changed lines or 10 files, without tests, docs, lock files and generated files), when it touches something sensitive (security, billing, personal data, stored data, a public contract, the CI or release setup), when it is risky, or when the rule gives no clear answer. "Routine and full groups" in the `RULES.md` of a run holds the exact rule.

- The prepare skill marks each group in `WORKLIST.md`. Change the "Review:" line of a group before the run starts to choose for yourself.
- The orchestrator checks the mark on the real diff. It can make a routine group full, and never the other way.
- A P0 or P1 finding makes a routine group full: `/fit-review` runs too, `/cubic-loop` reviews the fixes, and a verifier checks the pull request.
- When the builder commits a fix for a P2 or P3 finding, the orchestrator runs the judging review of the routine group a second time, on the new head. This costs one more review.
- To run every review on every group, as before version 0.11.0, put this in `.ba-orchestration.yml`:

```yaml
routine_lenses: ce-code-review, fit-review, cubic-loop
routine_verify: true
```

### Known limit: two review skills hang inside a helper

`/ce-code-review` and `/fit-review` start their own reviewer agents, and a helper subagent cannot start agents. So the orchestrator runs these two reviews itself, at the top level, on the builder's head commit. It calls `/ba-orchestration-gate` with `lenses:judging` for them, and the builder calls it with `lenses:cubic-loop`. It runs the two reviews a second time when no review looked at the pushed head, and one time for each group when the fixes are large. A review that `DECISIONS.md` waives does not run again.

- The builder lists them in `tools_skipped` with the reason "subagent: the orchestrator runs it".
- The orchestrator moves both names to `tools_used` in the builder's record before it records the hand-back. `handback.py record` refuses the record until it does. On a later finished hand-back of that builder, `record` keeps a review as used when an earlier line of the group from the same helper (or when one of the two has no helper id) holds it in `tools_used` and the record gives the first-return reason again.
- A builder that runs as its own side session can run them itself.

The fix is item 5 of [issue #5](https://github.com/davidteren/better_agentic_skills/issues/5).

## What is in the plugin

| Part | Path | What it does |
|---|---|---|
| Skill | `skills/ba-orchestration-setup/` | Chooses the orchestration folder and the project's run rule switches, and writes the config files. Its templates are in `references/`. |
| Skill | `skills/ba-orchestration-prepare/` | Groups the work and writes the run folder. Its templates are in `references/templates/`. |
| Skill | `skills/ba-orchestration-run/` | Starts or resumes a run and runs it to the end. |
| Skill | `skills/ba-orchestration-status/` | Shows the state of every run. |
| Skill | `skills/ba-orchestration-gate/` | Runs the review gate on one head commit: the review lenses in their fixed order, one report, and the gate record. With the default lenses, `/cubic-loop` commits its fixes, and the record names the new head. It also works outside a run. |
| Skill | `skills/ba-orchestration-learn/` | Collects the lessons of a run: the retro, the verifier records and the review threads of each pull request. It groups the findings that repeat and writes one proposal for each to `learn/proposals.md` in the run folder. It posts a plugin lesson only on your yes in that session. |
| Skill | `skills/ba-orchestration-land/` | Lands the pull requests of a run, one at a time, lowest of a stack first. It waits for the checks and the review bots, answers each thread, sets the base, updates a branch only when the main branch brings a change, and checks the gate record. It merges with a merge commit, and only when the owner types the go-ahead for that pull request in that session. Then it checks each commit that a comment, a reply or a review of your own GitHub account names, and calls the learn skill after the last merge. It is for pull requests into the main branch: a run with an integration branch merges its groups by the rules in its own `ORCHESTRATOR.md`. |
| Script | `scripts/ba_config.py` | Reads the config files. Holds the default list of review lenses. Prints the orchestration folder (`folder`), every setting with its source (`show`), and the lenses and stage skills of a run (`run-settings`). Writes the config templates and the folder (`write-user`, `write-project`, `init-folder`), and `run-config.yml` in a run folder (`write-run`). |
| Script | `scripts/check_deps.py` | Checks the plugins and tools a run needs. The prepare and run skills call it at the start. |
| Script | `scripts/check_checkout.py` | Reports a checkout that is behind the main branch, has unpushed commits on the main branch, is on another branch, or is dirty. It fetches and does not update the checkout. Prepare stops on a finding. A run warns, and tells planners to read the remote base branch. |
| Script | `scripts/worktree_cleanup.py` | Removes a builder worktree after its pull request is merged, only when the worktree is clean (no changed, untracked or ignored file) and its commits are in the base. `check` gives the reason a worktree is kept. `stale` lists merged and detached worktrees and removes nothing. |
| Script | `scripts/github_writes.py` | `check-commit` tells if a commit is on a branch of `origin`, so that a reply names only a pushed commit. `log` adds one line for each GitHub write to `github-writes.jsonl` in the run folder. `unlogged` prints each URL that the log does not hold. `compare` reads the issues, new pull requests, merges, review texts and edits of the account on GitHub since the start of the run, and prints each one that the log does not hold. That is not each write: `docs/FILES.md` names what it leaves out. |
| Script | `scripts/gate_record.py` | `write` adds the review lenses and the open findings to the gate record of a head commit. `check` passes only when a record names the commit, each lens ran or is skipped with a reason, one lens or more ran on that commit, the reviews start at the base of the pull request or at an earlier commit of it (`--base`), and no P0 or P1 finding is open. The records are outside the repository. |
| Script | `scripts/learn.py` | `fetch` saves the review threads of each pull request, page by page. `collect` and `group` list the lessons of a run and count the ones that repeat. `check` refuses a draft that holds a name of the project that the script can read in the run folder. A clean check is not a proof, so read each draft. `post` makes an issue in the repository of the plugin, or a comment on an issue there with `--comment-on`, and only after that check. `check --plan` refuses a plan that holds a home folder path, an email address or a token, before its copy goes into the repository. |
| Script | `scripts/land.py` | `plan` checks the merge order of the pull requests of a run against the stack and writes `land/plan.json`. `status` says if one pull request is ready: its place in the order, its base, the last changes of the main branch, the checks, the review threads, the merge settings of the repository and the gate record. It also compares the main branch of `origin` with GitHub, and it gives a note for a resolved thread with no confirmed reply from this account (unless the bot that submitted all its comments also resolved it) and for a review bot with no review on the head commit. `verify` checks a merged one: a merge commit on the main branch, each commit that a comment, a reply or a review of the current GitHub account names is there, and a note when the main branch moved after the last `status`. It changes nothing on GitHub. |
| Script | `scripts/readiness.py` | `check` refuses a readiness table in `WORKLIST.md` whose verdict does not follow from its marks, a `not ready` item in a group, an item of a group with no row, two items with no comma between them, a row that does not hold exactly one item, and a default with no row in `DECISIONS.md`. It writes nothing. |
| Script | `scripts/runstate.py` | The run lock (`acquire`, `heartbeat`, `release`), the planning claim for all runs (`plan-claim`, `plan-release`), the helper state files (`helper`), the usage-limit stop (`limit`) and a read-only `status`, which also shows the age of `HANDOFF.md`. |
| Script | `scripts/resources.py` | The processes of a run: `start` runs a command and records it, `status` says if each one is live, exited or unknown, and `close` stops only the processes that it can prove are of the run |
| Script | `scripts/handback.py` | Checks a helper's hand-back record (`check`). Writes the `runs.jsonl` line (`record`, `record-missing`). Checks that a plan is complete (`plan-ready`). |
| Script | `scripts/plan_coverage.py` | The file check of the verify step. It compares the files of a pull request with the plan's "Units and files" table. |
| Script | `scripts/runs_cost.py` | Prints the cost of one run or many, from their `runs.jsonl` files. It writes nothing. |
| Script | `scripts/gate_cost.py` | Prints the runs, minutes and tokens of each review step of one run, from the transcripts of its sessions. Counts only. It writes nothing. |
| Script | `scripts/transcript_cost.py` | Reads a helper transcript (`count`) and fills turns, billed tokens and `ran_models` on the matching `runs.jsonl` line (`apply`). It also writes the line of the orchestrator session (`record-orchestrator`). |
| Script | `scripts/run_snapshot.py` | Prints one JSON snapshot of every run, for the run pane. It writes nothing. |
| Mod | `hooks/register.tsx`, `types/index.d.ts` | The read-only run pane, its status line and notifications. See [Run pane](#run-pane). |
| Schemas | `schema/*-return.schema.json` | The form of the hand-back record of each helper role, and the form of the orchestrator line. |
| Agent | `agents/ba-planner.md` | A planner helper: model, effort and a turn cap. It has no Edit tool. |
| Agent | `agents/ba-builder.md` | A builder helper: model, effort and a turn cap. |
| Agent | `agents/ba-run-verifier.md` | A verifier helper: checks a pull request against its plan. |
| Docs | `docs/` | How runs work, each file of a run folder, the turns, the learnings and the open ideas. |

### Fixed names

Some text in a run is fixed, because the scripts and skills look for it:

- The heading "Decisions for the owner" in a plan. `handback.py plan-ready` refuses a plan without it.
- The queue status `needs owner`.
- In `DECISIONS.md`, the headings "Open (owner)" and "Parked (the run waits for the owner)" and the column "Owner's answer".

These words name no person. To put your name into the text of your runs, set `owner_name` in a config file.
The scripts also read the fixed words of versions before 0.12.0, so an older run folder and an older queue row still work.

## Run pane

The plugin carries a mod: a live, read-only view of your runs beside the chat. It needs a Claude Code version with mods (function hooks). Other tools ignore it, and the skills and scripts work without it.

- **`/orch`** opens the pane "Runs" where the app places panes (in the desktop app, the side pane), or brings it forward when it is already open. A session that starts while a run is active opens the pane by itself, without taking the keyboard. The pane has one tab per run that is not done, with a health mark (`●` healthy, `▲` problem, `◆` needs you, `✓` done), and a "Done" tab for the rest.
- **Summary:** groups merged, active helpers, the context budget with a meter, and the orchestrator lock (`fresh 12m ago` or `stale 3h ago`).
- **Needs you:** only what stops a run or waits on you: each blocked or `plan-no-go` group, each `parked` group, each unanswered row in "Parked", each final PR that is not verified, each PR whose verifier model was refused, and a queue status of `needs owner`. Copy path puts the path of the file to read on the clipboard: `DECISIONS.md` for a parked row, `QUEUE.md` for the queue, and `WORKLIST.md` otherwise.
- **Open decisions:** the `## Open (owner)` items of `DECISIONS.md`, as one collapsed card, "N open decisions (the run goes on with its default)". They never stop the run, so they do not count as needs you.
- **Problems:** a stale lock while the queue says running, a silent helper, a skipped review lens, a helper or a run over its cap, an unreadable file.
- **Groups:** one card per group in worklist order, with its status, a five-step track (plan, build, PR, verify, merged) and, opened, each helper with its model, effort, last moment and context meter.
- **Status line:** shown only while a run is live (its queue says `running` or its lock is fresh): the run, groups merged, active helpers and the items that need you.
- **Notifications:** one when a group reaches `pr-open`, `verified`, `needs-fix`, `merged` or `blocked`, when a new entry needs you, and when a run is done. Each change is sent once on this computer, however many sessions are open. The first snapshot of a session sends none.

How it works: once a minute the mod checks the modification times of the run files. When one changed (or after 10 minutes), it runs `scripts/run_snapshot.py`, which reads every run folder and prints one JSON snapshot. The mod draws that snapshot. It never starts, stops or changes a run: the run files stay the only source of truth. It makes no GitHub calls, and it reads the budget caps from each run's Budget table in `WORKLIST.md`.

## Hard stops

The `RULES.md` template of every run holds this list. Every planner, builder and verifier follows it. `hooks.json` registers the run pane only. It blocks nothing.

- Never merge a pull request into the main branch. Never push to it.
- Never tag, publish or release.
- Never force-push, and never delete a branch or worktree you did not create.
- Never commit the run folder or any file from it. The one exception is the copy of a group's plan, when the project sets `plan_dir`.
- Never create a new label.
- Never stop to ask. Take the plan's recommendation, build it, and write the choice under "Decisions for the owner".

These are soft rules. No hook blocks them. A helper that would need one does not do that action, notes it in its report and continues.

### Run rule switches

A project can relax some hard stops with a switch in its project file `.ba-orchestration.yml`. All are `false` by default. The prepare skill reads them, changes the matching line in "Hard stops" of the run's `RULES.md`, and adds one line per switch to `DECISIONS.md`. A change applies to the next run that is prepared.

| Switch | When `true`, agents may |
|---|---|
| `allow_push_main` | push to the main branch |
| `allow_merge_main` | merge a pull request into the main branch |
| `allow_force_push` | force-push |
| `allow_tags` | create, change, delete and push tags |
| `allow_releases` | create, change and delete releases |
| `allow_new_labels` | create new labels |

- A proof of concept that lets agents push straight to main sets `allow_push_main: true`. A greenfield project that also lets agents merge their own pull requests adds `allow_merge_main: true`.
- With `allow_merge_main`, the main-branch workflow still leaves merges to the owner unless the run's `ORCHESTRATOR.md` says otherwise ([issue #11](https://github.com/davidteren/better_agentic_skills/issues/11)).
- Run rule switches belong in the project file only. A switch in the user file is an error.
- A project file that git tracks, or that is a symbolic link, is an error: setup and prepare stop with a message, and so does a run that looks up its folder by a short name. A cloned repository cannot relax the hard stops through a commit.

### Enforce a hard stop for real

The hard stops are rules that agents follow, not a block. To enforce one for real, protect the branch on GitHub: branch protection or a ruleset can refuse a direct push, a force-push or a merge without review, and a tag ruleset can refuse tag changes. GitHub has no such control for releases or new labels; limit those through the account's permissions. Deny rules in your Claude Code settings can add another layer.

## Check the gate record in your own hook

In a run, the rules tell the orchestrator to open no pull request until the record check passes. No hook of this plugin enforces it. The record check is a command, so your own hook can call it. This example is a `PreToolUse` hook for the Bash tool. It refuses `gh pr create` when the record check does not pass: for example, no gate record names the head commit, a lens has no entry, or a P0 or P1 finding is open.

Save this as `~/.claude/hooks/gate-check.sh` and make it executable. Set `GATE_RECORD` to the path of `scripts/gate_record.py` in your copy of the plugin.

```sh
#!/bin/sh
# Refuse "gh pr create" when no gate record names the head commit.
GATE_RECORD="$HOME/path/to/ba-orchestration/scripts/gate_record.py"
BASE="origin/main"  # the base branch of your pull requests
command=$(python3 -c 'import json, sys; print(json.load(sys.stdin)["tool_input"]["command"])') || exit 2
case "$command" in
  *"gh pr create"*) ;;
  *) exit 0 ;;
esac
case "$command " in
  *" -B"*|*--base*--base*) echo "Name the base one time, with --base" >&2; exit 2 ;;
  *"--base ${BASE#origin/} "*) ;;
  *) echo "Name the base in the command: --base ${BASE#origin/}" >&2; exit 2 ;;
esac
if ! out=$(python3 "$GATE_RECORD" check --repo "${CLAUDE_PROJECT_DIR:-$PWD}" --base "$BASE" 2>&1); then
  echo "$out" >&2
  exit 2
fi
```

Then name it in `.claude/settings.local.json` of the project, so that the hook runs only in that project:

```json
{"hooks": {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "~/.claude/hooks/gate-check.sh"}]}]}}
```

- Exit code 2 of a `PreToolUse` hook refuses the tool call, and Claude gets the lines that the check printed.
- **The example is for work outside an orchestrated run.** It checks the head of the project folder and the records folder outside a run. In a run, the branch is in a worktree and the records are in the run folder, so the example refuses each pull request. There, the record check in the rules of the run applies.
- The example looks for the words in the whole command. So it also refuses a command that only names `gh pr create`, for example in a file that it writes. It does not see a pull request that another tool, a script or a variable opens.
- The check reads `review_lenses` from the project file, and asks for an entry of each lens in it. Exit 2 of the check also means a config file that is not valid.
- The check reads the head of the folder in `CLAUDE_PROJECT_DIR`. When the branch is in a worktree, give the path of the worktree to `--repo`.
- `BASE` must be the base of the pull request. The example refuses a command that does not hold `--base <that branch>` exactly one time in this form, because the pull request could then go into another base than the one that the check looks at. The check refuses a pull request into an older base than the reviews had.
- Nobody has run this example in a real session yet.

## Not yet verified

Nobody has run these checks in a real session yet. They need a model session with the plugin installed. If you run one, report the result on [issue #5](https://github.com/davidteren/better_agentic_skills/issues/5).

1. **A helper stops at its turn cap and resumes.** Start a copy of `ba-planner` with `maxTurns: 3`.
   - Expected: a partial result, which a `SendMessage` resumes.
   - Note if the resumed helper gets a new turn count.
2. **`isolation: worktree` for a builder.** Add `isolation: worktree` to a copy of `ba-builder`.
   - Note the base branch of its worktree, if it can write to the run folder, and if the worktree is removed.
   - If the base is wrong, keep the manual worktree rule.
3. **The `model_` keys in a real run.** Put `model_planner: opus` in `.ba-orchestration.yml`, prepare a run, and check that each "Plan" cell of `WORKLIST.md` that is not "none" says `opus, high`.
   - Start the run and check that the planner line in `runs.jsonl` has `"model": "opus"`.
   - The tests check the config reader and the rule text only.
4. **A refused model.** Set `model_planner` or `model_builder` to a model that your account cannot use, and start a run.
   - Check that the group gets `blocked` with the line in `STATE.md`, and that no helper starts on another model.
   - With `model_verifier`, check that the row says `pr-open #N (not verified: model <model> refused)`.
5. **`model_orchestrator` in the desktop app.** Set `model_orchestrator: opus`, prepare a run and start it.
   - Check that the model check of the run skill takes the alias `opus` from "Start command".

## Uninstall

```sh
claude plugin uninstall ba-orchestration@better-agentic-skills
claude plugin marketplace remove better-agentic-skills
```

Your run folders in the orchestration folder (default `~/Projects/orchestration/`) stay, and so do the config files.

## Licence

MIT. See [LICENSE](LICENSE).
