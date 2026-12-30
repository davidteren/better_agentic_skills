# Orchestrated runs: learnings

Newest first. One entry for each run or each finding. Each entry says what happened, why it matters, and what changed. A finding from a run names the run and the date. Its `reports/RETRO.md` stays in the local run folder.

Label each entry: **confirmed** (seen in a finished run) or **assumed** (a design choice that no run has tested yet).

**A note for public readers.** These entries are history from the author's own runs and setup in November 2026. Some names in them are private:

- "The owner" is the author of the plugin. `m1` is one of the author's computers.
- `better_agentic` is the author's private repository. A public reader cannot open it. These names belong to it: issue numbers with no repository name (such as #37), rule numbers (such as "rule 1") and goal ids (such as G4). The radar, the `machines/` paths, `private/`, `share.machine_name()` and the sync script belong to it too.
- `ba-global-sync`, the gate hook and the "global rules" are the author's private setup. This plugin does not ship them. The session-end skill is in the `ba-utils` plugin of this repository.
- mutineer is the author's public project ([davidteren/mutineer](https://github.com/davidteren/mutineer)). "mutineer #569" and "#565" are its pull requests. `v2.0` and `1.10.0` are its runs.

## 2026-11-25: first night (m1)

- **confirmed: the usage limit on the strongest model is the real ceiling.** Two runs started together. Their planners at `high` used the limit in a few hours, and it resets 5 days later. One pull request was open and green by then (mutineer #569), and one group was in build.
- **confirmed: a draft pull request starts no CI job and no cubic review.** Proved on mutineer #565. A second "ready" costs a full cubic review.
- **confirmed: the owner's hook that stops the opening of a pull request without a gate record also stops a draft.** The draft-first flow needs that hook changed.

- **confirmed: a plain archive is not a session end.** An agent archived three sessions with the archive tool, then told the owner to archive a fourth from the sidebar, because the tool's refusal message suggests that. None of them ran the session-end skill, so their stats, memory save and worktree removal were skipped. The rule is now in the owner's global rules and in the run skill: end a session with the session-end skill, in that session.
- **confirmed: a run's session must write its state before it ends.** Ending all sessions showed that a resume depends on `WORKLIST.md`, `STATE.md` and `QUEUE.md` being true at that moment. The session-end skill now does this first for an orchestrator, a planner or a builder.
- **confirmed: ask a session before you end it.** An orchestrator that looked idle had two builders with unsaved code. A message to the session gave the true state in one turn.
- **confirmed: the status skill reported stale state.** It read `WORKLIST.md` and `QUEUE.md`, which the orchestrator updates only when a helper ends. A group showed `building` while its builder waited on CI for an open pull request. Helpers that run inside the orchestrator session are also not in the session list. The status skill now reads each run session's last messages and the open pull requests, and says the age of each source. The run skill now updates the worklist at more moments and writes a `STATE.md`.
- **confirmed: a status line from a file led to a wrong reason.** An agent said "builders can still work" from worklist rows, without a check of the sessions. Read the live state before you say what a run does.

## 2026-11-24: `ba-global-sync` build (m1)

One brief, built outside an orchestrated run: a plan on Fable 5.2 at `high`, a build on Opus 5.5 at `medium`.
Report: `machines/m1/orchestration/global/2026-11-24-ways-of-working/reports/global-sync.md`.

- **confirmed: a plan with function names, data shapes and a numbered test list lets the cheaper model build without questions.** Opus 5.5 at `medium` wrote 1,033 lines and 21 tests in 7 minutes (173,000 tokens). All tests passed on the first return. The planner's review found 2 gaps, and both were gaps in the plan, not in the build.
- **confirmed: put the behaviour in the script, and keep the skill short.** In the skill tests, 2 of 3 cases scored the same with and without the skill (6 of 6 and 5 of 5), because the script prints the backup path, the by-hand steps and the conflict rule. The skill made the difference only where the order of steps matters (6 of 6 against 3 of 6).
- **confirmed: a worktree session has no `private/` folder,** so `share.machine_name()` gives the host name there and not the short name. Run the tools that write `machines/<name>/` from the main checkout.
- **confirmed: a test of a skill that changes `~/.claude` needs a sandbox.** `CLAUDE_CONFIG_DIR` points the script at a made-up Claude folder, and a bare git remote takes the pushes. Six test runs changed nothing in the real setup.
- **confirmed: "copy the folder in full" also copies what the owner forgot is in it.** The first snapshot pushed a client proposal that sits in a skill's `assets/` folder. A scan had counted 43 skills that name a project folder, and the planner copied them anyway because the brief said so. The owner found the file the next day. Next time: list each non-instruction file (HTML, PDF, image, config) before the first push, and ask.
- **confirmed: a tool that pulls its own repository runs the old code for that run.** The snapshot pulled a commit that changed the tool, then ran with the version it had loaded. Run it a second time after a pull that changes `tools/`.
- **assumed: copied rule sections stay equal on every computer.** A shared file with sections that the sync copies was chosen over an include, because only Claude Code reads an include. No second computer has run the sync yet.

## 2026-11-24: setup day (m1)

- **confirmed: a session in a git worktree cannot write to its base checkout.** Claude Code refuses Write and Edit there, also for a git-ignored folder, and has no setting to allow a path. Run folders moved out of the project's `wip/` for this reason.
- **confirmed: do not link the run folders into a repository.** For one hour the live folder was a link into `machines/m1/orchestration/`. That brings the worktree write block back for every run on that repository. The live folder is plain again, and a script copies it into the repository.
- **confirmed: "is the session running" is not a health signal.** An orchestrator is idle while its helpers work. The status skill said "stopped" for two healthy runs. It now uses the last activity time and the newest file change.
- **confirmed: on a public repository the runners are free, and the review bots are the cost.** Measured on mutineer: 535 CI runs in 30 days, 78% replaced by a later push, and the cubic quota at 24,515 of 100,000 lines after 3 days.
- **confirmed: an earlier run of this pattern opened 9 pull requests in one night** from finished plans (mutineer 1.10.0, round 2).
- **assumed: a cheaper model at `medium` builds risky code well from a detailed plan.** The first mutineer runs test this.
- **assumed: a run that never asks produces decisions the owner accepts.** Count the changed decisions after each run.
- **confirmed: a status view with every group and issue is too much.** The owner wants one line per run first, and detail only on request.

## 2026-11-23 to 25: UI and UX skill bake-off on one client status page (m1)

Not an orchestrated run. One session made a single-page status briefing for a client meeting, then ran 11 UI and UX skills over it one after another, one version each. Each version, its findings, changes, rejected advice and a value rating are kept in the owner's private client repo (not named here, rule 1). Helps G4: it gives evidence for keep or remove decisions on installed skills.

- **confirmed: one shared brief file and one shared log file make a chain of subagents work.** Each run read `BRIEF.md` (goal, audience, fact rules, steps) and `log.json` (what earlier runs did), made one version, logged it and committed it. Each run took 2 to 6 minutes and 120,000 to 210,000 tokens, all on Opus 5.5.
- **confirmed: a run's report is not proof.** One run said a table fits at 800px. The in-app browser pane is 481 CSS px wide, and its screenshot frame is scaled to 800, so the claim was wrong. The next run found the cause. Check layout claims with a measurement, not a screenshot.
- **confirmed: copywriting passes drift from the facts.** A design skill rewrote the headline to "the core is built" when 4 of 9 features were built but not released. The orchestrator caught it. Give every design run a fact rule and read the headline yourself.
- **confirmed: reviewer agents that cannot write files need a second "verify, then apply" run.** That second run gives the accuracy number: 14 of 17 findings right for `fit-experience-reviewer`, 4 of 7 for `impeccable-finish-reviewer` (one wrong finding came from a screenshot taken mid-animation).
- **confirmed: a client page needs an audience flag in its data.** Internal items (a prototype branch, database column names, code paths) showed in client views until the 11th run. A flag plus a check in the data checker fixed it.
- **confirmed: a skill can only be judged with its dependencies.** `refero-design` rated low because its MCP server and reference files were missing. `interface-craft` rated low because it targets React. `tinycharts` correctly declined: the process it would draw was not decided yet.
- **assumed: order matters in a chain.** Early skills had more to fix, so ratings are not fully comparable. A fair comparison runs each skill on the same start version (#37).

Value ratings: high for `html-scope-brief`, `impeccable`, `dataviz`, `dte-ux`, `visual-explainer`, `fit-experience-reviewer`. Medium for `artifact-design`, `frontend-design`, `impeccable-finish-reviewer`. Low for `refero-design` (degraded) and `interface-craft`. None for `tinycharts`. Radar entries for the 8 skills that were not on it are added at `assess`. Best order for a briefing page: `html-scope-brief` first, then `impeccable`, `dataviz`, `dte-ux`, `visual-explainer`, then a reviewer agent with a verify step.
