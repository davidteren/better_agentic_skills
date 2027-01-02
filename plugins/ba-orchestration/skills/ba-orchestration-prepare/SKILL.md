---
name: ba-orchestration-prepare
description: Prepare an orchestrated run for a project. Give it a project folder and a goal (a release, a label, a list of issues, a stage). It groups the work, sets the order and a model and effort for each group, writes the run folder under <orchestration folder>/<project>/<YYYY-MM-DD>-<run-name>/ (default ~/Projects/orchestration), adds the row to QUEUE.md, and ends with the command that starts the run. Use when the user says "prepare a run", "prepare the orchestration", "set up an orchestration for X", or "/ba-orchestration-prepare". Next skills: ba-orchestration-run, ba-orchestration-status.
---

# ba-orchestration-prepare

Step 1 of 3. `ba-orchestration-prepare` writes the run folder. `ba-orchestration-run` runs it.
`ba-orchestration-status` shows where every run stands.

Model and effort: the strongest model at `high`. The grouping and the order are design choices, and a wrong
group costs a whole run. Say the model in one line when you start.

## Requires

The run that this skill prepares calls these. "First: check the checkout, then the dependencies" checks them.

| Dependency | Kind | Used for |
|---|---|---|
| compound-engineering | plugin, required | `/ce-code-review` |
| expectation-fit | plugin, required | `/fit-plan-assist`, `/fit-validate-plan`, `/fit-review` |
| cubic | command, required | `cubic review` against the base branch |
| cubic-loop | user skill, required | `/cubic-loop` in local mode |
| Augment context retrieval | MCP server, optional | `codebase-retrieval`. Without it, use exact search (`grep`, `rg`). |

With a `review_lenses` list of your own, the run needs only the items of the lenses in the list, and each
other lens as an installed skill.

The install commands are in "Requires" in the plugin's `README.md`.

## Input

- A project folder (default: the current one).
- A goal: a release, a label, a milestone, a list of issues or pull requests, or a stage in the project's own
  board. If the goal is not clear, ask once. This skill may ask questions. A run may not.
- The mode: **main branch** (each group is a pull request against the main branch, a person merges) or
  **integration branch** (a long-lived branch, the agent merges into it). Default: main branch.

## First: check the checkout, then the dependencies

Run these two checks before anything else. The checkout check is first.

```
python3 "${CLAUDE_PLUGIN_ROOT}/scripts/check_checkout.py" --cwd <project folder>
```

The script fetches the remote and does not pull, switch or commit.

- **Exit 0:** say "The checkout is on the main branch, clean and current."
- **Exit 1:** stop. Show each finding line (`behind:`, `ahead:`, `branch:`, `dirty:`). The last line, `main:`, is not a finding: it names the remote ref of the main branch, for example `origin/main`. It is the remote's default branch, not the local branch on the `branch:` line. Say that a code search over the working files can return old results on a stale checkout. Offer two choices and wait. Do not pick one yourself, and do not update the checkout:
  1. The owner updates the checkout and says so. Run the check again in this session. On exit 0, go on; on exit 1, offer the choices again.
  2. This session reads every project file only from the ref on the `main:` line (`git show <main ref>:<path>`, `git grep <pattern> <main ref>`), not from the working files, and writes the run from that. This covers the project's rules, its board, the code and every helper brief, not only the code search.
  Keep the choice and the finding lines in this session. When the run folder is written, record the choice under "Made" in `DECISIONS.md`: "Checkout: the owner updated it." or "Checkout: read only from <main ref>." Also record every printed finding line (`behind:`, `ahead:`, `branch:` and `dirty:`).
- **Any other exit:** the check did not run. Say the `error:` line and stop. Go on only when the owner says so, and then write "Checkout check did not run: <message>" under "Made" in `DECISIONS.md`.

Run the dependency check after the checkout check. The helper-file check comes once the orchestration folder is known, in the next section, and it comes before you read the project or group the work.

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
  run reads that section. A missing lens of your own goes into that section by its name. A missing stage skill
  cannot be skipped: tell the owner to install it, or to take its line out of the project file, and stop.
