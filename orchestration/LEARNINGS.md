# Orchestrated runs: learnings

Newest first. One entry for each run or each finding. Each entry says what happened, why it matters, and what changed. A finding from a run links to its `reports/RETRO.md`.

Label each entry: **confirmed** (seen in a finished run) or **assumed** (a design choice that no run has tested yet).

## 2026-11-24: setup day (m1)

- **confirmed: a session in a git worktree cannot write to its base checkout.** Claude Code refuses Write and Edit there, also for a git-ignored folder, and has no setting to allow a path. Run folders moved out of the project's `wip/` for this reason.
- **confirmed: do not link the run folders into a repository.** For one hour the live folder was a link into `machines/m1/orchestration/`. That brings the worktree write block back for every run on that repository. The live folder is plain again, and a script copies it into the repository.
- **confirmed: "is the session running" is not a health signal.** An orchestrator is idle while its helpers work. The status skill said "stopped" for two healthy runs. It now uses the last activity time and the newest file change.
- **confirmed: on a public repository the runners are free, and the review bots are the cost.** Measured on mutineer: 535 CI runs in 30 days, 78% replaced by a later push, and the cubic quota at 24,515 of 100,000 lines after 3 days.
- **confirmed: an earlier run of this pattern opened 9 pull requests in one night** from finished plans (mutineer 1.10.0, round 2).
- **assumed: a cheaper model at `medium` builds risky code well from a detailed plan.** The first mutineer runs test this.
- **assumed: a run that never asks produces decisions the owner accepts.** Count the changed decisions after each run.
- **confirmed: a status view with every group and issue is too much.** The owner wants one line per run first, and detail only on request.
