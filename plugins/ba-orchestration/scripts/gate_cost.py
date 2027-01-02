#!/usr/bin/env python3
"""Print what each review step of one orchestrated run cost: runs, minutes and tokens.

Usage:

  gate_cost.py <run folder> [--session ID]... [--root DIR] [--json]

The review steps are the review lenses of the run (run-config.yml). The numbers
come from the Claude Code transcripts of the run: the sessions that STATE.md
names, each --session, each helper of runs.jsonl that ran as its own session,
and the helpers of all of these. --root is the folder that holds the
transcripts. The default is $CLAUDE_CONFIG_DIR/projects, or ~/.claude/projects.
It writes nothing. The output holds counts and lens names only: no prompt text,
no path and no session id.

A step starts at its Skill call that was not denied, or at a typed /<name>. It
ends at the next review step or the next typed prompt of the same transcript.
In a helper transcript a message of the coordinator ends it too. A tool call
that starts a helper of the run (a helper_id of runs.jsonl), or that sends it a
message by its id, also ends the step. The minutes stop at the last answer
before the end.

The tokens of a step are its own requests plus the requests of the helpers that
it started, also after the step ended. When the coordinator gives such a helper
a new task after the end, the work on that task does not count. A step inside a
step counts for the inner step only. Forks and resumes copy records, so each
step call and each request counts once over all files.
A review with no new Skill call is a step when its gate record holds its start
and end: the step belongs to the transcript whose command wrote those times. A planner or a verifier
runs no review gate, so a skill that it calls is not a step. A line that is not JSON
and a record with a bad timestamp are skipped.

The gate records of the run (gates/*.json) name the commits that each lens
reviewed. When they name more commits than the lens has steps, the report says
"partial" and gives the number.

Exit codes: 0 the report is printed, also when no transcript was found ("not
measured"). 2 wrong use, a config file that is not valid, a file that cannot be
read, or an unexpected failure. There is no exit 1.

Python 3.9 or later, standard library only.
"""

import argparse
import contextlib
import datetime
import glob
import json
import os
import re
import sys
from collections import Counter
from pathlib import Path

import ba_config
import gate_record
import runs_cost
import transcript_cost

TOKENS = ("input", "cache_write", "cache_read", "output")
STARTS_HELPERS = ("Agent", "Task", "Skill", "Workflow")
SESSION_RE = re.compile(r"\b[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b")
SAFE_ID_RE = re.compile(r"[A-Za-z0-9_-]+")
HEREDOC_RE = re.compile(r"<<-?\s*(['\"]?)(\w+)\1.*?^\s*\2\b", re.S | re.M)
QUOTED_RE = re.compile(r"""'[^']*'|"(?:\\.|[^"\\])*"|(?<!\S)\#[^\n]*""", re.S)
# cubic as the program of a command, not as text in a commit message or a search
CUBIC_RE = re.compile(r"(?:^|[;&|(]|\$\()\s*(?:\w+=\S+\s+)*"
                      r"(?:(?:timeout|time|nohup|exec|command|npx)\s+(?:\S+\s+)??)*"
                      r"(?:\S*/)?cubic (review|run)\b", re.M)
WORKFLOW_RE = re.compile(r"\bwf_[\w-]+")
COMMAND_RE = re.compile(r"<command-name>/?([^<\s]+)</command-name>")
BASE_DIR = "Base directory for this skill:"

LIMITS = [
    "A step ends at the next review step, at the next typed prompt, or when the session starts or continues a helper "
    "of the run. In a session with no typed prompt, the other work of the session before that end counts for the "
    "step. A helper whose line in runs.jsonl has no helper id, or that gets a message by a name and not by its id, "
    "does not end a step. When a step started such a helper, all its work counts for the step.",
    "Minutes include the time that the session waited inside a step. Steps in helpers can run at the same time, so the "
    "minutes of all steps can be more than the time of the run.",
    "Only transcripts on this computer count. Claude Code deletes old transcripts, and a cloud session leaves none "
    "here.",
    "A session that worked on two runs, or that STATE.md names for another reason, counts in full for this run.",
    "A review round with no new Skill call and no typed command is a step only when its gate record holds its start "
    "and end time and a transcript holds the command that wrote them. Else its work counts for no step, or for another "
    "step that is still open. The gate records show such a round only when a lens has fewer steps than reviewed commits. "
    "A run with no gates folder has no such check.",
    "cubic CLI calls are the shell commands `cubic review` and `cubic run`, inside and outside the steps. Their tokens "
    "are not known.",
    "A stage skill with the name of a review lens is not a step in a planner or a verifier that runs.jsonl names by "
    "its id. Each other call of that skill counts as a step.",
    "A helper that cannot be linked to its tool call counts as a helper not linked, and not in a step.",
    "Tokens are not money. A cache read costs much less than an input token, and most tokens of a long step are cache "
    "reads.",
]


