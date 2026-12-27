#!/usr/bin/env python3
"""Check the file names of a pull request against the plan's "Units and files" table.

Usage:
  plan_coverage.py <plan.md> <pull-request.diff> [--run-name NAME]

It reads the plan and the diff and prints one line per unit, then one line per
placeholder path with the files it covers, then each changed file that the plan
does not name, and each run-folder file. It writes nothing.
It reads file names only: it never says that a unit is done. A verifier reads
the diff next.

A plan path can hold a placeholder for digits: a run of two or more N (NNNN),
YYYYMMDDHHMMSS, YYYYMMDD or YYYY-MM-DD, with no letter or digit next to it. It
covers a changed path that has the same number of digits (0 to 9) in that place.
Every other part of a path is an exact match. It can cover more files than the
plan means, so its line names each one. That line is no finding.

--run-name is the name of the run folder, for example 2026-01-15-billing-fixes.
A changed path with that name as one of its parts is a run-folder file. So is a
path the plan does not name whose first part is a run-folder folder (plans/,
reports/, returns/, state/, briefs/) or whose file name is a run-folder file
name (WORKLIST.md, RULES.md, runs.jsonl and the others in RUN_ONLY_NAMES).
A repository's own docs/plans/ is not a run-folder folder.

Exit codes:
  0 nothing found. Units the plan names no file for are listed as
    "not checked", and the last line counts them; they do not change the code.
  1 findings, or the whole check did not run ("file check: not checked").
  2 wrong use, or something is broken.

Python 3.9 or later, standard library only.
"""

import argparse
import re
import sys
from pathlib import Path

USE = "use: plan_coverage.py <plan.md> <pull-request.diff> [--run-name NAME]"
RUN_ONLY_NAMES = ("ORCHESTRATOR.md", "WORKLIST.md", "runs.jsonl", "STATE.md", "LOCK", "LIMIT", "QUEUE.md",
                  "RULES.md", "DECISIONS.md", "SUMMARY.md", "RETRO.md",
                  "github-writes.jsonl", "HANDOFF.md")
RUN_ONLY_FOLDERS = ("plans", "reports", "returns", "state", "briefs")
LAST_LINE = "This check reads file names only. It cannot say that a unit is done. Read the diff next."
PLACEHOLDER = re.compile(r"(?<![^\W_])(?:N{2,}|YYYYMMDDHHMMSS|YYYYMMDD|YYYY-MM-DD)(?![^\W_])")


def plan_units(plan_text):
    lines = plan_text.splitlines()
    start = None
    for index, line in enumerate(lines):
        if re.match(r"^ {0,3}#", line) and "units and files" in line.lower():
            start = index
    if start is None:
        return None
    units, seen_header = [], False
    for line in lines[start + 1:]:
        text = line.strip()
        if text.startswith("#"):
            break
        if not text.startswith("|"):
            continue
        cells = [cell.strip() for cell in text.strip("|").split("|")]
        if all(set(cell) <= set("-: ") for cell in cells):
            continue
        if not seen_header:
            seen_header = True
            continue
        unit = cells[0].strip("`* ")
        files = re.findall(r"`([^`]+)`", cells[-1]) if len(cells) > 1 else []
        if unit:
            units.append((unit, files))
        elif units:
            units[-1][1].extend(files)  # a row with a blank unit cell continues the unit above
    return units


def unquote(path):
    """Decode a path that git wrote in C-style quotes ("caf\\303\\251.py"). Other paths come back as they are."""
    if len(path) < 2 or not (path.startswith('"') and path.endswith('"')):
        return path
    raw, index, body = bytearray(), 0, path[1:-1]
    escapes = {"n": b"\n", "t": b"\t", '"': b'"', "\\": b"\\", "a": b"\a", "b": b"\b", "f": b"\f",
               "r": b"\r", "v": b"\v"}
    while index < len(body):
        char = body[index]
        if char == "\\" and index + 1 < len(body):
            octal = body[index + 1:index + 4]
            if len(octal) == 3 and all(c in "01234567" for c in octal):
                raw.append(int(octal, 8))
                index += 4
                continue
            raw += escapes.get(body[index + 1], body[index + 1].encode("utf-8"))
            index += 2
            continue
        raw += char.encode("utf-8")
        index += 1
    return raw.decode("utf-8", errors="replace")


def changed_files(diff_text):
    files, in_header = [], False

    def add(path):
        if path and path != "/dev/null" and path not in files:
            files.append(path)

    for line in diff_text.splitlines():
        if line.startswith("diff --git "):
            in_header = True
            rest = line[len("diff --git "):]
            quoted = re.match(r'^"a/((?:[^"\\]|\\.)*)" "b/((?:[^"\\]|\\.)*)"$', rest)
            half = (len(rest) - 5) // 2
            if quoted and quoted.group(1) == quoted.group(2):
                add(unquote('"%s"' % quoted.group(1)))
            elif half > 0 and rest == "a/%s b/%s" % (rest[2:2 + half], rest[2:2 + half]):
                add(rest[2:2 + half])
        elif line.startswith("@@"):
            in_header = False
        elif in_header:
            text = line.split("\t")[0]
            if text[:5] in ('--- "', '+++ "'):
                text = text[:4] + unquote(text[4:])
            if text.startswith("--- a/") or text.startswith("+++ b/"):
                add(text[6:])
            elif text.startswith("rename from ") or text.startswith("rename to "):
                add(unquote(text.split(" ", 2)[2]))
    return sorted(files)


