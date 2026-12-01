# Large amounts have no thousands separator

## What

An amount of one thousand or more shows as one long number, for example 1234.50. People misread such amounts.

## Why

Readers expect a comma between the thousands. Invoices with large amounts are the ones where a misread costs most.

## How

Change `money` in `myapp/formatting.py` to put a comma between each group of three digits. Add a test in `tests/test_formatting.py` for an amount above one thousand.
