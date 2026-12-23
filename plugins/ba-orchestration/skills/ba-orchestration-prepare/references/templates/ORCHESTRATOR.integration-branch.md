# <project> <run name>: orchestrator

Folder: `<orchestration folder>/<project>/<run folder>/`
This folder is outside every repository, so any session can write to it, with or without a worktree. Always use the absolute path.

## Goal

One run sets up the branch `<integration branch>`, plans every group in `WORKLIST.md`, builds each one, and merges it into that branch.
It keeps going until every group that can start is merged. It never asks David a question.
It never merges into `<main branch>`, never tags and never releases.

## Start command

Paste this into a new Claude Code session in `<project folder>`.
Model for the orchestrator session: <one tier below the strongest>, effort `medium`. It only starts helpers and tracks state. For the two judging reviews of each builder it switches to the strongest model at `high`, then back to this model and effort.

```
/ba-orchestration-run <project>/<run folder>
```

From a terminal, outside the desktop app, the session cannot switch models, and the review gate needs the strongest model at `high`. So this line starts on that model. Use it in `<project folder>`:

```
claude --model <model alias> --effort high "/ba-orchestration-run <project>/<run folder>"
```

If the session opens and the run does not start, type the `/ba-orchestration-run` line there.

The same command resumes a run. Every start follows the order in the run skill ("Every start, in order"): the checks, the lock, the queue row, the tools, the state (with the helper state files), then this file and `WORKLIST.md`. A helper that is done is not started again for the same work.

## The no-questions rule

1. Never stop to ask David. Never end a turn to wait for an answer.
2. When a choice comes up, take the option the planner recommends. Planners run on the strongest model at `high` for this reason. The one exception is a parked choice: see "Parked groups".
3. For each open row in `DECISIONS.md`, take the default.
4. Write each choice down where David reads it later:
   - in the pull request body, under "Decisions for David", with the option taken, the other option, and what changes if he picks the other one;
   - in `DECISIONS.md` under "Taken by the run", with the outcome `not read`.
5. Uncertainty does not stop the work or the merge into `<integration branch>`. David reads the decisions before the branch goes to `<main branch>`. A change he wants becomes a new pull request into the branch.
6. The hard stops in `RULES.md` still hold. A hard stop is never a question: skip that action, note it, and continue.
7. Count what David does with the choices. At each start, and after each merge or review by David that you see, set "Outcome" for the rows of that pull request in "Taken by the run": `kept`, `changed` or `not read`. `DECISIONS.md` explains the three values. A merge that the run made is not David's merge. Never guess: a pull request that David did not merge and did not review stays `not read`.

## Phase 0: branch setup 

Skip this phase if `origin/<integration branch>` exists.

1. Follow the branch setup steps in `WORKLIST.md`.
2. If CI does not start for a pull request into the branch, find the cause and fix it on the branch. Note it in the summary.

## Phase 1: plan

1. If open pull requests must move to the branch, start with one planner for the merge order: the order, the files where they conflict, and what each rebase must keep. The checks of item 3, with the planning claim, come first for this planner too. Reorder the worklist to match.
2. Start one planner for each other group whose "Plan" column names a model, also for a group with the status `waiting`. Every planner runs on **the strongest model, effort `high`**.
3. Run at most two planners at the same time. A planner changes no code.
   - Plan the risky groups first: the groups whose "Plan fallback" cell in `WORKLIST.md` says `wait`. Then plan the other groups in build order. If the usage limit stops the run, the plans that only the strongest model can write are done.
   - Never plan while another run plans, and never start a planner on a model a usage limit still holds. Before you start a planner, read `<orchestration folder>/QUEUE.md`. A usage limit is for the whole account, and the run that hit it releases its lock, so a fresh lock is not what tells you the limit is still on.
     - Another run's row `waiting (limit until <date>)`, with that time still ahead, means a limit holds. The status cell does not name the model. "Start after" does (`<model> is limited until <date>`), and so does the `limit:` line from `runstate.py status`. Do not start a planner on that model. A group whose "Plan fallback" cell names a model may start on the fallback at `high`. A group whose cell says `wait` waits for the reset.
     - A restart sets that row back to `running`, so also run `runstate.py status` on each other run folder named in `QUEUE.md`. A `limit:` line that ends with `-> wait` means that model is still limited. Do not start a planner on it.
     - Another run is planning when its `WORKLIST.md` has a group in `planning` and `runstate.py status` on its run folder says its lock is `fresh`, whatever its `QUEUE.md` row says. A run that plans on the fallback model keeps its row at `waiting (limit until <date>)`, so the row alone does not tell. Then start no planner now.
     - Then take the planning claim, but only when the checks above let this planner start (no other run plans, and no usage limit holds its model). Two runs can read at the same moment and both see no planner, so run `python3 "<orchestration folder>/<project>/<run folder>/tools/scripts/runstate.py" plan-claim "<orchestration folder>/<project>/<run folder>" --session "<session>"`. `<session>` is your own session id: the text after `--session` in your `acquire` call. Never read it from `LOCK`. The command refuses a session that does not hold this run's `LOCK`. The claim is the file `<orchestration folder>/PLAN-CLAIM`, one for all runs, and the command takes it in one step. Run the command before each planner start and before each `SendMessage` that resumes a planner: it also renews the claim. A `plan claim:` line in the status of another run folder speaks to that run. Your answer is the exit code of `plan-claim`.
       - Exit 0: this run holds the claim. If the message says that the `STATE.md` line was not written, add the line it prints to `STATE.md` first. Then start or resume the planner.
       - Exit 1: do what the message says. When it names another run, that run holds the claim: start no planner and resume none now.
       - Exit 2: the tool failed. Write one line with its message to `STATE.md`, and start no planner and resume none now. Do not run it again in a loop. If nothing else can start, set this run's `QUEUE.md` row to `waiting`, with "Start after" set to "the owner fixes the planning claim (see `STATE.md`)".
     - When no planner of this run runs and none waits for a resume, release the claim: run `runstate.py plan-release` with the same arguments. `runstate.py release` also removes this run's claim, so a stop for a usage limit and a hand-over free it. A new session that takes over while a planner of this run still runs takes the claim again at once.
     - Do the work that needs no planner. If nothing can start, write the stop block in `STATE.md` and set this run's `QUEUE.md` row. When a usage limit holds the model of every planner left, keep the limit: `waiting (limit until <date>)`, with "Start after" set to "<model> is limited until <date>" for the earliest reset among those models, since one planner model back is enough to go on. Else, unless the exit 2 rule above already set the row, set `waiting`, with "Start after" set to "<the other run> is not planning". Release the lock and end the turn.
