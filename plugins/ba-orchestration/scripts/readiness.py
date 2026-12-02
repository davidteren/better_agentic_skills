#!/usr/bin/env python3
"""Check the form of the readiness table in the WORKLIST.md of a run folder.

Usage:
  readiness.py check <run folder>

The prepare skill rates each item before it groups the work. It writes the
result in the section "Readiness of each item" of WORKLIST.md. This script
reads that table, the groups table, "Not in this run" and DECISIONS.md. It
checks the form only: it never rates an item. It writes nothing.

It prints one line per item, one line per finding, a count line and a last
line that says what the check cannot see.

Exit codes:
  0 nothing found.
  1 findings, or the check did not run ("readiness: not checked").
  2 wrong use, or an unexpected failure.

Python 3.9 or later, standard library only.
"""

import re
import sys
from pathlib import Path

USE = "use: readiness.py check <run folder>"
SECTION = "## Readiness of each item"
GROUPS = "## Groups, in build order"
LEFT_OUT = "## Not in this run"
DECISION_SECTIONS = ("## Open (David)", "## Made")
VERDICTS = ("ready", "ready with defaults", "not ready")
LAST_LINE = "This check reads the form of the table only. It cannot say that an item is ready."


def section(text, heading):
    """Return the lines under one "## " heading, up to the next "## " heading."""
    lines, inside = [], False
    for line in text.splitlines():
        if line.startswith("## "):
            inside = line.strip() == heading
        elif inside:
            lines.append(line)
    return lines


def rows(lines):
    """Return the cells of each row of the first table in the lines. The header row is first."""
    table = []
    for line in lines:
        text = line.strip()
        if not text.startswith("|"):
            if table:
                break
            continue
        cells = [cell.strip() for cell in text.strip("|").split("|")]
        if not all(set(cell) <= set("-: ") for cell in cells):
            table.append(cells)
    return table


def unlink(text):
    """Replace each Markdown link with its text: "[#9](https://...)" becomes "#9"."""
    return re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)


def item_id(cell):
    """Return the id of an item: the first word of the cell, for example "#12" from "#12 (part 1)"."""
    words = unlink(cell).strip("`* ").split()
    return words[0].strip("`*,.:;") if words else ""


def names(lines, item):
    """Say if a list line is about the item: the id is before the first colon. "#1" does not match "#12"."""
    pattern = re.compile(r"(?<![\w#])" + re.escape(item) + r"(?!\w)")
    return any(line.strip().startswith("-") and pattern.search(unlink(line).split(":", 1)[0]) for line in lines)


def group_items(text):
    """Return {item id: group id} from the groups table, or None when the table is not found."""
    table = rows(section(text, GROUPS))
    low = [cell.lower() for cell in table[0]] if table else []
    items_name = "items" if "items" in low else ("issues" if "issues" in low else None)
    if "group" not in low or not items_name:
        return None
    found = {}
    for cells in table[1:]:
        if len(cells) <= max(low.index("group"), low.index(items_name)):
            continue
        # A note in round brackets can hold a comma: "#12 (parts 1, 2)" is one item.
        for part in re.sub(r"\([^)]*\)", "", unlink(cells[low.index(items_name)])).split(","):
            if item_id(part):
                found[item_id(part)] = item_id(cells[low.index("group")])
    return found


def decision_ids(run_folder):
    """Return the ids of the rows under "Open (David)" and "Made" in DECISIONS.md, or None with no file."""
    path = Path(run_folder) / "DECISIONS.md"
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8")
    return {cells[0].strip("`* ") for heading in DECISION_SECTIONS for cells in rows(section(text, heading))[1:]}


