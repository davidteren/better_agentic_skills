#!/usr/bin/env python3
"""Print the cost of orchestrated runs from their runs.jsonl files.

Usage:

  runs_cost.py [<folder> ...]

Each folder can be one run folder, a project folder, or a whole orchestration
folder. The script finds every runs.jsonl below it. With no folder it reads the
orchestration folder of the config files (see ba_config.py; the default is
~/Projects/orchestration, the default folder). It writes nothing and has no flags.

For each run it prints the helper rows, the run total, the three largest
helpers by context tokens, and the cost per merged item (from WORKLIST.md).
The total, the largest helpers and the cost per item count a helper one time,
with the numbers of its last line.
The "real model" block compares the model that each brief asked for with
ran_models, the model ids that transcript_cost.py read in the transcript.
The lines of the orchestrator sessions print in their own block. The counts,
the run total and the tables are for the lines of the helpers only.

context_tokens is the helper's context size at its last step, as the harness
reports it. It is not the billed total.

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
from collections import Counter
from pathlib import Path

import ba_config

ORCHESTRATOR_ROLE = "orchestrator"
ORCHESTRATOR_NUMBERS = ("turns", "billed_input", "cache_read_tokens", "cache_write_tokens", "output_tokens")
NOTE = "context_tokens is the helper's context size at its last step. It is not the billed total."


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


def _words(text):
    return Counter(re.findall(r"[a-z0-9]+", text.lower()))


def _version(model):
    """The version numbers in order. A date, a "1m" and the "-v1:0" at the end of a provider id are not versions."""
    return re.findall(r"(?<![a-z0-9])\d{1,2}(?![a-z0-9])", re.sub(r"-v\d+:\d+$", "", model.lower()))


def model_differs(asked, ran_models):
    """True when a ran model lacks a word of the asked model or has another version.

    "Opus 5.6" fits claude-opus-5-6. "Opus 5" does not fit claude-opus-5-6. "Opus" fits each version.
    """
    wanted = _words(asked) if isinstance(asked, str) else None
    if not wanted:
        return True
    version = _version(asked)
    return any(wanted - _words(ran) or (version and version != _version(ran)) for ran in ran_models)


def _ran_models(record):
    """The list of the line, or None when the real model is not known."""
    value = record.get("ran_models")
    if isinstance(value, list) and value and all(isinstance(model, str) for model in value):
        return value
    return None


def latest(records):
    """One line for each helper. A resumed helper's later line holds its totals so far, not the work since the last."""
    out, by_id = [], {}
    for record in records:
        key = record.get("helper_id")
        if not isinstance(key, str) or not key:
            out.append(record)
        elif key not in by_id:
            by_id[key] = dict(record)
            out.append(by_id[key])
        else:  # a line with no number keeps the earlier one
            by_id[key].update((name, value) for name, value in record.items() if value is not None)
    return out


def summarise(records, groups):
    orchestrator = [r for r in records if r.get("role") == ORCHESTRATOR_ROLE]
    records = [r for r in records if r.get("role") != ORCHESTRATOR_ROLE]
    rows = []
    for record in records:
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
            "ran_models": _ran_models(record),
        })
    not_known = [row for row in rows if row["ran_models"] is None]
    differs = [{key: row[key] for key in ("group", "role", "model", "ran_models")} for row in rows
               if row["ran_models"] and model_differs(row["model"], row["ran_models"])]
    with_tokens = [row for row in rows if row["context_tokens"] is not None]
    helpers = latest(records)
    total = {
        "context_tokens": _sum(number(r, "context_tokens") for r in helpers),
        "tool_uses": _sum(number(r, "tool_uses") for r in helpers),
        "minutes": _minutes(_sum(number(r, "duration_ms") for r in helpers)),
    }
    largest = sorted((r for r in helpers if number(r, "context_tokens") is not None),
                     key=lambda r: r["context_tokens"], reverse=True)[:3]
    largest = [{key: r.get(key) for key in ("group", "role", "context_tokens")} for r in largest]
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
            mine = [r for r in helpers if r.get("group") == group]
            sums = {
                "context_tokens": _sum(number(r, "context_tokens") for r in mine),
                "tool_uses": _sum(number(r, "tool_uses") for r in mine),
                "duration_ms": _sum(number(r, "duration_ms") for r in mine),
            }
            builders = [r for r in mine if r.get("role") == "builder"]
            closed = builders[-1].get("items_closed") if builders else None
            items = len(closed) if isinstance(closed, list) and closed else info["items"]
            row = {"group": group, "items": items, "context_tokens": None, "tool_uses": None, "minutes": None}
            if items is None:
                unknown_items.append(group)
            else:
                if sums["context_tokens"] is not None:
                    row["context_tokens"] = int(round(sums["context_tokens"] / float(items)))
                if sums["tool_uses"] is not None:
                    row["tool_uses"] = int(round(sums["tool_uses"] / float(items)))
                if sums["duration_ms"] is not None:
                    row["minutes"] = round(sums["duration_ms"] / 60000.0 / items, 1)
            per_item.append(row)
    counts = {
        "lines": len(records),
        "repeats": len(records) - len(helpers),
        "helpers_with_tokens": sum(1 for r in helpers if number(r, "context_tokens") is not None),
        "by_orchestrator": sum(1 for r in records if r.get("written_by") == "orchestrator"),
        "no_written_by": sum(1 for r in records if "written_by" not in r),
        "with_tokens": len(with_tokens),
        "partial": sum(1 for r in records if r.get("partial") is True),
        "with_ran_models": len(rows) - len(not_known),
        "no_transcript": sum(1 for row in not_known if row["turns"] is None),
        "read_no_model": sum(1 for row in not_known if row["turns"] is not None),
    }
    return {"rows": rows, "total": total, "largest": largest, "per_item": per_item,
            "not_merged": not_merged, "unknown_items": unknown_items, "counts": counts,
            "groups": groups, "differs": differs, "orchestrator": orchestrator}