- **An `error:` line that names `.ba-orchestration.yml` or the user config file:** the config file is not valid.
  Give the line and stop. Do not go on as for a check that did not run.
- **Any other exit:** the check did not run, so the required items are not known. Say the message in one line
  and stop, as for exit 1. Go on only when the user says so: then write "Dependency check did not run:
  <message>" in the run's `DECISIONS.md` when you write the run folder.

## Then: the orchestration folder

Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/ba_config.py" show --cwd <project folder>`.

- **Exit 1:** a config file is not valid. Show the message (it names the file and the line) and stop.
- **No user file and no project file** (both say `(none)`): offer the setup skill once:
  "Run `/ba-orchestration-setup` first to choose the orchestration folder and this project's run rule
  switches?" On yes, run the setup skill, then come back here. On no, use the default folder.
- Read the line that starts with `owner_name:`. The name is the text between `owner_name: ` and the first ` (`.
  A name cannot hold `(`. The word after the name is its source. Step 8 below uses both.
- Then run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/ba_config.py" folder --cwd <project folder>`. The path it
  prints is the **orchestration folder**. Below it is `<orchestration folder>`.
- Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/ba_config.py" init-folder --cwd <project folder>`. It creates the
  folder with `README.md` and `QUEUE.md` when they are missing, and never overwrites a file.

The orchestration folder is a plain folder outside every repository. Every agent session can write to it, also
a session in a git worktree. Do not make it a link into a repository.

### Code-mapping helpers

Step 3 may start helpers to map which code each item changes. On every start and every resume, as soon as the
orchestration folder is known and before you read the project, group, or write the run folder, check their
output files. If one is missing, that is the first thing you say about the work. The name starts with a dot so it is not a run folder. A folder whose name starts with `.` is not a run.

Before the first helper starts, make `<orchestration folder>/<project>/.prepare-scratch/maps/` and write
`maps/helpers.txt`. The first line is `goal: <the prepare goal>`. The second line is
`source: <checkout or main ref> <commit>`: `checkout` and the commit of `HEAD` when the helpers read the working
files, or the ref on the `main:` line and its commit when they read only from the remote. Each later line is
`<id> <output path>`. The output path is `maps/<id>.md` in that folder. This scratch folder is not the run folder.
One scratch per project, so only one prepare for that project uses it at a time. This path is a default; the owner
can revisit it.

If `helpers.txt` exists and both its goal line and its source line match this prepare (same goal, same source,
same commit now), each output path must exist and be non-empty. Name each missing id, then resume or restart that
helper. Do not group or write the run folder until every listed file exists. If the goal or the source differs,
the maps are from another prepare or from other code. Say the old goal and source, and do not resume those
helpers. Do not delete the old maps: move `maps/` intact to `.prepare-scratch/set-aside-<YYYY-MM-DD-HHMM>/`,
then write a new `maps/helpers.txt`. Delete a set-aside folder only when the owner says so. If there is no
`helpers.txt`, no code-mapping helper was started.

A copy of the run folders into version control is optional and is not part of this plugin.

## Steps

If the checkout choice was to read only from the remote, steps 1 to 3 read every project file with
`git show <main ref>:<path>` and `git grep <pattern> <main ref>`, where `<main ref>` is the ref on the `main:`
line. Do not use context retrieval or read the working files.

