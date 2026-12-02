# Plan: a live run pane for ba-orchestration (v1)

Planned by: Opus 5.5, 2026-12-02. Not yet reviewed by a second model.
Build with: Opus 5.5, effort `medium` (`high` for the snapshot script, because the pane trusts its output).

## What

A Claude Code mod that shows orchestrated runs live, beside the chat. It shows every run, each group's step, each helper's last sign of life, the context budget, and what needs the owner. It also gives a status line, a band above the prompt when something needs the owner, and a notification when a group changes state.

## Why

Today the owner must ask (`/ba-orchestration-status`) to learn how a run stands. A run takes hours and many sessions. A stalled helper or a decision for the owner can wait unseen. A live view shows it without a question.

## How

The plugin gets one new Python script that reads every run folder and prints one JSON snapshot. A small mod runs that script when a run file changes, and draws the result. The mod only reads. It never starts, stops or changes a run. The run files stay the only source of truth.

---

## Decisions taken (change before the build if you disagree)

| # | Decision | Chosen | Why |
|---|---|---|---|
| D1 | Where the mod lives | Inside `plugins/ba-orchestration`, as `hooks/hooks.json` with `modules` | `$.process.hookEnv()` gives `CLAUDE_PLUGIN_ROOT`, so the mod can call the plugin's own scripts. A separate plugin would have to search for them. One version number keeps the mod and the file format in step. |
| D2 | Which sessions load it | Every session. It stays silent (no status line, no band, no notification) while no run is active. | The owner works in many sessions. A silent mod costs one `stat` call a minute. |
| D3 | GitHub calls | None in v1 | Time and rate limits. The PR number from the worklist and the state files is enough. Live CI is a later item. |
| D4 | Data source | A new script, `scripts/run_snapshot.py`, reuses `ba_config.resolve_folder`, `runstate.read_lock`, `runstate.helper_states`, `runstate.last_sign_of_life`, `runs_cost.read_lines` and the worklist parser | One parser for each file. The repo's Python test suite and CI cover the data rules. The mod stays a thin drawing layer. |
| D5 | Notification spam across sessions | One notification per change on this computer: `$.store` keeps the keys already sent | Every open session loads the mod. Without this rule, five sessions send five notifications. |
| D6 | Budget caps | The defaults from `docs/FILES.md`: planner 200,000, builder 250,000, verifier 60,000; run cap (planners x 200,000 + builders x 250,000) x 1.5 | Shortcut: a run's own Budget table in `WORKLIST.md` is not parsed in v1. Upgrade when a run sets other caps. |

## Out of scope for v1

Write actions, live CI, a model-callable tool, run state in the system prompt, labels on Agent tool rows, jump to a helper transcript, cost history across runs, sound. See the design list in the session of 2026-12-02 (items 7 to 9 and 13 to 21).

## Part 1: `scripts/run_snapshot.py`

### Command

```
run_snapshot.py [--folder DIR] [--now ISO-TIME]
```

- Without `--folder`, it uses `ba_config.resolve_folder(cwd)`.
- `--now` is for tests only.
- It prints one JSON object to stdout and exits 0. It exits 2 on wrong use or a broken config file, with the reason on stderr.
- It writes nothing. Standard library only, Python 3.9.

### Finding runs

- A run folder is `<folder>/<project>/<run>/` that holds `WORKLIST.md`. Do not use `runs_cost.find_runs`: a run has no `runs.jsonl` before its first hand-back.
- Read `<folder>/QUEUE.md` for each run's queue status. A status cell starts with one of `waiting`, `running`, `needs David` or `done`, then free text (for example `needs David (run 2 ended 2026-11-27): 11-G waits for the merge`). Take the leading word as `queue` and the rest, cut to 200 characters, as `queue_note`. Match a row to a run folder by the Project cell and the backticked name in the Run cell (`` `2026-11-24-v2.0` ``). A run folder with no queue row gets `queue: null`.

### Output shape

