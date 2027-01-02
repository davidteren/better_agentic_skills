---
name: ba-orchestration-gate
description: Run the review gate on one head commit and write the gate record. Give it a worktree or a branch, and a base branch. It runs the review lenses in their fixed order, writes one report, and writes a record that says which lenses looked at the commit and which findings are open. The record check then passes only when a record names the head commit, each lens ran or is skipped with a reason, one lens or more ran on that commit, and no P0 or P1 finding is open. Use when the user says "run the gate", "run the review gate", "gate this branch", "review before the pull request", or "/ba-orchestration-gate". With the default `lenses:all`, `/cubic-loop` fixes what it finds and commits, so the head can move and the record names the new head. An orchestrated run calls it before each pull request.
---

# Review gate

Run the review lenses on one head commit, write one report, and write the gate record of that commit. This file is
the only place that holds the order of the lenses. Rules, templates and agent files call this skill and do not
repeat the order. The names come from `ba_config.py`.

## Requires

| Item | Kind | Gives |
|---|---|---|
| compound-engineering | plugin, required | `/ce-code-review` |
| expectation-fit | plugin, required | `/fit-review` |
| cubic | command, required | `cubic review` |
| cubic-loop | user skill, required | `/cubic-loop` in local mode |

With a `review_lenses` list of your own, the gate needs only the items of the lenses in the list, and each
other lens as an installed skill.

A missing item does not stop the gate. The lens that needs it is written to the record as skipped, with the reason.
When a config file cannot be read, the items are not known: the gate stops (step 4). The install commands are in "Requires" in the plugin's `README.md`.

## Inputs

- `worktree:<path>` or `branch:<name>`: what to review. Default: the current folder. With `branch:`, find the
  worktree that holds the branch (`git worktree list`). If no worktree holds it, stop and say so. The gate makes no
  worktree and changes no checkout.
- `base:<branch>`: the base branch of the pull request. Default: the default branch of `origin`
  (`git symbolic-ref --short refs/remotes/origin/HEAD`). Step 1 turns it into `<base>`.