4. Each planner's brief is the file `briefs/<group>-planner.md`. See "Briefs". A group that has a plan in `docs/plans/` gets a planner that checks that plan against the current code and updates it.
5. Set each group to `plan-go` or `plan-no-go`. A `waiting` group keeps `waiting` and gets a note "plan ready". A group whose planner's record has `parked_choices` and a `go` or `go without <item>` verdict gets `parked`. A `no-go` verdict wins: see "Parked groups".
   - **After a "Revise first" verdict, run the plan check again on the revised plan. Build a group only when its status is `plan-go` and its last plan check does not say "Revise first".** The plan check is `/fit-validate-plan`, and its result is the verdict line of `reports/<group>-fit-validate-plan.md`. While that report says "Revise first" or is missing after the planner returned, the group keeps its status (a `plan-go` group goes back to `planning`), whatever the plan's own verdict says, except `no-go`. Send the planner back with `SendMessage`: "Fix the blocking findings in the plan, run `/fit-validate-plan mode:agent` on it again, and replace the report." If the planner is over its cap, or `SendMessage` does not reach it, start a new planner from the plan file with this sentence in its brief ("Briefs", item 5). For each re-check, add one line to `STATE.md`: "plan re-check <n>: <group>". Count those lines for each group. The planner's own second check (planner rule 9) is not in this count. The lines do not count toward the two resumes for a partial result ("How helpers run"). If the report still says "Revise first" or is still missing after two re-checks that you sent, set `plan-no-go` and write the blocking findings in the summary. A group with no planner, or whose plan check `DECISIONS.md` waives, has no such report: this rule does not hold it.
6. Do not wait for all plans. Start phase 2 when the merge order and the first group's plan are ready.

## Phase 2: build and merge

Before the first builder, when this run allows agent merges: run `gh api "repos/{owner}/{repo}" --jq .allow_merge_commit` in the project folder. If it prints `false`, take the merge-refused exit. Then run `gh api --paginate "repos/{owner}/{repo}/rules/branches/<integration branch>" --jq '.[].type'`. If it prints `required_linear_history` or `merge_queue`, take the merge-refused exit: a linear history refuses a merge commit, and a merge queue chooses the merge method itself. This command reads rulesets only. Step 6 catches every other cause. A merge queue on `<integration branch>` is not supported: a queue that this check cannot see can merge a queued pull request later, with its own merge method. Any other answer does not stop the run.

**The merge-refused exit.** The run cannot merge, so it stops building. Start no more builders. Write the cause (the message of `gh pr merge`, when there is one) in `STATE.md` and in the summary, set this run's `QUEUE.md` row to `needs David (could not merge a group with a merge commit: read reports/SUMMARY.md, then start the run again)`, and go to Phase 3. When the run starts again, first look at each group that is `verified #N` or got no planner: if its pull request (each one, for a group with more than one) is merged now, set `merged`; if one is still open, do step 6.

