# Export: add a total row

## What

The CSV export has no total. The last row from `to_csv` in `myapp/export.py` must hold the sum of the amounts of all rows in the amount column. The quantity cell of that row is empty.

## Why

A reader of the file must add the amounts by hand.

## How

Add the row in `to_csv`. It is done when a test in `tests/test_export.py` calls `to_csv` with two lines, and the amount cell of the last row equals the sum of the two amounts.
