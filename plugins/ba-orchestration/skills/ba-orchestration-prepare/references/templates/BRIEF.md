# Brief: <group id and name>, <planner or builder>

Run folder: `<orchestration folder>/<project>/<run folder>`. Read `RULES.md` there first: "Rules for a <planner or builder>", "Helper state", "Hand-back record" and "Hard stops".
Model and effort for this helper: <model>, `<effort>`. The orchestrator sets them when it starts you.
Agent file: <`ba-planner` or `ba-builder`>.
Stage skill: <the skill of this helper's stage from `run-settings`; leave the line out when the stage is built-in>.

## 1. Objective

<One or two sentences: what this helper must produce for this group. Name the items.>

## 2. Output

- <Planner: the plan file `plans/<group>-plan.md`. Builder: the report `reports/<group>.md`. A builder that runs as a subagent pushes the branch and returns before any pull request. The orchestrator opens the pull request against `<base branch>` after the review gate.>
- <Planner only: a section "Key files" in the plan, with the 5 to 10 files a builder must read first, and a section "Units and files".>
- The hand-back record `<orchestration folder>/<project>/<run folder>/returns/<group>-<role>.json`, in the form of `<orchestration folder>/<project>/<run folder>/tools/schema/<role>-return.schema.json`. Check it with `python3 <orchestration folder>/<project>/<run folder>/tools/scripts/handback.py check <orchestration folder>/<project>/<run folder>/returns/<group>-<role>.json`.
- Return only these lines: <planner: the plan path, the verdict, the files the group changes, the open questions. Builder, first return: the branch, the head commit, `pr: none`, the items closed, the items dropped, the open questions. After the pull request is open: the pull request number, the items closed, the items dropped, the open questions.>
- <Builder: Hand back only after the local gate has ended and the push is on the remote. After the pull request is open, wait until CI on the head commit has ended. An early stop (section 5) is the one exception: write the record with `partial` set to `true` and hand back.>
- <Builder: Tests before you hand back: for each rule of the code that you add or change (a check, a condition, a calculation), write a test that fails when that rule breaks. Cover the error path and the empty case too. If one of them cannot occur, or a test cannot check it, say so in the report with the reason. At an early stop (section 5), do not write the missing tests first: name them in the report and hand back.>

## 3. Tools and sources

- The items: <how to read each one, for example the issue command with all comments>.
- The code: `<project folder>`. Use context retrieval first, then exact search.
- Notes from the worklist: <the group's notes>.
- <Builder: "Review: routine" or "Review: full", as `WORKLIST.md` says when you start. "Routine and full groups" in `RULES.md` says which lenses a routine group leaves out.>
- <Builder: the plan file `plans/<group>-plan.md`, or "build from the items".>
- <Builder: the services for the local gate: "Local services" in `RULES.md`. It gives the version that CI uses, and the command, the port and the gate setting of a matching local server. Install nothing.>
- <Builder: required reading before you build and before a local review: <the review rule files of the project, one path each, or "none">. "Project review rules and reviewer" in `RULES.md` says how to use them, and it names the hosted reviewer of the project.>
- The Expectation Fit calls, as `RULES.md` says. <Planner: `/fit-plan-assist` once before the plan, then `/fit-validate-plan mode:agent` (a run with no `fit-review` lens: neither call, and a "Second opinion" section). List each in `tools_used`, or in `tools_skipped` with the reason. Builder: the review gate is the skill `/ba-orchestration-gate`, once per head. Builder rule 5 in `RULES.md` gives each call in full. After a later commit, run the later-commit call. A builder that runs as a subagent does not open the pull request. Before its first return it runs the project's author self-check, if the project has one, and fixes what it finds. On that return it records `ce-code-review` and `fit-review` in `tools_skipped` with the reason "subagent: the orchestrator runs it", and `cubic-loop` with the reason "builder: runs after the orchestrator's findings". The orchestrator runs the two reviews on the gate model and effort of `WORKLIST.md` and sends the path of the gate report. The builder reads the findings there and in the findings files that it names, applies them, runs the builder call in its own worktree, moves `cubic-loop` to `tools_used`, and returns. A lens that "Skipped review lenses" in `DECISIONS.md` waives is not run: in every return it stays in `tools_skipped` with that reason. The orchestrator then runs the record check and opens the pull request. These are the default lenses. In a run with its own lenses, "Stage skills and review lenses" in `RULES.md` says which lens takes the place of which.>

## 4. Limits

- Scope: only the items above. <Builder: the plan is the scope.>
- Files that another group also changes: <the rows of "Files that more than one group changes" that name this group, or "none">. Anchor your edits by heading, and do not move text that is not yours.
- <Planner: change no code and open no pull request.>
- <Builder: Labels: <the labels of this run, copied from "Labels for this run" in `RULES.md`>. Add no other label.>
- Scratch files: use only your own folder `"${TMPDIR:-/tmp}/<project>-<run folder>-<group>-<role>/"`. Delete only your own scratch folder.
- The hard stops in `RULES.md`. No step that needs the owner's yes.

## 5. Stop rule

- Your cap: <the "Budget" row for this role in `WORKLIST.md`, and the turn limit of the agent file if the run uses one>.
- Stop when your work is complete, when the cap or the usage limit stops you, or when a rule in `RULES.md` says stop.
- When you stop early: write the hand-back record with `partial` set to `true`, <builder: update the triage file,> and return.
- Never ask a question. Take the recommended option and write it down. The one exception is a choice from "What cannot be undone" in `RULES.md`: do not take it, and write it in `parked_choices`, unless this brief holds the owner's answer to it. Then follow the answer, as far as the hard stops allow. A choice that the plan marks "(parked, does not block the build)", with no answer in this brief, is listed already: leave the action out, and do not write it in `parked_choices`.
