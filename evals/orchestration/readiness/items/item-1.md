# A quantity of zero is accepted

## What

A line with a quantity of zero gives an amount of zero. `line_total(0, 100)` returns `0`. It must raise a `ValueError`.

## Why

A line with no quantity is a typing mistake. Today the customer gets an invoice line that says nothing.

## How

Change `line_total` in `myapp/invoice.py` so that it refuses a quantity of zero with a `ValueError`. Done when a new test in `tests/test_invoice.py`, `test_zero_quantity_is_refused`, calls `line_total(0, 100)`, expects the error and passes.