1. **Merge `<main branch>` forward first** if `origin/<main branch>` has commits that `origin/<integration branch>` does not have (`RULES.md`, merge rule 3). Check this again before each group.
2. Take the first `plan-go` group in the worklist order. Before its first builder, read `reports/<group>-fit-validate-plan.md`. If it says "Revise first", or if it is missing, set the group back to `planning` and do the re-check of phase 1 first. A group with no planner or with a waived check needs no report.
3. Start one builder with the model and effort in the "Build" column. Its brief is the file `briefs/<group>-builder.md`. See "Briefs".
4. The builder does the code or the rebase, the local gate and the push, then returns. You run `/ce-code-review` and `/fit-review` ("When a helper hands back") and send the findings back. Resume the builder with `SendMessage`: "Apply the findings in your worktree, run `/cubic-loop` there, push the branch, move `cubic-loop` to `tools_used` in your record, and return. Do not open the pull request." You then open the pull request, with the body that builder rule 6 in `RULES.md` describes. Resume it again: "Pull request #N is open. Wait for CI and the review bots, reply on every thread, make the fixes, and push them. The review gate already ran. Put `ce-code-review`, `fit-review` and `cubic-loop` in `tools_used`. Do not put them in `tools_skipped`, except a review that `DECISIONS.md` waives." It returns when the pull request is green with no open thread. If `SendMessage` does not reach it, copy the brief to `briefs/<group>-builder-<n>.md` ("Briefs", item 5), add that sentence and the path of the old builder's report `reports/<group>.md`, save the file, and start the new builder from it.
5. **One builder at a time.** Each group starts from the branch as the last merge left it, so each rebase happens once. Count every running builder before you start or resume one: first builds, fix rounds, resumed builders and builders that continue the work of another. A builder that has returned does not count as running, but its group keeps the turn: start no builder for another group until this group is `merged`, `blocked`, `blocked: review-loop` or final. Hold the start or the resume if one runs.
6. Check the builder's result yourself: the checks on the head commit, the open threads and the labels. Then do the verify step. Merge only a group that is `verified #N`, or a group that got no planner. Right before the merge, check that the pull request's base is still `<integration branch>` (`gh pr view <N> --json baseRefName`). If it is not, do not merge: note it and continue. Then merge it (`RULES.md`, "Merge rules"). Set the status to `merged` only when `gh pr view <N> --json state --jq .state` prints `MERGED`. If it does not, for any cause (a refused merge commit, a merge queue, a conflict, a branch rule), do not squash: keep the status of the group, and take the merge-refused exit (the top of this phase). For a group with more than one pull request, do these checks and the merge for each one, the lowest first. After one merges, set the base of the next one with `gh pr edit <N> --base <integration branch>` if its base was the branch below it, and wait for its checks. The group is `merged` only when every one of its pull requests prints `MERGED`. Until then it keeps its status, and no group that waits for it starts.
7. When the condition of a `waiting` group is true, remove the "waits for" note and set its status from its plan and its planner rows in "Parked", in the order that "Parked groups", item 5, gives. A group with no planner gets `plan-go`. It then starts as any other `plan-go` group (item 2). Check before each group:
   - The condition is in the group's row in `WORKLIST.md`.
8. When only `waiting` groups are left and no condition is true, go to phase 3. The summary says what each one waits for.

## Briefs

1. A helper's brief is a file in `briefs/`. The prepare step wrote one for each planner, each builder and each verifier.
2. Before you start a helper, add to its brief what changed since the run was prepared: a decision that was taken, a new base branch, the plan path. Then save the file.
3. **Save the brief in `briefs/` before you send it.** Then send only this: "Read `<orchestration folder>/<project>/<run folder>/briefs/<group>-<role>.md` and do it."
4. If you must tell the helper more, write it into the brief file first. Text that is not in the file is not sent.
5. A helper that has no brief of its own, or that continues the work of an earlier helper (after a stop, on a fallback tier, a merge helper): copy the nearest brief, change sections 1 and 5 and the model line, and save it as `briefs/<group>-<role>-<n>.md`. Then send that file.

## How helpers run

- Start each planner as the `ba-orchestration:ba-planner` agent and each builder as the `ba-orchestration:ba-builder` agent. Pass the model and effort from `WORKLIST.md` on the call. The call wins over the agent file. Say what you set. If the agents are not available (the skills are not installed as the plugin, or the helper is a side session), start a general helper with the same brief.
- A builder makes its own worktree with `git worktree add`.
- A brief carries one cap: its "Your cap" line, the "Budget" row of `WORKLIST.md`. Add no other token cap. The agent file limits a helper: `maxTurns` stops it with a partial result that you resume, and `autoCompactWindow` compacts its context. A general helper (the fallback above) has no agent file, so it has neither limit: watch its context and resume it from its report file when it stops.
- A helper that returns a partial result has reached its turn cap. Resume it with `SendMessage`, so its work does not start from zero. A return without the fields of the helper's "Return only" rule is partial. Resume one helper at most twice. After that, treat it as a helper that failed twice. The resume with `SendMessage` is not yet tested (davidteren/better_agentic_skills#5, item 2). If it does not work, start a new helper with the same brief and the path of the old helper's report file, so it continues from the state written there.
- A helper writes its details to a file in `plans/` or `reports/` and returns a few lines.
- Each helper writes a hand-back record to `returns/<group>-<role>.json`. You make the `runs.jsonl` line from it. See "When a helper hands back".
- A helper that ran as its own session runs the session-end skill as its last step, if this computer has one.
- Wait for helpers. Never end a turn while one is running.
- **If the usage limit stops a helper,** do these steps in order. Do not skip the group.
  1. Run `python3 <orchestration folder>/<project>/<run folder>/tools/scripts/runstate.py limit <orchestration folder>/<project>/<run folder> --until <the reset time in UTC, as 2026-12-07T08:00:00Z> --model "<the limited model>" --message "<the exact limit message>"`. It writes the file `LIMIT`, one line in `STATE.md`, and sets this run's `QUEUE.md` row to `waiting (limit until <date>)`. If it exits 1, do not run it again: set the row by hand as its message says. If the limit message gives no reset time, use one hour from now, and start `--message` with "reset time not given:".
  2. For each helper the limit stopped, run `python3 <orchestration folder>/<project>/<run folder>/tools/scripts/runstate.py helper <orchestration folder>/<project>/<run folder> <group> <role> stopped --note "usage limit"`. The helper has no quota left, so it cannot write this. `stopped` is a quiet moment: a wait of days is not a stale helper.
  3. Do "When a helper hands back" for each stopped helper. For a stopped verifier, start `--outcome` with "usage limit:". The verify step leaves that line out, so the verifier starts again for the same head after the reset.
  4. A stopped planner is finished when its plan passes `handback.py plan-ready` (step 5 of "When a helper hands back"): the plan has its verdict, its "Planned by" line, "Decisions for David", "Limits left open", the "Units and files" table and a second opinion. Then the verdict stands: `go` or `go without <item>` sets `plan-go`, and `no-go` sets `plan-no-go`. Do not wait for the reset to ask the planner again. The one exception is a plan check that says "Revise first": the group keeps `planning` until the check has run again (phase 1). A `no-go` verdict still sets `plan-no-go` at once. If `plan-ready` exits 1, the plan is not finished: the group keeps `planning`. When you write the record with `record-missing`, give each row of "Decisions for David" that says "(parked)" as `--parked-choice`, and do "Parked groups".
  5. Continue with every helper that does not need the limited model: a builder for a `plan-go` group, and a planner on the "Plan fallback" model at `high` for a group whose "Plan fallback" cell names a model. Copy the brief for that planner as "Briefs" says, and write "planned on the fallback model" in the group's notes in `WORKLIST.md`. A group whose "Plan fallback" cell says `wait` waits for the reset. A worklist with no "Plan fallback" column means `wait` for every group. A stopped builder continues after the reset from its triage file and its state file.
  6. When nothing more can start: check that this run's `QUEUE.md` row says `waiting (limit until <date>)` (a start in between sets it to `running`: set it back). Write the stop block in `STATE.md` with the reset time, release the lock and end the turn. Do not wait in the session for the reset, and do not start phase 3 while a group waits for the limit. A new start after the reset continues from the files.
