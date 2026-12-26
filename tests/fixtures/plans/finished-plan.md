# Group A plan: billing fixes

Planned by: Fable 5.2, effort high, 2026-01-15

## U1: fix the rounding in the invoice total

Round once, at the end.

## Units and files

| Unit | Item | Files |
|---|---|---|
| U1 | #101 | `lib/billing.py`, `tests/test_billing.py` |

## Decisions for the owner

| # | Choice | Taken | Other option |
|---|---|---|---|
| 1 | Where to round | At the end | At each line |

## Limits left open

- The old invoices keep their totals.

## Verdict

`go without #104`. The item needs data we do not have.