```json
{
  "schema_version": 1,
  "folder": "/Users/x/Projects/orchestration",
  "generated_at": "2026-12-02T10:00:00Z",
  "runs": [
    {
      "project": "mutineer",
      "run": "2026-11-24-v2.0",
      "path": "/Users/x/Projects/orchestration/mutineer/2026-11-24-v2.0",
      "queue": "running",
      "queue_note": "third pass, started 2026-12-01 18:20",
      "lock": { "state": "fresh", "last_sign_of_life": "2026-12-02T09:40:00Z", "source": "A builder pr-opened" },
      "health": "healthy",
      "groups": [
        {
          "id": "20-A",
          "title": "Baseline completeness",
          "status": "pr-open #42",
          "step": "pr",
          "pr": 42,
          "helpers": [
            { "role": "builder", "moment": "pr-opened", "at": "2026-12-02T09:40:00Z", "pr": 42, "note": null,
              "model": "Opus 5.5", "effort": "medium", "context_tokens": 180000, "cap": 250000 }
          ]
        }
      ],
      "needs_you": [
        { "kind": "decision", "text": "Pick the score rounding rule", "group": null },
        { "kind": "blocked", "text": "20-C blocked: a helper failed twice", "group": "20-C" }
      ],
      "problems": ["20-B builder skipped fit-review"],
      "budget": { "used": 640000, "cap": 1500000 },
      "counts": { "groups": 7, "merged": 3, "active": 1 }
    }
  ],
  "errors": ["mutineer/2026-11-20-old: WORKLIST.md has no groups table"]
}
```

### Field rules

- `lock.state`: `none`, `fresh`, `stale` or `unreadable`, from `read_lock` and `last_sign_of_life` with `runstate.STALE_SECONDS`.
- `groups`: from the worklist groups table. Extend `runs_cost.worklist_groups` to also return the raw status text and the group title. Keep its current keys, so `runs_cost.py` does not change behaviour.
- `step`: map the status to one of `plan`, `build`, `pr`, `verify`, `merged`, `stopped`, `todo`:
  `todo` to `todo`; `planning`, `plan-go` to `plan`; `building` to `build`; `pr-open` to `pr`; `verified`, `needs-fix` to `verify`; `merged` to `merged`; `plan-no-go`, `blocked`, `skipped`, `waiting` to `stopped`.
- `helpers`: one per `state/<group>-<role>.json`. Add model, effort and context tokens from the newest `runs.jsonl` line for the same group and role, else null.
- `needs_you`, one entry each for:
  - every list item under the heading `## Open (David)` in `DECISIONS.md` (the heading in the template `references/templates/DECISIONS.md`); skip a placeholder item that still holds `<`;
  - a group whose status is `blocked`, `blocked: review-loop` or `plan-no-go`;
  - a group whose status row holds "final, not verified" or "final" with `needs-fix`;
  - a queue status of `needs David`, with `queue_note` as its text.
- `problems`: a stale lock while the queue says `running`; a helper with no state write for over `STALE_SECONDS` whose moment is not `done` or `stopped`; an unreadable state file; a `runs.jsonl` line with `tools_skipped` for a required lens that `DECISIONS.md` does not list under "Skipped review lenses" (the same rule as the status skill); a helper over its cap; the run over its cap.
- `health`: `needs-you` when `needs_you` is not empty, else `problem` when `problems` is not empty, else `done` when the queue says `done` or every group is `merged` or `skipped`, else `healthy`.
- A run folder that cannot be read adds a line to `errors` and is left out. One bad run never hides the others.

### Tests: `tests/test_run_snapshot.py`

Use `tests/script_loader.py` like the other script tests, and temporary run folders built in the test.

