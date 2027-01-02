#!/usr/bin/env python3
"""Check the readiness table that prepare writes in WORKLIST.md.

Usage:

  readiness.py check --run <run folder>

Prepare rates each item of a run on six points, under "## Readiness of each item". This script checks that each
verdict follows from its marks, that no "not ready" item is in a group, that each item of a group has a row, and that
each default has a row under "## Open (owner)" in DECISIONS.md. It rates no item, and it writes nothing.

Exit codes: 0 the table is good. 1 the table has problems, one line for each on stderr. 2 the check did not run (no
WORKLIST.md, wrong use or an unexpected failure), with the reason on stderr.

Python 3.9 or later, standard library only.
"""

import argparse
import re
import sys
from pathlib import Path

from run_snapshot import section, table_rows

CRITERIA = ("Goal", "Done when", "Reproduce", "Area", "Decisions", "Links")
COLUMNS = ("Item",) + CRITERIA + ("Verdict", "Defaults", "Missing facts")
NEVER_DEFAULT = ("Goal", "Links")
VERDICTS = ("ready", "ready with defaults", "not ready")
NOTHING = ("", "-", "none")


def clean(cell):
    """Return the text of a cell in lower case, with no back-ticks, bold marks or spaces around it."""
    return cell.strip("`* ").lower()


def verdict(marks):
    marks = list(marks)
    if "missing" in marks:
        return "not ready"
    return "ready with defaults" if "default" in marks else "ready"


def cell_items(cell):
    """Return the items of a cell: "#12" for a part with a number, else the clean text of the part."""
    items = []
    for part in cell.split(","):
        items += re.findall(r"#\d+", part) or [clean(part)]
    return [item for item in dict.fromkeys(items) if item not in NOTHING]


def comma_problems(cell):
    """Return a problem for each part that holds two item numbers: which one is the item is not clear."""
    # shortcut: only numbers with "#" count, upgrade when a project writes its items in another form
    return ['"%s" holds more than one item number: write a comma between the items, and no other number' % part.strip()
            for part in cell.split(",") if len(set(re.findall(r"#\d+", part))) > 1]


def clean_id(text):
    """Return the id of a row in DECISIONS.md, so that "1" and "#1" are the same id."""
    text = clean(text)
    return text[1:] if text.startswith("#") else text


def open_ids(run_folder):
    path = run_folder / "DECISIONS.md"
    if not path.is_file():
        return set()
    rows = list(table_rows(section(path.read_text(encoding="utf-8"), "Open (owner)")))
    return {clean_id(row[0]) for row in rows[1:]}


def default_problems(cell, marks, run_folder):
    if clean(cell) in NOTHING:
        return ['is ready with defaults, but "Defaults" names no row']
    ids = [i for i in dict.fromkeys(clean_id(part) for part in re.split(r"[,\s]+", cell)) if i]
    found = []
    wanted = marks.count("default")
    if len(ids) < wanted:
        found.append('has %d default marks, but "Defaults" names %d rows' % (wanted, len(ids)))
    known = open_ids(run_folder)
    return found + ['the default %s has no row under "Open (owner)" in DECISIONS.md' % i for i in ids if i not in known]


def row_problems(row, run_folder):
    """Return the problems of one row that has the right number of cells."""
    found = []
    marks = [clean(cell) for cell in row[1:1 + len(CRITERIA)]]
    unknown = False
    for column, mark in zip(CRITERIA, marks):
        allowed = ["ok", "missing"] if column in NEVER_DEFAULT else ["ok", "default", "missing"]
        if column == "Reproduce":
            allowed.append("n/a")
        if mark == "default" and column in NEVER_DEFAULT:
            found.append('%s never takes "default": rate it "ok" or "missing"' % column)
        elif mark not in allowed:
            unknown = True
            found.append('%s holds "%s", it takes only: %s' % (column, mark, ", ".join(allowed)))
    given, defaults, missing = clean(row[-3]), row[-2], row[-1]
    # An unknown mark gives no verdict to compare with.
    if not unknown and given != verdict(marks):
        found.append('the verdict is "%s", but the marks give "%s"' % (given, verdict(marks)))
    if given == "not ready" and clean(missing) in NOTHING:
        found.append('is not ready, but "Missing facts" names no fact')
    if given == "ready with defaults":
        found += default_problems(defaults, marks, run_folder)
    return found