1. **Read the project's rules.** `AGENTS.md` or `CLAUDE.md`: the local gate commands, the label rules, the merge
   policy, the review bots, the hard rules. The project's file wins over this skill.
   - **CI services.** Read the CI config (for example `.github/workflows/*.yml`, `.circleci/config.yml` or
     `.gitlab-ci.yml`) and list each service that CI runs, with its version: a `services:` entry, a container
     image tag, or a version in a setup step. The local version is the version of the server that the
     local gate connects to. Find the address the gate uses (a setting, the test config or the compose file), and
     ask the server at that address for its version with a command that only reads (for example `SHOW
     server_version` or `redis-cli INFO server`). An installed program or an image tag shows only what is
     installed, not what the gate uses. If no server answers at that address, or you cannot read its version,
     the local version is "version not known", not a match. Where the two differ, or the local version is not
     known, look for a server of the CI version that is already on this computer. Note the command that starts it, a free
     port, the setting that points the local gate at that port, and the command that stops it.
     Install nothing, pull no image and start no server. The owner approves an install and does it.
     If you cannot read the CI config or one version, note that with the reason. Do not guess a version.
   - **Review rules and reviewer.** Find the review rule files of the project: for example `REVIEW.md`,
     `CODING_STANDARDS.md`, `.github/copilot-instructions.md`, a rules folder of a coding tool, or a file that
     `AGENTS.md` or `CLAUDE.md` names for reviews. Find the project's own reviewer: a review agent or a review skill in the
     repository, or a hosted reviewer that a comment or a label on the pull request starts (the CI config shows
     it). Mark a hosted reviewer "free" only when the project's rules say that a review costs no money and no
     paid quota, or when the user says so now. If the rules do not say it, ask the user one time. With no yes,
     mark it "do not start". A reviewer that a label starts is "free" only when that label is also one of the
     labels of the run. A bot that starts by itself on each pull request is one of the review bots, not this
     reviewer.
2. **Collect the work.** The issue tracker and the open pull requests for the goal. For a project with no
   tracker, use its board (`STATUS.md`, a roadmap). Read each item's text, not only its title.
3. **Find the code each item changes.** Use context retrieval first, then exact search. With the remote-only
   choice, use only `git grep` and `git show` on `<main ref>`.
4. **Rate each item for readiness.** A run never asks, so each item must hold enough facts before the run
   starts. Rate each item on six points. Use the item's text, its comments and the code from step 3.

   | Point | `ok` | `default` | `missing` |
   |---|---|---|---|
   | Goal | The item says what changes and the result that the user gets. | Never. | You cannot write the goal in one sentence from the item. |
   | Done when | The item gives acceptance criteria, or a result that a test can check. | The goal is clear, and you can write the check from it. | The goal allows two or more different results, and the item does not say which. |
   | Reproduce | The item gives the steps or the input, what happens and what must happen. | The item gives what happens and what must happen, but no steps. The planner reproduces it. | The item does not say what goes wrong. |
   | Area | Step 3 found the code that the item changes, or the place where the new code goes. | Step 3 found two or more possible places, and you choose one. | Step 3 found no code and no place for the item. |
   | Decisions | The item needs no choice, or it states each choice. | An open choice has an option that the project's rules, the code or the item supports. | An open choice has no such option. Only the owner can make it. |
   | Links | The item links each issue, pull request or document that its text names, or it names none. | Never. | The text points to something that it does not link, and you cannot find it. |

   - Write `n/a` for "Reproduce" when the item is not a defect. No other point takes `n/a`.
   - The verdict follows from the marks. One `missing` or more: `not ready`. No `missing`, and one `default`
     or more: `ready with defaults`. All others: `ready`.
   - Keep each default of a `ready with defaults` item in this session: the gap as a question, and the
     default that the run takes. The step "Write the run folder" records them. A `not ready` item gets no
     such record.
   - A choice from "What cannot be undone" in the `RULES.md` template is not a readiness gap. Do not count it
     under "Decisions", and keep no default for it: the run must not take that choice. Keep one note for the
     group of the item: "Item <n> holds a choice that cannot be undone. The planner parks it for the owner."
   - A `not ready` item is in no group. Show the user each `not ready` item with its exact missing facts,
     and say: "Add these facts to the item, then prepare again. Or answer now." Ask one time: answer now, or
     leave these items out. Prepare may ask. The run may not. Keep each answer in this session and rate the
     item again, with the answer as a fact of the item. With no answer, the item stays out.
   - If every item is still `not ready` after the question, write no run folder. Give the missing facts and stop.
5. **Group.** Items that change the same code go in one group. One group is one branch and one pull request.
   Give each group a short id and a plain name. Write the ids in `WORKLIST.md` before you use them in chat.
