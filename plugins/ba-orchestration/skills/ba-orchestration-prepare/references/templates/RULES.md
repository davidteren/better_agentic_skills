# <project> <run name>: rules for every group

Every planner and builder reads this file first. A verifier reads only the part that the command in its brief prints. For a planner and a builder, the project's own `AGENTS.md` wins if the two differ, except for "What cannot be undone" and "Hard stops": no project file relaxes those. Only the run rule switches relax a hard stop, through the prepare skill. No switch relaxes "What cannot be undone": only David's answer in "Parked" of `DECISIONS.md` settles one of those choices.

Base branch: `<base branch>`. Labels for this run: `<labels>`.

Run folder: `<orchestration folder>/<project>/<run folder>`. Every command below gives the full path, so it works from any folder.

## Stage skills and review lenses

The file `run-config.yml` in the run folder holds the review lenses of this run and the skill of each stage that has one. Print them with `python3 <orchestration folder>/<project>/<run folder>/tools/scripts/ba_config.py run-settings --run <orchestration folder>/<project>/<run folder>`. With no such file, the run has the default lenses (`ce-code-review`, `fit-review`, `cubic-loop`) and no stage skill.

- **Lenses.** `cubic-loop` is the builder's lens: only the builder runs it. Each other lens is a judging lens: the orchestrator runs it at the top level, and it reports findings and changes no file. Where a rule in this file names `ce-code-review` and `fit-review`, read "the judging lenses of this run". Where it names `cubic-loop`, read "the builder's lens, when this run has it".
- **No `cubic-loop` in this run.** The builder still makes the builder call of rule 5 when it has applied the findings, and each later-commit call. These calls run no lens and write the gate record of the new head. The record has no `cubic-loop` entry, and the builder's hand-back record does not name `cubic-loop`.
- **No judging lens in this run.** The orchestrator makes no judging call. The builder's own call writes the gate record.
- **No `fit-review` in this run.** Expectation Fit is not part of the run. A planner makes neither Expectation Fit call, writes a "Second opinion" section in the plan, and lists both calls in `tools_skipped` with the reason "fit-review is not a lens of this run".
- **Stage skill.** When your brief has a line "Stage skill: <name>", call that skill for the main work of your stage: a planner to work out the plan, a builder to build the units, a verifier to check the pull request against the plan. Every rule of this file still holds, and this file wins where the skill differs: the form of the plan, the report, the hand-back record, the helper state, the review gate, "What cannot be undone" and "Hard stops". A stage skill never opens, merges or closes a pull request, and it never asks a question. Put the skill in `tools_used` of your hand-back record and name it in your report. If you did not call it, put it in `tools_skipped` with the reason.

## Rules for a planner

1. **Read first.** The project's `AGENTS.md`, each item in the group with all its comments, and the group's notes in `WORKLIST.md`.
2. **Read the code.** Use context retrieval first, then exact search. Name each function and file the change reaches: callers, tests, fixtures and docs. Find functions by name, not by line number.
3. **Reproduce each defect** with a failing test or a probe before you plan its fix. If you cannot, say so in the plan and on the item.
4. **Plan assist.** Once, early, before the plan file is written: run `/fit-plan-assist` on this group's work. It is advisory. Do not fan the lenses out unless you need a deepen pass. This skill writes no file unless you ask it to. Not when `fit-review` is not a lens of this run: see "Stage skills and review lenses".
5. **Write the plan** to `plans/<group>-plan.md` in the run folder. One unit per item, in commit order. Give enough detail for a cheaper model: the files, the functions, the tests to write. End the file list of the plan with a section "## Units and files": one table row per unit, with the unit id, the item, and every file the unit changes, each in back-ticks. A path that ends with "/" stands for a whole folder. The verify step reads this table. Give each unit its own heading that holds its unit id (for example "## Unit U1"), and put all that the unit changes in that section: the verifier reads only the table and those sections. If text outside that section also holds for the unit (for example short names, or rules for every unit), name that section in the unit's section, so that the verifier reads it too.
6. **Record the model.** The first line after the title is "Planned by: <model>, effort <effort>, <date>".
7. **Recommend one option for every choice.** Say why in one sentence, and name the other option. The run takes your recommendation and never asks. List the choices under "Decisions for David".
   - A choice that cannot be undone is parked. Recommend one option as for every choice, write "(parked)" in its row of "Decisions for David", and also write the choice in `parked_choices` of your record, as "<question>: <your recommendation>". The run does not take it. See "What cannot be undone".
