# <project> <run name>: orchestrator

Folder: `<orchestration folder>/<project>/<run folder>/`
This folder is outside every repository, so any session can write to it, with or without a worktree. Always use the absolute path.

## Goal

One run sets up the branch `<integration branch>`, plans every group in `WORKLIST.md`, builds each one, and merges it into that branch.
It keeps going until every group that can start is merged. It never asks David a question.
It never merges into `<main branch>`, never tags and never releases.

## Start command

Paste this into a new Claude Code session in `<project folder>`.
Model for the orchestrator session: <one tier below the strongest>, effort `medium`. It starts helpers, tracks state, and runs the review gate (`/ce-code-review` and `/fit-review`) for subagent builders. Keep this session on the strong tier: the strongest model, or one tier below it. Never lower it to the middle or the fastest tier to save cost: the two reviews inherit this session's model.

```
/ba-orchestration-run <project>/<run folder>
```

From a terminal, outside the desktop app, use this one line in `<project folder>`:

```
claude --model <model alias> --effort medium "/ba-orchestration-run <project>/<run folder>"
```

If the session opens and the run does not start, type the `/ba-orchestration-run` line there.

The same command resumes a run. Every start follows the order in the run skill ("Every start, in order"): the checks, the lock, the tools, the state (with the helper state files), then this file and `WORKLIST.md`. A helper that is done is not started again for the same work.

## The no-questions rule

1. Never stop to ask David. Never end a turn to wait for an answer.
2. When a choice comes up, take the option the planner recommends. Planners run on the strongest model at `high` for this reason.
3. For each open row in `DECISIONS.md`, take the default.
4. Write each choice down where David reads it later:
   - in the pull request body, under "Decisions for David", with the option taken, the other option, and what changes if he picks the other one;
   - in `DECISIONS.md` under "Taken by the run".
5. Uncertainty does not stop the work or the merge into `<integration branch>`. David reads the decisions before the branch goes to `<main branch>`. A change he wants becomes a new pull request into the branch.
6. The hard stops in `RULES.md` still hold. A hard stop is never a question: skip that action, note it, and continue.

## Phase 0: branch setup 

Skip this phase if `origin/<integration branch>` exists.

1. Follow the branch setup steps in `WORKLIST.md`.
2. If CI does not start for a pull request into the branch, find the cause and fix it on the branch. Note it in the summary.

## Phase 1: plan

1. If open pull requests must move to the branch, start with one planner for the merge order: the order, the files where they conflict, and what each rebase must keep. Reorder the worklist to match.
2. Start one planner for each other group whose "Plan" column names a model, also for a group with the status `waiting`. Every planner runs on **the strongest model, effort `high`**.
3. Run at most three planners at the same time. A planner changes no code.
4. Each planner's brief is the file `briefs/<group>-planner.md`. See "Briefs". A group that has a plan in `docs/plans/` gets a planner that checks that plan against the current code and updates it.
5. Set each group to `plan-go` or `plan-no-go`. A `waiting` group keeps `waiting` and gets a note "plan ready".
6. Do not wait for all plans. Start phase 2 when the merge order and the first group's plan are ready.

## Phase 2: build and merge

1. **Merge `<main branch>` forward first** if `origin/<main branch>` has commits that `origin/<integration branch>` does not have (`RULES.md`, merge rule 5). Check this again before each group.
2. Take the first `plan-go` group in the worklist order.
3. Start one builder with the model and effort in the "Build" column. Its brief is the file `briefs/<group>-builder.md`. See "Briefs".
4. The builder does all of it: the code or the rebase, the local gate, the pre-PR gate, the pull request, the wait for CI and the review bots, a reply on every thread, and the fixes. A subagent builder returns twice. First it returns `gate-ready: <branch> <head commit>` before the pull request: do "Gate pause" below. Then it returns when the pull request is green with no open thread.
5. **One builder at a time.** Each group starts from the branch as the last merge left it, so each rebase happens once.
6. Check the builder's result yourself: the checks on the head commit, the open threads and the labels. Then do the verify step. Merge only a group that is `verified #N`, or a group that got no planner. Right before the merge, check that the pull request's base is still `<integration branch>` (`gh pr view <N> --json baseRefName`). If it is not, do not merge: note it and continue. Then merge it (`RULES.md`, "Merge rules"). Set the status to `merged`.
7. A `waiting` group can start when its condition is true. Check before each group:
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
- If the usage limit stops a helper, write the state in `WORKLIST.md`, wait for the limit to reset, and continue the same group from its report. Do not skip the group.
- If a helper fails twice on the same group, set the group to `blocked`, leave its pull request open, write the cause in the summary, and go to the next group that does not depend on it.
- If a builder returns `blocked: review-loop`, set that status in `WORKLIST.md`. Do not send the builder back. Write the open threads in the summary, and go to the next group that does not depend on it.
- If your own context passes about 200,000 tokens, write `WORKLIST.md` and the stop block, release the lock, and only then start one new orchestrator session with the start command above. Then end. Outside the desktop app you cannot start a session: follow the run skill ("Outside the desktop app", item 6) instead.
- One run has one orchestrator. The file `LOCK` says which session it is. If a heartbeat call says you do not hold the lock, change nothing more in `WORKLIST.md`, add one line to `STATE.md`, and end. Before you hand over to a new orchestrator session: write `WORKLIST.md` and the stop block, release the lock, and only then start the new session.
- Each helper writes its own state file in `state/` at fixed moments (`RULES.md`, "Helper state"). You read them. You alone write `WORKLIST.md`.