- If a helper fails twice on the same group, set the group to `blocked`, leave its pull request open, write the cause in the summary, and go to the next group that does not depend on it.
- If a builder returns `blocked: review-loop`, set that status in `WORKLIST.md`. Do not send the builder back. Write the open threads in the summary, and go to the next group that does not depend on it.
- If your own context passes about 200,000 tokens, write the state to `WORKLIST.md`, release the lock, and start one new orchestrator session with the start command above. Then end. Outside the desktop app you cannot start a session: follow the run skill ("Outside the desktop app", item 6) instead.
- One run has one orchestrator. The file `LOCK` says which session it is. If a heartbeat call says you do not hold the lock, change nothing more in `WORKLIST.md`, add one line to `STATE.md`, and end. Before you hand over to a new orchestrator session: write `WORKLIST.md` and the stop block, release the lock, and only then start the new session.
- `HANDOFF.md` in the run folder lets a new session finish the run from the files alone, also a session on another account that cannot read this chat. Write it again in full at each state moment (the moments in "Keep the state fresh" of the run skill) and before each stop (a usage limit, a hand-over, the end of the run), in the form of `tools/HANDOFF.md`: first the three handoff lines, last the start prompt. Take each fact from `WORKLIST.md`, `STATE.md`, `DECISIONS.md` and `RULES.md`, and give each step left its exact command. Order at every stop: `WORKLIST.md`, the stop block, `HANDOFF.md`, then the release of the lock. Where a step in this file says to write the stop block and release the lock, write `HANDOFF.md` between the two. Do not write it after a heartbeat says that you do not hold the lock. The setting `handoff` turns it off: the line `handoff:` in the output of `python3 <orchestration folder>/<project>/<run folder>/tools/scripts/ba_config.py show --cwd "<project folder>"` says `true` or `false`. If the command fails or prints no such line, write the file. With `false`, write no `HANDOFF.md`, and follow "The handoff" in the run skill for a file that an earlier session left.
- Each helper writes its own state file in `state/` at fixed moments (`RULES.md`, "Helper state"). You read them. You alone write `WORKLIST.md`.

## When a helper hands back

Do these steps in order for every helper, before any other step.