1. The sample run in `evals/orchestration/run-folders` gives one run with group `A`, its helpers and its model and effort.
2. Each status maps to the right `step` (one table-driven test).
3. A lock older than `STALE_SECONDS` while the queue says `running` is a problem. The same lock with queue `done` is not.
4. `## Open (David)` items, a `blocked` group and a queue `needs David` each give one `needs_you` entry. Health is `needs-you`.
5. `tools_skipped` for `fit-review` is a problem, unless `DECISIONS.md` lists it under "Skipped review lenses".
6. A helper over its cap, and a run over its cap, are problems.
7. A run folder with a broken `WORKLIST.md` lands in `errors`, and the other run still shows.
8. No orchestration folder gives `{"runs": [], "errors": []}` and exit 0.
9. `runs_cost.py` output is unchanged for the sample run (guards the parser change).

## Part 2: the mod

### Files

| File | What |
|---|---|
| `plugins/ba-orchestration/hooks/hooks.json` | `{ "modules": ["./register.tsx"] }` |
| `plugins/ba-orchestration/hooks/register.tsx` | The mod |
| `plugins/ba-orchestration/hooks/register.test.tsx` | Mod tests, run with `claude plugin test plugins/ba-orchestration` |
| `plugins/ba-orchestration/types/index.d.ts` | The state contract, named in `plugin.json` as `"types"` |
| `plugins/ba-orchestration/tsconfig.json` | Extends `./.claude-plugin/types/tsconfig.json`, as the Assistant mod does |

### Data loop

1. At `session.start`: run the snapshot once, then start `$.clock.every(60_000, tick)`.
2. `tick`: `$.fs.stat` the orchestration folder's `QUEUE.md` and every known run's `WORKLIST.md`, `STATE.md`, `LOCK`, `runs.jsonl` and `state/` folder. Run the snapshot again only when a modification time changed, or every 10 minutes at most (a stale lock is a change of time, not of files).
3. Run the snapshot with `$.process.run(["python3", root + "/scripts/run_snapshot.py"], { env: await $.process.hookEnv(), timeoutMs: 20_000 })`. `root` is `CLAUDE_PLUGIN_ROOT` from `hookEnv()`.
4. Keep the parsed snapshot in an atom (`snapshot`). Keep the last error text in another atom (`snapshotError`). On a failed run, keep the last good snapshot and show the error line in the pane.
5. After each new snapshot, update the status line, the band and the notifications (below).

### Pane (`/orch` opens it; id `ba-orchestration`, title "Runs")

Use the drawing rules learned from agent-trace and the Assistant mod 1.11.0:
- Every secondary Button is `plain dimColor`, because a desktop draws any other Button as a solid native button.
- Colours by theme name for text (`text`, `inactive`, `subtle`, `success`, `warning`, `error`, `suggestion`); hex only inside Svg.
- Off the terminal: Svg icon tiles and Svg meters. On the terminal: text glyphs and text bars.
- Every `Box` with `paddingX` also sets `paddingY`.

Sections, top to bottom:

1. **Run tabs.** A segmented control with one tab per run that is not `done`, plus "Done" for the rest. The newest active run is picked first. Each tab shows a health dot: a text glyph whose colour and shape differ (`●` healthy, `▲` problem, `◆` needs you, `✓` done), so it reads without colour.
2. **Summary strip.** One rounded card with four stats: Groups merged (`3 of 7`), Active (helpers not done), Budget (used of cap, with a meter), Orchestrator (`fresh 12m ago` or `stale 3h ago`, in `warning` when stale).
3. **Needs you.** Shown only when not empty. A card with a `warning` border. One line per entry, with a Copy button that copies a pointer to the file (for example `DECISIONS.md` in the run folder).
4. **Problems.** Shown only when not empty. One line each, in `error` colour.
5. **Groups.** One card per group, in worklist order. The head row: a step tile (icon per step), the group id and title in bold, the status text in grey, `›` to open. Below the head: a five-step track `plan · build · PR · verify · merged`, the reached steps in colour. Opened, the card lists each helper: role tile, model and effort, moment, time since, PR number, context meter against its cap.
6. **Footer.** "Updated 2 min ago" and a Refresh button (`plain dimColor`) that runs the snapshot at once. "Open folder" copies the run folder path.

