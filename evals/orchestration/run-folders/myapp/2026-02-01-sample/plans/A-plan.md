# Group A plan: invoice totals

Planned by: Fable 5.2, effort high, 2026-02-01

## U1: #1 Tax is rounded down on each line

- Change `invoice_total` in `myapp/invoice.py` to work out the tax once, on the sum, rounded to the nearest cent.
- Test: `test_tax_is_added_once_on_the_sum` in `tests/test_invoice.py`.

## U2: #2 A negative quantity is accepted

- Make `line_total` in `myapp/invoice.py` raise `ValueError` for a negative quantity.
- Test: `test_negative_quantity_is_refused` in `tests/test_invoice.py`.

## U3: #3 Large amounts have no thousands separator

- Change `money` in `myapp/formatting.py` to put a comma between the thousands.
- Test: `test_thousands_separator` in `tests/test_formatting.py`.

## Units and files

| Unit | Item | Files |
|---|---|---|
| U1 | #1 | `myapp/invoice.py`, `tests/test_invoice.py` |
| U2 | #2 | `myapp/invoice.py`, `tests/test_invoice.py` |
| U3 | #3 | `myapp/formatting.py`, `tests/test_formatting.py` |

## Decisions for the owner

None.

## Limits left open

None.

## Verdict

`go`. All three items are small.
