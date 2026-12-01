# Brief: <group id and name>, verifier

Run folder: `~/Projects/orchestration/<project>/<run folder>`. Read `RULES.md` there first: "Rules for a verifier", "Helper state", "Hand-back record" and "Hard stops".
Model and effort for this helper: <the middle tier>, `medium`. The orchestrator sets them when it starts you.
Agent file: `ba-run-verifier`.

## 1. Objective

Check the pull request of this group against its plan. Say for each plan unit if it is done, and list each broken hard stop.

## 2. Output

- The report `~/Projects/orchestration/<project>/<run folder>/reports/<group>-verify.md`.
- The hand-back record `~/Projects/orchestration/<project>/<run folder>/returns/<group>-verifier.json`, in the form of `~/Projects/orchestration/<project>/<run folder>/tools/schema/verifier-return.schema.json`. Check it with `python3 ~/Projects/orchestration/<project>/<run folder>/tools/scripts/handback.py check ~/Projects/orchestration/<project>/<run folder>/returns/<group>-verifier.json`.
- Return only these lines: the result, the count of units for each status, and the report path.

## 3. Tools and sources

- The plan: `~/Projects/orchestration/<project>/<run folder>/plans/<group>-plan.md`.
- The pull request: the last line of this file gives its number and head commit. Repository: `<owner and repository>`.
- The builder's report: `~/Projects/orchestration/<project>/<run folder>/reports/<group>.md`.
- The file check: `python3 ~/Projects/orchestration/<project>/<run folder>/tools/scripts/plan_coverage.py ~/Projects/orchestration/<project>/<run folder>/plans/<group>-plan.md <the diff file> --run-name <run folder>` (verifier rule 3 in `RULES.md`).

## 4. Limits

- As "Rules for a verifier" says: read only the plan, the diff and the report, and change nothing.
- The hard stops in `RULES.md`.

## 5. Stop rule

- Your cap: the "One verifier" row of the "Budget" table in `WORKLIST.md`, and the turn limit of the agent file.
- Stop when the report and the record are written, or when the cap stops you.
- When you stop early: write the record with `result` set to `unknown` and `partial` set to `true`, and return.
- Never ask a question.
