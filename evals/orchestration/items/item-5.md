# Show the currency in amounts

## What

Amounts show no currency. A reader of an export cannot tell euros from dollars.

## Why

Some customers pay in more than one currency. They ask for the currency next to each amount.

## How

Give `money` in `myapp/formatting.py` an optional `currency` argument with an empty default, and use it in `myapp/export.py`. Add tests in `tests/test_formatting.py` and `tests/test_export.py`.
