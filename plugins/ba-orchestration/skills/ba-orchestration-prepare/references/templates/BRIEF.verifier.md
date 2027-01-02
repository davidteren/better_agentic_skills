# Brief: <group id and name>, verifier

Run folder: `<orchestration folder>/<project>/<run folder>`. Do not open `RULES.md` there as a whole. Print your part of it first, and follow it: `awk '/^## /{p=/^## (Rules for a verifier|Helper state|Hand-back record|Hard stops)/} p||/Labels for this run:/' "<orchestration folder>/<project>/<run folder>/RULES.md"`. The command prints the line with the labels of the run and the sections "Rules for a verifier", "Helper state", "Hand-back record" and "Hard stops". If the command fails or prints no heading "Rules for a verifier", read those four sections and the labels line of `RULES.md` with a file read.
Model and effort for this helper: <verifier model>, `medium`. The orchestrator sets them when it starts you.
Agent file: `ba-run-verifier`.
Stage skill: <the skill of this helper's stage from `run-settings`; leave the line out when the stage is built-in>.
With a stage skill: call it to check the pull request against the plan. You still change nothing, and you still write the report and the record in the form of the verifier rules. Put the skill in `tools_used`.

## 1. Objective

Check the pull request of this group against its plan. Say for each plan unit if it is done, and list each broken hard stop.

## 2. Output

- The report `<orchestration folder>/<project>/<run folder>/reports/<group>-verify.md`.
- The hand-back record `<orchestration folder>/<project>/<run folder>/returns/<group>-verifier.json`, in the form of `<orchestration folder>/<project>/<run folder>/tools/schema/verifier-return.schema.json`. Check it with `python3 <orchestration folder>/<project>/<run folder>/tools/scripts/handback.py check <orchestration folder>/<project>/<run folder>/returns/<group>-verifier.json`.
- Return only these lines: the result, the count of units for each status, and the report path.

## 3. Tools and sources

- The plan: `<orchestration folder>/<project>/<run folder>/plans/<group>-plan.md`. Read only its "Units and files" table and the section of each unit (verifier rule 1; the whole plan in the cases that rule names).
- The pull request: the last line of this file gives its number and head commit. A group with more than one pull request has one such line for each: see the first paragraph of "Rules for a verifier" in `RULES.md`. Repository: `<owner and repository>`.
- The builder's report: `<orchestration folder>/<project>/<run folder>/reports/<group>.md`. Do not read it as a whole. Search it only for a file outside the plan (verifier rule 5) and, if a plan copy is named below, for the path of that copy (verifier rule 3).
- The file check: `python3 <orchestration folder>/<project>/<run folder>/tools/scripts/plan_coverage.py <orchestration folder>/<project>/<run folder>/plans/<group>-plan.md <the diff file> --run-name <run folder>` (verifier rule 3 in `RULES.md`).
- Plan copy in the repository: `none`. If this names a path, save the text of that file at the head commit, add `--plan-copy <that path>` to the file check, add `--plan-copy-text <the text file>` too when the read gave that file, and write `plan_copy` in your record (verifier rule 3 in `RULES.md`).

## 4. Limits

- As "Rules for a verifier" says: read only what verifier rule 1 lists, and change nothing.
- The hard stops in `RULES.md`.

## 5. Stop rule

- Your cap: the "One verifier" row of the "Budget" table in `WORKLIST.md`, and the turn limit of the agent file.
- Stop when the report and the record are written, or when the cap stops you.
- When you stop early: write the record with `result` set to `unknown` and `partial` set to `true`, and return.
- Never ask a question.