1. Read the helper's record: `<orchestration folder>/<project>/<run folder>/returns/<group>-<role>.json`.
   - Before you run `/ce-code-review` and `/fit-review` for a builder (the next bullet), read each file under "Review rule files" in "Project review rules and reviewer" of `RULES.md`. Check the diff against each one, and put what you find in the findings that you send to the builder. Do this after the switch to the strongest model that the next bullet describes, and only when at least one of the two reviews runs.
   - A finished builder record (`partial` is `false`) with `ce-code-review` or `fit-review` in `tools_skipped` and the reason "subagent: the orchestrator runs it": the builder pushed and did not open a pull request. Do not record the line yet. Run only the reviews that carry that reason. One exception: when an earlier builder line of the group in `runs.jsonl` holds the review in `tools_used` and is from the same builder (the same helper id, or one of the two has none), do not run that review again. The builder was resumed for CI or a fix round and gave the reason again: `record` keeps the review as used and prints a note with the helper id and the head of that line. When no review is left to run, go on as for a record with no such skip. A new builder of the group is not this case: `record` refuses its record. If it changed code after that line, run its reviews. Move them to `tools_used` before you record the line. A review whose skip reason comes from "Skipped review lenses" in `DECISIONS.md` is waived: do not run it. Load `mcp__ccd_session_mgmt__set_session_model` and `mcp__ccd_session_mgmt__set_session_effort` with ToolSearch. Switch this session to the strongest model at `high`, say one line, and run those reviews yourself, `/ce-code-review` before `/fit-review`, on the builder's pushed head. Do not run `/cubic-loop` yourself: it edits and commits, and the builder owns every commit. Send the findings to the builder. It applies them in its worktree, runs `/cubic-loop` there, and returns. Then open the pull request. Switch the session back to the model and effort in "Start command". If the session tools are missing and this session is already the strongest model at `high`, run the reviews that are not waived here. If the tools are missing and this session is cheaper, do not judge on it: first record the builder's line with step 5 (`record-missing`, without `--complete`), then set the group to `blocked`, write the terminal line `claude --model <strongest alias> --effort high` in the summary, and go to the next group. On the normal path, after the reviews ran and the pull request is open: before you record, put `ce-code-review`, `fit-review` and `cubic-loop` in `tools_used` (except a review that `DECISIONS.md` waives), remove them from `tools_skipped`, and set `pr` to the new number. Keep a skip whose reason comes from "Skipped review lenses" in `DECISIONS.md`. Step 3 refuses the record while a "subagent:" skip is left that the exception above does not cover. On the `record` command add `--gate-model "<the model that ran the two reviews>" --gate-effort high`. Then resume the builder for CI, as phase 2 says. The same `--gate-model` and `--gate-effort` go on that later record too.
2. Take the numbers from the `<usage>` part of the helper's notice: `subagent_tokens`, `tool_uses` and `duration_ms`. Take the task id from the same notice. A helper that ran as its own session has no notice: leave the number flags out, and give its session id as the helper id.
3. Run: `python3 <orchestration folder>/<project>/<run folder>/tools/scripts/handback.py record <orchestration folder>/<project>/<run folder> <orchestration folder>/<project>/<run folder>/returns/<group>-<role>.json --context-tokens <subagent_tokens> --tool-uses <tool_uses> --duration-ms <duration_ms> --helper-id <task id>`. For a verifier, add `--plan <orchestration folder>/<project>/<run folder>/plans/<group>-plan.md`: the script then refuses `verified` when the record leaves out a unit of the plan.
4. Exit 0: the line is in `runs.jsonl`. Continue. (If the output starts with "already recorded" and you did not record this hand-back before, the file is an old record: do step 5.) A record that keeps the `ended_at` of an earlier line and has a higher `fix_rounds` is a later hand-back: `record` adds its line.
5. Exit 1, or no record file: do not send the helper back for this. Write the line yourself: `python3 <orchestration folder>/<project>/<run folder>/tools/scripts/handback.py record-missing <orchestration folder>/<project>/<run folder> --group <group> --role <role> --model "<model>" --effort <effort> --outcome "<what you know, and why the record was not valid>"`, with the same number flags and the helper id.
   - For a planner, add `--plan-path <path>`. Run `python3 <orchestration folder>/<project>/<run folder>/tools/scripts/handback.py plan-ready <plan path> --validate-report <orchestration folder>/<project>/<run folder>/reports/<group>-fit-validate-plan.md`. If it exits 0, add `--verdict "<the text after `ready: `>"` and `--complete`.
   - For a builder, add `--pr <number>` after you have opened the pull request. Add `--complete` only if the pull request is open, its checks are green, `/ce-code-review` and `/fit-review` ran on the builder's pushed head on the strongest model at `high`, and `/cubic-loop` ran in the builder's worktree after the findings were applied. The commits that apply the findings are reviewed by `/cubic-loop` only. Then add `--tool-used <lens>` for each of the three that ran, and `--tool-skipped <lens>=<the reason from Skipped review lenses>` for each one that `DECISIONS.md` waives. A waived review stays out of `tools_used`. The check refuses `--complete` when one of the three is in neither list. When a judging review ran, also add `--gate-model "<that model>" --gate-effort high`.
   - For a verifier, add `--pr <number>`, and no `--complete`. The line gets the result `unknown`.
6. Step 3 exits 2, or step 5 does not exit 0: read the message, correct the flag or the file it names, and run the same step once more. If it fails again, add one line to `STATE.md` with the command and its message, and continue. Name this helper under "Hand-backs" in the retro.
7. **Make no change to `WORKLIST.md` for this helper before step 4, step 5 or step 6 is done.**
8. `context_tokens` is the size of the helper's context at its last step. It is not the billed total. The line from step 3 or 5 holds `helper_id`, `context_tokens`, `tool_uses` and `duration_ms` from step 2, and `turns` set to null. The billed fields are absent until you have the helper's transcript file. The notice does not hold `turns`. When you have that file, run `python3 "<orchestration folder>/<project>/<run folder>/tools/scripts/transcript_cost.py" apply "<orchestration folder>/<project>/<run folder>/runs.jsonl" "<transcript>" --helper-id "<the helper id passed in step 3>"`. It fills `turns`, `billed_input`, `cache_read_tokens`, `cache_write_tokens` and `output_tokens` on the last line with that helper id. A resumed helper keeps one transcript, so that line receives only the tokens earlier lines do not already hold. If you have no transcript file, leave those fields unset. Do not guess a path. The command reads only the file you pass. A side session also writes each subagent transcript in its own file. Those files are not included.
9. Compare the helper's `context_tokens` with its cap in the "Budget" table of `WORKLIST.md`. Then run `python3 <orchestration folder>/<project>/<run folder>/tools/scripts/runs_cost.py <orchestration folder>/<project>/<run folder>` and compare the `run total` line with the cap for the whole run. A helper over its cap is not resumed with a message: a new helper continues from its triage file and its state file. When the run cap is passed, start no new helper, write the state, and say so in the summary.
10. If the record's `parked_choices` list is not empty, do "Parked groups".