## Gate pause (a subagent builder)

A subagent builder returns one line, `gate-ready: <branch> <head commit>`, before it opens the pull request. The head commit is the last word of the line. This is a pause, not a hand-back and not a partial result. Write no `runs.jsonl` line and do not use `record-missing`.

1. Read the head of the branch on the remote: `git ls-remote origin <branch>`. If it is another commit than the line says, use the remote commit as the gate head and say so in the gate file.
2. Start `reports/<group>-gate.md` with three lines: "Gate head: <commit>", "Gate model: <model>, effort <effort>" and "Status: reviewing". Take the model and the effort from your first `STATE.md` line of this session ("orchestrator model: ..."). Write `unknown` for a value that line does not give. Never copy them from the "Start command" line. Add a fourth line, "Pause usage: <tool_uses> tool uses, <duration_ms> ms", from the `<usage>` part of this notice.
3. Run `/ce-code-review` on the branch against its base branch, then `/fit-review mode:agent plan:<plan path>`, yourself, at the top level. Leave out a review that "Skipped review lenses" in `DECISIONS.md` lists. If a review cannot run, try it one time more.
4. Add one line for each review to the gate file: "<review>: ran, <n> findings", "<review>: skipped: <reason from `DECISIONS.md`>" or "<review>: did not run: <message>". Then add each finding with its file and line. A review that did not run gets one line in `STATE.md`. At the hand-back it stays in `tools_skipped` with that reason ("When a helper hands back", step 1). Then change the status line to "Status: done, resuming".
5. Resume the same builder with `SendMessage`: "Gate done on <head commit>. Findings: `reports/<group>-gate.md`. Fix the real ones, run `/cubic-loop`, then go on with builder rule 6." When the message is sent, change the status line to "Status: done, builder resumed <UTC time>". This planned resume does not count as one of the two resumes in "How helpers run".
6. If the resume fails, or the builder is over its cap, start a new builder with a copy of the brief (`briefs/<group>-builder-<n>.md`). Name `reports/<group>-gate.md` in it, and add "Continue from the pushed branch, after the gate pause. Do not pause again." Give it the path of the first builder's worktree: git refuses a second worktree on a branch that one worktree already holds.
7. Keep the group at `building`. The gate head, the model and the effort are in the gate file. Read them from that file at the hand-back, not from memory.

A second `gate-ready:` line from the same group: do not run the reviews again. Resume the builder with "The gate is done. Go on with builder rule 6."

After a restart of this session: a group at `building` with a builder state of `branch-pushed`, no pull request, and a builder that ran as a subagent is in a gate pause. Treat a builder as a subagent unless you know it runs as its own session. With no gate file, or with "Status: reviewing", do this section from step 1 on the head of the remote branch. With "Status: done, resuming", the resume may not have gone out: do step 5 again. With "Status: done, builder resumed", the builder works on the findings: wait for its hand-back as for any helper. If you cannot reach a builder that an older session started, use step 6.

A builder that runs as its own top-level session has no gate pause. It runs the two reviews itself.

## When a helper hands back

A builder return that starts with `gate-ready:` is not a hand-back: do "Gate pause" first.

Do these steps in order for every helper, before any other step.

1. Read the helper's record: `<orchestration folder>/<project>/<run folder>/returns/<group>-<role>.json`.
   - A finished builder record (`partial` is `false`) with `ce-code-review` or `fit-review` in `tools_skipped` and the reason "subagent: the orchestrator runs it": the gate pause ran that review on the gate head (`reports/<group>-gate.md` gives it). If the record's `head` is another commit, run the review now on the new commits only, as builder rule 5 says for a head that moved. If `reports/<group>-gate.md` does not exist, no gate pause happened: run the review now on the head commit. Send the findings to the builder to fix, or note them in the group's report. Then move the name from `tools_skipped` to `tools_used` in the record file. For a review that the gate file marks "did not run" or "skipped", replace the reason in `tools_skipped` with "did not run: <message>" or the reason from `DECISIONS.md`. Keep a skip whose reason comes from "Skipped review lenses" in `DECISIONS.md`. Step 3 refuses the record while a "subagent:" skip is left.
