# Tax is rounded down on each line

## What

The invoice total adds tax to each line and rounds it down each time. On an invoice with many small lines the total is too low by a few cents.

## Why

Customers and the tax office expect the tax of the whole invoice, rounded once. A total that is a few cents off causes support tickets.

## How

Change `invoice_total` in `myapp/invoice.py` so that the tax is worked out once, on the sum of the lines, and rounded to the nearest cent. Add a test in `tests/test_invoice.py` with two lines whose tax is rounded the wrong way today.
