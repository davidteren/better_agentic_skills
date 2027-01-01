#!/usr/bin/env python3
"""Print one JSON snapshot of every orchestrated run, for the run pane.

Usage:

  run_snapshot.py [--folder DIR] [--now ISO-TIME]

Without --folder it reads the orchestration folder of the config files (see
ba_config.py). --now (for example 2026-12-02T10:00:00Z) is for tests only.

A run folder is <folder>/<project>/<run>/ that holds WORKLIST.md. The snapshot
reads QUEUE.md, WORKLIST.md, DECISIONS.md, run-config.yml, LOCK, state/*.json and
runs.jsonl.
A run that cannot be read adds a line to "errors" and is left out; the other
runs still show. No orchestration folder gives no runs and no errors.

"needs_you" lists only what stops a run or waits on the owner: a blocked, parked or
plan-no-go group, each unanswered row in "Parked" of DECISIONS.md, a final PR
that is not verified, and a queue row that says needs owner. The "## Open (owner)" items of DECISIONS.md go to
"open_decisions": the run goes on with its default for each. The readers also accept the words of versions
before 0.12.0 (the LEGACY_ constants).

It writes nothing. Exit codes: 0 the snapshot is printed. 2 wrong use or a
config file that is not valid, with the reason on stderr.

Python 3.9 or later, standard library only.
"""

import argparse
import json
import os
import re
import sys
from pathlib import Path

import ba_config
import runs_cost
import runstate

SCHEMA_VERSION = 1
NOTE_LIMIT = 200
# Words written by plugin versions before 0.12.0. The readers still accept them.
LEGACY_QUEUE_WORD = "needs david"
LEGACY_OPEN_HEADING = "Open (David)"
LEGACY_PARKED_HEADING = "Parked (the run waits for David)"
LEGACY_ANSWER_COLUMN = "david's answer"

# Fixed words. They never hold the name of a person. The first entry of each tuple is the one the templates write.
NEEDS_OWNER = "needs owner"
OPEN_HEADINGS = ("Open (owner)", LEGACY_OPEN_HEADING)
PARKED_HEADINGS = ("Parked (the run waits for the owner)", LEGACY_PARKED_HEADING)
ANSWER_COLUMNS = ("owner's answer", LEGACY_ANSWER_COLUMN)
# No key is the start of another key, so the order of the keys does not matter.
QUEUE_WORDS = {NEEDS_OWNER: NEEDS_OWNER, "needs-owner": NEEDS_OWNER, "needs the owner": NEEDS_OWNER,
               LEGACY_QUEUE_WORD: NEEDS_OWNER, "waiting": "waiting", "running": "running", "done": "done"}
# The defaults of docs/FILES.md. A run's own Budget table in WORKLIST.md wins.
DEFAULT_CAPS = {"planner": 200000, "builder": 250000, "verifier": 95000}
RUN_CAP_FACTOR = 1.5
BUDGET_ROWS = {"one planner": "planner", "one builder": "builder", "one verifier": "verifier", "the whole run": "run"}
STEPS = {
    "todo": "todo",
    "planning": "plan", "plan-go": "plan",
    "building": "build",
    "pr-open": "pr",
    "verified": "verify", "needs-fix": "verify",
    "merged": "merged",
    "plan-no-go": "stopped", "blocked": "stopped", "parked": "stopped", "skipped": "stopped", "waiting": "stopped",
}
QUIET_MOMENTS = ("done", "stopped")
# The stage whose skill does the main work of a helper. The orchestrator calls the skill of stage_open_pr itself.
STAGE_OF_ROLE = {"planner": "stage_plan", "builder": "stage_build", "verifier": "stage_verify"}


class RunError(Exception):
    """A run folder cannot be read as the snapshot expects."""


def cut(text):
    text = " ".join(text.split())
    return text if len(text) <= NOTE_LIMIT else text[:NOTE_LIMIT - 1].rstrip() + "…"


def table_rows(lines):
    """Yield the cells of each table row in lines, header first, without separator rows."""
    for line in lines:
        text = line.strip()
        if not text.startswith("|"):
            continue
        cells = [cell.strip() for cell in re.split(r"(?<!\\)\|", text.strip("|"))]  # "\|" is text, not an end
        if all(set(cell) <= set("-: ") for cell in cells):
            continue
        yield cells


def section(text, title):
    """Return the lines under the '## <title>' heading, up to the next '## ' heading."""
    out, inside = [], False
    for line in text.splitlines():
        if line.startswith("## "):
            if inside:
                break
            inside = line[3:].strip().lower() == title.lower()
            continue
        if inside:
            out.append(line)
    return out


def status_word(status):
    match = re.match(r"[a-z-]+", status.lower())
    return match.group(0) if match else ""