- `plan:<path>`: optional. The plan file that the branch builds. `/fit-review` reads it.
- `mode:full` (default) or `mode:new-commits`. See step 3.
- `lenses:all` (default), `lenses:judging` or `lenses:cubic-loop`. `judging` is the two judging lenses,
  `/ce-code-review` and `/fit-review`. Use `judging` and `cubic-loop` when two sessions share one gate (see "In an
  orchestrated run"). With a `review_lenses` list of your own, `judging` is each lens of the list but
  `/cubic-loop`, and `cubic-loop` is `/cubic-loop` when it is in the list. The name of one judging lens, for example
  `lenses:fit-review`, runs that lens only, and each rule for `lenses:judging` holds for the call. The other lenses get
  no `--ran` and no `--skipped`, so their entries in the record stay.
- `run:<run folder>`: optional, the full path of the run folder. The gate is part of an orchestrated run. The records
  go to `gates/` in that run folder. The scripts still come from the installed plugin.
- `report:<path>`: optional. Where the report goes: a path outside the repository and outside each of its worktrees
  (`git worktree list`). Stop when it is inside one. Default: the `report` field of the record that step 2 finds
  (the record of the head, else the record of `<since>`), so a later call adds to the same report. With no such
  record: `<records folder>/<head commit at the start>.md`.
- `skip:<lens>=<reason>`: optional, one for each lens. A lens that nobody runs for this head. See step 4.

## Rules

- The gate itself makes no commit and changes no file of the repository. `/cubic-loop` edits and commits. Run
  `lenses:all` or `lenses:cubic-loop` only in the session that owns the commits of the branch.
- The two judging lenses start their own reviewer agents, and a subagent cannot start agents. Run `lenses:all` and
  `lenses:judging` only at the top level of a session. A subagent runs `lenses:cubic-loop` only.
  Every other judging lens follows the same rule: only at the top level of a session, and only as a review.
- The judging lenses judge on the model of this session. The record holds that model and effort for each lens.
- Never run `/fit-review` in default interactive mode: it can apply fixes and commit. Ask `/ce-code-review` for
  the review only, with no fix.
- Run `/cubic-loop` in local mode only, also when the branch has an open pull request.
- The record and the report are never inside the repository.

## Steps

`<scripts>` is always `${CLAUDE_PLUGIN_ROOT}/scripts`, the folder of the installed plugin, also when `run:` is given.
Never use `<run folder>/tools/scripts`: each helper of the run can write in the run folder, and these scripts decide
if a pull request opens. `<place>` is `--run "<run folder>"` when `run:` is given, else nothing: the script then takes
the folder from the config files (`<orchestration folder>/<project>/gates`).

First look at this text. If it shows the words `${CLAUDE_PLUGIN_ROOT}` with the dollar sign, the harness did not fill
them: the skill is not loaded from the plugin. Stop, say so, and write no record.

The lenses of this gate: run `python3 "<scripts>/ba_config.py" run-settings --run "<run folder>"` when `run:` is
given, else `python3 "<scripts>/ba_config.py" run-settings --cwd "<main checkout>"` (the main checkout is the first
line of `git worktree list`). Each `lens:` line names one lens. The lines are in the order of the gate. Any exit but
0: stop, give the line, and write no record. The line names the file to fix.

1. **The head.** Go to the worktree. `git status --porcelain` must print nothing. If it prints a line, stop and
   say so: a review of work that is not committed names no commit. Read the head: `git rev-parse HEAD`.
   Then get the base. `<branch>` is the branch name of `base:` without `origin/`.
   - `git remote` lists `origin`: run `git fetch origin "+refs/heads/<branch>:refs/remotes/origin/<branch>"`. `<base>`
     is `origin/<branch>`. When the fetch fails, stop and say so.
   - No `origin`: do not fetch. `<base>` is the local branch `<branch>`. Stop when `base:` is not given.
2. **The record so far.** Run `python3 "<scripts>/gate_record.py" check --repo "<worktree>" <place> --base "<base>"`.
   - Exit 2: stop, and give the `error:` line.
   - The line `folder: <path>` is the records folder.
   - A line `last-recorded: <commit>` names the nearest earlier commit that has a record of this branch. A
     record of another branch does not count. Call it `<since>`. Its record is `<records folder>/<since>.json`,
     and the `report` field of that record is the last report. Then run the check again with `--commit <since>`.
   - A line "the review of the lens <lens> does not start at <base>", in one of the two checks: the base changed after
     that review, or the entry does not say where the review started. A squash merge or a rebase merge of the lower
     branch of a stack also gives this line.
   - No line says "no gate record names the commit": the head has a record already.
3. **The range.**
   - `mode:full`: each lens of `lenses:` reviews the whole branch against the base.
   - `mode:new-commits`: each lens of `lenses:` reviews the commits after the commit that its own `ran` entry names
     (`<seen>..HEAD`). Read the entry in the record of the head, else in the record of `<since>`. An entry that
     names the head: nothing to review for that lens. A lens with no `ran` entry there reviews the whole branch
     against the base: say so in the report.
   - In `mode:new-commits`, each lens of `lenses:` reviews the whole branch in three cases, and the record gets `full`:
     - There is no `<since>` and the head has no record (the first gate of the branch, or a history that was
       rewritten). Reason: "No record names an earlier commit of this branch."
     - The commits that the lens must review add a code file, change more than about 50 lines of code, or change a
       public contract (a skill name, a file format, a schema field). Reason: "The new commits are too large for a review of
       new commits only."
     - A lens of `lenses:` has a line "does not start at" in step 2. Reason: "The base of the branch changed after
       the last review."
   - In these three cases, give the reason in the report and in the reply. With `lenses:all` or `lenses:judging`, add:
     "So the lenses reviewed the whole branch." With `lenses:cubic-loop`, never say that this is a full gate. Add:
     "`/cubic-loop` looked at the whole branch. The judging lenses did not look at the new commits. A top-level
     session must run the gate with `mode:full lenses:judging` on this head." With `run:`, the rule in the
     `ORCHESTRATOR.md` of the run decides if it does.
   - In `mode:new-commits`, when no lens of `lenses:` has something to review, say "nothing new to review" and go
     to step 8. Write nothing, with one exception: when the report now gives the reason why an open finding is not
     valid, add that to the report and write the record with the new `--open` counts and with no `--ran` and no
     `--skipped`. A second exception: with `lenses:cubic-loop`, when `/cubic-loop` is not in the list or is in `skip:`, and the head
     has no record, run no lens and do steps 6 and 7 with `--since` and with no `--ran`, so the head gets its record.
4. **The lenses that can run.** Run `python3 "<scripts>/check_deps.py" --cwd "<main checkout>"` (the main checkout
   is the first line of `git worktree list`). With `run:`, add `--run "<run folder>"` to the command. A `not needed:`
   line is not a problem. A `missing:` line that gives only a stage skill names no lens and skips no lens. When
   the line also gives "the review lens", it names that lens. Exit 1 with
   `missing:` lines is expected here, and it does not stop the gate. For each `missing:` line, the lens of `lenses:` that the item gives is skipped with the reason
   `not installed: <item>`, plus the note in square brackets when the line has one (for example "installed but
   turned off in the settings"). A line `warning: cannot read a config file`, or any exit but 0 and 1: the items
   are not known. Say the line, write no record, and stop. A lens in `skip:` does not run and gets a skipped
   entry with its reason, also when it is outside `lenses:`. Give `skip:` only for a lens that nobody runs for this
   head (in a run: a lens that `DECISIONS.md` waives or that a routine group leaves out), never for a lens that the other session runs. Any other
   lens outside `lenses:` gets no entry from this call.
5. **Run the lenses, in this order.** Right before you start each lens, and right after it ends, run
   `date -u +%Y-%m-%dT%H:%M:%SZ` and keep the two times for step 7. Do this for every round, also when the skill of
   the lens is loaded already. First run the project's author self-check, if the project's rules name one.
   With `run:` and `lenses:judging` or the name of one judging lens, do not run it: the builder ran it before its first return. It is not a lens of the
   record. Write its result in the report.
   Each judging lens has one findings file, next to the gate report:
   `<report path without .md>-<first 7 characters of the head>-<lens>.md`. `<lens>` is the name of the lens. The
   file of `/fit-review` ends in `.json`. When that file exists, put the lowest number that is not used yet (`-2`,
   `-3` and so on) before the ending: never write over an earlier review.
   1. `/ce-code-review` on the range, with no `mode:`. Review only, no fix. It writes `report.md` in the run folder of
      the review: the absolute path that the review makes at its start, not `<run folder>` and not the current folder.
      Copy that file to the findings file with `cp`, with both paths in full. Do not use `mode:agent`: its answer
      repeats each finding in full, and that answer stays in this session.
   2. `/fit-review mode:agent` on the range, with `out:<findings file>`, and with `plan:<path>` when a plan is given.
      In `mode:new-commits`, also pass `prior:<path to the last report>`: the `/fit-review` file that the last gate
      report names. Before that call, set the `status` of its findings: `fixed <sha>` for each one that a commit
      fixed, and `declined: <reason>` for each one that the report calls not valid. Change nothing else in that file:
      `prior:` reads only the findings with such a status.
   3. `/cubic-loop` in local mode. For new commits only, tell it to review against `<seen>` as the base. It fixes
      what it finds and commits, so the head can move.

   With `lenses:all`, write the record (step 7) one time after the last judging lens, for the head that the
   judging lenses saw. Then, when `/cubic-loop` is in the list, run it and write the record again.

   After each judging lens that finished, check that its findings file is there. If it is not, write the full result
   of the lens to it yourself. Do not repeat the findings in a message. `/cubic-loop` has no findings file: it fixes
   what it finds, and the report holds the rest.

   Run only the lenses of the list. The order is the order of the `lens:` lines. A lens that is not one of the
   three above runs at its place among the judging lenses: call `/<lens>` on the range, with the plan path when a
   plan is given, and with the path of its findings file. Tell it to write its full result there, and to answer with
   the number of findings, the worst priority and the path. Review only: tell it to change no file of the repository
   and to make no commit. `/cubic-loop` runs last.
   Save the output of `git rev-parse HEAD`, `git symbolic-ref --quiet --short HEAD` and `git status --porcelain` of
   the worktree before such a lens, and compare all three with the state when it ends. If one differs, the lens
   changed the branch or the working tree: undo nothing, write no record, say what changed, and stop. No lens reviewed that change.

   With `lenses:judging` when the list has no judging lens: run no lens and write no record. Say that the list
   has no judging lens. With `lenses:cubic-loop` when `/cubic-loop` is not in the list: run no lens. Do steps 6
   and 7, with `--since` and with no `--ran`, so the head gets its record.

   A lens that starts and does not finish (an error, a time-out, a quota, a `/ce-code-review` answer that gives a
   reason and no report or says that all its reviewers failed, a result with the `status` `failed` or `degraded`,
   or a `/fit-review` result with a `failed` in `coverage.lens_status`) did not run and is not skipped. Give it no
   `--ran` and no `--skipped`: give `--unfinished <lens>` in step 7. Write its error in the report, run and write
   the other lenses, and say in the reply that the gate has not passed. The check refuses until the lens runs.
   With `lenses:judging`, do not run the lens again inside this call: the session that needs the result makes the
   whole call again, one time. A result with the `status` `skipped` looked at nothing: give no `--ran`, give
   `--skipped "<lens>=<the reason in the result>"`, and say it in the reply.
6. **Count.** For each lens that ran, count its findings by priority: P0, P1, P2, P3. If a lens uses other words,
   use critical for P0, high for P1, medium for P2 and low for P3, and say so in the report. Then count the open
   findings over all lenses. A finding is open until a commit fixes it, or until the report gives the reason why
   it is not valid. In every mode, when the head or `<since>` has a record, start from the open findings of the
   last report, and say for each one if a later commit fixes it. A call that runs one lens only keeps the open
   findings of the other lenses: it never sets an open count to zero by leaving those findings out.
7. **Write the report, then the record.** If the report file exists, keep its text and add a new section at the end.
   The section holds: the date, the model and the effort; the repository, the branch and the base; the mode and the
   range; the head at the start and the head at the end; one line for each lens (ran with its counts and, for a
   judging lens, the path of its findings file, or skipped with the reason, or not finished with the error and, when
   it has one, the path of its findings file, or not part of this call); a table of the open findings (priority,
   lens, file and line, the finding in one line, and the findings file of a judging lens); and the findings that are
   fixed or not valid, with the reason. The full text of a judging finding stays in its findings file.
   Give an open finding of `/cubic-loop` in full, because it has no other file. Then:

   ```sh
   python3 "<scripts>/gate_record.py" write --repo "<worktree>" <place> --base "<base>" --mode <full or new-commits> \
     --ran "<lens>=<P0>,<P1>,<P2>,<P3>" --time "<lens>=<start>,<end>" --skipped "<lens>=<reason>" --unfinished "<lens>" \
     --open "<P0>,<P1>,<P2>,<P3>" --model "<model>" --effort <effort> --report "<report path>"
   ```

   Give one `--ran` for each lens that ran in this call, with one `--time` for it. Write the two times in the
   command as they are, not as shell variables: `gate_cost.py` finds the review by that text. With no time for a
   lens, leave its `--time` out. Give one `--skipped` for each skipped lens and one
   `--unfinished` for each lens that did not finish. The lens names are `ce-code-review`, `fit-review` and
   `cubic-loop` by default. With a list of your own, they are the names of the `lens:` lines. When the
   head at the end has no record, add
   `--since <commit>`: the new record then starts with the lens entries of that record. `<commit>` is the head
   at the start when that head has a record now (step 2 found one, or the first write of step 5 made one). Else
   it is `<since>` of step 2. With no such commit, add no `--since`. Exit 1 or 2: the gate
   has not passed. Give the line that the script printed.
8. **Check and reply.** Run the check of step 2 again, with `--base`. Reply with: `passed` or each `refused:` line,
   each `skipped:` line, each `note:` line (a lens that looked at another commit), the open counts, the report path,
   the record path, and the model and effort. For each lens that ran, give the number of findings, the worst priority
   (`none` with no finding) and the path of its findings file (`/cubic-loop` has none). Put no finding in the reply:
   the report holds them. When the check refuses for open findings, the session that owns the commits fixes the P0
   and P1 findings, commits, and runs the gate again with `mode:new-commits`. With `lenses:judging`, change nothing:
   give the session that owns the commits the report path, not the findings. There the line "the record
   has no entry for the lens cubic-loop" is expected (only when `cubic-loop` is a lens of the list), because the
   other session adds that lens. When the check refuses a lens name, the list came from the file of the `source:` line.

   When the check refuses with "no lens looked at this commit", each review in the record is of an earlier commit, and
   a lens must run on this head. In an orchestrated run, a builder that runs as a subagent pushes the head and returns:
   the orchestrator makes the judging call again. With the pull request open, the builder first finishes builder rule 7
   (CI and the review threads), and then returns. Outside a run, run the gate again on this head at the top level of a
   session, with a lens that is not skipped.

## In an orchestrated run

Two sessions share one gate, because a builder subagent cannot run the judging lenses and the builder owns every
commit. Both pass `run:<run folder>`. The first call names the `report:` path, and each later call takes that
path from the record, so both add to one report and one record. Builder rule 5 in the `RULES.md` of the run gives each
call in full.

1. The orchestrator, at the top level, on the model that the run rules name, makes the judging call (`mode:full
   lenses:judging`). It sends the builder the path of the gate report, not the findings. With no judging lens in the run, the
   orchestrator makes no judging call.
2. The builder reads the findings in the report and in the findings files that it names, applies them and commits.
   Then it makes the builder call (`mode:full lenses:cubic-loop`). It
   adds `skip:<lens>=<reason>` for each lens that `DECISIONS.md` waives. In a routine group, both calls add
   `skip:<lens>=routine group` for the lenses that the group leaves out ("Routine and full groups" in `RULES.md`).
   The judging lenses did not look at the commits that apply the findings. The record says so: each lens entry
   holds the commit that the lens looked at. With no `cubic-loop` in the run, the builder call runs no lens and
   writes the record of the builder's head.
3. Before each later push of fixes, the builder makes the later-commit call (the same call with `mode:new-commits`). Then
   it pushes the head that the record names. With no `cubic-loop` in the run, each later-commit call does the same:
   no lens, and the record of the new head. The record check refuses that head with "no lens looked at this commit", so
   the orchestrator runs the judging lenses on it (item 4).
4. The orchestrator runs the record check before it opens the pull request, and again when the builder returns with the
   pull request open. When no lens looked at the pushed head, or when the commits after the judging reviews are large
   (the limit of step 3), it makes the judging call a second time. "When a helper hands back" in the `ORCHESTRATOR.md`
   of the run holds that rule. With `lenses:cubic-loop`, the limit of step 3 only makes that lens review the whole
   branch: the orchestrator's rule decides if the judging reviews run again. If `ORCHESTRATOR.md` has no bullet "The
   judging reviews, a second time", the run was prepared before 0.11.2: run no second judging call, and follow its own
   rules for a check that refuses. One exception: when its `RULES.md` has the section "Routine and full groups", the
   group is routine, and no lens looked at the pushed head, make the judging call one more time on that head, with the
   same `skip:`. Its rules name `tools/scripts/gate_record.py`: run the check with
   `<scripts>/gate_record.py` in its place. When still no lens looked at the pushed head of such a run, write in
   `reports/SUMMARY.md`: "in a session on the gate model and effort, run the gate at the top level on <head> with base:<base branch> lenses:judging
   run:<run folder>". Add `skip:<lens>=<reason>` to that text for a judging lens that `DECISIONS.md` waives. When it
   waives each judging lens, name no gate call: write that the owner must take back one waiver first. In a routine
   group, also add it for each judging lens that the group leaves out.

## The check before a pull request

```sh
python3 "<scripts>/gate_record.py" check --repo "<worktree>" <place> --base "<base>" [--commit <commit>]
```

- Exit 0: a record names the commit, it holds each lens as ran or as skipped with a reason, one lens or more ran on
  that commit, each review starts at the base or at an earlier commit of it, and no P0 or P1 finding is open. `<base>`
  is the base of the pull request, also when it changed after the review.
- Exit 1: refused. Each `refused:` line gives one reason. Open no pull request.
- Exit 2: the check did not do its work. Open no pull request.

The plugin ships no hook that calls the check. The plugin's `README.md` shows how your own hook can call it before
`gh pr create`.
