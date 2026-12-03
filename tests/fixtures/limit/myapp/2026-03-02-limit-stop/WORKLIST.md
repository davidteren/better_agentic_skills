# myapp limit stop: worklist

Status values: `todo`, `planning`, `plan-go`, `building`, `pr-open`, `merged`, `blocked`.

## Groups, in build order

| Order | Group | Items | Plan file (in `plans/`) | Plan: model and effort | Build: model and effort | Plan fallback | Status |
|---|---|---|---|---|---|---|---|
| 1 | A Scoring | #201 | `A-plan.md` | Fable 5.2, `high` | Opus 5.5, `medium` | wait | planning |
| 2 | B Labels | #202 | `B-plan.md` | Fable 5.2, `high` | Opus 5.5, `medium` | Opus 5.5 | planning |
| 3 | C Typo | #203 | none | - | Sonnet, `medium` | - | todo |