6. **Find the conflicts.** List the files that more than one group changes. Set the build order from that list,
   and name the pairs that are safe to build at the same time.
7. **Set the models.** For each group: plan on the strongest model at `high`, or "none" when each item already
   states its cause and fix. Build one tier lower at `medium`, or the middle tier for a small fix. Never the
   strongest model at `high` for a build, unless the code is truly complex, and then say why. For a risky group,
   add the note "verify on the strongest model" to its notes in `WORKLIST.md`. Fill the "Plan fallback" column:
   `wait` for a risky group, the model one tier below the strongest for a low-risk group, and `-` for a group with
   no planner.

   Then apply the config. `ba_config.py show` printed one line for each `model_` key. A key with the source `user` or
   `project` wins over the tier rules of this step, for every group: write the value of `model_planner` as the model
   of each "Plan" cell (a group with "none" keeps "none"), and the value of `model_builder` as the model of each
   "Build" cell. Write the alias as the config has it (`opus`), not a version name. The effort rules do not change.
   In "Why each model", write "from config (`model_planner`, project file)" for such a cell, with the key and the
   file that apply. A key that `show` printed as `not set (default)` changes nothing. When the "Plan fallback" cell
   would name the same model as the "Plan" cell, or a stronger one, write `wait`.

   Write the line "Gate model and effort" below the verifier line of `WORKLIST.md`: the value of `model_gate` that
   `show` printed, also when its source is `default` (`opus`), at `high`. This is the model of the two judging reviews.
   Do not put the strongest model there on your own: each review starts many agents on this model.

   Write the line "Verifier model and effort" below the table of `WORKLIST.md`: the value of `model_verifier`, else
   the middle-tier model, at `medium`. When `model_verifier` is set, do not add the note "verify on the strongest
   model" to any group: the key applies to every group. A person who wants the stronger verifier for one group writes
   that note in the entry of the group under "Notes for each group". In "Why each model", name each group that would
   have got the note.
   Then mark each group `routine` or `full`, with the rule in "Routine and full groups" of the `RULES.md` template.
   You have no diff yet, so judge from the items and the files of steps 3 to 6. When you are not sure, write `full`.
   Write it on the line "Review:" of the group under "Notes for each group", and in its builder brief. A routine
   group runs only the lenses of `routine_lenses` (one judging review by default) and gets no verifier, unless
   `routine_verify` is `true`. Do not mark a group `routine` when its notes say "verify on the strongest model".