Empty and error states:
- No orchestration folder or no runs: one line, "No orchestrated runs on this computer.", and the folder path in grey.
- Snapshot failed and no earlier snapshot: the error text and a Refresh button.

### Status line

Only while a run's queue status is `running` or its lock is fresh. Text: `<project> <run> · <merged> of <groups> merged · <active> active` and, when present, ` · <n> need you`. With two active runs, show the one with the worst health and add ` · +1 run`. Clear it (`$.ui.status(undefined)`) when no run is active.

### Band above the prompt

Shown when any run has `needs_you` entries the owner has not dismissed. Text: `<n> run decisions need you` with Open (opens the pane) and Dismiss. Dismiss stores the set of entry texts in `$.store` (`band:dismissed`), so the band returns only when a new entry appears. Every session shares the dismissal.

### Notifications

On a new snapshot, compare with the last one this session saw. For each change below, build a key such as `<project>/<run>/<group>/<status>`. Send only when `$.store` does not hold the key yet, then store it (decision D5):
- a group reaches `pr-open`, `verified`, `needs-fix`, `merged` or `blocked`;
- a new `needs_you` entry;
- a run's health becomes `done`.
Use `$.ui.notify(text, { title: "Orchestrated run" })`. Do not notify on the first snapshot of a session (that is old news).
Keep at most 500 keys in the store; drop the oldest.

### Mod tests (`register.test.tsx`)

Mock `process.run` to return a fixed snapshot JSON (and a failing one), and seed `$.store`.
1. `/orch` opens the pane, and it shows the run tab, the summary numbers and each group card.
2. Opening a group card shows its helpers with model, effort and moment.
3. With no runs, the pane says "No orchestrated runs on this computer."
4. A failed snapshot keeps the last good one on screen and shows the error line.
5. The status line is set for a running run and cleared when none runs.
6. The band shows for a new `needs_you` entry, hides after Dismiss, and returns for a new entry.
7. A group change from `building` to `pr-open #42` sends one notification, and a second session with the same store sends none.
8. The first snapshot of a session sends no notification.

## Part 3: docs and version

- `plugin.json`: version 0.8.0; add the run pane to the description; add `"types": "./types/index.d.ts"`.
- `CHANGELOG.md`: a 0.8.0 section.
- `plugins/ba-orchestration/README.md` and `docs/FILES.md`: a short "Run pane" section: `/orch`, what each part shows, that it only reads, that it needs Claude Code with mods, and that other tools ignore it.
- Root `AGENTS.md` layout table: add `plugins/<plugin>/hooks/` for the mod.

## Commit order

1. `runs_cost.worklist_groups` returns status text and title; test 9 passes.
2. `run_snapshot.py` with tests 1 to 8.
3. Mod skeleton: `hooks.json`, `register.tsx` with `/orch`, the data loop and the empty state; `claude plugin validate` clean for the module.
4. Pane sections 1 to 6, with mod tests 1 to 4.
5. Status line, band and notifications, with mod tests 5 to 8.
6. Docs, version and changelog.

## Done when

- `python3 -m unittest discover tests` passes (CI runs it).
- `claude plugin test plugins/ba-orchestration` passes. CI cannot run it, so the pull request says it ran locally, with the output.
- `claude plugin validate plugins/ba-orchestration` shows no error in the module.
- The owner opens `/orch` in the desktop app on a real run folder, in light and dark mode, and in a terminal session. A screenshot of each is in the pull request.
- The full PR gate from the owner's global rules runs before the pull request opens.

## Risks

- **Older Claude Code versions** may refuse a `hooks.json` with `modules`. Check with `claude plugin validate` on the oldest version the plugin supports. If it fails, fall back to a separate plugin `ba-orchestration-pane` that finds the scripts through `installed_plugins.json`, as `check_deps.py` does.
- **Markdown tables change.** The worklist parser is the one weak point. The snapshot reports a bad table in `errors` instead of guessing.
- **Many sessions.** Each one runs the snapshot after a change. With ten sessions that is ten short Python runs a minute at most, only after a change.

