# Group D plan: data change

Planned by: Fable 5.2, effort high, 2026-01-15

## U1: drop the old export column

## Units and files

| Unit | Item | Files |
|---|---|---|
| U1 | #101 | `lib/billing.py`, `tests/test_billing.py` |

## Decisions for the owner

- Drop the column, or keep it.

## Limits left open

- The data cannot be restored.

## Verdict

`no-go`. The data change cannot be undone.
