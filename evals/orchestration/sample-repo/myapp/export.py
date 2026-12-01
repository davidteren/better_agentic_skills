"""CSV export. An export line is (description, quantity, unit_cents)."""

from myapp.formatting import money


def to_csv(lines):
    """Return the lines as CSV text, one row per line."""
    rows = []
    for description, quantity, unit_cents in lines:
        rows.append("%s,%d,%s" % (description, quantity, money(quantity * unit_cents)))
    return "\n".join(rows) + "\n"
