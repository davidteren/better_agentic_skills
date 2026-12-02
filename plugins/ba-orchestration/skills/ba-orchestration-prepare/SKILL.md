---
name: ba-orchestration-prepare
description: Prepare an orchestrated run for a project. Give it a project folder and a goal (a release, a label, a list of issues, a stage). It rates each issue for readiness, groups the work, sets the order and a model and effort for each group, writes the run folder under <orchestration folder>/<project>/<YYYY-MM-DD>-<run-name>/ (default ~/Projects/orchestration), adds the row to QUEUE.md, and ends with the command that starts the run. Use when the user says "prepare a run", "prepare the orchestration", "set up an orchestration for X", or "/ba-orchestration-prepare". Next skills: ba-orchestration-run, ba-orchestration-status.
---

# ba-orchestration-prepare

Step 1 of 3. `ba-orchestration-prepare` writes the run folder. `ba-orchestration-run` runs it.
`ba-orchestration-status` shows where every run stands.

Model and effort: the strongest model at `high`. The grouping and the order are design choices, and a wrong
group costs a whole run. Say the model in one line when you start.

## Requires

The run that this skill prepares calls these. "First: check the dependencies" checks them.

| Dependency | Kind | Used for |
|---|---|---|
| compound-engineering | plugin, required | `/ce-code-review` |
| expectation-fit | plugin, required | `/fit-plan-assist`, `/fit-validate-plan`, `/fit-review` |
| cubic | command, required | `cubic review` against the base branch |
| cubic-loop | user skill, required | `/cubic-loop` in local mode |
| Augment context retrieval | MCP server, optional | `codebase-retrieval`. Without it, use exact search (`grep`, `rg`). |

The install commands are in "Requires" in the plugin's `README.md`.

## Input

- A project folder (default: the current one).
- A goal: a release, a label, a milestone, a list of issues or pull requests, or a stage in the project's own
  board. If the goal is not clear, ask once. This skill may ask questions. A run may not.
- The mode: **main branch** (each group is a pull request against the main branch, a person merges) or
  **integration branch** (a long-lived branch, the agent merges into it). Default: main branch.

## First: check the dependencies

Run the check before anything else:

```
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/check_deps.py" --cwd <project folder>
```

- **Exit 0:** say "Every required plugin and tool is found." Say each `warning:` line in one line too.
- **Exit 1 with a line that starts with `warning: cannot read a config file`:** show that line and stop. The
  user fixes the file named there and prepares again. There is no way to go on past it: the run skill stops on
  it too.
- **Exit 1:** a required item is missing or turned off. Show the user each `missing:` line with its `install:`
  or `enable:` line, and each `warning:` line, and stop.
  The user installs it, starts a new session, and prepares again. Only when the user says to go on without
  one: go on, and write a section "Skipped review lenses" in the run's `DECISIONS.md`, one line per item:
  the item, the reviews it gives (`ce-code-review`, `fit-review`, `cubic-loop`), and the user's reason. The
  run reads that section.
- **Any other exit:** the check did not run, so the required items are not known. Say the message in one line
  and stop, as for exit 1. Go on only when the user says so: then write "Dependency check did not run:
  <message>" in the run's `DECISIONS.md` when you write the run folder.

## Then: the orchestration folder

Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/ba_config.py" show --cwd <project folder>`.

- **Exit 1:** a config file is not valid. Show the message (it names the file and the line) and stop.
- **No user file and no project file** (both say `(none)`): offer the setup skill once:
  "Run `/ba-orchestration-setup` first to choose the orchestration folder and this project's run rule
  switches?" On yes, run the setup skill, then come back here. On no, use the default folder.
- Then run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/ba_config.py" folder --cwd <project folder>`. The path it
  prints is the **orchestration folder**. Below it is `<orchestration folder>`.
- Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/ba_config.py" init-folder --cwd <project folder>`. It creates the
  folder with `README.md` and `QUEUE.md` when they are missing, and never overwrites a file.

The orchestration folder is a plain folder outside every repository. Every agent session can write to it, also
a session in a git worktree. Do not make it a link into a repository.

A copy of the run folders into version control is optional and is not part of this plugin.

## Steps

1. **Read the project's rules.** `AGENTS.md` or `CLAUDE.md`: the local gate commands, the label rules, the merge
   policy, the review bots, the hard rules. The project's file wins over this skill.
2. **Collect the work.** The issue tracker and the open pull requests for the goal. For a project with no
   tracker, use its board (`STATUS.md`, a roadmap). Read each item's text, not only its title.
3. **Find the code each item changes.** Use context retrieval first, then exact search. Then rate each item for
   readiness before you group: see "Readiness check" below.
