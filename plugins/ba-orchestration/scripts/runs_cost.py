#!/usr/bin/env python3
"""Print the cost of orchestrated runs from their runs.jsonl files.

Usage:

  runs_cost.py [<folder> ...]

Each folder can be one run folder, a project folder, or a whole orchestration
folder. The script finds every runs.jsonl below it. With no folder it reads the
orchestration folder of the config files (see ba_config.py; the default is
~/Projects/orchestration, the default folder). It writes nothing and has no flags.

For each run it prints the helper rows, the run total, the billed total, the
three largest helpers by context tokens, the billed tokens per helper, and the
cost and billed tokens per merged item (from WORKLIST.md).

context_tokens is the helper's context size at its last step, as the harness
reports it. It is not the billed total. The billed numbers are the token counts
in the transcripts of the helper and its child agents (see helper_usage.py), a
lower bound of what the provider billed. turns counts the helper's own requests
only. A transcript total is cumulative, so for lines that share one helper_id
only one line counts: the last one with billed numbers. A - means the number
was not recorded.

Exit codes: 0 the report is printed. 1 no runs.jsonl was found.
2 wrong use (an argument that is not a folder), a config file that is not valid,
a runs.jsonl that cannot be read (the other runs are still reported), or an
unexpected failure.

Python 3.9 or later, standard library only.
"""

import json
import os
import re
import sys
from pathlib import Path

import ba_config

NOTE = ("context_tokens is the helper's context size at its last step. It is not the billed total. "
        "The billed numbers are the token counts in the transcripts of the helper and its child agents, "
        "a lower bound of what the provider billed. turns counts the helper's own requests only. "
        "A - means the number was not recorded.")
BILLED = ("billed_input_tokens", "billed_cache_read_tokens", "billed_cache_write_tokens", "billed_output_tokens")
BILLED_LABELS = ["input", "cache_read", "cache_write", "output"]


def find_runs(folders):
    found = set()
    for folder in folders:
        for root, dirs, files in os.walk(str(folder)):
            dirs.sort()
            if "runs.jsonl" in files:
                found.add(Path(root, "runs.jsonl").resolve())
    return sorted(found)


def read_lines(path):
    """Return (records, bad_line_numbers)."""
    records, bad = [], []
    for number_, text in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), start=1):
        if not text.strip():
            continue
        try:
            value = json.loads(text)
        except ValueError:
            bad.append(number_)
            continue
        if isinstance(value, dict):
            records.append(value)
        else:
            bad.append(number_)
    return records, bad


def _title(cell, match):
    rest = cell[match.end():]
    if cell.startswith("`") and rest.startswith("`"):  # the backtick that closes `A`
        rest = rest[1:]
    return rest.lstrip(":-. ").strip() or None


def worklist_groups(worklist_path):
    if not worklist_path.is_file():
        return None, 0
    groups, skipped, header = {}, 0, None
    for line in worklist_path.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if not text.startswith("|"):
            header = None
            continue
        cells = [cell.strip() for cell in text.strip("|").split("|")]
        low = [cell.lower() for cell in cells]
        if header is None:
            items_name = "items" if "items" in low else ("issues" if "issues" in low else None)
            if "group" in low and "status" in low and items_name:
                header = (low.index("group"), low.index(items_name), len(cells) - low.index("status"), len(cells))
            continue
        if all(set(cell) <= set("-: ") for cell in cells):
            continue
        group_at, items_at, status_from_end, width = header
        match = re.match(r"`?([A-Za-z0-9][A-Za-z0-9._-]*)", cells[group_at]) if len(cells) >= width else None
        if not match:
            skipped += 1
            continue
        raw_status = cells[-status_from_end].strip("`* ")
        groups[match.group(1)] = {
            "merged": raw_status.lower().startswith("merged"),
            "items": len(re.findall(r"#\d+", cells[items_at])) or None,
            "status": raw_status,
            "title": _title(cells[group_at], match),
        }
    return groups, skipped


def number(record, key):
    value = record.get(key)
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


def _minutes(ms):
    return None if ms is None else round(ms / 60000.0, 1)


def _sum(values):
    values = [v for v in values if v is not None]
    return sum(values) if values else None


def _has_billed(record):
    return any(number(record, key) is not None for key in BILLED)


def counted_flags(records):
    """One flag per record: does it count for the billed numbers?

    A transcript total is cumulative, so of the records that share one helper_id only
    one counts: the last one with billed numbers, else the last one.
    """
    chosen = {}
    for index, record in enumerate(records):
        helper_id = record.get("helper_id")
        if isinstance(helper_id, str) and helper_id:
            if helper_id not in chosen or _has_billed(record) or not _has_billed(records[chosen[helper_id]]):
                chosen[helper_id] = index
    picked = set(chosen.values())
    return [not (isinstance(r.get("helper_id"), str) and r.get("helper_id")) or i in picked
            for i, r in enumerate(records)]