2. Take the numbers from the `<usage>` part of the helper's notice: `subagent_tokens`, `tool_uses` and `duration_ms`. Take the task id from the same notice. For a resumed helper, take `context_tokens` from the last notice (it is a size), and `tool_uses` and `duration_ms` as the sum over all its notices (each counts one part). After a gate pause, the earlier part is the "Pause usage" line of `reports/<group>-gate.md`. Measured on 2026-12-02: one helper with three notices gave `tool_uses` 26, 6, 3 and `duration_ms` 322160, 44646, 69250 per part, while `subagent_tokens` grew 127976, 135341, 137974. A helper that ran as its own session has no notice: leave the number flags out, and give its session id as the helper id.
3. Run: `python3 <orchestration folder>/<project>/<run folder>/tools/scripts/handback.py record <orchestration folder>/<project>/<run folder> <orchestration folder>/<project>/<run folder>/returns/<group>-<role>.json --context-tokens <subagent_tokens> --tool-uses <tool_uses> --duration-ms <duration_ms> --helper-id <task id>`. For a verifier, add `--plan <orchestration folder>/<project>/<run folder>/plans/<group>-plan.md`: the script then refuses `verified` when the record leaves out a unit of the plan. For a builder whose record names `ce-code-review` or `fit-review` in `tools_used`, add `--gate-model <model> --gate-effort <effort>`: the model and effort of the session that ran them. After a gate pause, read them from `reports/<group>-gate.md`. For a builder that ran as its own top-level session, pass that builder's `model` and `effort` from its record. Write `unknown` for a value you cannot read: never guess. Without both flags `record` returns exit 2: add them and run the same command again (step 6).
4. Exit 0: the line is in `runs.jsonl`. Continue. (If the output starts with "already recorded" and you did not record this hand-back before, the file is an old record: do step 5.)
5. Exit 1, or no record file: do not send the helper back for this. Write the line yourself: `python3 <orchestration folder>/<project>/<run folder>/tools/scripts/handback.py record-missing <orchestration folder>/<project>/<run folder> --group <group> --role <role> --model "<model>" --effort <effort> --outcome "<what you know, and why the record was not valid>"`, with the same number flags and the helper id.
   - For a planner, add `--plan-path <path>`. Run `python3 <orchestration folder>/<project>/<run folder>/tools/scripts/handback.py plan-ready <plan path> --validate-report <orchestration folder>/<project>/<run folder>/reports/<group>-fit-validate-plan.md`. If it exits 0, add `--verdict "<the text after `ready: `>"` and `--complete`.
   - For a builder, add `--pr <number>` if a pull request is open. Add `--complete` only if the pull request is open, its checks are green, and `/ce-code-review` and `/fit-review` ran on its head commit (run them yourself at the top level if you cannot tell). Then also add `--tool-used ce-code-review --tool-used fit-review`. Add `--gate-model` and `--gate-effort` too. The check refuses `--complete` without both.
   - For a verifier, add `--pr <number>`, and no `--complete`. The line gets the result `unknown`.
6. Step 3 exits 2, or step 5 does not exit 0: read the message, correct the flag or the file it names, and run the same step once more. If it fails again, add one line to `STATE.md` with the command and its message, and continue. Name this helper under "Hand-backs" in the retro.
7. **Make no change to `WORKLIST.md` for this helper before step 4, step 5 or step 6 is done.**
8. `context_tokens` is the size of the helper's context at its last step. It is not the billed total. `turns` stays empty: the notice does not hold it.
9. Compare the helper's `context_tokens` with its cap in the "Budget" table of `WORKLIST.md`. Then run `python3 <orchestration folder>/<project>/<run folder>/tools/scripts/runs_cost.py <orchestration folder>/<project>/<run folder>` and compare the `run total` line with the cap for the whole run. A helper over its cap is not resumed with a message: a new helper continues from its triage file and its state file. When the run cap is passed, start no new helper, write the state, and say so in the summary.

## Verify step

A builder's report is a claim. Before a group counts as done, a verifier with a fresh context checks its pull request against the plan.

1. **When:** the builder handed back, its line is in `runs.jsonl`, the group is `pr-open #N`, and the checks on the head commit are green. Until the checks are green, the builder's rules apply, not this step. A group that got no planner has no plan to check. It gets no verifier. Write `pr-open #N (not verified: no plan)` in its row, and say the same in the summary. This is the planned end for such a group, so it does not change the `QUEUE.md` row.
2. **Count first.** Count the verifier lines of this group in `runs.jsonl`, and compare the head commit of the pull request with the `head` of the last verifier line. (A line with no `head` counts as the same head.) The count and the head, not the status word, say what may start:
   - The last line has the result `verified`, and the same head: set the group to `verified #N` if it is not. The verify step ends for this group. This case comes first: it holds also when there are two lines.
   - No line: start the first verifier (step 3).
   - One line, and the head commit is new since then: start the second verifier (step 3).
   - One line with the result `needs-fix`, and the same head: do the fix round (step 5).
   - One line with the result `unknown`, and the same head: do step 6.
   - Two lines: start nothing more for this group. Do step 6.