def queue_status(text):
    low = text.lower()
    for word, name in QUEUE_WORDS.items():
        if low.startswith(word) and (len(low) == len(word) or not low[len(word)].isalnum()):
            note = text[len(word):].strip(" :,.-")
            if note.startswith("(") and ")" in note:  # "running (third pass): x" gives "third pass: x"
                note = note[1:].replace(")", "", 1)
            return name, cut(note) or None
    return None, cut(text) or None


def read_queue(folder):
    """Return {(project, run): (queue, queue_note)} from QUEUE.md. The first row of a run wins."""
    path = folder / "QUEUE.md"
    if not path.is_file():
        return {}
    rows, header = {}, None
    for cells in table_rows(path.read_text(encoding="utf-8").splitlines()):
        low = [cell.lower() for cell in cells]
        if header is None:
            if {"project", "run", "status"} <= set(low):
                header = (low.index("project"), low.index("run"), low.index("status"))
            continue
        if len(cells) <= max(header):
            continue
        match = re.search(r"`([^`]+)`", cells[header[1]])
        if match:
            rows.setdefault((cells[header[0]], match.group(1)), queue_status(cells[header[2]]))
    return rows


def unanswered_parked(text):
    """Return (question, group) for each "Parked" row whose answer cell is empty, under each heading form."""
    return [row for title in PARKED_HEADINGS for row in _unanswered_rows(section(text, title))]


def _unanswered_rows(lines):
    out, header = [], None
    for cells in table_rows(lines):
        low = [cell.lower() for cell in cells]
        if header is None:
            if "question" in low and "group" in low:
                answer = next((low.index(name) for name in ANSWER_COLUMNS if name in low), len(cells) - 1)
                header = (low.index("group"), low.index("question"), answer, len(cells))
            continue
        if len(cells) < header[3]:
            continue
        answer = cells[header[2]].strip()
        question = cells[header[1]].strip()
        if answer and not answer.startswith("<"):
            continue
        if not question or question.startswith("<"):
            continue
        out.append((cut(question), cells[header[0]].strip() or None))
    return out


def open_decisions(text):
    """Return (text, group) for each table row or list item under '## Open (owner)' or the older heading."""
    return [item for title in OPEN_HEADINGS for item in _open_items(section(text, title))]


def _open_items(lines):
    out, header = [], None
    for line in lines:
        item = re.match(r"\s*(?:[-*]|\d+\.)\s+(.*)", line)
        if item and not item.group(1).startswith("<"):
            out.append((cut(item.group(1)), None))
    for cells in table_rows(lines):
        low = [cell.lower() for cell in cells]
        if header is None:
            question = low.index("question") if "question" in low else min(1, len(cells) - 1)
            header = (question, low.index("group") if "group" in low else None)
            continue
        text_cell = cells[header[0]] if header[0] < len(cells) else ""
        if not text_cell or text_cell.startswith("<"):
            continue
        group = cells[header[1]] if header[1] is not None and header[1] < len(cells) else None
        out.append((cut(text_cell), group or None))
    return out


def budget_caps(worklist_text, group_count):
    """Return ({role: cap}, run_cap) from the worklist's Budget table, else the defaults."""
    caps, run_cap = dict(DEFAULT_CAPS), None
    for cells in table_rows(section(worklist_text, "Budget")):
        role = BUDGET_ROWS.get(cells[0].lower())
        match = re.match(r"([\d,]+)", cells[1]) if role and len(cells) > 1 else None
        if match:
            value = int(match.group(1).replace(",", ""))
            if role == "run":
                run_cap = value
            else:
                caps[role] = value
    if run_cap is None:
        # shortcut: counts every group as one planner and one builder; parse the plan column if that misleads.
        run_cap = int((caps["planner"] + caps["builder"]) * group_count * RUN_CAP_FACTOR)
    return caps, run_cap


ROUTINE_REASON = "routine group"  # RULES.md, "Routine and full groups", gives these words


def tool_names(record, planned=False):
    """Return the tools a record skipped.

    It leaves out the planned 'subagent:' skips, which the orchestrator runs itself, unless planned is True.
    """
    names = []
    for row in record.get("tools_skipped") or []:
        if not planned and isinstance(row, dict) and str(row.get("reason", "")).strip().lower().startswith("subagent:"):
            continue
        tool = row.get("tool") if isinstance(row, dict) else row
        if isinstance(tool, str):
            names.append(tool.strip().lstrip("/").rsplit(":", 1)[-1].strip().lower())
    return names


