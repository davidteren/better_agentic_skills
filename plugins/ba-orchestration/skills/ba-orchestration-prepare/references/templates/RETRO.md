# <project> <run name>: retro

Written <date> by the orchestrator (<model>, effort <effort>). Sources: `runs.jsonl`, `reports/`, and the cost report `tools/scripts/runs_cost.py`, and the review step report `tools/scripts/gate_cost.py`.

## What worked

- <one line per point>

## What cost the most

Cost per merged item:

| Group | Items | Context tokens per item | Tool uses per item | Minutes per item |
|---|---|---|---|---|

The three most expensive helpers:

| Group | Role | Model | Context tokens | Tool uses | Minutes | Partial |
|---|---|---|---|---|---|---|

Orchestrator session: <turns n, billed input n, cache read n, cache write n, output n, asked <model>, ran <ran_models>; or "not recorded, <why>">. Not counted: the turns after the line was written, the child agents of the gate reviews and each other subagent, an earlier session of a resumed run, and compaction requests.

Helpers that passed a cap in the "Budget" table: <list, or "none">.

The usage limit: how many hours did the limit cost? <hours from the limit stop to the next start, the model, and which groups waited; or "no limit stop">.

Verify step: for each verifier line in `runs.jsonl`, the group, the verifier's context tokens and the changed lines (additions plus deletions) at the `head` of that line, not at the last commit of the pull request. Count them with `gh api "repos/<repository>/compare/$(gh pr view <number> --repo <repository> --json baseRefOid --jq .baseRefOid)...<head>" --jq '[.files[].changes] | add'`: <group: n context tokens ("not recorded" if `context_tokens` is null), m changed lines ("not recorded", without the command, if `head` is null), or "no verify step">. For a line with `prs`, run the count for each entry with its `pr` and its `head`, add the results, and write "m changed lines in k pull requests". The "One verifier" cap in the Budget table still holds: name each verifier that went over it. Only the relation between the tokens and the changed lines has no limit yet. These numbers are there to set the cap from measured runs.

Top-level reviews: for each group, the sum of the context tokens of the review agents, from the note of the group in `WORKLIST.md`: <group: n context tokens, under or over the row "The reviews of one group" of the "Budget" table, or "not recorded">. If the worklist has no such row, give the sum only.

Review steps: copy each line under "retro lines" of `tools/scripts/gate_cost.py`, also the line "partial" and the line "cubic CLI" when it prints them: <lens: runs n, minutes n, tokens n>. When the script prints "not measured", or ends with an error, write "not measured: " and the reason it gives. The lines cover the review lenses of the run only: the plan checks of a planner and the verify stage are not in them. The tokens are all tokens of the requests of the step and of the helpers it started (input, cache write, cache read, output). Tokens are not money. The line "Top-level reviews" above counts only the context tokens of the review agents, so the two numbers differ.

## Hand-backs

`runs.jsonl` lines written by the orchestrator: <n> of <total>. For each one: the group, the role, and why the helper left no valid record.

## Briefs

Which brief was too vague? Quote it.

- <the brief file, the quoted words, and what the helper did because of them; or "none">

## Missing tests

Review findings that asked for a missing test: <n> of <total> findings. For each group: <group: n of m, or "not counted, <why>">. Count the valid findings of every review of the group (the review gate, the review bots, the project's own reviewer), from `reports/<group>-gate.md` (the open findings and the fixed ones), `reports/<group>.md` and the review threads of its pull request. Count a finding one time, also when two reviewers made it. With no review findings, write "0 of 0".

## Project reviewer

Findings of the project's own reviewer for each pull request: <pull request: reviewer: n, or "not started, <why>", or "no answer", or "not reported", or "the project has no reviewer">. Take each one from the "Project reviewer" lines in `reports/<group>.md`.

## GitHub writes

Writes in `github-writes.jsonl`: <n>. Writes from the account of the run that the file does not hold, on an item of this run: <one line for each: the kind and the URL, or the pull request, the name and the time of a label or a review request on it; or "none"; or "not compared, <why>">. On another item, where the owner or another session can be the writer: <one line for each, or "none", or "not compared, <why>">. Not read in full: <each `cut:` line; or "none"; or "not compared, <why>">. When `compare` did not run, neither of these two is "none". Never compared: a close, a reopen, a removed label, a changed base, a resolved thread, an earlier edit of a text that was edited again, a write on another tracker. Broken lines of the file, left out of the comparison: <each `skipped:` line; or "none">. Make the lists with the commands in "GitHub writes" in `ORCHESTRATOR.md`. If that file has no such section, write "not compared, the run was prepared before version 0.8.17". If the section has no `compare` command, write "issues, edits, merges and review texts not compared, the run was prepared before version 0.11.6".

## Decisions

Choices the run took: <n>. Kept: <n>. Changed: <n>. Not read: <n>. Parked choices: <n>.

- <for each changed choice: the group, what the owner changed, and what the change cost in rework; or "none">

Readiness gaps that the planners found: <n>. Count the `open_questions` entries that start with "readiness gap: " in the planner lines of `runs.jsonl`. Count each different entry one time for each group. For a group whose planner did not write its own line (`written_by` is not `helper`), write "not recorded". These are gaps that prepare did not see.

- <for each gap: the group, the item and the point; or "none">

## What to change next run

Start each line with `plugin:` (a change to the plugin or to how a run works) or `project:` (a change to the project that the run built). The learn skill (`/ba-orchestration-learn`) reads these lines.

1. <plugin or project>: <one line per change>