class ReportError(Exception):
    """The report cannot be made. The text is safe to print: it holds no path."""


@contextlib.contextmanager
def reading(what):
    try:
        yield
    except (OSError, UnicodeError) as error:
        raise ReportError("error: cannot read %s: %s" % (what, type(error).__name__))


def lens_of(skill, lenses):
    name = str(skill or "").split(":")[-1].lstrip("/")
    return name if name in lenses else None


def runs_cubic(command):
    """True when the shell command starts a cubic review. Text in quotes, heredocs and comments does not count."""
    command = HEREDOC_RE.sub("", command)
    command = QUOTED_RE.sub(lambda q: q.group() if q.group()[0] == '"' and "$(" in q.group() else '""', command)
    return bool(CUBIC_RE.search(command))


def seconds(stamp):
    return datetime.datetime.fromisoformat(stamp.replace("Z", "+00:00")).timestamp()


def minutes(start, end):
    return (seconds(end) - seconds(start)) / 60


def text_and_results(content):
    """Split the content of a user record into its text and its tool results."""
    if isinstance(content, str):
        return content, []
    blocks = [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []
    return ("\n".join(str(b.get("text") or "") for b in blocks if b.get("type") == "text"),
            [b for b in blocks if b.get("type") == "tool_result"])


def typed_skill(text, last_command):
    """Return the skill that a typed /<name> loaded, or None. text is a hidden user record."""
    if not text.startswith(BASE_DIR):
        return None
    folder = text[len(BASE_DIR):].strip().split("\n")[0].strip()
    return last_command or os.path.basename(folder.rstrip("/"))


def ends_window(rec, text, helper):
    """True when this user record is a new prompt, not a system or tool record."""
    kind = rec["origin"].get("kind") if isinstance(rec.get("origin"), dict) else None
    if rec.get("isMeta"):
        return helper and kind == "coordinator"
    if not text.strip() or rec.get("isCompactSummary"):
        return False
    if kind:
        return kind == "human"
    if rec.get("turnOrigin") not in (None, "human"):
        return False  # a turn that a notification, a schedule or another agent started
    # Older records name no origin. Text that Claude Code adds starts with a tag.
    content = rec["message"]["content"]
    blocks = [content] if isinstance(content, str) else [b.get("text") for b in content if isinstance(b, dict)]
    return any(b and b.strip() and not b.lstrip().startswith("<") for b in blocks)


def tokens_of(usage):
    return (transcript_cost._optional_int(usage, "input_tokens"), transcript_cost.cache_write(usage),
            transcript_cost._optional_int(usage, "cache_read_input_tokens"),
            transcript_cost._optional_int(usage, "output_tokens"))


def records(path):
    """Yield (record, message, timestamp) for each usable line."""
    with open(path, encoding="utf-8", errors="replace") as lines:
        for line in lines:
            try:
                rec = json.loads(line)
                stamp = rec["timestamp"]
                seconds(stamp)
            except (ValueError, KeyError, TypeError, AttributeError):
                continue
            if isinstance(rec.get("message"), dict):
                yield rec, rec["message"], stamp


def full_stamp(stamp, fraction):
    """The record's time in the form of a transcript time, so that the two compare as text."""
    return "%s.%sZ" % (stamp[:-1], fraction)


def read(path, lenses, timed=()):
    """Return the steps, requests, helper starts and cubic CLI calls of one transcript.

    Each request and helper start carries the id of the step that was open at that moment in this file, or None.
    """
    helper = os.path.basename(path).startswith("agent-")
    events, denied, returned, names, written = [], set(), {}, {}, set()
    last_command = None
    for rec, msg, stamp in records(path):
        if rec.get("type") == "assistant":
            for block in msg.get("content") or []:
                if not isinstance(block, dict) or block.get("type") != "tool_use" or not block.get("id"):
                    continue
                key, name = block["id"], block.get("name")
                given = block.get("input") if isinstance(block.get("input"), dict) else {}
                if name == "Skill" and lens_of(given.get("skill"), lenses):
                    events.append((stamp, "step", key, lens_of(given["skill"], lenses)))
                if name == "Bash":
                    command = str(given.get("command") or "")
                    written.update((lens, start, end) for lens, start, end in timed
                                   if lens in lenses and "%s=%s,%s" % (lens, start, end) in command)
                if name in STARTS_HELPERS:
                    events.append((stamp, "tool", key, name))
                elif name == "Bash" and runs_cubic(str(given.get("command") or "")):
                    events.append((stamp, "cubic", key, bool(given.get("run_in_background"))))
                elif name == "SendMessage":
                    events.append((stamp, "message", key, given.get("to")))
            request = msg.get("id") or rec.get("requestId")
            if isinstance(msg.get("usage"), dict) and request:
                try:
                    events.append((stamp, "request", request, tokens_of(msg["usage"])))
                except ValueError:
                    continue
        elif rec.get("type") == "user":
            text, results = text_and_results(msg.get("content"))
            for block in results:
                key, detail = block.get("tool_use_id"), rec.get("toolUseResult")
                returned[key] = stamp
                if block.get("is_error"):
                    denied.add(key)
                workflow = WORKFLOW_RE.search(json.dumps(block.get("content")))
                names.setdefault(key, {"Workflow": workflow and workflow.group(),
                                       "Agent": detail.get("agentId") if isinstance(detail, dict) else None})
            if ends_window(rec, text, helper):
                events.append((stamp, "prompt", None, bool(rec.get("isMeta"))))  # hidden: from the coordinator
            if rec.get("isMeta") and not rec.get("sourceToolUseID"):
                lens = lens_of(typed_skill(text, last_command), lenses)
                if lens:
                    events.append((stamp, "step", rec.get("uuid") or stamp, lens))
            last_command = (COMMAND_RE.findall(text) or [last_command])[0]

    for lens, start, end in sorted(written, key=lambda w: w[1]):
        first, last = full_stamp(start, "000"), full_stamp(end, "999")  # a record holds whole seconds
        if not any(e[1] == "step" and e[3] == lens and e[2] not in denied and first <= e[0] <= last for e in events):
            key = "%s=%s" % (lens, start)
            events += [(first, "step", key, lens), (last, "end", key, None)]

    out = {"path": path, "helper": helper, "runs": {}, "requests": {}, "tools": {}, "started": {}, "cubic": {},
           "messages": [], "tasks": []}
    current = None

    def close(stamp):
        if current:
            run = out["runs"][current]
            run["closed"] = run["closed"] or stamp

    for stamp, kind, key, value in sorted(events, key=lambda e: e[0]):  # stable: ties keep file order
        if kind == "prompt":
            close(stamp)
            current = None
            if value:
                out["tasks"].append(stamp)
        elif kind == "step" and key not in denied:
            if key != current:
                close(stamp)
            current = key
            out["runs"].setdefault(key, {"lens": value, "start": stamp, "closed": "", "helper": helper})
        elif kind == "end" and key == current:
            close(stamp)
            current = None
        elif kind == "tool":
            out["tools"][key] = (current, stamp)
            started = names.get(key, {}).get("Workflow" if value == "Workflow" else "Agent")
            if started:
                out["started"].setdefault(started, key)
        elif kind == "message" and key not in denied:
            out["messages"].append((current, stamp, value))
        elif kind == "cubic":
            out["cubic"][key] = (stamp, None if value else returned.get(key))
        elif kind == "request":
            out["requests"][key] = (current, stamp, value)  # one request spans several records
    return out


def helper_id(path):
    return os.path.basename(path)[len("agent-"):-len(".jsonl")]


def started_by(path, started):
    """Return the id of the tool call that started this helper, or None.

    started maps a workflow run id or a helper id to its tool call, from the tool results. The .meta.json file
    beside a helper names the call too, but not in every version of Claude Code.
    """
    folder = os.path.basename(os.path.dirname(path))
    if folder in started:
        return started[folder]
    try:
        with open(path[:-len(".jsonl")] + ".meta.json", encoding="utf-8") as meta:
            tool = json.load(meta).get("toolUseId")
    except (OSError, ValueError, AttributeError):
        tool = None
    return tool or started.get(helper_id(path))


def measure(files, lenses, run_helpers):
    """Join the transcripts and add up each step. files is a list of read() results."""
    files = sorted(files, key=lambda f: (f["helper"], f["path"]))  # sessions before their helpers
    runs, started, tools, cubic = {}, {}, {}, {}
    for f in files:
        for key, run in f["runs"].items():
            kept = runs.setdefault(key, dict(run, end=run["start"], own=Counter(), helpers=Counter()))
            kept["closed"] = min(filter(None, (kept["closed"], run["closed"])), default="")
        for name, tool in f["started"].items():
            started.setdefault(name, tool)
        for tool, (run, stamp) in f["tools"].items():
            tools.setdefault(tool, (run, f["path"], stamp))
        for key, call in f["cubic"].items():
            cubic.setdefault(key, call)
    parent = {f["path"]: started_by(f["path"], started) for f in files if f["helper"]}

    # A helper of the run is other work, so its start or a message to it ends the open step.
    starts = {tool for name, tool in started.items() if name in run_helpers}
    starts.update(tool for path, tool in parent.items() if helper_id(path) in run_helpers)
    ends = [(tools[tool][0], tools[tool][2]) for tool in starts if tool in tools]
    ends += [(run, stamp) for f in files for run, stamp, to in f["messages"]
             if isinstance(to, str) and to in run_helpers]
    for run, stamp in ends:
        if run:
            runs[run]["closed"] = min(runs[run]["closed"] or stamp, stamp)

    tasks = {f["path"]: f["tasks"] for f in files}

    def step_of(path, run, stamp):
        """Return the innermost step that this moment of a transcript counts for, or None."""
        seen = set()
        while not (run and (not runs[run]["closed"] or stamp < runs[run]["closed"])):
            if path in seen or parent.get(path) not in tools:
                return None
            seen.add(path)
            run, above, start = tools[parent[path]]
            # The helper works for the step that was open when it got its last task.
            stamp = max([start] + [task for task in tasks[path] if start < task <= stamp])
            path = above
        return run

    total, counted = Counter(), set()
    for f in files:
        for key, (run, stamp, tokens) in f["requests"].items():
            if key in counted:
                continue
            counted.add(key)
            step = step_of(f["path"], run, stamp)
            tokens = dict(zip(TOKENS, tokens))
            total.update(tokens)
            if step and step == run:
                runs[run]["own"].update(tokens)
                runs[run]["end"] = max(runs[run]["end"], stamp)
            elif step:
                runs[step]["helpers"].update(tokens)

    timed = [minutes(start, end) for start, end in cubic.values() if end]
    return {
        "sessions_read": sum(not f["helper"] for f in files),
        "helpers_read": len(parent),
        "helpers_not_linked": sum(tool not in tools for tool in parent.values()),
        "steps": [row(lens, [run for run in runs.values() if run["lens"] == lens]) for lens in lenses],
        "all_work": {kind: total[kind] for kind in TOKENS},
        "cubic_cli": {"calls": len(cubic), "timed_calls": len(timed), "minutes": round(sum(timed), 1)},
    }


def row(lens, runs):
    helpers = sum((run["helpers"] for run in runs), Counter())
    both = sum((run["own"] for run in runs), helpers)
    return {"lens": lens, "runs": len(runs), "runs_in_helpers": sum(run["helper"] for run in runs),
            "minutes": round(sum(minutes(run["start"], run["end"]) for run in runs), 1),
            "tokens": {kind: both[kind] for kind in TOKENS}, "total_tokens": sum(both.values()),
            "helper_tokens": sum(helpers.values())}


def helpers_of(run):
    """Return ({helper id: role} of runs.jsonl, the number of its lines with no helper id)."""
    path = run / "runs.jsonl"
    if not path.exists():
        return {}, 0
    with reading("runs.jsonl"):
        ids = [(line.get("helper_id"), line.get("role")) for line in runs_cost.read_lines(path)[0]]
    named = [(id_, role) for id_, role in ids if isinstance(id_, str) and id_]
    return dict(named), len(ids) - len(named)


def transcripts(root, run, extra):
    """Return (files, sessions named, sessions named with no file, {helper id: role}). Look up exact ids only."""
    state, named = run / "STATE.md", set(extra)
    if state.exists():
        with reading("STATE.md"):
            named.update(SESSION_RE.findall(state.read_text(encoding="utf-8")))
    run_helpers = helpers_of(run)[0]
    base = glob.escape(str(root))

    def found(*parts):
        return glob.glob(os.path.join(base, "*", *parts))

    files, not_found = set(), 0
    for id_ in named | {id_ for id_ in run_helpers if SAFE_ID_RE.fullmatch(id_)}:
        session = found(id_ + ".jsonl")
        if not session:
            not_found += id_ in named
            if id_ not in named:
                continue  # a helper that was not its own session
        files.update(session, found(id_, "subagents", "agent-*.jsonl"),
                     found(id_, "subagents", "workflows", "*", "agent-*.jsonl"))
    return sorted(files), len(named), not_found, run_helpers


def gate_entries(run):
    """Return the "lenses" of each gate record of the run."""
    try:
        return [gate_record.read_record(path)["lenses"] for path in (run / "gates").glob("*.json")]
    except gate_record.Problem:  # its text holds the path
        raise ReportError("error: cannot read a gate record of the run")


def review_times(found):
    """Return {(lens, start, end)} of the entries that hold both times. An older record holds none."""
    return {(lens, entry["started"], entry["ended"]) for record in found for lens, entry in record.items()
            if isinstance(entry, dict) and entry.get("result") == "ran"
            and gate_record.TIMES.fullmatch("%s,%s" % (entry.get("started"), entry.get("ended")))}


def reviewed_commits(found, lenses):
    """Return, for each lens, how many commits it reviewed by the gate records of the run."""
    # A later record repeats the entry of an earlier review, with the commit of that review.
    return {lens: len({entry.get("head") for entry in (record.get(lens) for record in found)
                       if isinstance(entry, dict) and entry.get("result") == "ran"}) for lens in lenses}


def transcript_id(path):
    return helper_id(path) if os.path.basename(path).startswith("agent-") else Path(path).stem


def report(run, root, extra, lenses):
    files, named, not_found, run_helpers = transcripts(root, run, extra)
    entries = gate_entries(run)
    timed = review_times(entries)
    with reading("a transcript"):
        # A planner or a verifier runs no gate, but its stage skill can have the name of a lens.
        result = measure([read(path, () if run_helpers.get(transcript_id(path)) in ("planner", "verifier") else lenses,
                               timed) for path in files], lenses, run_helpers)
    reviewed = reviewed_commits(entries, lenses)
    for step in result["steps"]:
        step["runs_not_found"] = max(0, reviewed[step["lens"]] - step["runs"])
    lost = len(run_helpers.keys() - {transcript_id(path) for path in files})
    return dict({"measured": bool(files),
                 "partial": bool(files) and bool(not_found or lost or result["helpers_not_linked"]
                                                or any(step["runs_not_found"] for step in result["steps"])),
                 "sessions_named": named, "sessions_not_found": not_found, "helpers_not_found": lost,
                 "helpers_without_id": helpers_of(run)[1]}, **result, limits=LIMITS)


def whole(number):
    return "{:,}".format(number)


def show(result):
    limits = ["limits:"] + ["- " + limit for limit in result["limits"]]
    if not result["measured"]:
        if not result["sessions_named"]:
            first = "not measured: STATE.md names no session. Give one with --session ID."
        else:
            first = ("not measured: none of the %d named sessions has a transcript on this computer (deleted, or the "
                     "run was on another computer or in the cloud). If the transcripts are in another folder, give it "
                     "with --root DIR." % result["sessions_named"])
        return "\n".join([first] + limits)
    cubic = result["cubic_cli"]
    header = ["step", "runs", "runs in helpers", "minutes", "total tokens", "helper tokens"]
    rows = [[step["lens"], str(step["runs"]), str(step["runs_in_helpers"]), "%.1f" % step["minutes"],
             whole(step["total_tokens"]), whole(step["helper_tokens"])]
            + [whole(step["tokens"][kind]) for kind in TOKENS] for step in result["steps"]]
    lines = ["review steps: sessions read: %d, helper transcripts read: %d (sessions named: %d, with no transcript: %d, "
             "helpers with no transcript: %d, helpers not linked: %d, lines of runs.jsonl with no helper id: %d)"
             % tuple(result[key] for key in ("sessions_read", "helpers_read", "sessions_named", "sessions_not_found",
                                             "helpers_not_found", "helpers_not_linked", "helpers_without_id"))]
    lines += runs_cost._table(header + [kind.replace("_", " ") for kind in TOKENS], rows)
    lines += ["cubic CLI calls: %d (%d in the foreground, %.1f minutes)"
              % (cubic["calls"], cubic["timed_calls"], cubic["minutes"]), "retro lines:"]
    if result["partial"]:
        parts = []
        if result["sessions_not_found"]:
            parts.append("named sessions with no transcript: %d of %d"
                         % (result["sessions_not_found"], result["sessions_named"]))
        if result["helpers_not_found"]:
            parts.append("helpers with no transcript: %d" % result["helpers_not_found"])
        if result["helpers_not_linked"]:
            parts.append("helpers not linked: %d" % result["helpers_not_linked"])
        rounds = ["%s %d" % (step["lens"], step["runs_not_found"]) for step in result["steps"]
                  if step["runs_not_found"]]
        if rounds:
            parts.append("review runs in the gate records with no step: %s (their work counts for no step or for "
                         "another one)" % ", ".join(rounds))
        bound = ("A step can hold work of such a run, so its numbers can be too low or too high." if rounds
                 else "The numbers are a lower bound.")
        lines.append("partial: %s. %s" % ("; ".join(parts), bound))
    for step in result["steps"]:
        if step["runs"]:
            lines.append("%s: runs %d, minutes %.1f, tokens %s (all kinds, with cache reads)"
                         % (step["lens"], step["runs"], step["minutes"], whole(step["total_tokens"])))
        else:
            lines.append("%s: no run found" % step["lens"])
    if cubic["calls"]:
        lines.append("cubic CLI: calls %d, minutes %.1f in the foreground, tokens not known"
                     % (cubic["calls"], cubic["minutes"]))
    return "\n".join(lines + limits)


def main(argv):
    parser = argparse.ArgumentParser(description="Print what each review step of a run cost.")
    parser.add_argument("run_folder")
    parser.add_argument("--session", action="append", default=[], metavar="ID", help="one more session to read")
    parser.add_argument("--root", metavar="DIR", help="the folder that holds the transcripts")
    parser.add_argument("--json", action="store_true", help="print JSON")
    args = parser.parse_args(argv)
    try:
        run = Path(args.run_folder).expanduser()
        if not (run / "WORKLIST.md").is_file():
            return 2, "error: the folder is not a run folder (no WORKLIST.md)"
        if not all(SAFE_ID_RE.fullmatch(id_) for id_ in args.session):
            return 2, "error: --session takes a session id: letters, digits, '-' and '_' only"
        if args.root is not None:
            root = Path(args.root).expanduser()
            if not root.is_dir():
                return 2, "error: --root is not a folder: %s" % args.root
        else:
            root = Path(os.environ.get("CLAUDE_CONFIG_DIR") or "~/.claude").expanduser() / "projects"
        lenses = ba_config.settings_of_run(run)[ba_config.LENSES_KEY]
        result = report(run, root, args.session, lenses)
        return 0, json.dumps(result, indent=2) if args.json else show(result)
    except ba_config.ConfigError as error:  # the place only: the text of the error holds the path, or a value
        return 2, ("error: run-config.yml is not valid%s. `ba_config.py run-settings` prints the reason."
                   % (" (line %d)" % error.line if error.line else ""))
    except ReportError as error:
        return 2, str(error)
    except Exception as error:  # the type only: the text of an OSError holds a path
        return 2, "error: unexpected failure in gate_cost.py: %s" % type(error).__name__


if __name__ == "__main__":
    code, message = main(sys.argv[1:])
    print(message, file=sys.stdout if code == 0 else sys.stderr)
    sys.exit(code)
