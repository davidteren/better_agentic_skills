# A negative quantity is accepted

## What

A line with a negative quantity gives a negative amount. No error tells the caller that the input is wrong.

## Why

A negative quantity is almost always a typing mistake. It lowers the invoice total without any sign.

## How

Make `line_total` in `myapp/invoice.py` refuse a negative quantity with a `ValueError`. Add a test in `tests/test_invoice.py` that expects the error.