8. **Write the run folder** `<orchestration folder>/<project>/<YYYY-MM-DD>-<run-name>/` with `README.md`,
   `WORKLIST.md`, `ORCHESTRATOR.md`, `RULES.md`, `DECISIONS.md`, `plans/`, `reports/`, `returns/`, `briefs/` and
   `run-config.yml` (the lenses and stage skills of this run). The date is today.
   The run name comes from a version, a goal or a stage. The folder names `<project>` and `<YYYY-MM-DD>-<run-name>`
   hold only letters, digits, `.`, `_` and `-`, so the commands work without quotes. In both names, replace
   each other character with `-` (example: `Billing cleanup` becomes `Billing-cleanup`). Do not ask the user for
   this.
   - **Check the folder name before you write any file of the run.** Make `<orchestration folder>/<project>`
     with `mkdir -p`. Then make the run folder with `mkdir`, without `-p`: it fails when the name exists, also
     when another session made the folder a moment ago. If a file or a folder with that name exists, keep it as
     it is: write nothing in it, and do not move or delete it. Add `-2` to the new name. If that name exists
     too, use `-3`, and so on, until `mkdir` makes the folder. Do not ask. Say it in one line: "The run folder
     `<name>` exists, so this run is `<new name>`." Use the new name in every file of the run, in the `QUEUE.md`
     row and in the start command. If `QUEUE.md` has a row for the old folder, leave that row as it is. Add this
     text to "Start after" of the new row, and to the one line: "`<name>` is an earlier run folder: close its
     row, or start only one". If `mkdir` fails for another reason (for example no permission), stop and say why.
     Never write into a folder that you did not make.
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
     planner, also for a routine group, because the run can make it `full`. Fill every angle-bracket word. Its model line names the model and effort of the line "Verifier model
     and effort" in `WORKLIST.md`.
   - Take the gate commands, the review steps, the labels and the bots from the project's own rules.
   - Fill "Local services" in `RULES.md` from the CI services of step 1: one line for each service, or "CI runs
     no service.", or "CI services: not known, <why>". Keep the section also when each version matches, so that
     each builder brief can point to it. When a version differs and no matching server is installed, write that
     on the line, and add an open question to `DECISIONS.md`: the service, the version CI uses, and the default
     "the run uses the local version, and CI checks the other one". Add the way to change it: the owner
     installs a server of that version and prepares again, or adds its start command, its port, the setting that
     points the local gate at that port and its stop command to the line in `RULES.md` before the run starts. Add the same open question when the CI config
     or one version was not read.
   - Fill "Project review rules and reviewer" in `RULES.md` from step 1, and write the review rule files in each
     builder brief. Write a reviewer that runs in the repository (a review agent or a review skill) with the
     review steps of builder rule 5, not on the "Hosted reviewer" line, and
     write "(the project's own reviewer)" after that step. For a hosted reviewer that is marked
     "do not start", add an open question to `DECISIONS.md`: the default "do not start", and that the owner
     can change the mark on its line in `RULES.md` to "free" before the run starts. For a reviewer that a label
     starts, add that with the change to "free" the owner also adds that existing label to "Labels for this run" in `RULES.md` and to each
     builder brief. Until then, leave that label out of both. The run never starts a paid bot.
   - Replace every `<orchestration folder>` with the orchestration folder, as a full path. `ba_config.py` refuses
     a folder with a space, a tab, a quote, a backslash, `$` or a backtick (also the default one), so the commands
     work without quotes. If the path holds one anyway, stop and tell the user.
   - Replace every `<owner name>` in `README.md`, `RULES.md`, `DECISIONS.md` and `ORCHESTRATOR.md` with that name of
     `owner_name`. Write a name from a config file as it is, in each place. When the line says `(default)`, write
     `The owner` where the slot starts a sentence, a list item or a table cell, and `the owner` everywhere else. Then
     also delete the line "Owner of this run" from `RULES.md`. Do not put the name into a heading, a table header or a status in back-ticks: those hold
     fixed words that the scripts read. Leave `<owner>` in `<owner>/<repo>` as it is: the run fills it. Then search
     the run folder for `<owner name>`: no hit must be left.
   - Fill every angle-bracket word that names a choice of this project or this run: the project, the run folder,
     the branches, the labels, the gate commands, the review steps, the project rules.
   - Leave every other angle-bracket word in `RULES.md` and `ORCHESTRATOR.md` as it is: it names a value that a
     helper or the orchestrator fills during the run, for example `<group>`, `<role>`, `<moment>`, `<number>` or `<plan folder>`.
     `README.md`, `WORKLIST.md`, `DECISIONS.md` and the briefs keep none.
   - In "Start command", fill `<gate model alias>` of the terminal line with the model of the line "Gate model and
     effort" in `WORKLIST.md`. The terminal line starts on that model, because a
     terminal session cannot switch models for the review gate. The alias starts the newest model of that family.
     To pin one version, write its full model name.
     In the sentence "Model for the orchestrator session", write the value of `model_orchestrator` when `show`
     printed it with the source `user` or `project`. Else write the model one tier below the strongest.
     `model_orchestrator` does not change the terminal line: that line keeps the gate model, because a terminal
     session cannot change its model for the two judging reviews.
   - Fill the "Budget" table in `WORKLIST.md`: 200,000 context tokens for a planner, 250,000 for a builder and
     95,000 for a verifier, unless the project's rules give other values. The whole run gets
     (planners x 200,000 + builders x 250,000) x 1.5. The row "The reviews of one group" gets 250,000
     context tokens, unless the project's rules give another value: it is a measure, not a stop.
     Do not copy `RETRO.md` or `HANDOFF.md`: they are the two templates that the run
     skill copies, because the orchestrator fills them during the run.
   - Fixed rules to keep: the run never stops to ask; it takes the planner's recommendation and writes it under
     "Decisions for the owner"; a helper writes details to a file and returns a few lines; each helper writes a
     hand-back record and the orchestrator makes the `runs.jsonl` line from it; each plan and report records its
     model; the last phase writes `reports/RETRO.md`; the hard stops in the `RULES.md` template (no merge into or push to the main branch, no tag or release, no force-push, no new label, no commit of the run folder); helpers start as the
     plugin's `ba-planner`, `ba-builder` and `ba-run-verifier` agents, with the model and effort from `WORKLIST.md` on the call. Keep the Expectation
     Fit calls in the `RULES.md` template: `/fit-plan-assist` once before the plan file; `/fit-validate-plan
     mode:agent` after the plan (and after a second opinion if the run uses one); the review gate as one call of
     `/ba-orchestration-gate` once per head, with the full calls of builder rule 5 (that skill holds the
     lenses and their order); never default interactive mode for those skills; no mid-build `/fit-review`, no per-group
     `/fit-audit`, and no `/fit-from-pr-learnings` in the run. A builder subagent does not open the pull request:
     the orchestrator runs the two judging lenses of the gate on the gate model and effort and sends the
     builder the path of the gate report, the builder applies the findings and runs the builder call of rule 5
     in its own worktree, and then the orchestrator runs the record check (`gate_record.py check`) and opens the pull request.
   - Run rule switches: if `ba_config.py show` printed a switch as `true (project)`, change only the clause of the
     matching line in "Hard stops" of `RULES.md` that names it, to say what this project allows (for example
     "Pushes to the main branch are allowed in this project"). Keep the clauses of switches that print `false`,
     and keep every other hard stop. Add one line per switch to `DECISIONS.md`. The hard stops are soft rules that agents
     follow, so `RULES.md` is the only place a switch takes effect. With `allow_merge_main`, the main-branch
     workflow still leaves merges to the owner unless the run's `ORCHESTRATOR.md` says otherwise
     (davidteren/better_agentic_skills#11): say so in `DECISIONS.md`.
   - Stage skills and review lenses: when the run folder is written, with its `WORKLIST.md`, run
     `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/ba_config.py" write-run --cwd <project folder> --run <run folder>`.
     `write-run` copies them from the project file into `run-config.yml`. A later change of the project file does not
     reach this run. On any exit but 0, stop the prepare and show the message: the run has no valid settings. On a
     "Not applied:" line, the run folder keeps an earlier file: show the line to the user and ask which values this
     run uses.
   - Plan folder: read the `plan_dir:` line that `ba_config.py show` printed. If it says `not set`, change nothing:
     builder rule 3 in `RULES.md` and each `briefs/<group>-verifier.md` keep `none`. If it names a folder
     (`plan_dir: <folder> (project)`), change the text "Plan folder in the repository: `none`." of builder rule 3 to
     "Plan folder in the repository: `<folder>`.", and change the text "Plan copy in the repository: `none`." of
     each verifier brief to "Plan copy in the repository: `<folder>/<run folder>-<group>-plan.md`.". Each text is in
     its file one time. Add one line to `DECISIONS.md` under "Made": "Plan copy: the builder commits each group's
     plan to `<folder>/` in the repository (`plan_dir`)." Then run `git -C <project folder> check-ignore -v --
     "<folder>/<run folder>-<group>-plan.md"` for each group. If it prints a line whose
     pattern does not start with `!`, add to that entry: "Git ignores the copy (<the printed line>). The builder adds
     the copy with `git add -f`." A change of `plan_dir` applies to the next run you prepare.
   - Put each open question in `DECISIONS.md` with a default, so the run does not need an answer.
   - If code-mapping helpers wrote maps, copy every file in `.prepare-scratch/maps/` into the run folder under
     `maps/`, then delete `<orchestration folder>/<project>/.prepare-scratch/maps/`. A later prepare must not
     treat those files as current. Leave any set-aside folder as it is.
   - A code-mapping helper's brief repeats the checkout choice. When the choice was to read only from the remote,
     the brief says to use `git grep` and `git show` on `<main ref>` and not context retrieval or the working
     files.
   - Record the readiness rating. Fill "Readiness of each item" in `WORKLIST.md`: one row for each item of
     the goal, also for an item that is in no group. Add each kept default as a row in "Open (owner)" of
     `DECISIONS.md`, with the group of its item, and write the id of each row (its first cell, for
     example `1, 2`) in the "Defaults" cell of the item. Add each kept answer as a row in "Made". For each
     default and each answer, also write one line in the entry of the group under "Notes for each group":
     "Readiness, <item>, <point>: <the default, or the owner's answer>. See row <id> of "<Open (owner) or Made>"
     in `DECISIONS.md`. When the two differ, the row wins." The planner reads the notes, not `DECISIONS.md`.
     The owner can change a row before the run starts, so the line sends the helper to that row.
     For a group with no plan file, write the same lines in its builder brief. Write each kept note on a choice that cannot be
     undone in the entry of its group. Write each `not ready` item under "Not in this run":
     "<item>: not ready. See "Readiness of each item"." Then run
     `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/readiness.py" check --run "<run folder>"`.
     Exit 0: go on. Exit 1: correct what each line names, and run it again. When a line names a mark that
     its column does not allow, rate that point again from the item. Never change `missing` or `default`
     to `ok` only to make the check pass. When an item becomes `not ready`, take it out of its group
     and out of each brief of that group, remove its lines from the notes and its rows from `DECISIONS.md`,
     and show the user its missing facts. When the group then has no item, remove the row of the group, its
     notes and its briefs. When no group is left, stop before the step
     "Add the row", and give the missing facts instead of a start command. If the same line comes back after
     one correction, show it and stop before the step "Add the row". Exit 2, or any other exit: the check did not run. Show the message and stop before the step
     "Add the row". Go on only when the user says so, and then write
     "Readiness check did not run: <message>" under "Made" in `DECISIONS.md`.
9. **Add the row** to `<orchestration folder>/QUEUE.md`, with the status `waiting`. "Session model and effort" names
   the same orchestrator model as "Start command".
10. **Do not start the run.**

## How much effort a group gets

Use this table in steps 5 to 7. The numbers come from the author's first runs in November 2026.

| The group | Planner | Builder | Why |
|---|---|---|---|
| Each item states its cause and its fix, in one or two files | none | the middle tier, `medium` | A group built with no plan needed 8 fix rounds. Planned groups needed 2 or 3. Skip the plan only for a small fix. |
| A design choice, a data or scoring risk, or a bug with an unknown cause | the strongest model, `high` | one tier lower, `medium` | A detailed plan let the cheaper model build with few fix rounds. |
| The plan would name more than about 10 files | the strongest model, `high` | split the group in two | One builder lost its place at about 388,000 context tokens. A builder that started from a triage file finished at 262,000. |
| Planners at the same time | at most two, as the `ORCHESTRATOR.md` templates say. Never more than two. | | The templates allow two for each run, and never two runs that plan at the same time. The usage limit stopped four planners across two runs on one day. |

## Output

1. One line: the run folder and how many items are in how many groups.
2. A short table: group, items, `routine` or `full`, plan model, build model. Below the table, write the verifier model, the gate model and the
   orchestrator model, and name each `model_` key that came from the config with its file.
3. What is left out, and why. For a `not ready` item, give its exact missing facts, and say: add these facts to the
   item, then prepare again. When `run-config.yml` holds other lenses than the default, or a stage skill, say them
   in one line.
4. The open decisions and their defaults, as a count with the file path. Give the readiness count: how many items are
   `ready`, `ready with defaults` and `not ready`, and name each item that runs on a default.
5. The start command in its own fenced block, with the folder to run it from and the model for that session:
   `/ba-orchestration-run <project>/<run folder name>`