def group_problems(text, rated, not_ready):
    """Compare the groups table with the items that have a row and with the ones that are not ready."""
    rows = list(table_rows(section(text, "Groups, in build order")))
    header = [clean(cell) for cell in rows[0]] if rows else []
    # The same two words that runs_cost.worklist_groups accepts.
    items_name = next((name for name in ("items", "issues") if name in header), None)
    if items_name is None:
        return ['no column "Items" under "## Groups, in build order" in WORKLIST.md']
    items_at, group_at = header.index(items_name), header.index("group") if "group" in header else 0
    found = []
    for row in rows[1:]:
        if len(row) != len(header):
            found.append('the groups row that starts with "%s" has %d cells, it needs %d'
                         % (" | ".join(row[:2]), len(row), len(header)))
            continue
        unclear = comma_problems(row[items_at])
        if unclear:
            found += ['the group "%s": %s' % (row[group_at], problem) for problem in unclear]
            continue
        for item in cell_items(row[items_at]):
            if item in not_ready:
                found.append('%s: is not ready, but it is in the group "%s": take it out of the group'
                             % (item, row[group_at]))
            elif item not in rated:
                found.append('%s: is in the group "%s", but it has no row in the readiness table'
                             % (item, row[group_at]))
    return found


def problems(run_folder):
    """Return the problem lines and the number of items for each verdict."""
    text = (run_folder / "WORKLIST.md").read_text(encoding="utf-8")
    counts = dict.fromkeys(VERDICTS, 0)
    rows = list(table_rows(section(text, "Readiness of each item")))
    if not rows or [clean(cell) for cell in rows[0]] != [clean(name) for name in COLUMNS]:
        return ['no table with the header "| %s |" under "## Readiness of each item" in WORKLIST.md'
                % " | ".join(COLUMNS)], counts
    found, rated, not_ready = [], set(), set()
    for number, row in enumerate(rows[1:], 1):
        name, items = row[0].strip("`* "), cell_items(row[0])
        if len(row) != len(COLUMNS):
            found.append("%s: the row has %d cells, it needs %d" % (name, len(row), len(COLUMNS)))
            rated.update(items)
            continue
        if not items:
            found.append("row %d of the readiness table has no item" % number)
            continue
        if len(items) > 1:
            found.append("%s: the row holds more than one item: write one row for each item, with no comma and no other "
                         "number in the cell" % name)
            rated.update(items)
            continue
        if rated.intersection(items):
            found.append("%s: the item has two rows" % name)
        rated.update(items)
        given = clean(row[-3])
        if given in counts:
            counts[given] += 1
        if given == "not ready":
            not_ready.update(items)
        found += ["%s: %s" % (name, problem) for problem in row_problems(row, run_folder)]
    return found + group_problems(text, rated, not_ready), counts


def check(args):
    run_folder = Path(args.run)
    if not (run_folder / "WORKLIST.md").is_file():
        return 2, "error: no WORKLIST.md in %s" % run_folder
    found, counts = problems(run_folder)
    if found:
        return 1, "\n".join("readiness: " + line for line in found)
    total = sum(counts.values())
    return 0, "readiness: ok. %d %s: %s." % (total, "item" if total == 1 else "items",
                                             ", ".join("%d %s" % (counts[name], name) for name in VERDICTS))


def main(argv=None):
    parser = argparse.ArgumentParser(description="Check the readiness table of a run folder.")
    commands = parser.add_subparsers(dest="command", required=True)
    command = commands.add_parser("check", help="check the readiness table in WORKLIST.md")
    command.add_argument("--run", required=True, help="the run folder")
    try:
        args = parser.parse_args(argv)
    except SystemExit as stop:
        return 2 if stop.code else 0
    try:
        code, message = check(args)
    except Exception as error:  # a crash must never look like exit 1
        print("error: unexpected failure in check: %r" % error, file=sys.stderr)
        return 2
    print(message, file=sys.stdout if code == 0 else sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