4. **Group.** Items that change the same code go in one group. One group is one branch and one pull request.
   Give each group a short id and a plain name. Write the ids in `WORKLIST.md` before you use them in chat.
5. **Find the conflicts.** List the files that more than one group changes. Set the build order from that list,
   and name the pairs that are safe to build at the same time.
6. **Set the models.** For each group: plan on the strongest model at `high`, or "none" when each item already
   states its cause and fix. Build one tier lower at `medium`, or the middle tier for a small fix. Never the
   strongest model at `high` for a build, unless the code is truly complex, and then say why. For a risky group,
   add the note "verify on the strongest model" to its notes in `WORKLIST.md`.
7. **Write the run folder** `<orchestration folder>/<project>/<YYYY-MM-DD>-<run-name>/` with `README.md`,
   `WORKLIST.md`, `ORCHESTRATOR.md`, `RULES.md`, `DECISIONS.md`, `plans/`, `reports/`, `returns/` and `briefs/`. The date is
   today.
   The run name is free text: a version, a goal or a stage.
   - Fill the templates in `references/templates/`: `README.md`, `WORKLIST.md`, `RULES.md`, `DECISIONS.md`, and
     `ORCHESTRATOR.main-branch.md` or `ORCHESTRATOR.integration-branch.md` (save it as `ORCHESTRATOR.md`). In
     integration-branch mode, add `RULES.integration-branch-additions.md` to `RULES.md`, and add the branch setup
     steps to `WORKLIST.md`.
   - Write one brief for each helper from `references/templates/BRIEF.md`: `briefs/<group>-planner.md` for each
     group that gets a planner, and `briefs/<group>-builder.md` for each group. Fill all five sections from the
     worklist: the objective from the group row and its items, the output, the sources and the notes, the limits
     (take the shared files from "Files that more than one group changes"), and the stop rule (take the cap from
     the "Budget" table). A brief keeps no angle-bracket word.
   - Write `briefs/<group>-verifier.md` from `references/templates/BRIEF.verifier.md` for each group that gets a
     planner. Fill every angle-bracket word.
   - Take the gate commands, the review steps, the labels and the bots from the project's own rules.
   - Replace every `<orchestration folder>` with the orchestration folder, as a full path. `ba_config.py` refuses
     a folder with a space, a tab, a quote, a backslash, `$` or a backtick (also the default one), so the commands
     work without quotes. If the path holds one anyway, stop and tell the user.
   - Fill every angle-bracket word that names a choice of this project or this run: the project, the run folder,
     the branches, the labels, the gate commands, the review steps, the project rules.
   - Leave every other angle-bracket word in `RULES.md` and `ORCHESTRATOR.md` as it is: it names a value that a
     helper or the orchestrator fills during the run, for example `<group>`, `<role>`, `<moment>` or `<number>`.
     `README.md`, `WORKLIST.md`, `DECISIONS.md` and the briefs keep none.
   - In "Start command", fill `<model alias>` with the family name of the orchestrator model in lower case (`opus`
     for Opus 5.5; also `sonnet`, `fable`, `haiku`). The alias starts the newest model of that family. To pin one
     version, write its full model name.
   - Fill the "Budget" table in `WORKLIST.md`: 200,000 context tokens for a planner, 250,000 for a builder and
     60,000 for a verifier, unless the project's rules give other values. The whole run gets
     (planners x 200,000 + builders x 250,000) x 1.5. Do not copy `RETRO.md`: it is the one template that the run
     skill copies, because the orchestrator fills it at the end of the run.
   - Fixed rules to keep: the run never stops to ask; it takes the planner's recommendation and writes it under
     "Decisions for David"; a helper writes details to a file and returns a few lines; each helper writes a
     hand-back record and the orchestrator makes the `runs.jsonl` line from it; each plan and report records its
     model; the last phase writes `reports/RETRO.md`; the hard stops in the `RULES.md` template (no merge into or push to the main branch, no tag or release, no force-push, no new label, no commit of the run folder); helpers start as the
     plugin's `ba-planner`, `ba-builder` and `ba-run-verifier` agents, with the model and effort from `WORKLIST.md` on the call. Keep the Expectation
     Fit calls in the `RULES.md` template: `/fit-plan-assist` once before the plan file; `/fit-validate-plan
     mode:agent` after the plan (and after a second opinion if the run uses one); `/fit-review mode:agent` once
     per head after `/ce-code-review` and before `/cubic-loop`, with `plan:<path>` and with `prior:<last report>`
     on fix rounds; never default interactive mode for those skills; no mid-build `/fit-review`, no per-group
     `/fit-audit`, and no `/fit-from-pr-learnings` in the run.
   - Run rule switches: if `ba_config.py show` printed a switch as `true (project)`, change only the clause of the
     matching line in "Hard stops" of `RULES.md` that names it, to say what this project allows (for example
     "Pushes to the main branch are allowed in this project"). Keep the clauses of switches that print `false`,
     and keep every other hard stop. Add one line per switch to `DECISIONS.md`. The hard stops are soft rules that agents
     follow, so `RULES.md` is the only place a switch takes effect. With `allow_merge_main`, the main-branch
     workflow still leaves merges to the owner unless the run's `ORCHESTRATOR.md` says otherwise
     (davidteren/better_agentic_skills#11): say so in `DECISIONS.md`.
   - Put each open question in `DECISIONS.md` with a default, so the run does not need an answer.
   - Fill "Readiness of each item" in `WORKLIST.md`. Then run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/readiness.py" check <run folder>`. Correct the files until it exits with 0.
8. **Add the row** to `<orchestration folder>/QUEUE.md`, with the status `waiting`.
9. **Do not start the run.**

## Readiness check

A run never stops to ask. So each item must hold enough facts before the run starts. Rate each item after step 3 and before step 4.

Rate the item on six criteria:

| # | Criterion | It is met when |
|---|---|---|
| 1 | Goal and expected result | The item says what is different when the work is done. |
| 2 | Acceptance | The item says how to know that the work is done, or the goal makes it plain. |
| 3 | How to reproduce | Defects only. The item gives the steps, or you found the cause in the code in step 3. |
| 4 | Files or area | The item names the code, or you found it in step 3. |
| 5 | Decisions | Each open choice has an answer in the item, or a default that you can defend. |
| 6 | Links | You searched for related items and docs, and you wrote them in the group's notes. This criterion never makes an item not ready. |

Give each item one verdict. Use these exact words:

- `ready`: the item has no gap.
- `ready with defaults`: the item has one or more gaps, and each gap has a default that you can defend. Write each default as a row in `DECISIONS.md` under "Open (David)". Give each row the next free number in the "#" column (D1, D2 and so on: one sequence for the file). Start its question with the item id. Name those ids in the item's readiness row.
- `not ready`: one or more gaps have no default that you can defend.

You can defend a default when the item, the code or the project's rules point to it, and a revert of the pull request undoes it. No such default exists when:

- the goal or the expected result is missing;
- a defect has no steps, and you cannot find the cause in the code;
- a revert cannot undo the choice: money, data, a public contract, the visibility of a repository, a release;
- the item is an umbrella or a tracking item with no single change to build. Its missing fact is "one buildable change: split the item, or name the part to build".

A `not ready` item goes in no group. When all items have a verdict, and before step 4, show the owner each `not ready` item with its exact missing facts. Ask once, in one message: give the facts now, or leave the item out. The owner can answer for some items and leave the rest out. This is the one point where the flow asks about an item. A run may not ask.

- The owner gives the facts for an item: rate the item again, one time. If it is now `ready` or `ready with defaults`, it goes into a group in step 4. Write each answer in `DECISIONS.md` under "Made" with the date, and name it in the group's notes in `WORKLIST.md`.
- The owner gives no facts for an item, or the item is still `not ready` after the second rating: the item stays out. Do not ask again. Write it under "Not in this run" as `<item>: not ready. See "Readiness of each item".` Its readiness row holds the missing facts.

The run folder does not exist yet at this point. Keep the verdicts, the defaults and the owner's answers, and write them in step 7.

Write one row for each item in "Readiness of each item" in `WORKLIST.md`: each item in a group, and each item that is `not ready`. In the groups table, put a comma between the item ids in "Items".

## How much effort a group gets

Use this table in steps 4 to 6. The numbers come from the author's first runs in November 2026.

| The group | Planner | Builder | Why |
|---|---|---|---|
| Each item states its cause and its fix, in one or two files | none | the middle tier, `medium` | A group built with no plan needed 8 fix rounds. Planned groups needed 2 or 3. Skip the plan only for a small fix. |
| A design choice, a data or scoring risk, or a bug with an unknown cause | the strongest model, `high` | one tier lower, `medium` | A detailed plan let the cheaper model build with few fix rounds. |
| The plan would name more than about 10 files | the strongest model, `high` | split the group in two | One builder lost its place at about 388,000 context tokens. A builder that started from a triage file finished at 262,000. |
| Planners at the same time | at most three, as the `ORCHESTRATOR.md` templates say. Never more than three. | | The templates allow three for each run. The usage limit stopped four planners across two runs on one day. |

## Output

1. One line: the run folder and how many items are in how many groups.
2. A short table: group, items, plan model, build model.
3. What is left out, and why. For each item that is not ready: the missing facts.
4. The open decisions and their defaults, as a count with the file path.
5. The start command in its own fenced block, with the folder to run it from and the model for that session:
   `/ba-orchestration-run <project>/<run folder name>`
