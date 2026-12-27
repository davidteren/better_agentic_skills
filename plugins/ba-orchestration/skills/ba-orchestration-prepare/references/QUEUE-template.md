# Orchestration queue

The one list of every run and brief: what runs now, what waits, and how to start it.
Every run updates its own row when its state changes. Read this file first when you want to know what is left.

Status values: `waiting`, `running`, `needs owner`, `done`.

| # | Project | Run | Status | Start after | How to start | Session model and effort |
|---|---|---|---|---|---|---|

## Rules

1. A session that starts a run sets its row to `running`.
2. A session that ends a run sets its row to `done` or `needs owner`, with a few words on why.
3. Before it ends, a session reads this file and lists in its last message every row that can start now: the status is `waiting` and the "Start after" condition is true. It gives the start command for each.
4. A session does not start another row by itself. The owner starts each run.
5. Add a row when you prepare a new run or write a brief that another session must do.
6. Remove nothing. A `done` row stays as the record.
7. A run that the usage limit stopped has the status `waiting (limit until <date>)`. "Start after" names the model and the reset time: `<model> is limited until <date>`. Rule 3 counts it as a `waiting` row: it can start when that time is passed. It can also start before that time when its next work needs no limited model, for example a group whose "Plan fallback" cell in the run's `WORKLIST.md` names a model that no limit holds. If that next work is planning, start it only once no other run is planning.
