# A comma in a description breaks the CSV

## What

A description that holds a comma gives a CSV row with too many columns. A spreadsheet then shows the wrong amount in the amount column.

## Why

Descriptions with commas are common, for example a list of parts. The export must stay readable for every description.

## How

Change `to_csv` in `myapp/export.py` to put a value in double quotes when it holds a comma. Add a test in `tests/test_export.py` with such a description.
