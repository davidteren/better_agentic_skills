# The CSV has no header row

## What

The CSV export starts with the first data row. A spreadsheet cannot name the columns.

## Why

People open the export in a spreadsheet and must guess what each column means. A header row removes the guess.

## How

Make `to_csv` in `myapp/export.py` start with the header row `description,quantity,amount`. Change the test in `tests/test_export.py` to expect it.