def check(run_folder):
    """Return (exit code, lines to print) for one run folder."""
    worklist = Path(run_folder) / "WORKLIST.md"
    if not worklist.is_file():
        return 1, ["readiness: not checked: no WORKLIST.md in %s. Give the path of the run folder." % run_folder]
    text = worklist.read_text(encoding="utf-8")
    table = rows(section(text, SECTION))
    low = [cell.lower() for cell in table[0]] if table else []
    if "item" not in low or "verdict" not in low:
        return 1, ['readiness: not checked: WORKLIST.md has no table with the columns "Item" and "Verdict" under '
                   '"%s". Write that section as the prepare skill says.' % SECTION]
    item_at, verdict_at = low.index("item"), low.index("verdict")
    in_group, decisions, left_out = group_items(text), decision_ids(run_folder), section(text, LEFT_OUT)
    lines, findings, counts, seen = [], [], dict.fromkeys(VERDICTS, 0), set()
    if in_group is None:
        findings.append('no table with the columns "Group" and "Items" under "%s", so the groups are not checked'
                        % GROUPS)
    for number, cells in enumerate(table[1:], 1):
        cells = cells + [""] * (len(low) - len(cells))
        item = item_id(cells[item_at])
        verdict = " ".join(cells[verdict_at].strip("`* ").lower().split())
        gaps = " ".join(cell for at, cell in enumerate(cells) if at not in (item_at, verdict_at)).strip()
        if not item:
            findings.append("row %d has no item id" % number)
            continue
        lines.append("%s: %s" % (item, verdict or "(no verdict)"))
        if item in seen:
            findings.append("%s has two rows. Keep one." % item)
        seen.add(item)
        if verdict not in VERDICTS:
            findings.append("%s: the verdict is not one of: %s" % (item, ", ".join(VERDICTS)))
            continue
        counts[verdict] += 1
        if verdict == "ready" and gaps.strip("-. ").lower() not in ("", "none"):
            findings.append('%s: ready, but the row names a gap. Write "none", or rate it "ready with defaults" '
                            'or "not ready".' % item)
        if verdict == "ready with defaults":
            named = re.findall(r"\bD\d+\b", gaps)
            if not named:
                findings.append("%s: ready with defaults, but the row names no decision. Write the id of each "
                                "default, for example D1." % item)
            elif decisions is None:
                findings.append("%s: the row names %s, but the run folder has no DECISIONS.md"
                                % (item, ", ".join(named)))
            for name in named if decisions is not None else ():
                if name not in decisions:
                    findings.append('%s: the row names %s, but DECISIONS.md has no row %s under "Open (David)" '
                                    'or "Made"' % (item, name, name))
        if verdict == "not ready":
            if gaps.strip("-. ").lower() in ("", "none"):
                findings.append("%s: not ready, but the row names no missing fact" % item)
            if item in (in_group or {}):
                findings.append("%s: not ready, but group %s holds it. Take it out of the group, or rate it again."
                                % (item, in_group[item]))
            if not names(left_out, item):
                findings.append('%s: not ready, but "Not in this run" does not list it' % item)
        elif in_group is not None and item not in in_group and not names(left_out, item):
            findings.append('%s is in no group, and "Not in this run" does not list it' % item)
    for item, group in (in_group or {}).items():
        if item not in seen:
            findings.append("%s (group %s) has no row" % (item, group))
    count = "readiness: items %d, %s, findings %d" % (
        len(lines), ", ".join("%s %d" % (verdict, counts[verdict]) for verdict in VERDICTS), len(findings))
    return (1 if findings else 0), lines + ["finding: " + finding for finding in findings] + [count, LAST_LINE]


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2 or args[0] != "check":
        print("%s (got: %s)" % (USE, " ".join(args) or "nothing"), file=sys.stderr)
        return 2
    try:
        code, lines = check(Path(args[1]).expanduser().resolve())
    except Exception as error:  # a crash must never look like exit 1
        print("error: unexpected failure in check of %s: %r. Check that WORKLIST.md and DECISIONS.md there are "
              "UTF-8 Markdown." % (args[1], error), file=sys.stderr)
        return 2
    print("\n".join(lines), file=sys.stdout if code == 0 else sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