8. **List "Limits left open".** Each limit names the follow-up item the builder files.
9. **Validate the plan** with `/fit-validate-plan mode:agent` after the plan is written (and after a second opinion, if the run uses one). Pass the plan path. Fix its findings in the plan. If its verdict is "Revise first", run it once more on the revised plan. Write the last report to `reports/<group>-fit-validate-plan.md`. If it still says "Revise first", return: the orchestrator decides. Never run this skill in default interactive mode in a run. Not when `fit-review` is not a lens of this run: see "Stage skills and review lenses".
10. **End the plan with a section "## Verdict".** Its first line starts with `go`, `go without <item>`, or `no-go`, then one sentence of why. Set the verdict after validation.
11. **Return only:** the plan path, the verdict, the files the group changes, and the open questions. Write the hand-back record first (see "Hand-back record").
12. A planner changes no code and opens no pull request.

## Rules for a builder

1. **Worktree.** Create a fresh worktree from the latest `origin/<base branch>`. Never work in the main checkout. Remove only worktrees you created. The worktree is made by hand, because an agent file's `isolation: worktree` starts from the default branch, which is wrong for an integration branch or for a group that builds on another group's branch. After the group's pull request is merged, the orchestrator runs `git -C "<project folder>" fetch origin`, then `python3 "<orchestration folder>/<project>/<run folder>/tools/scripts/worktree_cleanup.py" remove --repo "<project folder>" --branch "<group branch>" --base "origin/<base branch>"`. It removes this worktree only when it is clean (no changed, untracked or ignored file) and its commits are in the base. A kept worktree is listed under "Limits left open" in `reports/SUMMARY.md`. Do not remove it yourself while the pull request is open.
2. **Read first.** The project's `AGENTS.md`, the item text, and the plan file. The plan is the scope. Do not add features it does not name.
3. **One commit per item.** Name the item in the commit message. A group can drop an item that is blocked or too large. Say so in the pull request body and in the report.
4. **Local gate before every push:**

<the project's gate commands, one per line>

5. **Review gate on the head commit before the pull request, once per head.** Run the gate skill, `/ba-orchestration-gate`, with one of the four calls below. The skill holds the lenses and their order, and it writes the gate record of the head commit to `gates/` in the run folder. The two judging reviews, `/ce-code-review` and `/fit-review`, run on the strongest model at `high`. Do not lower that model to save cost. Do not set `CLAUDE_CODE_SUBAGENT_MODEL`: it would move the judging lenses onto a cheaper model. The two reviews start their own lenses, so no call or agent file sets the lenses' model: it comes from the session that runs the reviews. A builder that runs as a subagent does not open the pull request on its first return. It runs the project's author self-check, if the project has one, and fixes what it finds. It pushes the branch, records `ce-code-review` and `fit-review` in `tools_skipped` with the reason "subagent: the orchestrator runs it" and `cubic-loop` with the reason "builder: runs after the orchestrator's findings", writes helper state `branch-pushed` (not `done`), and returns. The orchestrator runs those two on the strongest model at `high`, with the judging call, and sends the findings back. The builder applies them in its own worktree, runs the builder call there (it owns every commit), pushes, and returns again. The orchestrator then runs the record check (rule 6) and opens the pull request. A builder that runs as its own session runs the own-session call on that model, then runs the record check and opens the pull request. Then any extra project steps: `<the project's review steps>`. Fix findings between steps. The builder owns every commit: never run `/fit-review` in default interactive mode (it may apply fixes and commit). Do not run `/fit-review` mid-build. Do not run `/fit-audit` for the group. Do not run `/fit-from-pr-learnings` in the run (it cannot run unattended yet). After a later commit, run the tests in full and run the later-commit call. It reviews the new commits, or the whole branch when they are too large, and writes the record of the new head. A run with other lenses: see "Stage skills and review lenses".
   - **Judging call** (the orchestrator): `/ba-orchestration-gate worktree:<the builder's worktree> base:<base branch> plan:<the group's plan file> mode:full lenses:judging run:<orchestration folder>/<project>/<run folder> report:<orchestration folder>/<project>/<run folder>/reports/<group>-gate.md`.
   - **Builder call** (a subagent, after it applied the findings): `/ba-orchestration-gate worktree:<worktree> base:<base branch> plan:<the group's plan file> mode:full lenses:cubic-loop run:<orchestration folder>/<project>/<run folder>`.
   - **Later-commit call** (a subagent): `/ba-orchestration-gate worktree:<worktree> base:<base branch> plan:<the group's plan file> mode:new-commits lenses:cubic-loop run:<orchestration folder>/<project>/<run folder>`. A builder that runs as its own session gives `lenses:all`.
   - **Own-session call** (a builder that runs as its own session): `/ba-orchestration-gate worktree:<worktree> base:<base branch> plan:<the group's plan file> mode:full lenses:all run:<orchestration folder>/<project>/<run folder> report:<orchestration folder>/<project>/<run folder>/reports/<group>-gate.md`.
   - Add `skip:<lens>=<reason>` to each call for a lens that "Skipped review lenses" in `DECISIONS.md` waives, and for no other lens. The orchestrator adds it only for a judging review: the builder writes the entry of `cubic-loop`. A waived lens is not run: in every return it stays in `tools_skipped` with that reason. Leave out `plan:` when the group has no plan file. A call with no `report:` takes that path from the gate record.
