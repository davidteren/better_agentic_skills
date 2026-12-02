# Export: leave out a line with the quantity 0

## What

A line with the quantity 0 becomes a row with an amount of zero in the CSV export. The text from `to_csv` in `myapp/export.py` must not have a row for such a line.

## Why

A row with no amount adds noise for the reader of the file.

## How

Skip the line in `to_csv`. It is done when a test in `tests/test_export.py` calls `to_csv` with one line of quantity 1 and one line of quantity 0, and the result has one row.