def summarise(records, groups):
    rows = []
    flags = counted_flags(records)
    counted = [record for record, flag in zip(records, flags) if flag]
    for record, flag in zip(records, flags):
        rows.append({
            "group": record.get("group"),
            "role": record.get("role"),
            "model": record.get("model"),
            "effort": record.get("effort"),
            "context_tokens": number(record, "context_tokens"),
            "tool_uses": number(record, "tool_uses"),
            "turns": number(record, "turns"),
            "minutes": _minutes(number(record, "duration_ms")),
            "partial": record.get("partial") if isinstance(record.get("partial"), bool) else None,
            "written_by": record.get("written_by"),
            "child_agents": number(record, "child_agents"),
            **{key: number(record, key) for key in BILLED},
            "counted": flag,
        })
    with_tokens = [row for row in rows if row["context_tokens"] is not None]
    total = {
        "context_tokens": _sum(row["context_tokens"] for row in rows),
        "tool_uses": _sum(row["tool_uses"] for row in rows),
        "minutes": _minutes(_sum(number(r, "duration_ms") for r in records)),
    }
    billed_total = {key: _sum(number(r, key) for r in counted) for key in BILLED}
    largest = sorted(with_tokens, key=lambda row: row["context_tokens"], reverse=True)[:3]
    per_item, not_merged, unknown_items = [], [], []
    if groups:
        seen = []
        for record in records:
            if record.get("group") not in seen:
                seen.append(record.get("group"))
        for group in seen:
            info = groups.get(group)
            if not info or not info["merged"]:
                not_merged.append(group)
                continue
            mine = [r for r in records if r.get("group") == group]
            sums = {
                "context_tokens": _sum(number(r, "context_tokens") for r in mine),
                "tool_uses": _sum(number(r, "tool_uses") for r in mine),
                "duration_ms": _sum(number(r, "duration_ms") for r in mine),
            }
            builders = [r for r in mine if r.get("role") == "builder"]
            closed = builders[-1].get("items_closed") if builders else None
            items = len(closed) if isinstance(closed, list) and closed else info["items"]
            row = {"group": group, "items": items, "context_tokens": None, "tool_uses": None, "minutes": None}
            row.update({key: None for key in BILLED})
            mine_counted = [r for r in counted if r.get("group") == group]
            if items is None:
                unknown_items.append(group)
            else:
                if sums["context_tokens"] is not None:
                    row["context_tokens"] = int(round(sums["context_tokens"] / float(items)))
                if sums["tool_uses"] is not None:
                    row["tool_uses"] = int(round(sums["tool_uses"] / float(items)))
                if sums["duration_ms"] is not None:
                    row["minutes"] = round(sums["duration_ms"] / 60000.0 / items, 1)
                for key in BILLED:
                    billed = _sum(number(r, key) for r in mine_counted)
                    if billed is not None:
                        row[key] = int(round(billed / float(items)))
            per_item.append(row)
    counts = {
        "lines": len(records),
        "by_orchestrator": sum(1 for r in records if r.get("written_by") == "orchestrator"),
        "no_written_by": sum(1 for r in records if "written_by" not in r),
        "with_tokens": len(with_tokens),
        "partial": sum(1 for r in records if r.get("partial") is True),
        "with_billed": sum(1 for r in counted if _has_billed(r)),
        "repeat_helpers": len(records) - len(counted),
    }
    return {"rows": rows, "total": total, "billed_total": billed_total, "largest": largest, "per_item": per_item,
            "not_merged": not_merged, "unknown_items": unknown_items, "counts": counts,
            "groups": groups}


def _show(value):
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "true" if value else "false"
    return str(value)


def _table(header, rows):
    widths = [len(h) for h in header]
    for row in rows:
        widths = [max(w, len(c)) for w, c in zip(widths, row)]
    return ["  ".join(cell.ljust(width) for cell, width in zip(line, widths)).rstrip()
            for line in [header] + rows]