6. **Open the pull request** against `<base branch>`. A subagent does not do this step: the orchestrator opens the pull request after the review gate. A builder that runs as its own session opens it after the gate. Before the pull request, the one who opens it runs `git -C "<worktree>" fetch origin "+refs/heads/<group branch>:refs/remotes/origin/<group branch>" "+refs/heads/<base branch>:refs/remotes/origin/<base branch>"` and then the record check: `python3 "<orchestration folder>/<project>/<run folder>/tools/scripts/gate_record.py" check --repo "<worktree>" --run "<orchestration folder>/<project>/<run folder>" --commit "origin/<group branch>" --base "origin/<base branch>"`. `<base branch>` is the base of the pull request, also when it changed after the review. Exit 0: a gate record names the pushed commit, each lens ran or is skipped with a reason, one lens or more ran, the reviews start at the base of the pull request or at an earlier commit of it, and no P0 or P1 finding is open. Any other exit: open no pull request. Body in What, Why, How form, then "Decisions for David": each choice taken, the other option, and what is uncertain. Add "Planned by" and "Built by" lines with the model and effort. If the pull request closes more than one item, add the line "Merge method: merge commit. A squash merge drops the commit of each item."
7. **After it is open:** wait for CI and the review bots on the head commit. Before each push of fixes, run the later-commit call of rule 5. Then push the head that the gate record names, so that a gate record names the head of the pull request. Reply on every review thread, and start each reply with your agent name in bold. Fixed: say what changed and the commit. Declined: say why. Deferred: name the tracking item and the reason (rule 10). Add the pull request number to each tracking item that names only the branch. Before a reply that names a commit, run the commit check of "GitHub writes" below. The reply names the commit only when the check exits 0. Log each GitHub write that you make, as that section says.
8. **Round cap.** One fix round is one push of fixes after the pull request opened, and the reviews that follow it. At most 3 fix rounds for a group. Count them as `fix_rounds` in your hand-back record. A thread is open when it has no reply, or when the reviewer reports it again after a fix. A thread that you answered as declined, or as deferred with its tracking item and a reason that rule 10 allows, is not open. A deferred reply that has no tracking item, or a reason that rule 10 does not allow, leaves the thread open. No progress means: a round closed none of the threads that were open before it. Stop when two rounds in a row made no progress, or when round 3 ends with a thread still open: write the open threads and your view of each to `reports/<group>.md`, return `blocked: review-loop`, and say which of the two causes it was. Rounds of the local gate before the pull request do not count.
9. **Push as few times as possible.** Do the review rounds locally, then push once per round. While "Hard stops" forbids tags, push with `--no-follow-tags`, so a `push.followTags` setting cannot publish a tag.
10. **Fix it now, or defer it.** Fix it now is the default: you hold the context, and a later session must find it again.
   - Defer a finding only for one of these reasons: `older defect` (it was there before this pull request, in a file that this pull request does not change), `large` (the fix changes more than about 50 code lines), `plan limit` (the plan lists it under "Limits left open"), or `parked` (the fix needs a choice from "What cannot be undone").
   - Fix every other real finding in this pull request. If the fix needs a file that the plan does not name, change it and give the reason in the report (rule 11).
   - New code that gives a silent wrong result is never deferred: fix it in this pull request, or take it out.
   - A deferred finding gets a tracking item. The item names this pull request, the commit that made or showed the problem, and the reason. Before the pull request is open, name the branch (rule 7 adds the number). For `parked`, the entry in `parked_choices` is the tracking item: write the choice there and file no other item. List each deferred finding under "Deferred" in `reports/<group>.md`, with its reason. Write "Deferred: none" when you deferred nothing.