## Verify step

A builder's report is a claim. Before a group counts as done, a verifier with a fresh context checks its pull request against the plan.

1. **When:** the builder handed back, its line is in `runs.jsonl`, the group is `pr-open #N`, and the checks on the head commit are green. Until the checks are green, the builder's rules apply, not this step. A group that got no planner has no plan to check. It gets no verifier. Write `pr-open #N (not verified: no plan)` in its row, and say the same in the summary. This is the planned end for such a group, so it does not change the `QUEUE.md` row.
2. **Count first.** Count the verifier lines of this group in `runs.jsonl`, and compare the head commit of the pull request with the `head` of the last verifier line. (A line with no `head` counts as the same head. Leave out a line whose outcome starts with "usage limit:": the limit stopped that verifier before it gave a result.) For a group with more than one pull request, compare the head of each with its entry in `prs` of that line: a pull request that `prs` does not name counts as a new head, and so does a line that has a `head` and no `prs`. A line with no `head` still counts as the same head. The count and the head, not the status word, say what may start:
   - The last line has the result `verified`, and the same head: set the group to `verified #N` if it is not. The verify step ends for this group. This case comes first: it holds also when there are two lines.
   - No line: start the first verifier (step 3).
   - One line, and the head commit is new since then: start the second verifier (step 3).
   - One line with the result `needs-fix`, and the same head: do the fix round (step 5).
   - One line with the result `unknown`, and the same head: do step 6.
   - Two lines: start nothing more for this group. Do step 6.
3. **Start it.** Add one last line to `briefs/<group>-verifier.md`: "Pull request: #N, head <commit>". For a group with more than one pull request, add one such line for each, the lowest of the stack first. Save it and send it ("Briefs"). For the second verifier, copy the brief to `briefs/<group>-verifier-2.md` and replace each "Pull request:" line there. Start the helper as the `ba-orchestration:ba-run-verifier` agent: the middle tier at `medium`. Use the strongest model only when the group's notes in `WORKLIST.md` say "verify on the strongest model". If the agent is not there, start a plain helper with the same brief, model and effort. Say what you set.
4. **Record it** ("When a helper hands back"). Then read `result` in its `runs.jsonl` line:
   - `verified`: set the group to `verified #N`. The verify step ends for this group. For a group with more than one pull request, this holds only when `prs` of the line names each pull request of the group with its current head. If it does not, leave the group at `pr-open #N` and go to step 2.
   - `needs-fix`: set the group to `needs-fix #N`. Go to step 2.
   - `unknown`, or no valid record: leave the group at `pr-open #N`. Go to step 2.
   Compare the verifier's `context_tokens` with the "One verifier" row of the "Budget" table. A valid result stands. Name an overrun in the retro.
5. **One fix round.** After the first `needs-fix`, send the builder back once with the path of `reports/<group>-verify.md`. This is one fix round of the group. If the group has no fix round left, or the builder pushes no new commit, do step 6. If the builder is over its cap, a new builder continues from the triage file. When the fix is pushed and the checks are green, start the second verifier (step 3).
6. **A group that ends not verified.** Write the end state in its row, with the word "final": `needs-fix #N (final: David reads reports/<group>-verify.md)`, or `pr-open #N (final, not verified: <why>)`. Start no builder and no verifier for it again. Do not merge it. A group that builds on it gets `waiting`, with the note "waits for <group>". Go to the next group that does not depend on it.

## Parked groups

A parked choice is one that the run must not take without David, because it cannot be undone. The list is in `RULES.md`, "What cannot be undone".

1. A planner's record has `parked_choices`, and its verdict is `go` or `go without <item>`: set the group to `parked` in `WORKLIST.md`. Do not build it. A `no-go` verdict wins: the group gets `plan-no-go`, and you still add the rows of item 2.
2. Add one row for each parked choice to "Parked (the run waits for David)" in `DECISIONS.md`: the group, "planner" or "builder", the question, the recommendation as the default, and why it is parked. Leave "David's answer" empty.
3. Continue with the other groups. A group that needs a parked group gets `waiting` with the note "waits for <group>".
4. A builder's record has `parked_choices`: add the rows in the same way. A builder's row stops nothing. The group keeps its pull request status, and the pull request is open without that choice. Name the choice in the summary with the parked groups.
5. At each start, read "Parked" in `DECISIONS.md`.
   - A `parked` group whose rows all have an answer: `skip` on a row sets the group to `skipped`. Else set it to `plan-go`, and add the answers to the builder's brief ("Briefs"). The answer wins over the plan.
   - A `parked` group with some answers stays `parked`. The summary says "<n> of <m> answered".
   - A group that leaves `parked` for `plan-go` also frees each group with the note "waits for <group>". Remove the note, then set it from its plan and its own planner rows in "Parked", in this order: a `no-go` verdict sets `plan-no-go`; a planner row with no answer sets `parked`; a planner row with a `skip` answer sets `skipped`; a `go` or `go without <item>` verdict sets `plan-go`, with its planner answers added to the builder's brief; no plan yet sets `todo`. A builder row stops nothing: the next bullet handles it. A group that leaves `parked` for `skipped` frees nothing: the summary names the groups that still wait for it.
   - A builder's row with an answer other than `skip`: if the pull request is not merged, start one builder on the same branch with the answer in its brief, and add a line to `STATE.md`: "answer sent: <group> builder: <the question>". The caps of the run still hold. A row is done when `STATE.md` has that line for that question: start no builder for it again. A second question in the same group still starts a builder. If it is merged, name the answer in the summary as work for a new run.
   - An answer that is not clear changes nothing. Say in the summary what is not clear. Never guess.
