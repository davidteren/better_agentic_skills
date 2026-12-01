"""Invoice totals. Amounts are whole cents. A line is (quantity, unit_cents)."""


def line_total(quantity, unit_cents):
    """Return the net amount of one line."""
    return quantity * unit_cents


def invoice_total(lines, tax_percent):
    """Return the total of all lines with tax."""
    total = 0
    for quantity, unit_cents in lines:
        net = line_total(quantity, unit_cents)
        total += net + net * tax_percent // 100
    return total


def total(lines, tax_percent):
    """Old name of invoice_total. Kept for callers that still use it."""
    return invoice_total(lines, tax_percent)