def _show(value):
    if value is None:
        return "-"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, list):
        return ", ".join(value)
    return str(value)


def _table(header, rows):
    widths = [len(h) for h in header]
    for row in rows:
        widths = [max(w, len(c)) for w, c in zip(widths, row)]
    return ["  ".join(cell.ljust(width) for cell, width in zip(line, widths)).rstrip()
            for line in [header] + rows]


def _real_model(summary):
    counts, differs = summary["counts"], summary["differs"]
    line = "real model: ran_models on %d of %d lines" % (counts["with_ran_models"], counts["lines"])
    if counts["with_ran_models"]:
        line += " | differs on %d" % len(differs)
    out = [line]
    for row in differs:
        out.append("  %s %s: asked %s, ran %s" % tuple(
            _show(row[key]) for key in ("group", "role", "model", "ran_models")))
    not_known = counts["no_transcript"] + counts["read_no_model"]
    if not_known:
        out.append("  not known on %d: no transcript read %d | transcript read, no model %d"
                   % (not_known, counts["no_transcript"], counts["read_no_model"]))
    return out


def _orchestrator_sessions(records):
    if not records:
        return ["orchestrator sessions: none recorded"]
    out = ["orchestrator sessions: %d (not in the lines count, not in the run total)" % len(records)]
    for record in records:
        parts = [_show(record.get("helper_id")),
                 "%s, effort %s" % (_show(record.get("model")), _show(record.get("effort"))),
                 "ran %s" % _show(_ran_models(record))]
        parts += ["%s %s" % (key, _show(number(record, key))) for key in ORCHESTRATOR_NUMBERS]
        out.append("  " + " | ".join(parts))
    return out


def render(run_name, summary, bad_lines, skipped_rows):
    counts, total = summary["counts"], summary["total"]
    out = ["== %s" % run_name]
    unreadable = "%d (line %s)" % (len(bad_lines), ", ".join(str(n) for n in bad_lines)) if bad_lines else "0"
    line = "lines: %d | written by the orchestrator: %d | with context_tokens: %d | partial: %d | unreadable: %s" % (
        counts["lines"], counts["by_orchestrator"], counts["with_tokens"], counts["partial"], unreadable)
    if counts["no_written_by"]:
        line += " | no written_by: %d" % counts["no_written_by"]
    out.append(line)
    # The total adds one line for each helper, so the count beside it does too.
    out.append("run total: context_tokens %s (from %d of %d %s) | tool_uses %s | minutes %s" % (
        _show(total["context_tokens"]), counts["helpers_with_tokens"], counts["lines"] - counts["repeats"],
        "helpers" if counts["repeats"] else "lines",
        _show(total["tool_uses"]), _show(total["minutes"])))
    if counts["repeats"]:
        out.append("earlier lines of a resumed helper, not added again: %d" % counts["repeats"])
    if skipped_rows:
        out.append("worklist rows skipped: %d" % skipped_rows)
    out.append("")
    header = ["group", "role", "model", "effort", "context_tokens", "tool_uses", "turns", "minutes",
              "partial", "written_by", "ran_models"]
    out.extend(_table(header, [[_show(row[key]) for key in header] for row in summary["rows"]]))
    out.append("")
    out.extend(_real_model(summary))
    out.append("")
    out.extend(_orchestrator_sessions(summary["orchestrator"]))
    out.append("")
    if summary["largest"]:
        out.append("three largest helpers by context tokens:")
        for index, row in enumerate(summary["largest"], start=1):
            out.append("%d. %s %s %d" % (index, _show(row["group"]), _show(row["role"]), row["context_tokens"]))
    else:
        out.append("three largest helpers by context tokens: none (no line has context_tokens)")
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