3. **Start it.** Add one last line to `briefs/<group>-verifier.md`: "Pull request: #N, head <commit>". Save it and send it ("Briefs"). For the second verifier, copy the brief to `briefs/<group>-verifier-2.md` and replace that line there. Start the helper as the `ba-orchestration:ba-run-verifier` agent: the middle tier at `medium`. Use the strongest model only when the group's notes in `WORKLIST.md` say "verify on the strongest model". If the agent is not there, start a plain helper with the same brief, model and effort. Say what you set.
4. **Record it** ("When a helper hands back"). Then read `result` in its `runs.jsonl` line:
   - `verified`: set the group to `verified #N`. The verify step ends for this group.
   - `needs-fix`: set the group to `needs-fix #N`. Go to step 2.
   - `unknown`, or no valid record: leave the group at `pr-open #N`. Go to step 2.
   Compare the verifier's `context_tokens` with the "One verifier" row of the "Budget" table. A valid result stands. Name an overrun in the retro.
5. **One fix round.** After the first `needs-fix`, send the builder back once with the path of `reports/<group>-verify.md`. This is one fix round of the group. If the group has no fix round left, or the builder pushes no new commit, do step 6. If the builder is over its cap, a new builder continues from the triage file. When the fix is pushed and the checks are green, start the second verifier (step 3).
6. **A group that ends not verified.** Write the end state in its row, with the word "final": `needs-fix #N (final: David reads reports/<group>-verify.md)`, or `pr-open #N (final, not verified: <why>)`. Start no builder and no verifier for it again. Do not merge it. A group that builds on it gets `waiting`, with the note "waits for <group>". Go to the next group that does not depend on it.

## Phase 3: close

1. Run the project's full local gate once on the head of `<integration branch>`. Write the result in the summary.
2. Write `reports/SUMMARY.md`: one line per group, with the pull request, the merge commit and the CI state. Add "Decisions for David" (every choice the run took), the groups that still wait and for what, and the commits on `<main branch>` that are not merged forward. Order of the summary: first what needs David, then a passed run cap, then one line per group, then "Decisions for David".
3. In the summary, the line of each group says one of these:
   - `verified`, and "(<n> claims not checked)" when the verifier's record lists unchecked claims. `verified` means the diff holds every plan unit. It does not mean that the verifier ran the tests.
   - `needs a fix`, with the open points (units not done, files outside the plan, hard stops) and the path of `reports/<group>-verify.md`. Then what David can do: merge it as it is, or tell an agent to fix the open points on the branch.
   - `not verified`, with the reason. Then what David can do: read the pull request himself and merge it, or tell an agent to verify it again.
   In the group lines, put the `needs a fix` groups first, then the `not verified` groups. If a group ends as `needs-fix #N`, or as `pr-open #N` with "final, not verified", set this run's `QUEUE.md` row to `needs David (<n> need a fix, <m> not verified: read reports/SUMMARY.md)`.
4. Add one row to "Run log" in `WORKLIST.md`.
5. Update the three status lines at the top of `README.md`.
6. Write `reports/RETRO.md` in the form of `tools/RETRO.md`. Take the cost tables from `python3 <orchestration folder>/<project>/<run folder>/tools/scripts/runs_cost.py <orchestration folder>/<project>/<run folder>`.
7. End the run in this order. No step moves, and no step is left out.
   - Write `WORKLIST.md`, then the stop block in `STATE.md` (the run skill, "Keep the state fresh").
   - Set this run's `QUEUE.md` row as the run skill says ("The queue", item 2): `done`, or `needs David` with a few words on why. Leave a `needs David (...)` text that step 3 of this phase set.
   - Run the sync step for the run folders, if the user's rules or the project's rules name one (the run skill, "Version control").
   - Release the lock (the run skill, "The lock", step 8). This is your last write to the run folder: do first what a session-end skill would write there (the state, the queue row, the sync).
   - In your last message before the session-end skill, list every `QUEUE.md` row that can start now, with its start command (the run skill, "The queue", item 3). Do not start it.
   - Run the session-end skill, if this computer has one. It is the last step of the session. Then stop. Do not leave a polling loop running.

## After the run (David)

1. Read `reports/SUMMARY.md`, and "Decisions for David" in it.
2. Look at what merged (`git log origin/main..origin/<integration branch> --oneline`). Say which decisions you want changed. An agent changes them with a new pull request into the branch.
3. When a waiting group's condition is true, start the run again. It then builds the groups that waited.