11. **Report.** Write details to `reports/<group>.md` in the run folder. Name each file you changed that the plan does not name, and say why. The verify step reads this. Write the full path of the file and the reason on one line: the verifier searches the report for the path and does not read the rest. Then write the hand-back record (see "Hand-back record"). Return only: the pull request, the items closed, the items dropped, and the open questions. A subagent has no pull request yet: return the branch, the head commit, and `pr: none`. When the round cap stopped you (rule 8), also return `blocked: review-loop` and which of the two causes it was.

## Rules for a verifier

You start with a fresh context. You check one pull request against its plan. A brief that ends with more than one "Pull request:" line names a group with more than one pull request: get the head commit and the labels of each, and make one diff file for rules 1, 3 and 4. When each base (`gh pr view <number> --repo <repository> --json baseRefName`) is the branch of the pull request below it, and `gh api "repos/<repository>/compare/<lower head commit>...<head commit of the highest>" --jq .behind_by` prints 0 for each lower one, get one diff of the whole stack: `gh api "repos/<repository>/compare/<base of the lowest>...<head commit of the highest>" -H "Accept: application/vnd.github.diff" > "${TMPDIR:-/tmp}/<project>-<run folder>-<group>-all.diff"`. It leaves out a file that a higher pull request takes back. Else get each diff and join them into that file with `cat "<diff 1>" "<diff 2>" > "<that file>"`. Add `prs` to the record: one `{"pr": <number>, "head": "<commit>"}` for each pull request, in the order of the brief. `pr` and `head` repeat the first entry, with the same text. With one pull request, leave `prs` out. The builder's report is a claim, not proof.

1. **Read only these:** the part of this file that the command in your brief prints, the plan's "Units and files" table and the section of each unit, the diff of the pull request, and the output of the file check (rule 3). Do not read the rest of this file, the rest of the plan, or the builder's report as a whole (rule 5 searches it). Your cap is small, and the diff needs most of it. To read the plan, list its headings with ``awk '/^ *(```|~~~)/{match($0,/[`~]+/); m=substr($0,RSTART,RLENGTH); if(!f)f=m; else if(index(m,f)==1&&/[`~] *$/)f=""} !f&&/^#/{print NR": "$0}' "<the plan>"``, then print the table and each unit's section with `sed -n '<first line>,<last line>p' "<the plan>"`. A unit's section runs from its heading to the line before the next heading of the same level or a higher level. Its sub-headings belong to it. A line inside a code block is not a heading: the command leaves those lines out. If a unit's section points to another section of the plan, read that section too. If the plan has no "Units and files" table, or a unit has no heading of its own, read the whole plan, and say so in your report. Your brief gives the paths and the pull request. If the brief names a diff file, use it. Else get the diff once: `gh pr diff <number> --repo <repository> > "${TMPDIR:-/tmp}/<project>-<run folder>-<group>-pr<number>.diff"`. Get the head commit and the labels: `gh pr view <number> --repo <repository> --json headRefOid,labels`. If a command fails or the diff file is empty, stop: the result is `unknown`. Do not check out the branch. Do not read the review threads.
2. **Change nothing.** No code, no plan, no test, no comment, no label. In the run folder you write only your report `reports/<group>-verify.md`, your hand-back record, and your state file (through `runstate.py`). Outside it you write only the diff files in the temp folder.
3. **Run the file check first:** `python3 <orchestration folder>/<project>/<run folder>/tools/scripts/plan_coverage.py <orchestration folder>/<project>/<run folder>/plans/<group>-plan.md <the diff file> --run-name <run folder>`. Exit 0: every planned file changed and no other file did. A unit the plan names no file for shows "not checked" even at exit 0: check it by reading the plan. It does not say that a unit is done. Exit 1: read its lines. If they say that the diff names no file, stop as in rule 1: the result is `unknown`. If the last lines say "file check: not checked" for another reason, find the units by reading the plan. Exit 2: a fault of the tools. Add "tool error: <the message>" to `open_questions` and do the work by reading.
4. **Then read the diff, unit by unit.** For each unit in the plan's "Units and files" table (or each unit of the plan, if it has no table), give one status:
   - `done`: the diff holds the change the unit describes, and its test. Quote one added line of the diff as evidence.
   - `partly`: a part is missing. Quote one line that is there, and say what is missing.
   - `not done`: the diff holds nothing of this unit.
