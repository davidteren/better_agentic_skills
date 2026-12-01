# Orchestrated runs: improvements to try

Ideas that are not built. Move one to `LEARNINGS.md` when a run has tested it. Each idea says what, why, and how to test it.

## Evals

1. **Compare the batch-branch flow with the standard flow.**
   - What: cheap builds onto one batch branch, then one full review on the strongest model.
   - Why: it removes the review of each item, which is the largest cost after planning.
   - Test: in one run, give two groups of like size and risk one flow each. Compare the cost per merged item, the wall time, the findings before and after the merge, the fix rounds, and the defects found later. Source: `runs.jsonl`, `reports/RETRO.md`, the session stats file.
2. **Plan detail against build model.**
   - What: how much plan detail lets the middle tier at `low` build correctly.
   - Test: build the same group twice from one plan, on two tiers. Compare the review findings.
3. **Decisions the owner changed.**
   - What: of the choices a run took, how many did the owner change before the merge.
   - Why: it measures if "never ask" costs rework.
4. **A fixed test run.** A small sample project with known items, to check the three skills after each change to them.
   - Built (davidteren/better_agentic#123): the sample project, the fixture run folder and the free checks are in `evals/orchestration/`. The paid run waits for the owner's yes.

## Tooling

1. **Session-end always runs.** A hook for the script parts (stats), and a check that runs the full skill when a pull request is merged.
2. **Sync the global setup between computers** (`ba-global-sync`): built on 24 Nov 2026, see `LEARNINGS.md`. Still to try: run it on the second computer, and let `apply` install plugins, hooks and MCP servers (today it prints the steps).
3. **The orchestrator commits its run folder** at each phase end, not only at the run end.
4. **A retrospective across runs:** read every `runs.jsonl` and `RETRO.md` on every computer, and write the patterns here.
5. **Status for helpers:** show the group each running helper works on.

## Open problems

1. **Old worktrees are not cleaned up.** A session's git worktree stays after the session is archived or deleted. On 25 Nov 2026, `~/Projects/claude_worktrees/` held 760 MB: 14 worktrees for mutineer, 3 for miela_next, 2 for better_agentic. Each orchestrator helper adds one. Ideas: the session-end skill removes a merged worktree (it does this only when it runs); the run skill removes each builder's worktree when its pull request is merged; a weekly check lists worktrees whose branch is merged or whose session is gone. A skill `ba-worktrees` exists in `.claude/skills/` and is not committed yet. Never remove a worktree with uncommitted work.
2. **The strongest model's usage limit stops planners.** On 24 Nov 2026 the limit stopped three planners of one run and one of another, with a reset 5 days later. Two runs at the same time, each with up to three planners at `high`, is too much. Ideas: one run at a time in the planning phase; at most two planners; plan the risky groups first; fall back to one tier lower at `high` for a group with low risk.
3. **A session cannot read another session's last message reliably.** The status skill uses file changes and activity times for this reason. A run must write its state to its run folder, not only to its chat.

## Naming

Skills for the global setup use `ba-global-`. Skills for orchestrated runs use `ba-orchestration-`.

Open: `ba-global-systems` (the old `ba-machines`) has one job that overlaps with `ba-global-sync`: compare the installed plugins, skills and MCP servers. Point that job to `ba-global-sync`. The skill is also in `.claude/skills/`, so it works only inside this repository. Move it to `plugins/better-agentic/skills/` if it must work elsewhere.

Done on 25 Nov 2026: `ba-machines` is now `ba-global-systems`. Run folders written before that day keep the old name in their text.

Done on 25 Nov 2026: `belief-audit` is now `ba-user-beliefs-audit`.