def routine_skips(record, settings):
    """Return the lenses that a builder record skipped with the reason "routine group" and that the run lets a
    routine group leave out."""
    keep = settings.get(ba_config.ROUTINE_LENSES_KEY, ())
    rows = [row for row in record.get("tools_skipped") or [] if isinstance(row, dict)
            and str(row.get("reason", "")).strip().lower().startswith(ROUTINE_REASON)]
    return {name for name in tool_names({"tools_skipped": rows}) if name not in keep} \
        if record.get("role") == "builder" else set()


def snapshot_run(run, queue_row, now):
    worklist_text = (run / "WORKLIST.md").read_text(encoding="utf-8")
    groups_map, _skipped = runs_cost.worklist_groups(run / "WORKLIST.md")
    if not groups_map:
        raise RunError("WORKLIST.md has no groups table")
    decisions_path = run / "DECISIONS.md"
    decisions_text = decisions_path.read_text(encoding="utf-8") if decisions_path.is_file() else ""
    records, bad_lines = [], []
    if (run / "runs.jsonl").is_file():
        records, bad_lines = runs_cost.read_lines(run / "runs.jsonl")
    states = runstate.helper_states(run)
    queue, queue_note = queue_row if queue_row else (None, None)
    problems, needs_you = [], []
    if queue is None and queue_note:
        problems.append("Unknown status in QUEUE.md: " + queue_note)

    try:
        lock, lock_state = runstate.read_lock(run), None
    except runstate.UnreadableError:
        lock, lock_state = None, "unreadable"
    sign, source = runstate.last_sign_of_life(lock, states)
    if lock_state is None:
        if lock is None:
            lock_state = "none"
        else:
            lock_state = "fresh" if (now - sign).total_seconds() <= runstate.STALE_SECONDS else "stale"
    if lock_state == "stale" and queue == "running":
        problems.append("The orchestrator lock is stale (last sign of life %s ago) while the queue says running."
                        % runstate.age_text((now - sign).total_seconds()))
    if lock_state == "unreadable":
        problems.append("LOCK cannot be read.")

    caps, run_cap = budget_caps(worklist_text, len(groups_map))
    newest = {}
    for record in records:
        newest[(record.get("group"), record.get("role"))] = record
    skipped_text = "\n".join(section(decisions_text, "Skipped review lenses")).lower()
    try:
        settings = ba_config.settings_of_run(run)
        required = ba_config.required_tools(settings[ba_config.LENSES_KEY])
    except ba_config.ConfigError as error:
        settings, required = {}, ()  # the settings are unknown, so no skipped skill can be judged
        problems.append("run-config.yml cannot be read: %s" % error)
    for record in records:
        left_out = routine_skips(record, settings)
        for name in tool_names(record):
            if name in required and name not in left_out and not re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(name), skipped_text):
                problems.append("%s %s skipped %s, and DECISIONS.md does not list it under Skipped review lenses."
                                % (record.get("group"), record.get("role"), name))
        stage_skill = settings.get(STAGE_OF_ROLE.get(record.get("role")))
        # A partial record is of a helper that stopped early, so it says nothing about the stage skill.
        # The orchestrator runs only a review lens for a helper, so a "subagent:" reason does not cover a stage skill.
        if stage_skill and not record.get("partial") \
                and stage_skill in tool_names(record, planned=stage_skill not in required):
            problems.append("%s %s skipped the stage skill %s."
                            % (record.get("group"), record.get("role"), stage_skill))
    if bad_lines:
        problems.append("runs.jsonl has unreadable lines: %s." % ", ".join(str(n) for n in bad_lines))

    helpers_by_group = {}
    active = 0
    for name, state in states:
        if state is None:
            problems.append("state/%s cannot be read." % name)
            continue
        group, role = state["group"], state["role"]
        record = newest.get((group, role), {})
        tokens = runs_cost.number(record, "context_tokens")
        cap = caps.get(role)
        helper = {
            "role": role, "moment": state["moment"], "at": state["at"], "pr": state.get("pr"),
            "note": state.get("note"), "model": record.get("model"), "effort": record.get("effort"),
            "context_tokens": tokens, "cap": cap,
        }
        if group not in groups_map:
            problems.append("state/%s names group %s, which is not in WORKLIST.md." % (name, group))
            continue
        helpers_by_group.setdefault(group, []).append(helper)
        if state["moment"] not in QUIET_MOMENTS:
            active += 1
            age = (now - runstate.parse_time(state["at"])).total_seconds()
            if age > runstate.STALE_SECONDS and queue != "done":
                problems.append("%s %s has written no state for %s (last: %s)."
                                % (group, role, runstate.age_text(age), state["moment"]))
        if tokens is not None and cap is not None and tokens > cap:
            problems.append("%s %s is over its cap: %d of %d context tokens." % (group, role, tokens, cap))

    groups, merged, all_closed = [], 0, True
    for group_id, info in groups_map.items():
        status = info["status"]
        word = status_word(status)
        low = status.lower()
        step = STEPS.get(word)
        merged += step == "merged"
        all_closed = all_closed and word in ("merged", "skipped")
        helpers = helpers_by_group.get(group_id, [])
        pr_match = re.match(r"(?:pr-open|verified|needs-fix)\s*#(\d+)", low)
        pr = int(pr_match.group(1)) if pr_match else None
        if pr is None:
            with_pr = [h for h in helpers if isinstance(h["pr"], int)]
            pr = max(with_pr, key=lambda h: h["at"])["pr"] if with_pr else None
        groups.append({"id": group_id, "title": info["title"], "status": cut(status), "word": word, "step": step, "pr": pr,
                       "helpers": helpers})
        if word in ("blocked", "plan-no-go"):
            needs_you.append({"kind": "blocked", "text": cut("%s %s" % (group_id, status)), "group": group_id})
        elif word == "parked":
            needs_you.append({"kind": "parked", "text": cut("%s %s" % (group_id, status)), "group": group_id})
        elif "final, not verified" in low or "not verified: model" in low or (word == "needs-fix" and "final" in low):
            needs_you.append({"kind": "unverified", "text": cut("%s %s" % (group_id, status)), "group": group_id})

    for question, group in unanswered_parked(decisions_text):
        needs_you.append({"kind": "parked", "text": question, "group": group})

    closed = queue == "done" or all_closed
    # The run goes on with the planner's pick for each open decision, so they never stop it and are not needs_you.
    # A finished run took every default, so it lists none.
    decisions = [] if closed else [{"text": text, "group": group} for text, group in open_decisions(decisions_text)]
    if queue == NEEDS_OWNER:
        needs_you.append({"kind": "queue", "text": queue_note or "The queue says needs owner.", "group": None})

    used = sum(runs_cost.number(r, "context_tokens") or 0 for r in records)
    if used > run_cap:
        problems.append("The run is over its cap: %d of %d context tokens." % (used, run_cap))

    if needs_you:
        health = "needs-you"
    elif closed:  # a finished run's problem lines are history; they stay listed
        health = "done"
    elif problems:
        health = "problem"
    else:
        health = "healthy"
    return {
        "project": run.parent.name,
        "run": run.name,
        "path": str(run),
        "queue": queue,
        "queue_note": queue_note,
        "lock": {"state": lock_state, "last_sign_of_life": runstate.time_text(sign) if sign else None,
                 "source": source},
        "health": health,
        "groups": groups,
        "needs_you": needs_you,
        "open_decisions": decisions,
        "problems": list(dict.fromkeys(problems)),
        "budget": {"used": used, "cap": run_cap},
        "counts": {"groups": len(groups), "merged": merged, "active": active},
    }


