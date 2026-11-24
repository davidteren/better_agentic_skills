# <project> <run name>: rules for every group

Every planner and builder reads this file first. The project's own `AGENTS.md` wins if the two differ.

Base branch: `<base branch>`. Labels for this run: `<labels>`.

## Rules for a planner

1. **Read first.** The project's `AGENTS.md`, each item in the group with all its comments, and the group's notes in `WORKLIST.md`.
2. **Read the code.** Use context retrieval first, then exact search. Name each function and file the change reaches: callers, tests, fixtures and docs. Find functions by name, not by line number.
3. **Reproduce each defect** with a failing test or a probe before you plan its fix. If you cannot, say so in the plan and on the item.
4. **Write the plan** to `plans/<group>-plan.md` in the run folder. One unit per item, in commit order. Give enough detail for a cheaper model: the files, the functions, the tests to write.
5. **Record the model.** The first line after the title is "Planned by: <model>, effort <effort>, <date>".
6. **End the plan with a verdict:** `go`, `go without <item>`, or `no-go`, with one sentence of why.
7. **Recommend one option for every choice.** Say why in one sentence, and name the other option. The run takes your recommendation and never asks. List the choices under "Decisions for David".
8. **List "Limits left open".** Each limit names the follow-up item the builder files.
9. **Return only:** the plan path, the verdict, the files the group changes, and the open questions.
10. A planner changes no code and opens no pull request.

## Rules for a builder

1. **Worktree.** Create a fresh worktree from the latest `origin/<base branch>`. Never work in the main checkout. Remove only worktrees you created.
2. **Read first.** The project's `AGENTS.md`, the item text, and the plan file. The plan is the scope. Do not add features it does not name.
3. **One commit per item.** A group can drop an item that is blocked or too large. Say so in the pull request body and in the report.
4. **Local gate before every push:**

<the project's gate commands, one per line>

5. **Review gate on the head commit before the pull request:** <the project's review steps>.
6. **Open the pull request** against `<base branch>`. Body in What, Why, How form, then "Decisions for David": each choice taken, the other option, and what is uncertain. Add "Planned by" and "Built by" lines with the model and effort.
7. **After it is open:** wait for CI and the review bots on the head commit. Reply on every review thread, and start each reply with your agent name in bold. Fixed: say what changed and the commit. Declined: say why. Deferred: name the tracking item.
8. **Push as few times as possible.** Do the review rounds locally, then push once per round.
9. **New code that gives a silent wrong result** is fixed in this pull request, or taken out. An older defect gets a tracking item.
10. **Report.** Write details to `reports/<group>.md` in the run folder, and add one line to `runs.jsonl`: group, role, model, effort, skills used, pull request, review findings, fix rounds, outcome. Return only: the pull request, the items closed, the items dropped, and the open questions.

<project rules: anything this project needs that is not above>

## Hard stops

- Never merge a pull request into `<main branch>`. Never push to it.
- Never tag, publish or release.
- Never force-push, and never delete a branch or worktree you did not create.
- Never commit the run folder or any file from it.
- Never create a new label.
- Never stop to ask. Take the plan's recommendation, build it, and write the choice under "Decisions for David".