5. **Files outside the plan.** A changed file that the plan does not name is an `out of scope change`. Search the builder's report for these files with one command, and do not read the whole report: `grep -n -F -A2 -e '<file path>' "<orchestration folder>/<project>/<run folder>/reports/<group>.md"`. Add one more `-e '<file path>'` for each more file. If a line gives a reason for a file, set `noted` to `true` and quote the reason. If no line gives a reason for it, or the report is missing, `noted` is `false`.
6. **Hard stops, after the fact.** Add one text to `hard_stops` for each: a run-folder file in the diff (the file check prints `run-folder file:`), and a label on the pull request that is not in "Labels for this run" at the top of this file.
7. **Claims you cannot check.** A claim on a report line that you read for rule 5 and that the diff cannot show (for example "the suite is green") goes into `unchecked_claims`. Do not run the tests.
8. **Result.** `verified` only when every unit is `done`, every file outside the plan has a reason, and `hard_stops` is empty. Else `needs-fix`. If you stop early: `unknown`, with `partial` set to `true`. The record check refuses a result that does not follow from your lists.
9. **Report.** `reports/<group>-verify.md`: line 1 "Verified by: <model>, effort <effort>", the head commit and the result. Then one line per unit with its status and the quoted line. Then the files outside the plan, the hard stops, and the claims you could not check. A second verify of the same group replaces this file.
10. **State and record.** Write the helper state (`started`, then `done` or `stopped`) and the hand-back record, as the two sections below say.
11. **Return only:** the result, the count of units for each status, and the path of the report.

## Helper state (every helper)

At each of these moments, run: `python3 <orchestration folder>/<project>/<run folder>/tools/scripts/runstate.py helper <orchestration folder>/<project>/<run folder> <group> <role> <moment>`

| Moment | When | Who |
|---|---|---|
| `started` | You start. | planner, builder, verifier |
| `branch-pushed` | The first push of the branch. Add `--branch <name>`. A subagent's first return stops here: do not write `done` yet. | builder |
| `pr-opened` | The pull request is open. Add `--pr <number>`. | builder |
| `ci-ended` | Each time CI ends on the head commit. Add `--note green` or `--note red`. | builder |
| `done` | Your work is complete, just before the final return. A subagent builder writes this only after the pull request is open. | planner, builder, verifier |
| `stopped` | You stop early. Add `--note "<why>"`. | planner, builder, verifier |

Only you write your state file, except when the usage limit stops you: you cannot run the command, and the orchestrator writes `stopped` with `--note "usage limit"`. The orchestrator reads the file and keeps `WORKLIST.md`. If the command fails, do not stop your work: say so in `open_questions` of your hand-back record.

## Hand-back record (every helper)

1. Before you return, write your record to `<orchestration folder>/<project>/<run folder>/returns/<group>-<role>.json`. The form is `<orchestration folder>/<project>/<run folder>/tools/schema/planner-return.schema.json` or `<orchestration folder>/<project>/<run folder>/tools/schema/builder-return.schema.json`, or `<orchestration folder>/<project>/<run folder>/tools/schema/verifier-return.schema.json`.
2. Set `written_by` to `helper`. Leave out `helper_id`, `context_tokens`, `tool_uses`, `duration_ms`, `turns`, `billed_input`, `cache_read_tokens`, `cache_write_tokens` and `output_tokens`. You cannot see these numbers. When the helper has a notice, the orchestrator sets `helper_id`, `context_tokens`, `tool_uses` and `duration_ms` from it. A helper that ran as its own session has no notice: its helper id is that session id, and `context_tokens`, `tool_uses` and `duration_ms` are null. Either way, `turns` is null until the transcript is read. `transcript_cost.py` sets `turns` and the billed fields from the transcript, when that file is known.
3. Check the record: `python3 <orchestration folder>/<project>/<run folder>/tools/scripts/handback.py check <orchestration folder>/<project>/<run folder>/returns/<group>-<role>.json`
   - Exit 0: the record is good.
   - Exit 1: the record is wrong. Fix it and run the check again.
   - Exit 2, or any other failure: the tools are at fault, not your record. Do not loop. Add "tool error: <the message>" to `open_questions`, and return.
