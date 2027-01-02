# A discount in percent for one line

## What

An invoice line can have a discount in percent. The total of the invoice uses the lower amount of the line.

## Why

Sales people give a discount on single lines. Today they change the unit price by hand, and the customer cannot see the discount.

## How

Give a line an optional discount in `myapp/invoice.py`. A line with no discount keeps its amount.