def placeholder_pattern(plan_path):
    """Return a pattern for a plan path that holds a digit placeholder (NNNN, YYYYMMDD ...), else None."""
    parts, last = [], 0
    for match in PLACEHOLDER.finditer(plan_path):
        parts.append(re.escape(plan_path[last:match.start()]))
        parts.append("".join("[0-9]" if char.isalpha() else re.escape(char) for char in match.group(0)))
        last = match.end()
    if not parts:
        return None
    rest = plan_path[last:]
    below = r"/.+\Z" if rest.endswith("/") else r"(?:/.*)?\Z"  # a path that ends with "/" is a folder only
    return re.compile("".join(parts) + re.escape(rest.rstrip("/")) + below, re.S)


def covers(plan_path, changed):
    if changed == plan_path or changed.startswith(plan_path.rstrip("/") + "/"):
        return True
    pattern = placeholder_pattern(plan_path)
    return bool(pattern and pattern.match(changed))


def coverage(units, changed, run_name=None):
    planned = [path for _, paths in (units or []) for path in paths]
    run_files, outside = [], []
    for path in changed:
        named = any(covers(plan_path, path) for plan_path in planned)
        parts = path.split("/")
        run_shaped = parts[-1] in RUN_ONLY_NAMES or (len(parts) > 1 and parts[0] in RUN_ONLY_FOLDERS)
        if (run_name and run_name in parts) or (not named and run_shaped):
            run_files.append(path)
        elif not named:
            outside.append(path)
    rows = []
    for unit, paths in (units or []):
        missing = [p for p in paths if not any(covers(p, c) for c in changed)]
        if not paths:
            status = "not checked"
        elif not missing:
            status = "files changed"
        elif len(missing) == len(paths):
            status = "not done"
        else:
            status = "partly"
        rows.append({"unit": unit, "status": status, "total": len(paths), "missing": missing})
    placeholders = [(plan_path, [path for path in changed if covers(plan_path, path)])
                    for plan_path in dict.fromkeys(planned) if PLACEHOLDER.search(plan_path)]
    return {"units": rows, "placeholders": [pair for pair in placeholders if pair[1]],
            "out_of_scope": outside, "run_files": run_files}


def render(result, changed_count, why_not_checked=None):
    lines = ["changed files: %d" % changed_count]
    if why_not_checked:
        lines.append("not checked: " + why_not_checked)
    else:
        for row in result["units"]:
            if row["status"] == "not checked":
                lines.append("unit %s: not checked (the plan names no file for it)" % row["unit"])
                continue
            text = "unit %s: %s (changed: %d of %d" % (
                row["unit"], row["status"], row["total"] - len(row["missing"]), row["total"])
            if row["status"] == "partly":
                text += "; not changed: " + ", ".join(row["missing"])
            lines.append(text + ")")
        lines.extend("placeholder %s: %s" % (path, ", ".join(files)) for path, files in result["placeholders"])
        lines.extend("out of scope change: " + path for path in result["out_of_scope"])
    lines.extend("run-folder file: " + path for path in result["run_files"])
    if why_not_checked:
        lines.append("file check: not checked")
        return 1, lines
    counts = [("not done", sum(1 for row in result["units"] if row["status"] == "not done")),
              ("partly", sum(1 for row in result["units"] if row["status"] == "partly")),
              ("out of scope", len(result["out_of_scope"])),
              ("run-folder files", len(result["run_files"]))]
    found = ["%s: %d" % pair for pair in counts if pair[1]]
    skipped = sum(1 for row in result["units"] if row["status"] == "not checked")
    if found:
        lines.append("file check: findings (%s)" % ", ".join(found))
    elif skipped:
        lines.append("file check: nothing found (units not checked: %d)" % skipped)
    else:
        lines.append("file check: nothing found")
    lines.append(LAST_LINE)
    return (1 if found else 0), lines


def check(plan_path, diff_path, run_name=None):
    if not plan_path.is_file():
        return 1, "not checked: no plan file at %s. Give the path of the plan in the run folder." % plan_path
    if not diff_path.is_file():
        return 1, "not checked: no diff file at %s. Save the diff of the pull request there first." % diff_path
    units = plan_units(plan_path.read_text(encoding="utf-8"))
    changed = changed_files(diff_path.read_text(encoding="utf-8", errors="replace"))
    why = None
    if not changed:
        why = "the diff names no file. Did `gh pr diff` fail?"
    elif units is None:
        why = 'the plan has no section "Units and files". Check the units by reading the plan.'
    elif not any(paths for _, paths in units):
        why = 'the "Units and files" table names no file. Check the units by reading the plan.'
    code, lines = render(coverage(None if why else units, changed, run_name), len(changed), why)
    return code, "\n".join(lines)


class UseError(Exception):
    """The arguments are wrong."""


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise UseError(message)


def build_parser():
    parser = Parser(prog="plan_coverage.py", add_help=False)
    parser.add_argument("plan")
    parser.add_argument("diff")
    parser.add_argument("--run-name")
    return parser


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        args = build_parser().parse_args(argv)
    except UseError as error:
        print("%s (got: %s): %s" % (USE, " ".join(argv), error), file=sys.stderr)
        return 2
    if args.run_name is not None and ("/" in args.run_name or not args.run_name.strip()):
        print("--run-name is the name of the run folder, not a path (got: %s)" % args.run_name, file=sys.stderr)
        return 2
    try:
        plan_path = Path(args.plan).expanduser().resolve()
        diff_path = Path(args.diff).expanduser().resolve()
        code, message = check(plan_path, diff_path, args.run_name)
    except Exception as error:  # a crash must never look like exit 1
        print("error: unexpected failure in check: %r" % (error,), file=sys.stderr)
        return 2
    print(message, file=sys.stdout if code == 0 else sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