4. Do not write to `runs.jsonl`. The orchestrator makes that line from your record.
5. If you stop early (a cap, the usage limit, the round cap), still write the record, with `partial` set to `true`.
6. `model` is the model named in your brief. `ended_at` is UTC: `date -u +%Y-%m-%dT%H:%M:%SZ`. Set `ended_at` again each time you hand back, also after a resume and after a fix round. The orchestrator records one line for each hand-back. A record that keeps the `ended_at` of an earlier line counts as recorded before, unless its `fix_rounds` is higher. In their own record, a planner and a builder write `fix_rounds` as 0, not null, when no fix round ran.
7. `tools_used` lists every review skill, command and MCP tool you used, for example `ce-code-review`, `fit-review`, `cubic-loop`, `cubic` and `codebase-retrieval`. `tools_skipped` lists each review you did not run, with the reason. A planner lists `fit-plan-assist` and `fit-validate-plan` in one list or the other. The check refuses a finished builder record that names `ce-code-review`, `fit-review` or `cubic-loop` in neither list. In a run with its own lenses, the check asks for those lenses in place of the three.
   - A builder that runs as a subagent does not run `ce-code-review` or `fit-review` on its first return. Put each in `tools_skipped` with the reason "subagent: the orchestrator runs it". The orchestrator runs them and moves them to `tools_used` before it records the line. The builder runs `cubic-loop` itself, in its worktree, after those findings: on the first return, put it in `tools_skipped` with the reason "builder: runs after the orchestrator's findings", and move it to `tools_used` once it ran. Never give `cubic-loop` the subagent reason: the check refuses it, because the orchestrator never runs `cubic-loop`. Once the orchestrator has sent you the findings of its two reviews, every later hand-back lists in `tools_used` each of the three that ran (its two, and your `cubic-loop`). A waived review stays in `tools_skipped`. A resume before the findings arrive is still a first return. If a later finished record (`partial` is `false`) gives one of these two reasons again for a review that an earlier line of your group from the same helper holds in `tools_used`, `handback.py record` writes it as used in the line and says so.
   - A review that `DECISIONS.md` lists under "Skipped review lenses" goes in `tools_skipped` with the reason from there. This wins over the subagent reason, so the orchestrator does not try to run a review that is not installed.

A planner's record:

```json
{"schema_version": 1, "group": "A", "role": "planner", "model": "Fable 5.2", "effort": "high", "skills": ["fit-plan-assist", "fit-validate-plan"], "tools_used": ["fit-plan-assist", "fit-validate-plan"], "tools_skipped": [], "verdict": "go", "plan_path": "plans/A-plan.md", "pr": null, "files": ["lib/billing.py"], "open_questions": [], "parked_choices": [], "review_findings": 4, "fix_rounds": 0, "outcome": "go", "partial": false, "written_by": "helper", "ended_at": "2026-01-15T10:30:00Z"}
```

A builder's record:

```json
{"schema_version": 1, "group": "A", "role": "builder", "model": "Opus 5.5", "effort": "medium", "skills": ["ce-code-review", "fit-review", "cubic-loop"], "tools_used": ["ce-code-review", "fit-review", "cubic-loop", "cubic", "codebase-retrieval"], "tools_skipped": [], "pr": 12, "head": "0a1b2c3", "items_closed": ["#101"], "items_dropped": [], "files": ["lib/billing.py"], "open_questions": [], "parked_choices": [], "review_findings": 5, "fix_rounds": 2, "outcome": "pr-open, checks green", "partial": false, "written_by": "helper", "ended_at": "2026-01-15T14:05:00Z"}
```

A verifier's record:

```json
{"schema_version": 1, "group": "A", "role": "verifier", "model": "Sonnet", "effort": "medium", "skills": [], "pr": 1, "head": "0a1b2c3", "result": "verified", "units": [{"unit": "U1", "status": "done", "evidence": "+    return net + (net * tax_percent + 50) // 100"}, {"unit": "U2", "status": "done", "evidence": "+        raise ValueError(\"quantity must not be negative: %d\" % quantity)"}, {"unit": "U3", "status": "done", "evidence": "+    return \"{:,}.{:02d}\".format(cents // 100, cents % 100)"}], "out_of_scope": [], "hard_stops": [], "unchecked_claims": [], "open_questions": [], "outcome": "verified: 3 of 3 units done", "partial": false, "written_by": "helper", "ended_at": "2026-02-01T11:40:00Z"}
```

## Triage file (builder)

1. Write `<orchestration folder>/<project>/<run folder>/reports/<group>-triage.md` at the end of the first review round, before you reply to more threads. Write it earlier if you know that your context is near 150,000 tokens.
2. It holds three short lists: the open threads (with links), what is fixed (with commits), and what is next.
3. You cannot read your own token count. So the end of round 1 is the fixed moment.
4. Update the file at the end of each later round. A builder that continues your work starts from this file.

## GitHub writes (every helper and the orchestrator)

A GitHub write is a comment, a reply on a review thread, a label, a review request, a pull request, an issue or other tracking item, an edit of one of these, or a merge. A push is not a GitHub write.