def run_folders(folder, errors):
    out = []
    for project in sorted(folder.iterdir()):
        if not project.is_dir() or project.name.startswith("."):
            continue
        try:
            out.extend(run for run in sorted(project.iterdir()) if (run / "WORKLIST.md").is_file())
        except OSError as error:
            errors.append("%s: %s" % (project.name, error))
    # Newest first: run names start with their date.
    return sorted(out, key=lambda run: (run.name, run.parent.name), reverse=True)


def snapshot(folder, now):
    result = {"schema_version": SCHEMA_VERSION, "folder": str(folder), "generated_at": runstate.time_text(now),
              "runs": [], "errors": []}
    if not folder.is_dir():
        return result
    try:
        queue = read_queue(folder)
    except (OSError, ValueError) as error:
        queue = {}
        result["errors"].append("QUEUE.md: %s" % error)
    for run in run_folders(folder, result["errors"]):
        try:
            result["runs"].append(snapshot_run(run, queue.get((run.parent.name, run.name)), now))
        except Exception as error:  # one bad run never hides the others
            result["errors"].append("%s/%s: %s" % (run.parent.name, run.name, error))
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description="Print one JSON snapshot of every orchestrated run.")
    parser.add_argument("--folder")
    parser.add_argument("--now")
    try:
        args = parser.parse_args(argv)
    except SystemExit as stop:
        return 2 if stop.code else 0
    try:
        now = runstate.parse_time(args.now) if args.now else runstate.utc_now()
    except ValueError:
        print("error: --now must look like 2026-12-02T10:00:00Z", file=sys.stderr)
        return 2
    try:
        folder = Path(args.folder).expanduser().resolve() if args.folder else ba_config.resolve_folder(os.getcwd())
    except ba_config.ConfigError as error:
        print("error: %s" % error, file=sys.stderr)
        return 2
    try:
        print(json.dumps(snapshot(folder, now), indent=2, ensure_ascii=False))
    except OSError as error:
        print("error: cannot read %s: %s" % (folder, error), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
