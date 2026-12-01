# <project> <run name>: rules for every group

Every planner and builder reads this file first. The project's own `AGENTS.md` wins if the two differ.

Base branch: `<base branch>`. Labels for this run: `<labels>`.

## Rules for a planner

1. **Read first.** The project's `AGENTS.md`, each item in the group with all its comments, and the group's notes in `WORKLIST.md`.
2. **Read the code.** Use context retrieval first, then exact search. Name each function and file the change reaches: callers, tests, fixtures and docs. Find functions by name, not by line number.
3. **Reproduce each defect** with a failing test or a probe before you plan its fix. If you cannot, say so in the plan and on the item.
4. **Plan assist.** Once, early, before the plan file is written: run `/fit-plan-assist` on this group's work. It is advisory. Do not fan the lenses out unless you need a deepen pass. This skill writes no file unless you ask it to.
5. **Write the plan** to `plans/<group>-plan.md` in the run folder. One unit per item, in commit order. Give enough detail for a cheaper model: the files, the functions, the tests to write.
6. **Record the model.** The first line after the title is "Planned by: <model>, effort <effort>, <date>".
7. **Recommend one option for every choice.** Say why in one sentence, and name the other option. The run takes your recommendation and never asks. List the choices under "Decisions for David".
8. **List "Limits left open".** Each limit names the follow-up item the builder files.
9. **Validate the plan** with `/fit-validate-plan mode:agent` after the plan is written (and after a second opinion, if the run uses one). Pass the plan path. Fix its findings in the plan. Write the report to `reports/<group>-fit-validate-plan.md`. Never run this skill in default interactive mode in a run.
10. **End the plan with a verdict:** `go`, `go without <item>`, or `no-go`, with one sentence of why. Set the verdict after validation.
11. **Return only:** the plan path, the verdict, the files the group changes, and the open questions.
12. A planner changes no code and opens no pull request.

## Rules for a builder

1. **Worktree.** Create a fresh worktree from the latest `origin/<base branch>`. Never work in the main checkout. Remove only worktrees you created. The worktree is made by hand, because an agent file's `isolation: worktree` starts from the default branch, which is wrong for an integration branch or for a group that builds on another group's branch.
2. **Read first.** The project's `AGENTS.md`, the item text, and the plan file. The plan is the scope. Do not add features it does not name.
3. **One commit per item.** A group can drop an item that is blocked or too large. Say so in the pull request body and in the report.
4. **Local gate before every push:**

<the project's gate commands, one per line>

5. **Review gate on the head commit before the pull request, once per head.** In this order: the project's author self-check if it has one, then `/ce-code-review`, then `/fit-review mode:agent` with `plan:<path>` set to this group's plan file, then `/cubic-loop` in local mode. Then any extra project steps: `<the project's review steps>`. Fix findings between steps. The builder owns every commit: never run `/fit-review` in default interactive mode (it may apply fixes and commit). Do not run `/fit-review` mid-build. Do not run `/fit-audit` for the group. Do not run `/fit-from-pr-learnings` in the run (it cannot run unattended yet). After a later commit, run the tests in full and review only the new commits. On a `/fit-review` fix round, pass `prior:<path to the last report>`.
6. **Open the pull request** against `<base branch>`. Body in What, Why, How form, then "Decisions for David": each choice taken, the other option, and what is uncertain. Add "Planned by" and "Built by" lines with the model and effort.
7. **After it is open:** wait for CI and the review bots on the head commit. Reply on every review thread, and start each reply with your agent name in bold. Fixed: say what changed and the commit. Declined: say why. Deferred: name the tracking item.
8. **Round cap.** One fix round is one push of fixes after the pull request opened, and the reviews that follow it. At most 3 fix rounds for a group. Count them as `fix_rounds` in `runs.jsonl`. A thread is open when it has no reply, or when the reviewer reports it again after a fix. A thread that you answered as declined, or as deferred with its tracking item, is not open. No progress means: a round closed none of the threads that were open before it. Stop when two rounds in a row made no progress, or when round 3 ends with a thread still open: write the open threads and your view of each to `reports/<group>.md`, return `blocked: review-loop`, and say which of the two causes it was. Rounds of the local gate before the pull request do not count.
9. **Push as few times as possible.** Do the review rounds locally, then push once per round.
10. **New code that gives a silent wrong result** is fixed in this pull request, or taken out. An older defect gets a tracking item.
11. **Report.** Write details to `reports/<group>.md` in the run folder, and add one line to `runs.jsonl`: group, role, model, effort, skills used, pull request, review findings, fix rounds, outcome. Return only: the pull request, the items closed, the items dropped, and the open questions. When the round cap stopped you (rule 8), also return `blocked: review-loop` and which of the two causes it was.

<project rules: anything this project needs that is not above>

## Hard stops

- Never merge a pull request into `<main branch>`. Never push to it.
- Never tag, publish or release.
- Never force-push, and never delete a branch or worktree you did not create.
- Never commit the run folder or any file from it.
- Never create a new label.
- Never stop to ask. Take the plan's recommendation, build it, and write the choice under "Decisions for David".