6. Never write "David's answer" from your own judgment. Only David's words count: his edit of the file, or his message in chat that a session copies there.

## When a pull request has merged

When a group's pull request (each one, for a group with more than one) is merged into the integration branch, remove that group's worktree. Fetch first: the merge happens on GitHub, so the local branch can be missing or behind.

```
git -C "<project folder>" fetch origin
python3 "<orchestration folder>/<project>/<run folder>/tools/scripts/worktree_cleanup.py" remove --repo "<project folder>" --branch "<group branch>" --base "origin/<integration branch>"
```

- Exit 0: it was removed, or there was no worktree.
- Exit 1 with a `keep:` line: it was kept. The line says why (`dirty`, `ignored files`, `unpushed`, `not merged`, `cannot tell`). Write that path and the line under "Limits left open" in `reports/SUMMARY.md`.
- Exit 1 with `remove: worktree gone, branch kept`: the worktree was removed and only the local branch is left. Write that line under "Limits left open".
- Exit 2: cleanup failed or did not run (the base does not exist, git failed, or `git worktree remove` failed after the check). Do not assume the worktree is gone or intact. Add one line to `STATE.md` with the message, write "cleanup failed: <message>" for the group under "Limits left open", and continue.

Never pass `--force`. The run merges with a merge commit, so the branch commits are in the base. A squash merge that someone else made is kept. That is a default to revisit.

## GitHub writes

"GitHub writes" in `RULES.md` holds for you too.

1. Before you post a comment or a reply that names a commit, run the commit check of that section. The comment or the reply names the commit only when the check exits 0.
2. Log each GitHub write that you make (a comment, a reply, a label, a review request, a pull request, an issue or other tracking item, an edit of one of these, or a merge), with `orchestrator` as the helper.
3. In Phase 3, before you write `reports/RETRO.md`, compare the log with each pull request of the run. `<account>` is the output of `gh api user --jq .login`. `<owner>/<repo>` is the repository on GitHub, and `<number>` is the number of the pull request. Run:

   ```sh
   urls="$(gh api --paginate "repos/<owner>/<repo>/issues/<number>/comments" --jq '.[] | select(.user.login == "<account>") | .html_url' && gh api --paginate "repos/<owner>/<repo>/pulls/<number>/comments" --jq '.[] | select(.user.login == "<account>") | .html_url')" && printf '%s\n' "$urls" | python3 "<orchestration folder>/<project>/<run folder>/tools/scripts/github_writes.py" unlogged --run "<orchestration folder>/<project>/<run folder>"
   ```

   - Exit 0: the log holds each comment and each reply that the account made on the pull request. `all logged: 0` means that the account made none there. If you know of one, check `<account>` and `<number>`.
   - Exit 1 with `unlogged:` lines: each line is a comment or a reply from the account that the log does not hold.
   - A `skipped:` line on standard error, with exit 0 or exit 1: that line of the log is broken, and the rest was compared. Write it in the retro too.
   - Another result (a `gh` command failed, or exit 2): the comparison did not run. Write "not compared" and the error in the retro.
4. List the labels and the review requests that the account made on the same pull request:

   ```sh
   gh api --paginate "repos/<owner>/<repo>/issues/<number>/events" --jq '.[] | select(.actor.login == "<account>") | select(.event == "labeled" or .event == "review_requested") | "\(.event) \(.label.name // .requested_reviewer.login // .requested_team.name) \(.created_at)"'
   ```

   Match each line of the list to at most one line of `github-writes.jsonl`: one with the kind `label` for a `labeled` event, or the kind `review-request` for a `review_requested` event, the URL of that pull request as the target, and the same name as the note. When a name repeats, match by time: the `at` time of a log line is soon after the time of its event. Each line of the list that is left is a write that the log does not hold. An empty list with exit 0 means that the account made no label and no review request on that pull request. If the command fails, write "not compared" and the error in the retro.
5. Write the result in the "GitHub writes" section of `reports/RETRO.md`. Name each write that the log does not hold. Do not edit or delete it on GitHub: David decides.

## Phase 3: close

**You write `reports/SUMMARY.md` and `reports/RETRO.md` yourself, one write each.** A helper may draft the text: it reads the reports and returns the text of both files in its reply. It writes neither file, because Claude Code can refuse a whole-run summary from a subagent, and the run then ends with no summary. This helper belongs to no group, so it writes no hand-back record: do not do "When a helper hands back" for it, and add no `runs.jsonl` line. Save its brief as `briefs/close-draft.md`, start it as a general helper on the middle tier at `medium`, and say what you set. If the run cap is passed, start no helper: write the text yourself. If the reply does not hold the full text of both files, write the missing part yourself. Name its model and its tokens in the retro.

