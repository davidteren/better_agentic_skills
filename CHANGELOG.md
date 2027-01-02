# Changelog

Changes to the `ba-orchestration` plugin, newest first. The version is the one in `plugins/ba-orchestration/.claude-plugin/plugin.json`.

## 1.5.1 (2 Jan 2027)

- `runs_cost.py` counts a resumed helper one time in the run total, the three largest helpers and the cost per item, with the numbers of its last line.
- The gate records when each review starts and ends (`gate_record.py write --time`), and `gate_cost.py` counts a review with no new Skill call from these times. A record with no times is read as before.
- The orchestrator adds each change that a review asked for to the plan before the verifier starts, in a dated section that wins over the older text. The verifier reads it.
- A builder's claim that the diff does not show names the file in the run folder that proves it.
- The `WORKLIST.md` template gives its status example with letters (`pr-open #N #M`), so the leak check of `learn.py` does not read it as a pull request.

## 1.5.0 (1 Jan 2027)

- Prepare rates each item for readiness before it groups the work (issue #23). Each item gets a mark on six points and a verdict: `ready`, `ready with defaults` or `not ready`. A default goes to `DECISIONS.md` and to the notes of its group, and the note names the row, which wins when the owner changes it. A `not ready` item stays out of the run, with its missing facts in the new section "Readiness of each item" of `WORKLIST.md`. Before prepare ends, `readiness.py check` refuses a table whose verdict does not follow from its marks, a `not ready` item in a group, two items with no comma between them, a row that does not hold exactly one item, and a default with no row in `DECISIONS.md`. A run folder that is prepared already has no such section, and nothing reads it there.
- The run snapshot and the readiness check read `\|` in a table cell as text, not as the end of the cell.
- Each planner checks its group again for readiness gaps (issue #23). For a gap that prepare did not see, it takes a default that the item, the code or the project's rules support, writes it under "Decisions for the owner" and starts an `open_questions` entry with "readiness gap: ". It leaves out an item whose goal or link is missing, or whose gap has no such default. When a note of the group and its row in `DECISIONS.md` differ, the planner follows the row. The retro counts these entries. The docs and the website describe the readiness check.

## 1.4.0 (1 Jan 2027)

- A `stage_open_pr` skill may add commits to the branch, for example docs. The run reviews them with the gate call for later commits and then opens the pull request itself (issue #104). A run that was prepared before this version keeps the old rule in its own files.

## 1.3.0 (1 Jan 2027)

- The retro of a run holds one line for each review step: runs, minutes and tokens (issue #96). The new script `gate_cost.py` counts them from the transcripts of the run's sessions. Its output holds counts only. When no transcript is found, it prints "not measured". When the gate records of the run show more review rounds than the script found, it prints "partial" and the number.

## 1.2.0 (1 Jan 2027)

- The file check compares the plan copy also when a pull request only edits it or does not change it (issue #110). The verifier reads the text of the copy at the head commit with one `gh api` call and gives it to `plan_coverage.py --plan-copy-text`. If the read fails, the check compares only a copy that the diff adds as a whole file, and the verifier writes an open question. After a failed read with a message other than "Not Found", a copy that the diff does not name gets the state `not compared`, not `missing`. A copy that the diff deletes or renames stays `missing`. A run that is prepared already keeps the rules in its `RULES.md`.
- `learn.py collect` gives one item when the plan copy differs from the plan or is missing, and the builder's report gives no reason (issue #110). The item holds a fixed sentence and the theme `run:plan-copy-not-same`. In a run that was prepared before 1.2.0, `missing` gives no item, because its verifier did not read the copy.
- The verifier saves the diffs and the text of the plan copy with `umask 077`, so no other user of the computer can read them.

## 1.1.0 (1 Jan 2027)

- A run records the model that each helper really ran on (issue #129). `transcript_cost.py` writes the model ids of the transcript in the new field `ran_models` of the `runs.jsonl` line. The cost report prints a `real model:` block, which names each helper that ran on another model than its brief asked for, and the run summary copies it. A line without the field still works.
- `runs.jsonl` can hold one line for each orchestrator session (issue #34). `transcript_cost.py record-orchestrator` reads the transcript of the session and writes the line. The cost report prints it in its own `orchestrator sessions:` block, apart from the run total. The line does not count the subagents of the session or the turns after the command.

## 1.0.0 (30 Dec 2026)

- A check looks at a group's plan before the builder commits its copy (`plan_dir`, issue #109). `learn.py check --plan` refuses a home folder path, an email address or a token, and gives the line without quoting it. The planner runs it before it returns, and the builder makes no copy when it refuses. It cannot find the name of a client or a person.
- The cap of one verifier is 95,000 context tokens, not 60,000 (issue #48). In the last measured run, 13 of 14 verifiers went over the old cap, and 1 goes over the new one. A run that is prepared already keeps the cap in its `WORKLIST.md`.
- The front page, the website and `docs/README.md` say that a project can choose its own review lenses and stage skills (issue #105).
- A run whose `RULES.md` has the section "Stage skills and review lenses" now stops at the dependency check if `run-config.yml` is missing, and the message says how to write the file again. An older run without that section still uses the default lenses when it has no file (issue #106).
- A run with `review_lenses: cubic-loop` alone still works. The builder runs the review before its first return, as in pull request #107 (issue #106).
- `ba_config.py` refuses a `stage_build` skill that is also a review lens, in the project file and in `run-config.yml`. Before, the builder could record a review just by using the skill to build. When the default lenses would cause this problem, the dependency check suggests another judging lens (issue #106).

## 0.12.3 (30 Dec 2026)

- `learn.py check` and `post` refuse a draft that repeats a sentence from a verifier note in `runs.jsonl` or `returns/*-verifier.json` (issue #123). The refusal gives the line of the draft without quoting the note. The fixed sentences of `collect` still pass.

## 0.12.2 (30 Dec 2026)

A second hand-back that kept its old `ended_at` keeps its content (issue #125).

- `handback.py record` adds a full line when a record keeps the `ended_at` of a line of the same helper but its content differs. This also works with no cost numbers. Before, it answered "already recorded" or refused the record, and the findings and the fix rounds were lost. `pr`, `tools_used` and `tools_skipped` do not count as content, because the orchestrator edits them in the file.
- `record` still refuses a record with the same content and other cost numbers. The orchestrator now starts the outcome of its `record-missing` line with "same record:". The verify step leaves that line out, so a verified group stays verified.
- `record-missing` without a helper id writes no second line when a line has the same content in each field but `ended_at`.
- Left as it is: a second hand-back with the same content and no cost numbers. Nothing shows that it is not a repeat of the call. Only its count, its cost and a changed `pr`, `tools_used` or `tools_skipped` can be missing. The answer "already recorded" says what to do.

## 0.12.0 (30 Dec 2026)

The plugin names no person. A config value holds the owner's name (issue #62).

- New config key `owner_name` (user file and project file, default "the owner"). The prepare skill writes it into the text of a run's files.
- The queue status is now `needs owner`. The headings are "Decisions for the owner", "Open (owner)" and "Parked (the run waits for the owner)", and the answer column is "Owner's answer". The scripts still read the older words, so an older run folder and an older `QUEUE.md` work with no change. `HANDOFF.md` and the last section of `ORCHESTRATOR.md` use "What needs the owner" and "After the run (the owner)".
- In the run pane contract (`types/index.d.ts`), the `queue` value `needs David` is now `needs owner`.
- An existing `QUEUE.md` keeps the older word in its status list and in rules 2 and 4. Both words mean the same and both work. To show only the new word, edit those three lines by hand.
- The run snapshot now lists a `QUEUE.md` status that it does not know as a problem on the run (issue #133).
- The land skill and the "no answer" message of `land.py` say what to do with a thread that the same agent opened and answered: resolve it, or have the other agent reply. The run rules name the signatures that `land.py` accepts, `**Claude:**` and `**Codex:**`.

## 0.11.9 (29 Dec 2026)

- `land.py status` checks who opened a review thread (issue #119). An open thread needs a submitted reply from this account at the end. When this account also opened the thread, the reply must start with the bold name of Claude or Codex. Either can answer an unsigned opening comment. If an agent signed it, the other agent must answer.
- An earlier reply counts when the account that opened the thread submitted the last comment and resolved it. A bot that submitted all the comments and closed its own thread needs no reply. Other resolved threads with no confirmed reply still get a note.

## 0.11.8 (27 Dec 2026)

A parked choice stops only the action that cannot be undone, not the whole build (issue #100).

- A planner says for each parked choice if it blocks the build (issue #100). The new optional list `parked_not_blocking` in the planner record repeats each entry of `parked_choices` that does not block. A choice that is not in it blocks, so a record without the field works as before.
- A group gets `parked` only when one parked choice or more blocks the build. Else the run builds it and opens its pull request without that choice, and the question stays in "Parked" in `DECISIONS.md` for the owner. Before, each parked choice of a planner stopped the whole group.
- The "Parked" table has a new column "Blocks the build". An answer to a row with `no` goes to one builder on the same branch. When the answer needs no change on the branch, or the pull request is merged, the summary names it.
- The summary and the pull request body say how to answer an open question before the merge. `ba-orchestration-land` shows the open questions of a group before it asks for the merge. A run with an integration branch reads the answers again right before each merge.
- A group that waits for a condition keeps `waiting`, also when its plan parks a choice. A revised plan updates the rows of its questions, and an old answer that no longer fits gets a new row. A group that two verifiers checked gets no builder for a late answer: the summary names it as work for a new run.
- `handback.py check` refuses an entry of `parked_not_blocking` that is not in `parked_choices`, and a parked choice that a planner record names twice. `record-missing` has a new flag `--parked-not-blocking` for a planner line, and it refuses a parked choice that is named twice.
- When no review lens looked at a pushed head, `ba-orchestration-run` now gives the owner the same gate command as the gate skill: with the base branch, `lenses:judging` and the waived lenses (a gap of issue #117). The old text left them out.

## 0.11.7 (27 Dec 2026)

The findings of the judging reviews go to files, not to the builder in a message (issue #101).

- `ba-orchestration-gate`: `/ce-code-review` and `/fit-review` each get a findings file next to the gate report, `<report path without .md>-<first 7 characters of the head>-<lens>.md` (`.json` for `/fit-review`). `/ce-code-review` runs in its default mode, because its `mode:agent` answer repeats each finding in full. A second review of the same head gets a new file. With a `review_lenses` list of your own, each judging lens gets one and is told to write its result there. The report holds one line for each open finding of these lenses. The reply gives the number of findings, the worst priority and the paths, and no finding.
- A review that answers with the status `failed` or `degraded`, or a `/fit-review` with a failed lens, counts as a lens that did not finish, and one with the status `skipped` gets a skipped entry with its reason. So neither looks like a review with no finding.
- The session that made the judging call makes that call again one time when a review did not finish, also in the second judging run. When it again does not finish, the orchestrator sets the group to `blocked`.
- Before a `/fit-review` with `prior:`, the gate sets the `status` of each fixed or declined finding in the earlier findings file, so the next review knows it.
- An orchestrator sends the builder the path of the gate report, not the findings. The builder reads the files. Only what the orchestrator itself finds with the review rule files of the project stays in the message, one line each.
- Limit: the two review skills run in the orchestrator's session, so their own last answer still lands there. A side session for each review, and the comparison, stay open in issue #101.
- A run that an older version prepared keeps its own rule files, and it uses the new gate skill. Its orchestrator then finds the findings in the gate report and in the files that the report names.
- When a routine group becomes full, the builder also gets the path of the gate report, not the findings of the two calls.

## 0.11.6 (27 Dec 2026)

The end of a run tests its merge order in a scratch clone, and the retro finds the comments, issues, merges and edits on GitHub that the log does not hold (issues #99 and #74).

- Phase 3 of both `ORCHESTRATOR` templates has a new step, "The trial merge" (issue #99). It merges the branches of the run in a scratch clone in the suggested order, records each conflict with its solution, and runs the full local gate once on the result. It pushes nothing and removes only its own folder. When it cannot run, the summary says why, and the close goes on. The clone uses the `core.sshCommand` of the checkout, if there is one. A conflict that is not solved, a branch that is not merged, a failed gate, or a trial or a gate that a failed command stopped sets the `QUEUE.md` row to `needs David (trial merge: read reports/SUMMARY.md)`. Before, each pull request was tested alone, and the owner found a conflict between two of them only while merging.
- `reports/SUMMARY.md` has a fixed section "Suggested merge order": the tested order, the conflicts, the result of the local gate and the merge method (issue #99). The list also names a merged pull request whose branch is still the base of an open one, because `land.py plan` refuses the open one without it. The land skill takes its default order from the numbered list, and at a conflict it shows what the summary says about that pull request. "After the run (David)" asks for a merge commit for each pull request, because the trial tested only merge commits.
- `github_writes.py` has a new subcommand `compare`. It reads GitHub and prints each new issue, comment or label on an issue, new pull request, merge, review text and edit from the account of the run, since the start of the run, that `github-writes.jsonl` does not hold (issue #74). It does not count the empty review that GitHub makes for a reply on a thread. When GitHub gives only a part of a list and no write is unlogged, it prints "logged, in the part that was read" and not "all logged". It matches each time that a label was set to one line of the log. `land.py` now takes `run_gh` and the check of `--repo` from `github_writes.py`, with no change of behaviour.
- The section "GitHub writes" of both `ORCHESTRATOR` templates runs `compare`, and the retro lists what it finds in two groups: on an item of the run, and on another item, where the owner or another session can be the writer (issue #74). Before, the retro looked only at comments, replies, labels and review requests on the pull requests of the run.
- The rules for a GitHub write say which URL the log holds for an edit (the thing that changed) and for the text of a review (the review, with the kind `comment`) (issue #74). A post and its edit now have the same URL, so `github_writes.py unlogged` has a new option `--posts`: only a line of the kind `comment`, `reply` or `review-request` counts. The `ORCHESTRATOR` templates use it. Without the option, `unlogged` works as before.

## 0.11.5 (27 Dec 2026)

`record` refuses a second hand-back that kept its `ended_at`, the file check reads a digit placeholder in a plan path, and the verifier rules name a group with more than one pull request (issues #70, #52 and #71).

- `handback.py record` stops with exit 1 and writes no line when a record keeps the `ended_at` and the `fix_rounds` of a recorded line and the cost numbers of the call (`context_tokens`, `tool_uses`, `duration_ms`) differ from that line (issue #70). The message says what to do: continue if `runs.jsonl` holds a line with the numbers of the call, else write the line with `record-missing`. A record that fails the check, in such a call, now gets its errors with exit 1. Before, `record` answered "already recorded" with exit 0, and the cost of the second hand-back was lost without a sign.
- The "already recorded" answer of `record` now ends with one sentence that says what to do when the hand-back was not recorded before (issue #70). The "already recorded" answer of `record-missing` now says that it wrote no line, and when to run it without `--helper-id`. Both answers still start with "already recorded".
- `plan_coverage.py` reads a run of two or more `N`, `YYYYMMDDHHMMSS`, `YYYYMMDD` and `YYYY-MM-DD` in a plan path as that many digits, when no letter or digit is next to it (issue #52). Before, a plan path such as `docs/decisions/NNNN-x.md` gave a unit that was "not done" and an "out of scope change" for `docs/decisions/0084-x.md`. A path with no placeholder matches as before: the file itself, or each file below a folder. The check prints one line for each placeholder path that covers a changed file, with those files, and the exit code does not change. That line does not name the plan copy of the run. The rules for a planner and for a verifier name the placeholder.
- The rules for a verifier name a group with more than one pull request: a diff, a head commit or a label list that cannot be read makes the result `unknown` with no head commit, each unit gets one status for the whole group, the labels of each pull request are checked, `verified` needs `prs` to name each one, and the report lists each pull request with its head commit and says how the diff file was made (issue #71). Before, the numbered rules spoke of one pull request only.
- The "One verifier" row of the "Budget" table and the retro name that case: the cap stays the same until a run measures such a group, and the retro gives the number of pull requests and their changed lines (issue #71).

## 0.11.4 (27 Dec 2026)

The learn step keeps the note of a verifier out of a plugin lesson, and it reads a large pull request to its end (issues #88 and #86).

- `learn.py collect` writes a fixed sentence for each fact of a verifier record (issue #88): `Unit U2 is partly done.`, `2 files changed that neither the plan nor the report names.`, `1 hard stop broken.`, `2 claims not checked.`. Before, the item held the evidence, the file name, the hard stop or the first claim of the record. These items have the scope `plugin`, so that text of the project could reach a draft for the public repository of the plugin. The note stays in the records of the run folder: each check in `runs.jsonl`, and only the last one in `returns/<group>-verifier.json`. A unit id that is not a short id such as `U2` is given as its row in the record. The `id` of the item is a hash of the group, the theme and the unit id, not of the row, so a new order of the rows in a fix round gives no second item. The same unit id in two groups gives two items. A row with no unit id has only its place in the record.
- One verifier record now gives one item for all its files outside the plan and one for all its hard stops. Before, each file and each hard stop was one item, so one pull request alone could make the theme count as repeated. A second record of the same group (a fix round) gives no second item: the first record that is read (the line of `runs.jsonl`) gives the sentence. Each unit that is not done is still one item, so two such units of one pull request make `run:unit-not-done` repeated. The ids of the verifier items change. The states in `learn/proposals.md` and `learn/posted.jsonl` are by theme, so they stay.
- `learn.py fetch` reads each page of the review threads, the comments, the reviews and the commits of a pull request, and each page of the comments of a long thread (issue #86). Before, it read 100 of each list and 50 comments of a thread, and `check` and `post` refused each draft of a run with a larger pull request. A page that fails is an `error:` line for that pull request and exit 2, and no file with a part of the pages is saved.
- `fetch` stops after 50 pages of one list (5,000 entries, or 4,950 comments of one thread). Such a pull request still gets a `cut:` line, and the check refuses for the threads, the comments and the reviews (a commit list that stays short gives only the `cut:` line, as before). The `cut:` line now ends with "than fetch read; the rest is not in the file".
- The learn skill always uses the scripts of the installed plugin, never the copy in `tools/scripts/` of the run folder. That copy is not refreshed after the end of a run, so without this rule a finished run keeps the old `fetch`. Each helper of a run can also write there, and the script decides what can be posted.

## 0.11.3 (27 Dec 2026)

`land.py status` checks more facts before it says "ready" (issues #94, #91 and #90).

- `status` reads the commit of the main branch from GitHub and stops (exit 2) when `origin` of the checkout has another one (issue #94). Before, a checkout whose `origin` is a fork or a mirror with an older main branch could pass.
- A value in `land/seen.json` that is not a whole number above 0 stops `plan` and `status` with exit 2 (issue #94). Before, `true` or `0` ended the 3-minute wait.
- `status` and `verify` have `--repo` (required) and `--main` (default `main`), and they stop with exit 2 when `land/plan.json` names another repository or another main branch (issue #94). The land skill gives both in each call. Another caller must add `--repo`, and also `--main` when it lands on another branch than `main`.
- An unresolved review thread with one comment has no answer, also when the account of the session wrote that comment (issue #91). `status` refuses it. Before, a thread that the owner opened counted as answered.
- A resolved review thread that does not end with a reply of the account of the session gives a `note:` line with the URL of each such thread (issue #94). It is not a refusal.
- `status` gives a `note:` line that names each bot that wrote a review on this pull request or on an earlier one of the plan, and none on the head commit (issue #90). It is not a refusal: a bot can also have nothing to say. It costs one more read from GitHub for each pull request of the plan up to this one.
- The gate call at a landing keeps the skips of the last gate record, so a routine group does not get every review again. The land skill also says when the session is not on the gate model.

## 0.11.2 (27 Dec 2026)

The gate record check refuses a commit when its record names no review of that commit (issues #85 and #83).

- `gate_record.py check` refuses (exit 1) when no lens that ran looked at the checked commit (issue #85). Before, it passed and printed only `note:` lines. A record that holds only reviews of earlier commits now needs a review of its own commit. This is the case when a fix followed the judging reviews and the review of the new commits is waived. A record that passed with 0.11.1 can now be refused. To pass that head, run the gate skill on it at the top level of a session, with a lens that is not skipped. For a head of a run, give `run:<run folder>` and `base:<base branch>`: without `run:`, the record goes to another folder and the check of the run does not find it.
- The gate skill and the record check of a run use the scripts of the installed plugin, also with `run:` (issue #85). The copy in `tools/scripts/` of the run folder is not used for the gate, because each helper of the run can write there. The run rules name the folder as `<plugin scripts>`. The land skill no longer names a stop for a run folder with no gate script.
- The orchestrator runs the two judging reviews a second time in two cases (issue #83): no lens looked at the pushed head, or the commits after the judging reviews are large (a new code file, more than about 50 lines of code, or a public contract change). A review that `DECISIONS.md` waives does not run again, and there is no second time when both are waived. The second case counts one time for each group. It looks for both cases before it opens the pull request, and again when the builder returns with the pull request open.
- In a run with its own lenses and no `cubic-loop`, the check also refuses the head with the fixes, until a judging lens looks at it. In 0.9.0 it passed with a `note:` line.
- A run that was prepared before 0.11.2 keeps its own `ORCHESTRATOR.md` and `RULES.md`. Its rules still name the copy in `tools/scripts/` for the record check. The run skill tells the orchestrator to use the script of the installed plugin in its place. Its orchestrator has no rule for a second judging run. When its check refuses with "no lens looked at this commit", run the gate skill on that head at the top level of a session, with `run:<run folder>`, `base:<base branch>`, `lenses:judging` and the `skip:` of a waived review.
- A routine group follows the same rule: when the builder commits a fix, the orchestrator runs `/ce-code-review` a second time on it. This closes the known limit of 0.11.0 for a run with a judging lens. It costs one more review for each such group.
- When a routine group becomes full, only the judging reviews that were left out run: `lenses:` of the gate skill also takes the name of one judging lens. In a run that 0.11.0 or 0.11.1 prepared, a routine group gets the second review only when no lens looked at the pushed head. Such a run has no second review for large fixes.

## 0.11.1 (27 Dec 2026)

Prepare and state fixes (issues #69, #98 and #79).

- The prepare skill makes the run folder with a plain `mkdir` before it writes any file of the run (issue #69). If the name exists, the old folder stays as it is, and the new run gets `-2`, then `-3`, at the end of its name. The skill says so in one line and does not ask. A row of the old folder in `QUEUE.md` stays, and the new row names the old folder.
- The builder brief asks for the tests that reviewers most often find missing (issue #98): for each rule of the code that the builder adds or changes, a test that fails when that rule breaks, and the error path and the empty case, before it hands back. The retro counts the review findings that asked for a missing test, so the runs can be compared.
- `runstate.py status` prints a `handoff:` line (issue #79): the age of `HANDOFF.md`, or that it is missing, empty or unreadable. It adds `-> old: STATE.md changed after it` when `STATE.md` changed after the file. With the setting `handoff: false` there is no such line. The status skill shows the same. The run skill adds no `STATE.md` line after the last `HANDOFF.md`, so a finished run does not look old. The run pane does not show the line.

## 0.11.0 (27 Dec 2026)

A routine pull request gets one judging review, not the whole relay.

- Each group of a run is `routine` or `full`. The new section "Routine and full groups" in `RULES.md` holds the rule: large, sensitive, risky or not clear means full.
- **Changed default.** A routine group runs `/ce-code-review` only. It gets no `/fit-review`, no `/cubic-loop` and no verifier, and it ends as `pr-open #N (not verified: routine)`. A full group runs as before.
- New project keys: `routine_lenses` (default `ce-code-review`) and `routine_verify` (default `false`). To run every review on each group, set `routine_lenses: ce-code-review, fit-review, cubic-loop` and `routine_verify: true`.
- A project with its own `review_lenses` line keeps that whole list for every group, unless it sets `routine_lenses`.
- `routine_lenses: cubic-loop` alone is refused when the run has a judging lens. When `DECISIONS.md` waives each judging lens of a routine group, the group is full.
- The orchestrator checks the mark on the real diff and can make a routine group full. A P0 or P1 finding does that too: the lenses that were left out then run, `/cubic-loop` reviews the fixes, and the group gets a verifier.
- `write-run` writes both keys into `run-config.yml`, and `run-settings` prints them. A run that an older version prepared has no such lines, so each of its groups runs every lens.
- The run pane shows no problem for a lens that a routine group leaves out.
- Known limit: when a routine group has only P2 and P3 findings, no lens reviews the commits that fix them (issue #103).

## 0.10.0 (27 Dec 2026)

The judging reviews before a pull request run on a model that you choose, and the default is no longer the strongest model (the review-model part of issue #128).

- New config key `model_gate`, valid in the user file and the project file: `fable`, `opus`, `sonnet` or `haiku`. The default is `opus`. `ba_config.py show` prints it.
- **Changed default.** `/ce-code-review` and `/fit-review`, with the agents that they start, ran on the strongest model at `high`. They now run on `model_gate` at `high`. To keep the old behaviour, set `model_gate: fable`.
- **Changed terminal start.** The terminal line in "Start command" started the whole run on the strongest model at `high`. It now starts on the gate model at `high`.
- The prepare skill writes the new line "Gate model and effort" into `WORKLIST.md`. To change the gate for one run, change that line and the terminal line in `ORCHESTRATOR.md`.
- A run that an older version prepared has no such line. The run skill then takes `model_gate` from the config, also where the `RULES.md`, `ORCHESTRATOR.md` or `HANDOFF.md` of that run says "the strongest model".
- An older run whose session cannot switch may still judge on the model and effort of its own saved terminal line.
- A session that cannot switch, or whose switch is refused, runs the gate only when it is on the gate model and effort already. It reads the effort from `$CLAUDE_EFFORT`. Else the group is `blocked` with the terminal line, as before.
- Planning does not change: a planner still runs on the strongest model at `high`, unless `model_planner` names another.

## 0.9.0 (24 Dec 2026)

A project can name its own review lenses and one skill for each stage of a run. With no key set, a run behaves as before (issue #61).

- The project file `.ba-orchestration.yml` takes `review_lenses` (skill names with commas on one line) and `stage_plan`, `stage_build`, `stage_verify` and `stage_open_pr` (one skill each).
- The prepare skill writes them into `run-config.yml` in the run folder. `ba_config.py run-settings` prints them.
- `check_deps.py`, `handback.py`, `gate_record.py` and the run pane read the lens list from there. `ba_config.py` holds the one default list. A run with `review_lenses: gr-verify` needs no cubic and no expectation-fit.
- `check_deps.py` takes `--run`, checks each lens and stage skill of your own as an installed skill, and prints `not needed:` for an item that no lens and no stage skill uses. A missing stage skill cannot be skipped. A stage skill `cubic-loop` also needs the cubic command.
- `check_deps.py` finds the skills, the settings and the MCP servers of the project also from a folder below the top of the checkout.
- A builder that runs as its own session also opens the pull request with the skill of `stage_open_pr`, when the run has one.
- The run pane shows a problem when a helper skipped the stage skill of its role.
- `write-run` never changes an existing `run-config.yml`. It prints a `Not applied:` line when the project settings differ from that file. A `run-config.yml` with no `review_lenses` line is not valid.
- `check_deps.py` and `gate_record.py` now read the ba-orchestration config files. A config file that is not valid, or a project file that git tracks, gives exit 2 with an `error:` line that names the file.
- In a run with no `cubic-loop`, `gate_record.py write` takes `--since` with only `--open` counts.
- `ba-run-verifier` gets the Skill tool, for a `stage_verify` skill.
- A run that was prepared before this version has no `run-config.yml` and keeps its own `RULES.md` and `ORCHESTRATOR.md`, so it runs with the default lenses and no stage skill.
- New project setting `plan_dir` (issue #64). With it, the builder commits a copy of each group's plan to `<plan_dir>/<run folder>-<group>-plan.md` as its first commit, and the run folder keeps a pointer in `plans/<group>-plan-pointer.md`. With no `plan_dir`, nothing changes.
- `plan_coverage.py` has a new option `--plan-copy PATH`. The plan copy is neither an out-of-scope change nor a run-folder file. The check compares the copy with the plan and reports a copy that is missing or different.
- The verifier record has a new optional field `plan_copy`. A copy that is missing or different, with no reason in the builder's report, makes the result `needs-fix`.
- The setting is read when a run is prepared. A run that was prepared before this version makes no copy.
- The hard stop on run-folder files names this one exception.
- Models for each role in the config (#63): the keys `model_planner`, `model_builder`, `model_verifier` and `model_orchestrator`, valid in the user file and the project file. Each takes `fable`, `opus`, `sonnet` or `haiku`. `ba_config.py show` prints them.
- The prepare skill writes a configured model into the "Plan" and "Build" cells of `WORKLIST.md`, into the new line "Verifier model and effort", into the briefs and into "Start command". With `model_verifier` set, the prepare skill adds the note "verify on the strongest model" to no group.
- The orchestrator passes the model of `WORKLIST.md` on each planner, builder and verifier start, and keeps the model line of the brief equal to it, so `runs.jsonl` names the model that `WORKLIST.md` names for that start. A model that a helper start refuses stops the group with a note that names the way back. The orchestrator never picks another model itself.
- A run that was prepared before this version keeps its own `ORCHESTRATOR.md`, and its `WORKLIST.md` has no verifier line.
- When the usage of the planning model is low (80%) or out, the run asks one question at the start: plan on the model one tier lower at `high` or `xhigh`, use the planning model until it runs out, or wait. With no answer, the run keeps the planning model until it runs out. When the limit comes in the middle, the run continues on the lower model at `high`, unless you chose to wait or that model is out too. Before, a group with `wait` stopped the run.
- Each plan of the lower model gets a row in the new file `PLAN-CHECKS.md` in the orchestration folder. Each start, the last message of a run and the status skill remind you to check it when the planning model is back.

## 0.8.23 (23 Dec 2026)

A run now records each process that it starts, and its close-out stops only those (part of issue #59).

- New script `resources.py`. `start` runs a command, such as a local server, and writes a record to `resources/<id>.json` in the run folder: the process id, the start time of the process, a random token that the command carries in its environment and, at the end, the exit status. `status` says for each record if the process is live, exited or unknown, and gives the reason for unknown. `close` sends SIGTERM to each live process of the run, waits for them to end (30 seconds, or the time of `--wait`), and names what is left. It can run again. With `--session` it stops nothing when that session does not hold the lock, and it checks the lock again at each signal: after a takeover it sends no more signals.
- No proof, no signal: `close` signals a process only when the process id, the start time and the token all fit the record, and the record was written for this run folder. A process id that another process took is "exited". A process that cannot be proved is "unknown" and gets no signal. On macOS that includes each server that sets its own process title, because the system then hides its environment. On Linux such a server can lose its token in the same way (not verified). The line of an unknown process gives the owner the next step. A process that stays in the process group of an ended command is named as left and gets no signal. The script never sends SIGKILL, and it leaves the process of a helper whose state is not `done` or `stopped`.
- A helper that runs inside the harness has no process of its own. Its line says "not seen", never "exited".
- The run skill and both `ORCHESTRATOR.md` templates run `resources.py close` before the release of the lock. The templates run it before they write the summary, and write "Recorded processes left" in the summary. When a process is left or the check did not run, `HANDOFF.md` names it under "What needs David" (when the `handoff` setting is on), and the `QUEUE.md` row says `needs David`, not `done`. A session that does not hold the lock does not run `close`, and one that loses the lock during `close` writes none of these files. The release of the lock no longer reads as proof that the processes ended. A start reads `resources.py status`, so it does not start a second server for a service with a live process record. A server with an exited or unknown record can still run.
- The rules template starts a local server through `resources.py start`. The command must stay in the foreground and have no shell syntax. A server whose command returns at once (a daemon start, a container) is started without the script, and its stop command goes under "Servers started".
- A run that was prepared before this version keeps its own `ORCHESTRATOR.md` and `RULES.md`, so it records no process. The run skill still runs `resources.py close` at the end of a session, and it then finds no record.
- Not in this version: the controls for memory pressure, the repeat-run check, and a stop of a process that ignores SIGTERM. Issue #59 stays open for them.

## 0.8.22 (23 Dec 2026)

A run's pull requests land in order (issue #55).

- New skill `ba-orchestration-land`. It takes the open pull requests of a run to merged, one at a time, lowest of a stack first. For each one it waits for the checks and the review bots, answers every review thread, sets the base to the main branch after the pull request below it merged, and updates the branch only when the main branch brings a change.
- It merges only when the owner of the repository types the go-ahead in that session. One yes covers one pull request at the head commit that the question names. In an orchestrated run the skill never merges. The `allow_merge_main` setting does not change this (issue #11 stays open).
- It always merges with a merge commit, and it passes the head commit to GitHub, so a head that moved after the question is refused. GitHub does not pin the main branch in the same way: `verify` gives a note when the main branch moved after the last check.
- It lands on the main branch only. For a run with an integration branch, the groups merge by the rules of that run, and this skill lands only the pull request from the integration branch into the main branch.
- It uses the scripts of the installed plugin, never the copy in the run folder, because each helper can write there.
- New script `land.py` with the commands `plan`, `status` and `verify`. It reads GitHub and fetches in a checkout. It changes nothing on GitHub. `plan` checks the order against the stack and the files of each pull request and writes `land/plan.json` in the run folder. It refuses a branch name with a character that is not safe in a command. `status` says if one pull request is ready: its place in the order, its base, the last changes of the main branch, the checks, the review threads, the merge settings of the repository and the gate record of the head commit. It refuses a main branch with a merge queue and a repository that allows no merge commit, and it gives a note when GitHub deletes the head branch after the merge. `verify` checks a merged pull request: the merge is a merge commit on the main branch, and each commit that a comment, a reply or a review of this account names is on the main branch.
- A new head commit is not ready in the first 3 minutes after `plan` or `status` first saw it, because its checks and review bots do not all show at once. The script keeps these times in `land/seen.json` in the run folder. It does not use the time of the commit, because the computer that makes the commit sets that time. A time in the future in that file is refused until you remove the entry.
- When the script cannot know something (a cut list of threads, a missing field, a fetch that failed), it stops with exit 2 and the pull request is not ready.
- A pull request with no check that ran and passed gives a note, also when each check was skipped.
- A head commit with no gate record is not ready. One exception: a head commit that only merges the main branch, with no conflict, can use the record of the commit below it. A run that was prepared before version 0.8.20 has no gate records. The owner runs `/ba-orchestration-gate` with `run:<run>` on it, or types that this pull request merges without a gate record. If the run folder has no gate script, only the second way works. A gate record that is there and fails always refuses.
- The question before a merge also names the local worktree and the local branch that go after it. The skill removes them only on that yes, when the worktree is clean and its commits are in the main branch, and never the worktree that the session itself runs in. It deletes no branch on GitHub.
- After the last merge the skill calls `/ba-orchestration-learn`.

## 0.8.21 (23 Dec 2026)

A run learns from its reviews (issues #54 and #22).

- New skill `ba-orchestration-learn`. It collects the lessons of a run (the retro items, the verifier records, and the review threads, reviews and commits of each pull request), groups the ones that repeat in this run and in the other runs of the same project, and writes `learn/proposals.md` in the run folder: one proposal for each repeated lesson and for each retro item, with a target and a draft change. When another run cannot be read in full, each lesson stays in the project.
- New script `learn.py` with the commands `fetch` (one GitHub query for each pull request), `collect`, `group`, `check` and `post`. A model only sorts the items into themes and writes the proposals. A new `fetch` or `collect` removes the old groups, so `post` refuses until `group` ran on the new items.
- `learn.py check` is a leak check for a draft that goes to this public repository. It refuses the name of the project and of its repository, a login of a person, a file path or file name of a review thread or a record, a number of an issue or a pull request, a commit id, a web address outside this repository, an `@name`, a home path, an email address and a token. It also finds a name that is split or encoded. It knows only the names that it can read in the run folder, so read each draft.
- The skill posts nothing on its own. `learn.py post` runs the leak check first, and the skill runs it only when the user of the session typed the yes for that draft in that session. In a run, the orchestrator never posts. The skill asks two questions: which proposals the user accepts, and then "Post <key>?" for each accepted draft that it shows.
- `learn.py check` and `learn.py post` refuse each draft while the script cannot know that its list of names is complete, for example when a pull request of the run is not saved, a record is broken, the last fetch of a pull request failed, or a pull request has more than 100 threads, comments or reviews, or more than 50 comments in one thread. There is no option to post all the same: the user can post by hand.
- `learn.py post` writes the key to `learn/posted.jsonl` before it calls GitHub, and it refuses a key that this run or another run of the project posted. Two posts of one project wait for each other. After a failed post, look at the issues first. When the post is not there, remove the line of the key and post again.
- The close of a run calls the skill before the summary and after the retro. `reports/SUMMARY.md` gets the section "Proposed improvements". Each line of "What to change next run" in the retro starts with `plugin:` or `project:`.
- A run that was prepared before this version keeps its own rules. You can still call `/ba-orchestration-learn` on its run folder.

## 0.8.20 (23 Dec 2026)

The review gate is one skill, and each reviewed head commit gets a gate record (issue #56).

- New skill `ba-orchestration-gate`. It runs the review lenses on one head commit in their fixed order, writes one report, and writes the gate record. Inputs: a worktree or a branch, a base branch, an optional plan file, and the mode `full` or `new-commits`. With the default `lenses:all`, `/cubic-loop` fixes what it finds and commits, so the head can move and the record names the new head. It also works outside a run.
- New script `gate_record.py`. `write` adds the lenses and the open findings to the record of a head commit: one JSON file for each commit, in `gates/` in the run folder, or in `<orchestration folder>/<project>/gates/` outside a run. `check` exits 0 only when a record names the commit, each lens ran or is skipped with a reason, one lens or more ran, and no P0 or P1 finding is open. With `--base`, it also refuses when a review started neither at the base of the pull request nor at an earlier commit of it: each entry that ran holds that start in `merge_base`. A lens that started and did not finish gets no entry (`--unfinished`), so `check` refuses.
- In a run, the orchestrator calls the skill with `lenses:judging`, the builder calls it with `lenses:cubic-loop`, and the orchestrator runs `gate_record.py check` before it opens the pull request. The order of the lenses is now in the gate skill only, and builder rule 5 in the `RULES.md` template gives each gate call in full.
- The check before a pull request is a run rule. No hook for it ships. The plugin README shows how your own hook can call the check before a pull request is created.
- A run that was prepared before this version keeps its own rules and writes no gate record. The run skill and `ba-builder.md` say so in one guard sentence.

## 0.8.19 (23 Dec 2026)

The orchestrator of a run now keeps a handoff file, `HANDOFF.md`, current in the run folder, so a new session can finish a run that stopped from the files alone (issue #44).

- New file `HANDOFF.md` in the run folder. After its title come the three handoff lines, and it ends with the line to paste into a new session. Between them: the run state, the state and the pull request of each group, the steps left, what needs you, the hard stops, and how to take over the run. It also works for a session on another account (issue #44).
- The orchestrator writes it at each start, at each state moment and before each stop. At a stop it comes after `WORKLIST.md` and the stop block and before it releases the lock (issue #44).
- New template `HANDOFF.md`, the form. The run skill copies it to `tools/HANDOFF.md` at each start, so a run that was prepared with an older version gets it at its next start (issue #44).
- New config key `handoff`, default `true`. It is valid in the user file and in the project file, and the project file wins. `handoff: false` turns the file off. A run reads the setting at each start. `ba_config.py show` prints it (issue #44).
- The file check `plan_coverage.py` now reports a `HANDOFF.md` that a pull request holds and the plan does not name (issue #44).
- A limit that stays: after a usage limit, a session on another account still starts no helper on the limited model before the reset time, because the file `LIMIT` names no account (issue #44).

## 0.8.18 (23 Dec 2026)

Two runs can no longer start planners at the same moment (issue #57).

- `runstate.py plan-claim` takes one planning claim for all runs in one step. The claim is the file `PLAN-CLAIM` at the top of the orchestration folder. `plan-release` removes it. Both `ORCHESTRATOR.md` templates call `plan-claim` before each planner start or resume.
- A claim is stale when its run's planners gave no sign of life for 120 minutes. The next `plan-claim` takes it over. When it cannot note that in `STATE.md`, it still exits 0 and prints the line to add by hand. `runstate.py release` also removes the claim of its run, so a run that stops for a usage limit frees it. A claim file that cannot be read stays until the next `plan-claim`, from any run, replaces it.
- `runstate.py status` prints a `plan claim:` line while a claim exists.
- A run prepared before this version takes no claim. For that reason the read of the other runs' `WORKLIST.md` stays in the rule.

## 0.8.17 (23 Dec 2026)

A reply names only a pushed commit, and each run keeps a log of its GitHub writes (issue #50).

- New script `github_writes.py`. `check-commit` tells if a commit is on a branch of `origin`: exit 0 means yes, exit 1 means refused with the reason, exit 2 means that the check did not run, or that it cannot tell (a shallow clone). A helper and the orchestrator run it before a comment or a reply that names a commit, and post only on exit 0 (issue #50).
- `github_writes.py log` adds one line to `github-writes.jsonl` in the run folder for each GitHub write: the time, the helper, the kind and the target URL (issue #50).
- The retro form has a "GitHub writes" section. The orchestrator compares the log with the comments, replies, labels and review requests that the account of the run made on each pull request, and names each write that the log does not hold. `github_writes.py unlogged` does the comparison of the URLs (issue #50).
- The rules are in "GitHub writes" in the `RULES.md` and the `ORCHESTRATOR.md` of a run. No hook runs the check. A run that was prepared before this version keeps its old rule files and does not use the check or the log (issue #50).

## 0.8.16 (23 Dec 2026)

The hand-back record tool closes three gaps that two runs found (issue #49).

- `handback.py record` adds a line for a fix-round record that kept the `ended_at` of an earlier line, when its `fix_rounds` is higher. Before, it answered "already recorded", and the orchestrator wrote the line by hand. No line is replaced or removed.
- `handback.py record` keeps a review as used when an earlier line of the same builder holds it as used and a later finished record gives a first-return reason for it again. It prints a note with the helper id and the head of that line. A record of another helper is still refused. Before, it refused the record.
- A verifier record can hold `prs`: each pull request that was checked, with its head commit. `pr` and `head` stay and repeat the first entry. Old records and old lines stay valid.
- For a group with a stack of pull requests, the verifier reads one diff of the whole stack. An orchestrator that merges sets the group to `merged` only when each pull request of the group is merged.
- `record-missing` already marks each line `written_by: orchestrator`. A test now guards it.

## 0.8.15 (23 Dec 2026)

The turn limits of the planner and the builder now come from measured runs, and a verifier reads less.

- The planner's turn limit is 90, not 60. The builder's is 200, not 150. Two runs on 3 Dec 2026 gave the numbers: 3 of 11 planners reached 60 turns, and 3 builders reached 150 (issue #47).
- A verifier reads only its part of `RULES.md` (one command in its brief prints it), the plan's "Units and files" table and unit sections, the diff and the output of the file check. It also reads a section that a unit points to, and it reads the whole plan if the table or a unit heading is missing. It searches the builder's report only for a file outside the plan, so `unchecked_claims` holds only claims on the report lines that it read (issue #48).
- A planner gives each unit its own heading, and a builder writes the path and the reason of a file outside the plan on one line, so the verifier finds both. A unit names each other section of the plan that holds for it (issue #48).
- The verifier agent no longer loads the `CLAUDE.md` files (`omitClaudeMd: true`) (issue #48).
- The verifier's cap stays at 60,000 context tokens until one run is measured. The retro no longer holds the 25% share. It records the verifier's context tokens and the changed lines of each pull request (issue #48).
- The "Budget" table has a new row, "The reviews of one group" (250,000 context tokens). It is a measure, not a stop (issue #48).
- The prepare skill gives the project folder and the run folder names with only letters, digits, `.`, `_` and `-`, so a space in a name does not break a command of the run (issue #48).

## 0.8.14 (23 Dec 2026)

A brief and the run rules now carry what a builder needs from the project: when to hand back, the labels, the services that CI uses and the review rules.

- A builder brief says: hand back only after the local gate has ended and the push is on the remote, and wait until CI on the head commit has ended after the pull request is open. An early stop is the one exception (issue #45).
- A builder brief carries the labels of the run, with "Add no other label" (issue #45).
- Each planner brief and each builder brief names the helper's own scratch folder in the temp folder, with "Delete only your own scratch folder" (issue #45).
- The prepare skill reads the CI config, lists the service versions that CI runs and compares them with the servers that the local gate connects to. A local version that it cannot read there is "not known", not a match. It writes them in a new section "Local services" of the run's `RULES.md`, with the command, the port and the gate setting of a matching local server. It installs nothing and starts nothing (issue #46).
- A builder brief points to "Local services". A builder starts a server only with the command in that section, and it uses a server that already answers on the port only when that server has the version CI uses. The summary names each server that the run started, with the command that stops it, and each group whose local gate ran against another version (issue #46).
- The prepare skill finds the review rule files of the project and its own reviewer. It writes the rule files and a hosted reviewer in a new section "Project review rules and reviewer" of the run's `RULES.md`, and a reviewer that runs in the repository with the review steps of builder rule 5. A builder brief names the rule files as required reading (issue #53).
- The orchestrator reads the review rule files before it runs `/ce-code-review` and `/fit-review` for a builder (issue #53).
- A builder starts a hosted reviewer of the project after the pull request is open, only when the section marks it "free". It writes "no answer" when the reviewer gives no result. A run never starts a paid bot. The summary names a reviewer that was not started or that gave no answer, and the retro form counts the findings of each reviewer for each pull request (issue #53).

## 0.8.13 (23 Dec 2026)

The orchestrator's rules now cover its own limits and who writes the close.

- The orchestrator writes `reports/SUMMARY.md` and `reports/RETRO.md` itself, one write each. A helper may draft the text and return it in its reply. In one run Claude Code refused both files from a helper, and the run ended with no summary (issue #43).
- Before it starts or resumes a builder, the orchestrator counts every running builder, fix rounds and resumed builders included. The caps do not change: two in main-branch mode, one in integration-branch mode (issue #51).
- After a "Revise first" verdict from `/fit-validate-plan`, the check runs again on the revised plan. A group is built only when it is `plan-go` and its last check does not say "Revise first". If the report still says so, or is still missing, after two re-checks from the orchestrator, the group gets `plan-no-go` (issue #51).

## 0.8.12 (9 Dec 2026)

A builder fixes a finding while it holds the context, and a merge keeps the commit of each item.

- Builder rule 10 is now "Fix it now, or defer it". A builder fixes every real finding in the pull request. It defers only an older defect in a file the pull request does not change, a fix of more than about 50 code lines, a limit the plan left open, or a choice from "What cannot be undone". Before, only new code with a silent wrong result had to be fixed.
- A tracking item for a deferred finding names the pull request, the commit and the reason. For a parked choice, the entry in `parked_choices` is the tracking item. The builder lists it under "Deferred" in `reports/<group>.md`. `reports/SUMMARY.md` gives the count for each group.
- A thread that is answered as deferred closes only with a reason that rule 10 allows.
- An agent merges a group into the integration branch with a merge commit (`gh pr merge <N> --merge`), never a squash. A squash merge drops the commit of each item, so `git log`, `git blame`, `git bisect` and `git revert` cannot see one item.
- A run with an integration branch that allows agent merges checks once, before the first builder, that the repository allows a merge commit and that no ruleset on the branch requires a linear history or a merge queue. If a group cannot be merged with a merge commit, for any cause, the run builds no more groups and sets its queue row to `needs David (could not merge a group with a merge commit: read reports/SUMMARY.md, then start the run again)`. A group is `merged` only when GitHub reports the pull request as merged. A merge queue on the integration branch is not supported.
- A commit names its item. A pull request that closes more than one item says "Merge method: merge commit" in its body, and the summary and "After the run (David)" say the same for the owner's merges.
- The worktree of a group that the run merged can now be removed, because its commits are in the base. `worktree_cleanup.py` is not changed.

## 0.8.11 (9 Dec 2026)

The plugin's own files agree on the review gate, the end of a run, and the names a hand-back records.

- A builder subagent pushes the branch and returns. It does not open the pull request. The orchestrator runs `/ce-code-review`, then `/fit-review`, on the strongest model at `high`, and sends the findings back. The builder applies them and runs `/cubic-loop` in its own worktree. Then the orchestrator opens the pull request. This is option (a) of issue #18. The paid replay in that issue is not done.
- Do not set `CLAUDE_CODE_SUBAGENT_MODEL` to a cheaper model. The judging lenses follow the session that starts them.
- A builder line in `runs.jsonl` can carry `gate_model` and `gate_effort`. `handback.py record` takes `--gate-model` and `--gate-effort`, and drops a gate model the helper wrote itself. A finished builder record must name `cubic-loop` as well as the two reviews.
- Before the two judging reviews, the orchestrator switches its own session to the strongest model at `high`, then back to the model and effort in "Start command". The builder runs `/cubic-loop` in its own worktree, so the orchestrator does not commit. The terminal line in both orchestrator templates starts on the strongest model at `high`, so a terminal run can pass the gate. The builder's first return is `branch-pushed`, not `done`.
- `handback.py record` never tells the orchestrator to run `cubic-loop`. A subagent's first return skips `cubic-loop` with the reason "builder: runs after the orchestrator's findings", and `record` refuses that record until the builder has run it. The check refuses the subagent reason for `cubic-loop`.
- `handback.py record` still answers "already recorded" for a line in `runs.jsonl` whose file today's check would refuse, such as an older builder record with no `cubic-loop`.
- The builder schema rejects a record that sets only one of `gate_model` and `gate_effort`.
- The orchestrator runs only the reviews that carry the subagent reason, never one that `DECISIONS.md` waives, including when the session tools are missing. A complete builder line records a waived review with `--tool-skipped`, not `--tool-used`. The builder pushes the commits that apply the findings before the pull request is opened. The orchestrator then resumes the builder for CI and the review replies. It records the builder's line before it sets a group `blocked`. A replacement builder starts from a copied brief file that names the old report. `--complete` says which review saw which commits: the two reviews see the pushed head, and `/cubic-loop` sees the commits that apply their findings.
- The end of a run releases the lock, then runs the session-end skill. The release is the last write. The skill is the last step and writes nothing in the run folder.
- Every start sets the `QUEUE.md` row to `running` after the lock. Planner and builder briefs name "Helper state". The planner example record includes `tools_used` and `tools_skipped`.
- `handback.py record-missing` refuses `--tool-used` or `--tool-skipped` on a planner or verifier line, a lens named twice (or in both lists), and the skip reason that means `cubic-loop` has not run yet.
- The templates say the "put the reviews in `tools_used`" step is for the normal path only, not the blocked `record-missing` path. `docs/README.md` says `gate_model` and `gate_effort` are optional and set by the orchestrator.

## 0.8.10 (9 Dec 2026)

A run survives a usage limit, parks a choice that cannot be undone, and counts what the owner did with its choices.

- Usage limit: at most two planners, never two runs that plan at the same time, risky groups first, a "Plan fallback" column in `WORKLIST.md`, and a finished plan stands after a limit stop.
- `runstate.py limit` writes the `LIMIT` file, a `STATE.md` line and the `QUEUE.md` row `waiting (limit until <date>)`. `runstate.py status` shows the limit while it holds. The status skill shows the wait with the reset date.
- A second run reads that queue row before it starts a planner. The run that hit the limit releases its lock, so a fresh lock is not the signal that the limit is still on.
- The orchestrator writes `stopped` on each helper the limit stopped, so a wait of days is not a stale helper in the run pane.
- A second run also reads the other run's `limit:` line. A restart sets the queue row back to `running`, which would hide the wait.
- A resume that finds a finished plan follows step 4, including a parked choice. It does not set that group to `plan-go`.
- The queue row's "Start after" names the limited model. An unanswered row in "Parked" shows under "Needs you" even when the group itself stays `building`.
- Copy path on a parked group copies `DECISIONS.md`, where the answer goes. Two parked questions in one group each get their own "answer sent" line.
- A `parked` status for a choice that cannot be undone, with the list in `RULES.md` and a "Parked" table in `DECISIONS.md`. The summary lists parked groups first. The run pane lists a parked group under "Needs you".
- "Taken by the run" in `DECISIONS.md` has an "Outcome" column (`kept`, `changed`, `not read`), and the retro has the count.
- A run that plans on the fallback model counts as planning for a second run, whatever its queue row says. A run that only another run's limit holds keeps `waiting (limit until <date>)` in its row.
- A verifier that the limit stopped gets a line whose outcome starts with "usage limit:". The verify step leaves that line out, so the verifier runs again for the same head after the reset.
- An answered parked choice is settled: the builder follows David's answer, as far as the hard stops allow. A group stays `parked` until every row has an answer. The groups that waited for it are freed only when it resumes as `plan-go`, and each freed group's own planner rows are applied first. A builder row does not park or skip that group. An early start while a limit holds can build. It plans only when no other run is planning. A run that waits for planner models to reset names the earliest reset in its queue row. A `no-go` verdict wins over parking.
- No project instruction relaxes "What cannot be undone". The run rule switches relax only the hard stops they name.
- `runstate.py limit` keeps the full limit message, and a `QUEUE.md` that cannot be read or written gives exit 1 with the row to set by hand. The run pane shows an unanswered parked question also for a group that is `parked`.
- `FILES.md` no longer says to delete `LIMIT` to end one model's wait: deleting it ends every wait.
- A note for a run folder that was prepared before this version: it has no "Plan fallback" column (read as `wait`) and no "Parked" table (add it when a group parks).
- The status skill marks a limited run "can start now" before the reset when queue rule 7 allows it: its next work needs no limited model, and planning waits until no other run plans.
- `docs/TURNS.md` and its test now say two planners, not three.

## 0.8.9 (9 Dec 2026)

Remove a builder's worktree after its pull request is merged. Part of [issue #27](https://github.com/davidteren/better_agentic_skills/issues/27): squash-merged worktrees are still kept, and the move of the open problem to `docs/LEARNINGS.md` waits for a run.

- `scripts/worktree_cleanup.py` removes the worktree and the local branch only when the worktree is clean and every commit is already in the base. Clean also means no ignored file, because `git worktree remove` deletes ignored files with the folder. Dirty, unpushed and unmerged worktrees are kept. It never uses `--force`. It deletes the local branch only while it still points at the commit it checked, so a stale local checkout of the base does not keep it.
- `stale` lists worktrees whose commit is in the base and worktrees with no branch (detached), with their size, and removes nothing. A branch whose remote was deleted is not detected.
- A base that does not exist is an error (exit 2) for `check`, `remove` and `stale`, not a kept or merged worktree. The templates say what the orchestrator does on exit 2, and that exit 1 with "branch kept" means the worktree is gone.
- Every cleanup command quotes its paths, so a project folder with a space stays one argument, and fetches first, also in `RULES.md` and the status skill.
- Exit 2 also covers a failed `git worktree remove` after the check, so the templates tell the orchestrator not to assume the worktree is gone or intact.
- A squash merge is kept, because those commits are not in the base. That is a default to revisit.
- The run skill, the orchestrator templates and `RULES.md` fetch first and call it with `origin/<base>` after a merge, by its full path in the run folder. The close phase lists each worktree of the run that is still there, with the reason from `check`. A main-branch run's summary gets the commands to run after David merges, since the run has stopped by then.
- The status skill reports the stale list once per project, not for each run, and does not remove anything.
- Open problem 1 in `docs/IMPROVEMENTS.md` stays until a run has used this. Then it moves to `docs/LEARNINGS.md`.

## 0.8.8 (9 Dec 2026)

The status skill's cheap model applies when you ask in plain words. Part of #26. `plugins/ba-orchestration/docs/TURNS.md` gains a current-rules index and leaves the November case study as it is. Part of #20.

- `ba-orchestration-status` sets `context: fork` and `background: false`, with `model: haiku` and `effort: low`. A skill's `model` applies only to a typed `/name`, except in a fork, where it is the subagent's model. The fork waits in the same turn. The docs section "Skill model headers" says which skills' headers apply when, from the Claude Code skills docs read on 2026-12-03.
- A fork cannot ask a question and wait, so the detail of one run comes from the argument. The "Back on" line is gone: the parent session never leaves its model.
- If the fork cannot load the session tools, the answer says so. It does not treat a missing session list as a checked live state.
- A test pins the status skill's `context`, `background`, `model` and `effort`.
- Not checked: a real session. That check stays open in #26.
- The fork gets the user's request through `$ARGUMENTS`, and the description tells Claude to pass the project and run when it starts the skill from plain words. Without that, the fork had no way to pick the detail view.
- A run name is all the text after the project, spaces included, not only the next word. The overview's closing example writes the full run folder name.
- The project is the longest project folder name that starts the argument, so a project name with spaces also resolves a run. Before, only the first word was taken as the project.
- The model line names its source: the fork's own system prompt. Before, the skill asked for the model name and forbade reading it.
- `plugins/ba-orchestration/docs/TURNS.md` now names the template sentences a reader should not take from the November case study. Part 1 and Part 2 are unchanged. The complete-plan rule after a usage limit is still not in this version.
- Its merges point no longer says a run rule switch alone allows a merge. It names the owner's approval and the integration-branch gates, and says main-branch mode leaves merges to David.
- The test checks the index's own planner sentence, and that both orchestrator templates still say it.

## 0.8.7 (9 Dec 2026)

Stop prepare on a stale checkout, and warn a run. Closes [issue #36](https://github.com/davidteren/better_agentic_skills/issues/36).

- `scripts/check_checkout.py` fetches the remote and reports `behind:`, `ahead:` (unpushed commits on the main branch), `branch:` and `dirty:`, then, only when it reports a finding, a `main:` line that names the remote ref of the main branch. Exit 0 prints nothing. It asks the remote which branch is the default, so a stale `origin/HEAD` does not win, and it fetches that branch by name, so a single-branch clone is compared with the new default and not an old one. It does not pull or switch. Each git command stops after 120 seconds. SSH batch mode is added to an existing `GIT_SSH_COMMAND` or `core.sshCommand`, and an explicit `BatchMode=no` there is turned into yes. A `GIT_SSH` wrapper is left as it is. Exit 0 is clean and current. Exit 2 means the check did not run. The 120 second limit is a default to revisit.
- Prepare runs it before anything else and stops on a finding. The owner updates the checkout and the check runs again in the same session, or the session reads every project file only from the ref on the `main:` line. The choice goes in `DECISIONS.md`. On a resume, prepare names each code-mapping helper whose output file is missing before it groups or writes the run folder. It reuses maps only when the goal and the source commit both match; other maps are moved aside intact, not deleted. The scratch path `.prepare-scratch/maps/` is a default to revisit. Its name starts with a dot so it is not listed as a run, and prepare copies its maps into the run folder and then deletes it. A helper brief repeats the checkout choice, so a helper does not search a stale checkout.
- A run whose checkout check does not run still tells every planner to read `origin/<base branch>` from `RULES.md` (the integration branch, once it exists), and stops when that ref is not in the clone. Prepare records every finding line in `DECISIONS.md`, including `ahead:` and `dirty:`.
- A run checks the checkout before the dependencies, reports the same findings and continues. It builds in worktrees from the latest remote base branch, and planner briefs are told to read that branch (the integration branch in integration-branch mode) rather than the stale checkout.

## 0.8.6 (3 Dec 2026)

A helper transcript can fill turns and billed tokens on its `runs.jsonl` line. Part of #14.

- `transcript_cost.py` counts one assistant response once, even when the transcript repeats it on several lines, and sums input, cache read, cache write and output tokens. `apply` writes the new part onto the last line with that `helper_id`, and replaces `runs.jsonl` in one step. A fixture transcript covers the count. No real run was read.
- `handback.py` and `transcript_cost.py` share `runs.jsonl.lock` from the read through the write, so a late hand-back is not lost when the billed fields are written. `apply` keeps the file mode of `runs.jsonl`, splits a transcript only on newline, and returns exit 2 when that file cannot be read or written.
- The hand-back rule and the three return schemas say the notice does not supply `turns`. Each line stores the new part of a resumed helper's transcript, and the billed fields are absent from that line until `transcript_cost.py` runs. The script writes the `runs.jsonl` line, not the return file. A helper with no notice uses its session id, and its notice fields stay null. The return schemas say the same. The hand-back step says the line starts with `turns` null and no billed fields. The transcript command quotes its paths, so a run name with a space still works.
- The builder cache lifetime is unchanged. `cacheTtl` is not set. `runs_cost.py` still reports `context_tokens`, not the billed fields.
- Pull requests #37 and #38 claim 0.8.2, #39 claims 0.8.3, #40 claims 0.8.4, and #41 claims 0.8.5. This version is 0.8.6 so it stays ahead of them.

## 0.8.1 (2 Dec 2026)

Fix the run pane after first use.

- The band above the prompt is gone. The status line still shows how many items need you.
- A session that starts while a run is active opens the pane by itself, without the keyboard. `/orch` now brings an open pane forward; before, it only retitled a pane that was open behind another one.
- "Needs you" holds only what stops a run or waits on you. The `## Open (David)` items of `DECISIONS.md` move to a new `open_decisions` list in the snapshot and show as one collapsed card, because the run goes on with its default for each.

## 0.8.0 (2 Dec 2026)

Add a live, read-only run pane.

- A mod in the plugin (`hooks/register.tsx`) adds `/orch`, a pane "Runs" with a tab per run, a summary (groups merged, active helpers, budget, orchestrator lock), what needs you, problems and one card per group with its helpers.
- A status line while a run is live, a band above the prompt while something needs you, and a notification when a group changes state. Each change is notified once per computer.
- A new script, `scripts/run_snapshot.py`, prints one JSON snapshot of every run. It writes nothing. The mod runs it when a run file changes.
- `runs_cost.worklist_groups` also returns each group's status text and title. The cost report does not change.
- The mod makes no GitHub calls and never changes a run. It needs a Claude Code version with mods; other tools ignore it.
- The docs and the website describe recursive self-improvement as coming: a run will learn from its pull request reviews and propose rules, tests and checks. Tracked in [issue #22](https://github.com/davidteren/better_agentic_skills/issues/22). No script changes.
- The docs and the website describe a readiness check as coming: before a run, each issue is rated for enough context to do the work without questions. Tracked in [issue #23](https://github.com/davidteren/better_agentic_skills/issues/23).

## 0.7.0 (2 Dec 2026)

Remove the run guard hook. The hard stops are soft rules now.

- The run guard hook (`hooks/run_guard.py`, `hooks/hooks.json`) and the run marker script (`scripts/run_marker.py`) are removed. A run no longer writes a marker into the repository's git folder.
- The hard stops (no merge into or push to the main branch, no force-push, no tag, no release, no new label, no deleting branches or worktrees the run did not create, no committing the run folder) are rules in each run's `RULES.md`. Every helper follows them. A helper that would need one notes it in its report and continues.
- The six switches in `.ba-orchestration.yml` stay, with the same names. They are now called run rule switches. The prepare skill writes each relaxed rule into the run's `RULES.md` and a line into `DECISIONS.md`.
- `write-project` no longer checks for an active run. `ba_config.py` still refuses a project file that git tracks, so a cloned repository cannot relax the hard stops through a commit.
- To enforce the branch stops for real (push, force-push, merge), use GitHub branch protection or a ruleset. Tags need a tag ruleset. Releases and labels have no such control. The docs say so.

## 0.6.0 (1 Dec 2026)

Set up the orchestration folder and the run guard for each project. Closes item 6 of issue #5 ("projects that push straight to main cannot use the run guard").

- A new skill, `ba-orchestration-setup`, explains why runs need one shared folder, asks where it goes (default `~/Projects/orchestration`), and asks which hard stops the project allows. It confirms, then writes the folder with `README.md` and `QUEUE.md`, and the config files. It runs the dependency check.
- A folder path may not hold a space, a tab, a quote, a backslash, `$` or a backtick (the default folder included), because run commands use it without quotes. Setup adds the `.gitignore` line when git does not ignore the file yet, and refuses a `.gitignore` that is a symbolic link.
- Two config files: the user file `~/.config/ba-orchestration/config.yml` (honours `XDG_CONFIG_HOME`) and the project file `.ba-orchestration.yml` in the main checkout, which setup adds to `.gitignore`. The project file wins over the user file. With no file, nothing changes from 0.5.1.
- `scripts/ba_config.py` reads them with a small YAML subset parser (`key: value`, comments, booleans, strings). An error names the file and the line. It prints the folder (`folder`) and every setting with its source (`show`), and writes the templates (`write-user`, `write-project`, `init-folder`). It never overwrites a file.
- Six guard switches in the project file, all off by default: `allow_push_main`, `allow_merge_main`, `allow_force_push`, `allow_tags`, `allow_releases`, `allow_new_labels`. `gh api` writes stay blocked.
- `run_marker.py write` copies the switches into the marker at the start. The guard reads them from the marker only. A config file that is not valid, tracked by git, or a symbolic link leaves every guard on, with a warning and a note in each block message.
- The guard blocks changes to the project config file and the marker while a run is active, by Bash and by the Write, Edit, MultiEdit and NotebookEdit tools. The hook now matches those tools too. A block message names the switch that would allow the command, and the file.
- The docs and the website say the plugin is built for Claude Code, and why: per-helper models and effort, agent files, resumed helpers and the guard hook. The scripts and the run folder stay portable.
- A refspec that the shell can expand into other refs (`{a,b}`, `?`, `[..]`, `~`, `$`) is blocked as one the guard cannot judge.
- The guard treats a `*` refspec that can match tags as a tag push. Each switch opens only its own rule: a tag pushed onto the main branch still needs `allow_push_main`, deleting the main branch or `--prune` needs `allow_force_push`, and a release that would create or delete a tag also needs `allow_tags`.
- The prepare skill offers setup when no config file exists, and makes the folder with `ba_config.py`. The prepare, run and status skills, the templates and `runs_cost.py` read the folder from the config instead of the fixed `~/Projects/orchestration`.

## 0.5.1 (1 Dec 2026)

Docs, licence and website. No script changes.

- The plugin and the repository have the MIT licence: a `LICENSE` file at the repository root and in the plugin, and `"license": "MIT"` in `plugin.json`.
- The run skill stops when `check_deps.py` cannot read a settings file. It checks for unfilled plugin variables before any script runs. A session-end skill runs only if the computer has one. A sync of the run folders runs only if the user's or the project's rules name one.
- The prepare skill allows at most three planners at the same time, as the `ORCHESTRATOR.md` templates do. It fills the verifier and whole-run rows of the budget table. When the dependency check exits 1, it shows each `enable:` and `warning:` line too. When a settings file cannot be read, it stops with no way to go on, because the run would stop there too.
- The builder agent's review gate starts with the project's author self-check, if it has one, as builder rule 5 in the `RULES.md` template already says. A builder that runs as a subagent still runs that self-check.
- The status skill reads the state files and the lock before the queue, as its own "Sources" section already says.
- The docs are corrected for a public reader. The root README gets a website link, "Before you start", "Your first run", "Update and uninstall" and "What a run will not do". This changelog is new.
- The templates no longer point to a private repository. The run folder README lists `STATE.md`.
- A website for the plugin is in `docs/`, for GitHub Pages.

## 0.5.0 (1 Dec 2026)

Pull request #6: name and check the plugins and tools a run needs.

- A "Requires" section in the plugin README and in each skill names the review plugins and tools a run needs.
- `scripts/check_deps.py` checks them. The prepare and run skills call it at the start, and a run stops when a required item is missing. A section "Skipped review lenses" in `DECISIONS.md` lets a run go on without one.
- A hand-back record lists the tools a helper used (`tools_used`). The check refuses a finished builder record that does not name `ce-code-review` and `fit-review`.
- A builder that runs as a subagent leaves `/ce-code-review` and `/fit-review` to the orchestrator, because the two reviews hang inside a helper.
- `handback.py plan-ready` asks for the "Units and files" table that the verify step reads.

## 0.4.1 (1 Dec 2026)

Part of pull request #3. Corrects the wording of the verifier and the status skill, and names the verifier agent in the layout.

## 0.4.0 (1 Dec 2026)

Pull request #3: verify step, terminal use and free checks.

- A verify step: after a builder opens a pull request, a `ba-run-verifier` helper with a fresh context checks it against the plan. `scripts/plan_coverage.py` compares the files of the pull request with the plan.
- The run and status skills work outside the Claude desktop app, for example in a terminal.
- A sample project and a fixture run folder in `evals/orchestration/`, with checks that start no model.

## 0.3.0 (1 Dec 2026)

Pull request #2: hand-back records, cost report, brief files, run lock and helper state.

- Each helper writes a hand-back record, checked against a schema. The orchestrator makes the `runs.jsonl` line from it with `scripts/handback.py`.
- The cost of each helper is recorded. `scripts/runs_cost.py` prints a cost report. A budget table and a triage file for long builders are added to the templates.
- Each helper gets its brief as a saved file in `briefs/`.
- A run lock (`LOCK`) allows one orchestrator per run. Each helper writes its own state file in `state/`. `scripts/runstate.py` does both.

## 0.2.0 (1 Dec 2026)

Pull request #1: guard orchestrated runs.

- A run guard hook blocks merges, pushes to the main branch, force-pushes, tags, releases and new labels while a run is active. `scripts/run_marker.py` writes and clears the marker that says a run is active.
- The `ba-planner` and `ba-builder` agent files set the model, the effort and a turn cap for each helper.
- At most 3 review fix rounds for a group, and a stop when two rounds in a row make no progress.

## 0.1.0 (30 Nov 2026)

The first version. The marketplace, the plugin manifest, the three skills `ba-orchestration-prepare`, `ba-orchestration-run` and `ba-orchestration-status`, their templates and docs, the tests and CI. The files came from the author's private `better_agentic` repository.

Pull request #4 (1 Dec 2026) changed CI only: the test job runs on Ubuntu 22.04, so Python 3.9 is available.