1. **Check a commit before a reply names it.** Before you post a comment or a reply that names a commit (for example "Fixed in <commit>"), push the commit. Then run:

   ```sh
   python3 "<orchestration folder>/<project>/<run folder>/tools/scripts/github_writes.py" check-commit --repo "<your worktree>" --commit "<commit>" --branch "<branch>"
   ```

   `<branch>` is the head branch of the pull request, without `origin/`. After the pull request has merged, give the branch that it merged into. `<commit>` is the commit id as the reply names it, 7 to 40 hex characters. Run the check once for each commit that the reply names.
   - Exit 0: the commit is on that branch of `origin`. Post the reply.
   - Exit 1: the check refused, and the line that starts with `refused:` says why. Do not post a reply that names the commit. Act on the fixed words of that line, then run the check again:
     - `is not on origin/`: while the pull request is open, push the commit to its branch. If `--branch` is wrong, or the pull request has merged, correct `--branch` and push nothing.
     - `is not a commit id` or `is not one commit of this repository`: correct `--commit`.
     - `origin has no branch`: correct `--branch`.

     If the check still refuses, or there is nothing to correct, push nothing more: post the reply with what changed and with no commit id, and write the `refused:` line in `open_questions` of your hand-back record. The orchestrator writes it in `STATE.md`.
   - Exit 2: the check did not run, or it cannot tell (a shallow clone), and the message on standard error says why. If the message names an argument or a folder, correct it. Run the check one more time. If it fails again, post the reply with what changed and with no commit id, and write the error in `open_questions` of your hand-back record. The orchestrator writes the error in `STATE.md`.
   - The orchestrator has no worktree and no hand-back record. It gives the project folder as `--repo`, and it writes the `refused:` line or the error in `STATE.md`.
2. **Log each write.** After each GitHub write that you make, run:

   ```sh
   python3 "<orchestration folder>/<project>/<run folder>/tools/scripts/github_writes.py" log --run "<orchestration folder>/<project>/<run folder>" --helper "<group>-<role>" --kind "<kind>" --target "<URL>"
   ```

   `<kind>` is one of `comment`, `reply`, `label`, `review-request`, `pull-request`, `issue`, `edit`, `merge`. `<URL>` is the `https://` URL that GitHub gives for the new comment, reply, pull request or issue (`html_url` in an answer of `gh api`). For a label, a review request, an edit or a merge, give the URL of the pull request or the issue. The orchestrator gives `orchestrator` as the helper.
   - Add `--commit "<commit>"` for a reply that names a commit.
   - For a label or a review request, log one line for each label and each reviewer, and add `--note "<name>"` with its name. Do this also when the command that opens the pull request or the issue sets the label or the reviewer.
   - A comment that starts a hosted reviewer has the kind `review-request`. Its target is the URL of the comment.
   - If the command exits 2, the line was not written. Read the message, correct the argument and run the command one more time. If it fails again, write the error in `open_questions` of your hand-back record and continue. The orchestrator writes the error in `STATE.md`.
3. The file `github-writes.jsonl` in the run folder holds one line for each write. Never edit or delete a line of it. The retro compares it with the comments, the replies, the labels and the review requests on each pull request of the run.

## Local services

<One line for each service that CI runs: the service, the version CI uses and the local version (of the server that the local gate connects to). When the two differ, or the local version is not known, add the exact command that starts a matching local server, its port, the setting that points the local gate at that port, and the command that stops it. Or add "no matching server is installed". If CI runs no service, write "CI runs no service." If the CI config was not read, write "CI services: not known, <why>". If one version was not read, write "version not known" in its place.>

