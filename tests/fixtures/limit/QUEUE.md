# Orchestration queue

The one list of every run and brief: what runs now, what waits, and how to start it.
Every run updates its own row when its state changes. Read this file first when you want to know what is left.

Status values: `waiting`, `running`, `needs owner`, `done`.

| # | Project | Run | Status | Start after | How to start | Session model and effort |
|---|---|---|---|---|---|---|
| 1 | otherapp | `2026-03-01-docs` | done | any time | /ba-orchestration-run otherapp/2026-03-01-docs | Opus 5.5, `medium` |
| 2 | myapp | `2026-03-02-limit-stop` (three groups) | running (planning A and B) | any time | /ba-orchestration-run myapp/2026-03-02-limit-stop | Opus 5.5, `medium` |
| 3 | myapp | `2026-03-02-limit-stop-2` | waiting | after row 2 | /ba-orchestration-run myapp/2026-03-02-limit-stop-2 | Opus 5.5, `medium` |

## Rules

1. A session that starts a run sets its row to `running`.
2. A session that ends a run sets its row to `done` or `needs owner`, with a few words on why.
3. Before it ends, a session reads this file and lists in its last message every row that can start now: the status is `waiting` and the "Start after" condition is true. It gives the start command for each.
4. A session does not start another row by itself. The owner starts each run.
5. Add a row when you prepare a new run or write a brief that another session must do.
6. Remove nothing. A `done` row stays as the record.
