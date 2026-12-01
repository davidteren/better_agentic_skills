"""Text forms for amounts. Amounts are whole cents."""


def money(cents):
    """Return the amount as text, for example 150 gives "1.50"."""
    return "%d.%02d" % (cents // 100, cents % 100)