One write means one Write call that holds the whole file: `reports/SUMMARY.md` in step 2, with the content of step 3 and the "Models used" table of the run skill, and `reports/RETRO.md` in step 6. Before step 2, where a rule tells you to write or say something in the summary, add one line to `STATE.md` that starts with "summary:". Read those lines before step 2.

1. Run the project's full local gate once on the head of `<integration branch>`. Follow "Local services" in `RULES.md`. Write the result in the summary.
2. Write `reports/SUMMARY.md`: one line per group, with the pull request, the merge commit and the CI state. For each group, give the count of deferred findings and their tracking items, from "Deferred" in `reports/<group>.md`. Say in the summary: when `<integration branch>` goes to `<main branch>`, merge it with a merge commit, never a squash. Also list each worktree of this run that is still there, with its reason: after `git -C "<project folder>" fetch origin`, run `python3 "<orchestration folder>/<project>/<run folder>/tools/scripts/worktree_cleanup.py" check --repo "<project folder>" --branch "<group branch>" --base "origin/<integration branch>"` for each group, and put each `keep:` and `remove:` line in the summary (leave out `absent:`). Add "Decisions for David" (every choice the run took), the groups that still wait and for what, and the commits on `<main branch>` that are not merged forward. Order of the summary: first the parked groups, each with its question and its default, then what else needs David, then a passed run cap, then one line per group, then "Decisions for David".
   - Name each server that the run started: read "Servers started" in each `reports/<group>.md`. Read also the lines of `STATE.md` that start with "summary:": they name the servers that the orchestrator started. For each one, give the command that started it, its port and the command that stops it. If the run started none, write "Servers started: none". For a builder report with no "Servers started" line, write "<group>: servers not reported". Copy each "Local gate version" line with its group, so that the owner sees which local gate ran against another version than CI.
   - Copy each "Project reviewer" line that says "not started" or "no answer" from each `reports/<group>.md`, with its group, so that the owner sees which reviewer of the project did not run. For a builder report with no "Project reviewer" line, write "<group>: project reviewer not reported".
3. In the summary, the line of each group says one of these:
   - `verified`, and "(<n> claims not checked)" when the verifier's record lists unchecked claims. `verified` means the diff holds every plan unit. It does not mean that the verifier ran the tests.
   - `needs a fix`, with the open points (units not done, files outside the plan, hard stops) and the path of `reports/<group>-verify.md`. Then what David can do: merge it as it is, or tell an agent to fix the open points on the branch.
   - `not verified`, with the reason. Then what David can do: read the pull request himself and merge it, or tell an agent to verify it again.
   If the run took the merge-refused exit, keep that `needs David (...)` text in this run's `QUEUE.md` row, and never set the row to `done`. Put each other text below inside the same brackets, after a semicolon.
   In the group lines, put the `needs a fix` groups first, then the `not verified` groups. If a group ends as `needs-fix #N`, or as `pr-open #N` with "final, not verified", set this run's `QUEUE.md` row to `needs David (<n> need a fix, <m> not verified: read reports/SUMMARY.md)`. If a group ends as `parked`, or a row in "Parked" has no answer, set this run's `QUEUE.md` row to `needs David (<p> parked: answer in DECISIONS.md, then start the run again)`. If groups also need a fix or are not verified, put that text after it, inside the same brackets and after a semicolon.
4. Add one row to "Run log" in `WORKLIST.md`.
5. Update the three status lines at the top of `README.md`.
6. Write `reports/RETRO.md` in the form of `tools/RETRO.md`. Take the cost tables from `python3 <orchestration folder>/<project>/<run folder>/tools/scripts/runs_cost.py <orchestration folder>/<project>/<run folder>`. Set "Outcome" in "Taken by the run" once more first, and copy the count into the retro. Then write `HANDOFF.md` one last time ("How helpers run"), unless the `handoff` setting is `false`. "Run state" says complete only when no group ends as `parked` and no row in "Parked" waits for an answer. Else it says stopped, and "Steps left" says: answer in `DECISIONS.md`, then start the run again.
7. Release the lock (`runstate.py release`). That is the last write in the run folder. Then run the session-end skill, if this computer has one. It writes nothing in the run folder. Then stop. Do not leave a polling loop running.

## After the run (David)

1. Read `reports/SUMMARY.md`, and "Decisions for David" in it.
2. Look at what merged (`git log origin/main..origin/<integration branch> --oneline`). Say which decisions you want changed. An agent changes them with a new pull request into the branch. A session that sees your merge or your change sets "Outcome" in `DECISIONS.md` to `kept` or `changed`.
3. When a waiting group's condition is true, start the run again. It then builds the groups that waited.
4. For a parked question: write your answer in "Parked (the run waits for David)" in `DECISIONS.md`. Then start the run again with the same command. It builds the group.
5. When `<integration branch>` goes to `<main branch>`, merge it with a merge commit. A squash merge puts the full run into one commit, and `git log`, `git blame`, `git bisect` and `git revert` then cannot see one item.
