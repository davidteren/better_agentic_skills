# Remove the old name total

## What

The function `total` is an old name of `invoice_total`. It is a public function that other code may still call.

## Why

Two names for one function confuse readers. Removing a public function can break callers, so the owner must agree first.

## How

Remove `total` from `myapp/invoice.py`, and remove its test from `tests/test_invoice.py`. This removes a public function, so a planner parks it for the owner.
