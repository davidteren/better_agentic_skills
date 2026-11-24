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

## Tooling

1. **Session-end always runs.** A hook for the script parts (stats), and a check that runs the full skill when a pull request is merged.
2. **Sync the global setup between computers** (`ba-global-sync`): built on 24 Nov 2026, see `LEARNINGS.md`. Still to try: run it on the second computer, and let `apply` install plugins, hooks and MCP servers (today it prints the steps).
3. **The orchestrator commits its run folder** at each phase end, not only at the run end.
4. **A retrospective across runs:** read every `runs.jsonl` and `RETRO.md` on every computer, and write the patterns here.
5. **Status for helpers:** show the group each running helper works on.

## Naming

Skills for the global setup use `ba-global-`. Skills for orchestrated runs use `ba-orchestration-`.

Open: `ba-global-systems` (the old `ba-machines`) has one job that overlaps with `ba-global-sync`: compare the installed plugins, skills and MCP servers. Point that job to `ba-global-sync`. The skill is also in `.claude/skills/`, so it works only inside this repository. Move it to `plugins/better-agentic/skills/` if it must work elsewhere.

Done on 25 Nov 2026: `ba-machines` is now `ba-global-systems`. Run folders written before that day keep the old name in their text.

Done on 25 Nov 2026: `belief-audit` is now `ba-user-beliefs-audit`.