## Changes during the build (2 Dec 2026)

Built by: Opus 5.5, effort `medium` (`high` for `run_snapshot.py`). The plan was wrong or silent on these facts in the code and the real run folders. The build follows the code.

1. **"Open (David)" is a table, not a list.** The template `references/templates/DECISIONS.md` and every real run hold a table (`#`, `Question`, `Default`, `Group`). The snapshot takes each row's Question cell as the text and its Group cell as the group. It still reads list items. It skips an entry that starts with `<` (a placeholder), not every entry that holds `<`, because real questions quote paths such as `<path>`.
2. **D6, budget caps.** Every run made from the template has a Budget table in `WORKLIST.md`, so the snapshot reads it ("One planner", "One builder", "One verifier", "The whole run"). With no table it uses the defaults, and the run cap counts each group as one planner and one builder. This is less code than counting planners from the plan column.
3. **Unknown status words.** Real worklists hold statuses outside the status list (for example `DONE 2026-12-02: ...`). Such a group gets `step: null`, and the pane shows its status text.
4. **Queue cells.** A status cell that starts with none of the four words (for example `mostly done`) gives `queue: null`, with the text as `queue_note`. When one run has several queue rows, the first row wins. A note in brackets right after the word loses the brackets.
5. **`needs_you` kinds:** `decision`, `blocked`, `unverified` and `queue`.
6. **More problems:** unreadable `runs.jsonl` lines, and a state file that names a group the worklist does not have. A silent helper is not a problem when the queue says `done`.
7. **Notifications:** at most three per snapshot (two, then one "And N more changes"). A run folder that is new in a snapshot is not a change.
8. **Each group also carries `word`**, the first word of its status in lower case, so the mod does not parse the status a second time.
9. **Run tabs** show the project and the run name without its date.
10. **Review wording.** The empty state says "No orchestrated runs in <folder>.", the band says "<n> run items need you" (it counts blocked groups and queue holds too), and the footer and needs-you buttons say "Copy folder path" and "Copy path", because they copy and do not open anything. The selected tab and the current step carry a mark (`◂`, `[build]`), so they read without colour.
11. **A finished run drops its open decisions.** When the queue says `done` or every group is merged or skipped, the run took each default, so "Open (David)" rows no longer count as needs-you and the run can show as done. A notification key is the full status text (which the run writes with a time), so a group that returns to a state is notified again.
12. **Health order.** A closed run (queue `done`, or every group merged or skipped) is `done` unless something still needs the owner; its problem lines stay listed as history. A skipped lens whose reason starts with `subagent:` is not a problem, because `agents/ba-builder.md` tells a subagent builder to skip the two reviews that way and the orchestrator runs them.

## Changes in 0.8.1 (2 Dec 2026)

Built by: Opus 5.5, effort `medium`. The owner's first use found three problems. These changes replace the band section, mod test 6 and the `needs_you` rule above.

1. **No band above the prompt.** The `AbovePrompt` hook, the `band:dismissed` store key and the `dismissed` atom are gone. The status line keeps the "need you" count.
2. **The pane shows itself.** After the first snapshot of a session, when any run is active (queue `running` or a fresh lock), the mod opens the pane unasked and without `focus`, so it does not take the keyboard. `/orch` opens with `focus: true`: an open of an id that is already open only retitles it, and `focus` likely raises it over another pane (unverified until a run in the desktop app). The missing `focus` is the likely cause of the band's Open doing nothing (also unverified). An open that is not placed writes its reason with `$.ui.log`.
3. **`needs_you` holds only what stops a run.** That is a `blocked` or `plan-no-go` group, a final PR that is not verified, and a queue `needs David`. The `## Open (David)` items move to a new `open_decisions` list (`text`, `group`), because the run goes on with its default for each. The pane shows them as one collapsed card, "N open decisions (the run goes on with its default)". Health is `needs-you` only when `needs_you` is not empty. The stored snapshot shape is now `snapshot-2`, so a value from 0.8.0 reads as empty after a reload.