def render(run_name, summary, bad_lines, skipped_rows):
    counts, total = summary["counts"], summary["total"]
    out = ["== %s" % run_name]
    unreadable = "%d (line %s)" % (len(bad_lines), ", ".join(str(n) for n in bad_lines)) if bad_lines else "0"
    line = "lines: %d | written by the orchestrator: %d | with context_tokens: %d | partial: %d | unreadable: %s" % (
        counts["lines"], counts["by_orchestrator"], counts["with_tokens"], counts["partial"], unreadable)
    if counts["no_written_by"]:
        line += " | no written_by: %d" % counts["no_written_by"]
    out.append(line)
    line = "run total: context_tokens %s (from %d of %d lines) | tool_uses %s | minutes %s" % (
        _show(total["context_tokens"]), counts["with_tokens"], counts["lines"],
        _show(total["tool_uses"]), _show(total["minutes"]))
    if counts["repeat_helpers"]:
        line += " | includes earlier lines of a resumed helper: %d" % counts["repeat_helpers"]
    out.append(line)
    billed = summary["billed_total"]
    line = "billed total: input %s | cache_read %s | cache_write %s | output %s (from %d of %d lines)" % (
        tuple(_show(billed[key]) for key in BILLED)
        + (counts["with_billed"], counts["lines"] - counts["repeat_helpers"]))
    if counts["repeat_helpers"]:
        line += " | earlier lines of a resumed helper left out: %d" % counts["repeat_helpers"]
    out.append(line)
    if skipped_rows:
        out.append("worklist rows skipped: %d" % skipped_rows)
    out.append("")
    header = ["group", "role", "model", "effort", "context_tokens", "tool_uses", "turns", "minutes",
              "partial", "written_by"]
    out.extend(_table(header, [[_show(row[key]) for key in header] for row in summary["rows"]]))
    out.append("")
    if summary["largest"]:
        out.append("three largest helpers by context tokens:")
        for index, row in enumerate(summary["largest"], start=1):
            out.append("%d. %s %s %d" % (index, _show(row["group"]), _show(row["role"]), row["context_tokens"]))
    else:
        out.append("three largest helpers by context tokens: none (no line has context_tokens)")
    out.append("")
    if not counts["with_billed"]:
        out.append("billed tokens per helper: none (no line has them)")
    else:
        out.append("billed tokens per helper:")
        keys = ["group", "role", "model", "turns", "child_agents"] + list(BILLED)
        out.extend(_table(["group", "role", "model", "turns", "child_agents"] + BILLED_LABELS,
                          [[_show(row[key]) for key in keys] for row in summary["rows"] if row["counted"]]))
    out.append("")
    if summary["groups"] is None:
        out.append("per merged item: no WORKLIST.md beside this runs.jsonl")
    elif not summary["per_item"]:
        out.append("per merged item: no group is merged in WORKLIST.md")
    else:
        out.append("per merged item:")
        header = ["group", "items", "context_tokens", "tool_uses", "minutes"]
        out.extend(_table(header, [[_show(row[key]) for key in header] for row in summary["per_item"]]))
        if summary["unknown_items"]:
            out.append("items unknown for: %s" % ", ".join(summary["unknown_items"]))
        if counts["with_billed"]:
            out.append("billed tokens per merged item:")
            keys = ["group", "items"] + list(BILLED)
            out.extend(_table(["group", "items"] + BILLED_LABELS,
                              [[_show(row[key]) for key in keys] for row in summary["per_item"]]))
    if summary["not_merged"] and summary["groups"] is not None:
        out.append("not merged, left out: %s" % ", ".join(_show(g) for g in summary["not_merged"]))
    out.append("")
    out.append(NOTE)
    return "\n".join(out)


def report(path):
    records, bad = read_lines(path)
    groups, skipped = worklist_groups(path.parent / "WORKLIST.md")
    run_name = "/".join(path.parent.parts[-2:])
    return render(run_name, summarise(records, groups), bad, skipped)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        if any(arg.startswith("-") for arg in argv):
            print("error: runs_cost.py has no flags. Usage: runs_cost.py [<folder> ...]", file=sys.stderr)
            return 2
        if argv:
            folders = [Path(arg).expanduser().resolve() for arg in argv]
        else:
            try:
                folders = [ba_config.resolve_folder(os.getcwd())]
            except ba_config.ConfigError as error:
                print("error: %s" % error, file=sys.stderr)
                return 2
        for folder in folders:
            if not folder.is_dir():
                print("%s: not a folder" % folder, file=sys.stderr)
                return 2
        runs = find_runs(folders)
        if not runs:
            print("no runs.jsonl under %s" % ", ".join(str(f) for f in folders), file=sys.stderr)
            return 1
        texts, unreadable = [], 0
        for path in runs:
            try:
                texts.append(report(path))
            except (OSError, ValueError) as error:
                unreadable += 1
                texts.append("== %s\nunreadable: %s (%s). The other runs are still reported."
                             % ("/".join(path.parent.parts[-2:]), path, error))
        print("\n\n".join(texts))
        if unreadable:
            print("%d runs.jsonl could not be read; see the report." % unreadable, file=sys.stderr)
            return 2
        return 0
    except Exception as error:  # a crash must never look like exit 1
        print("error: unexpected failure in runs_cost: %r" % (error,), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
