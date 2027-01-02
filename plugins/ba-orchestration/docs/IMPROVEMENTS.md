# Orchestrated runs: improvements to try

Ideas that are not built, or built and not yet used by a run. Move one to `LEARNINGS.md` when a run has tested it. Each idea says what, why, and how to test it.

Open design choices from the first run are in [issue #5](https://github.com/davidteren/better_agentic_skills/issues/5).

## A readiness check for each issue (built, not yet used by a run)

Built as a step of the skill `/ba-orchestration-prepare`, the script `readiness.py` and a rule for planners. No run has used it yet.

- What: before grouping, the prepare step rates each issue: `ready`, `ready with defaults` (each gap gets a default in `DECISIONS.md`), or `not ready`. It looks at the goal, the acceptance criteria, how to reproduce a defect, the area of code, the decisions needed and the links. A `not ready` issue stays out of the run, with the exact missing facts. `readiness.py check` refuses a table that does not fit the groups or the decisions. The planner checks its group again, and the retro counts the gaps that prepare did not see.
- Why: a run never stops to ask. A vague issue makes the run guess, and a wrong guess costs a full plan, build and review cycle.
- Open: a model has not rated the fixture items in `evals/orchestration/readiness/`. That needs a paid run ([issue #30](https://github.com/davidteren/better_agentic_skills/issues/30)).

## Recursive self-improvement (built, not yet used by a run)

Built as the skill `/ba-orchestration-learn` and the script `learn.py` ([issue #22](https://github.com/davidteren/better_agentic_skills/issues/22) and [issue #54](https://github.com/davidteren/better_agentic_skills/issues/54)). No run has used it yet. This is a core part of the flow, not an extra.

- What: in the last phase, the run collects every review finding of its pull requests (bots, local review lenses, verifier reports, owner comments). It groups the findings that repeat, in this run and in earlier runs. For each, it proposes the cheapest lasting fix: a test, a lint rule, a line in the project's agent rules, a CI or branch-protection check, or a change to the plugin's templates and agent files.
- Why: a finding that reviewers catch twice should not need a third catch. Fewer findings mean fewer fix rounds, which are a large part of the cost of a run.
- Safety: the run only proposes. It writes the proposals to a "Proposed improvements" section in `reports/SUMMARY.md`. The owner accepts each one, and it lands as a normal pull request. A proposal never weakens a guard or a hard stop.
- Reuse: an accepted project lesson goes to `/ce-compound`. The skill never runs `/fit-from-pr-learnings`, because that skill cannot run unattended. The owner can run it.
- Still open: a count of the themes over projects and computers, and a pull request with more than 50 pages of one list ([issue #122](https://github.com/davidteren/better_agentic_skills/issues/122)).

## Evals

1. **Compare the batch-branch flow with the standard flow.**
   - What: cheap builds onto one batch branch, then one full review on the strongest model.
   - Why: it removes the review of each item, which is the largest cost after planning.
   - Test: in one run, give two groups of like size and risk one flow each. Compare the cost per merged item, the wall time, the findings before and after the merge, the fix rounds, and the defects found later. Source: `runs.jsonl` and `reports/RETRO.md`.
2. **Plan detail against build model.**
   - What: how much plan detail lets the middle tier at `low` build correctly.
   - Test: build the same group twice from one plan, on two tiers. Compare the review findings.
3. **Decisions the owner changed.**
   - What: of the choices a run took, how many did the owner change before the merge.
   - Why: it measures if "never ask" costs rework.
4. **A fixed test run.** A small sample project with known items, to check the skills after each change to them.
   - Built: the sample project, the fixture run folder and the free checks are in `evals/orchestration/`. The paid run is not done yet.

## Tooling

1. **A run always closes cleanly.** The lock is released, also when a session dies.
2. **The orchestrator copies its run folder to a record repository** (never the project's repository) at each phase end, not only at the run end.
3. **A retrospective across runs:** read every `runs.jsonl` and `RETRO.md` on every computer, and write the patterns here.
4. **Status for helpers:** show the group each running helper works on.

## Open problems

1. **Old worktrees are not cleaned up.** Each builder adds a git worktree, and it stays after the session ends. On 25 Nov 2026, the author's old worktrees took 760 MB.
   - Built, not yet used by a run: `scripts/worktree_cleanup.py` removes a worktree only when it is clean (no changed, untracked or ignored file) and its commits are in the base. The status skill lists stale ones. Move this problem to `LEARNINGS.md` after a run has used it.
   - Never remove a worktree with uncommitted or unpushed work. A squash merge is kept until that default is revisited.
2. **The strongest model's usage limit stops planners.** On 24 Nov 2026 the limit stopped three planners of one run and one of another, with a reset 5 days later. Two runs at the same time, each with up to three planners at `high`, is too much.
   - Ideas: one run at a time in the planning phase. At most two planners. Plan the risky groups first. Fall back to one tier lower at `high` for a group with low risk.
   - Written in 0.8.3: the two-planner cap, the "Plan fallback" column, the finished-plan rule and `runstate.py limit`. Move this to LEARNINGS.md after a run has hit a limit and resumed.
3. **A session cannot read another session's last message reliably.** The status skill uses file changes and activity times for this reason. A run must write its state to its run folder, not only to its chat.

## Naming

Skills for orchestrated runs use `ba-orchestration-`.
