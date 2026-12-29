# Group A plan: scoring fixes

Planned by: Fable 5.2, effort high, 2026-01-15

## U1: fix the rounding in the score total

Round once, at the end.

## Units and files

| Unit | Item | Files |
|---|---|---|
| U1 | #201 | `lib/scoring.py`, `tests/test_scoring.py` |

## Decisions for the owner

| # | Choice | Taken | Other option |
|---|---|---|---|
| 1 | Where to round | At the end | At each line |

## Limits left open

- The old scores keep their totals.

## Verdict

`go without #204`. The item needs data we do not have.