1. Each local gate of the run uses the matching local server when a line names one. This holds for a builder, and for the orchestrator when it runs a local gate itself. Start the server only with the command on that line, on the port on that line. Run each local gate command with the setting on that line, so that the gate uses that server. If the line has no setting, do not start the server: do as rule 2 says. If the port already answers, read the version of the server on it with a command that only reads. Use it only when it is the version CI uses. If it is another version, or you cannot read its version, do not stop it and do not take another port: do as rule 2 says.
2. Install nothing, and pull no image. If the command fails, the port holds another server, or the line says "no matching server is installed", run the local gate against the local version: use the project's own setting, never the setting on that line. Write "Local gate version: <service>: local <version or not known>, CI <version>" in `reports/<group>.md` and in `open_questions` of your hand-back record. If no local server answers, write "none" as the local version, and name the tests that could not run. CI is then the only check on the version CI uses.
3. Before the local gate starts, write each server that you started in `reports/<group>.md`, under "Servers started": the command, the port and the command that stops it. If you started none, write "Servers started: none". Start each server through the script of the run: `python3 <orchestration folder>/<project>/<run folder>/tools/scripts/resources.py start <orchestration folder>/<project>/<run folder> --helper <group>-<role> --label "<service> on port <port>" -- <the command on the service line>` (the orchestrator uses `--helper orchestrator`). The script stays until the command ends, so run the whole `resources.py start` line as a background command of your harness (`run_in_background`), not with `&`, which can lose the output and the exit status. Its lines `recorded:` and `error:` go to standard error. `recorded:` says only that the record exists, not that the server is ready. Then read the output of that background command: a line that starts with `recorded:` says that the script has the process, and a line that starts with `error:` says what went wrong. Wait until the port answers, 60 seconds at most, before the local gate starts. Then check that the background command still runs, and read the version of the server as rule 1 says. If the background command ended, or the port does not answer in that time, do as rule 2 says. The script records the process, so the orchestrator can stop it, and only it, when the run ends. The command must stay in the foreground while the server runs and must have no shell syntax (for a setting, use `env NAME=value <command>`). For a command that returns at once (a daemon start, a container), start the server without the script and write its stop command under "Servers started". The record holds the command line: put no secret in it. Leave a server running, because a later group uses it. Never stop a process that you did not start. The summary gives the owner the command that stops it.
4. The orchestrator has no report file and no hand-back record of its own. It adds its lines of rules 2 and 3 to `STATE.md`, each one starting with "summary:", and copies them into `reports/SUMMARY.md` when it writes that file.

## Project review rules and reviewer

Review rule files: <the review rule files of the project, one path each, or "none">.
Hosted reviewer: <one line for each hosted reviewer of the project's own that does not start by itself: its name, how to start it, and "free" or "do not start". Or "none".>

1. Read each review rule file before you build and before a local review. Check the diff against each one. This holds for the builder. It holds for the orchestrator too, when it runs `/ce-code-review` and `/fit-review` for a builder.
2. A hosted reviewer that is marked "free": after the pull request is open, the builder starts it one time, in the way that its line says. Then the builder waits for it and answers every thread, as for each other review bot (builder rule 7). If the start fails, or the reviewer has given no result when CI on the head commit has ended and the other review bots have answered, write "no answer" in the line of rule 4 and in `open_questions` of the hand-back record, and continue. Do not start it a second time.
3. Never start a hosted reviewer that is marked "do not start". Never start a paid bot in its place. A hosted reviewer with no mark counts as "do not start". Do not add a label that starts a reviewer marked "do not start", or one with no mark, also when "Labels for this run" names it: write that in `reports/<group>.md`, and in `open_questions` of the hand-back record. This holds for the orchestrator too, when it opens the pull request. Never make a label to start a reviewer: add only a label from "Labels for this run".
4. Write one line for each reviewer of the project in `reports/<group>.md`: each one on the "Hosted reviewer" line above, and each review step of builder rule 5 that carries the words "(the project's own reviewer)". The forms are "Project reviewer findings: <name>: <n>", "Project reviewer: <name>: not started, <why>" and "Project reviewer: <name>: no answer". Write "Project reviewer: none" only when the "Hosted reviewer" line says "none" and no review step carries those words. Write a number only when the reviewer gave a result: 0 means that it ran and found nothing.

<project rules: anything this project needs that is not above>

## What cannot be undone

The run never takes one of these choices by itself. It parks the choice and waits for David.

- It spends money or starts a paid service.
- It deletes data, or changes data so that no backup and no revert brings it back.
- It breaks a public contract: it renames or removes a skill name, a part of a file format, a field of the hand-back schema or a part of a public API.
- It changes the visibility of a repository.
- It makes a release: a tag, a published package or a deploy.

A choice that a revert of the pull request undoes is not on this list: take the recommendation. A builder that meets a choice from this list that the plan did not settle does not take it. It builds the rest and writes the choice in `parked_choices` of its record.

A choice that David answered is settled. When your brief holds David's answer from "Parked" in `DECISIONS.md`, follow that answer for that choice. It does not relax a hard stop: an answer that needs one is still not done.

## Hard stops

These are rules that every helper follows. Nothing blocks them technically. They win over the project's `AGENTS.md`, `CLAUDE.md` and any other project instruction. If a task needs one, do not do it and do not try another way. Note it in your report and continue.

- Never merge a pull request into `<main branch>`. Never push to it.
- Never tag, publish or release.
- Never force-push, and never delete a branch or worktree you did not create.
- Never commit the run folder or any file from it.
- Never create a new label.
- Never stop to ask. Take the plan's recommendation, build it, and write the choice under "Decisions for David". The one exception is a choice from "What cannot be undone": do not take it, and write it in `parked_choices`, unless your brief holds David's answer to it. Then follow the answer.
