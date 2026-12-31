#!/usr/bin/env python3
"""Read a helper transcript and fill the billed fields on its runs.jsonl line.

Usage:

  transcript_cost.py count <transcript>
  transcript_cost.py apply <runs.jsonl> <transcript> --helper-id <id>
  transcript_cost.py record-orchestrator <run folder> <transcript> --model <model> --effort <effort> --helper-id <session id>

count prints one JSON object and writes nothing.
apply writes those fields onto the last line of runs.jsonl whose helper_id
matches, and prints the same object. Earlier lines with that id are left as
they are: a resumed helper keeps one line per hand-back.
record-orchestrator writes one new line for the orchestrator session, with the
role orchestrator, and prints it. It writes the whole line or no line. A second
call for the same session writes no line. It counts only the transcript lines
whose sessionId is the given session id, because a session transcript can start
with copies of the lines of an earlier session. It refuses a transcript with no
turn of that session, and the transcript of a helper. The turns after the call
and the child agents of the session are not counted.

A turn is one assistant API response. Claude Code writes one JSONL line per
content block, and each line repeats the same message id and usage. Only the
first line for a message id counts. When the message id is absent, the first
line for a request id counts. When both are absent, each assistant line counts. A line whose model is
`<synthetic>` is an error or an interrupt, not a turn, and its usage is not
added.

ran_models holds the model ids of the counted turns, the one with the most
turns first. apply writes it too. The list is for the whole transcript, also on
the line of a resumed helper. When no counted turn names a model, count prints
an empty list and apply writes no ran_models.

Token fields are summed from that message's usage.
cache_creation_input_tokens is the cache write. When that field is absent, the
ephemeral 5-minute and 1-hour counts are summed instead. They are not added on
top of cache_creation_input_tokens.

A resumed helper keeps one transcript for every hand-back. apply writes, on
the last matching line, the transcript totals minus the numbers already stored
on earlier lines with that helper id. The sum of those lines is the whole
transcript. If the transcript is smaller than the earlier lines, apply writes
nothing.

The transcript file does not have to contain the helper id. Pass --helper-id
to apply. If a line does contain helper_id or agentId and it differs, apply
writes nothing. This command reads only the file you pass. A side session also
writes each subagent transcript in its own file. Those files are not included.

apply and handback.py share the lock file runs.jsonl.lock, held from the
read through the write. A hand-back that arrives while apply is replacing
runs.jsonl is kept.

Exit codes: 0 done, or the orchestrator session is already recorded. 1 apply
found no line with that helper id, or the orchestrator line does not fit its
schema. 2 bad use, a missing file, a usage value that is not an integer, a
transcript that names a different helper or that is not of the given session, a
folder that is not a run folder, or a runs file that cannot be read or written.

Python 3.9 or later, standard library only.
"""

import argparse
import json
import os
import stat
import sys
import tempfile
from collections import Counter
from pathlib import Path

import handback

FIELDS = ("turns", "billed_input", "cache_read_tokens", "cache_write_tokens", "output_tokens")
ID_KEYS = ("helper_id", "agentId")
ORCHESTRATOR_ROLE = "orchestrator"


def _int(value, label):
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError("%s must be an integer of 0 or more" % label)
    return value


def _optional_int(usage, key):
    if key not in usage or usage[key] is None:
        return 0
    return _int(usage[key], key)


def cache_write(usage):
    if "cache_creation_input_tokens" in usage and usage["cache_creation_input_tokens"] is not None:
        return _int(usage["cache_creation_input_tokens"], "cache_creation_input_tokens")
    creation = usage.get("cache_creation")
    if not isinstance(creation, dict):
        return 0
    return (_optional_int(creation, "ephemeral_5m_input_tokens")
            + _optional_int(creation, "ephemeral_1h_input_tokens"))


def usage_of(obj):
    message = obj.get("message")
    if isinstance(message, dict) and isinstance(message.get("usage"), dict):
        return message["usage"]
    if isinstance(obj.get("usage"), dict):
        return obj["usage"]
    return None


def turn_key(obj):
    """None when this line has no id and must be counted on its own."""
    message = obj.get("message") if isinstance(obj.get("message"), dict) else {}
    message_id = message.get("id")
    if isinstance(message_id, str) and message_id:
        return ("id", message_id)
    request_id = obj.get("requestId") or message.get("requestId")
    if isinstance(request_id, str) and request_id:
        return ("request", request_id)
    return None


def is_synthetic(obj):
    message = obj.get("message")
    return isinstance(message, dict) and message.get("model") == "<synthetic>"


def is_assistant(obj):
    if obj.get("type") == "assistant":
        return True
    message = obj.get("message")
    return isinstance(message, dict) and message.get("role") == "assistant"


def ids_in(obj):
    found = []
    for key in ID_KEYS:
        if key in obj and obj[key] is not None:
            found.append(obj[key])
    message = obj.get("message")
    if isinstance(message, dict):
        for key in ID_KEYS:
            if key in message and message[key] is not None:
                found.append(message[key])
    return found


def read_transcript(path, session_id=None):
    """Return (counts, skipped_lines, helper_ids). Raises ValueError.

    counts holds each key of FIELDS, and ran_models: the model ids of the counted turns, most turns first.
    With session_id, only the lines of that session count: a main session transcript can start with copies of
    the lines of an earlier session. helper_ids still holds each helper id of the file.
    """
    counts = {key: 0 for key in FIELDS}
    models = Counter()
    skipped = []
    seen_ids = set()
    seen_turns = set()
    # Split on the JSONL newline only. splitlines() also breaks on U+2028
    # and U+2029, which a JSON string may contain, and then both pieces are skipped.
    for number, text in enumerate(Path(path).read_text(encoding="utf-8").split("\n"), start=1):
        if text.endswith("\r"):
            text = text[:-1]
        if not text.strip():
            continue
        try:
            obj = json.loads(text)
        except ValueError:
            skipped.append(number)
            continue
        if not isinstance(obj, dict):
            skipped.append(number)
            continue
        for helper_id in ids_in(obj):
            if not isinstance(helper_id, str) or not helper_id:
                raise ValueError("line %d: helper id must be text" % number)
            seen_ids.add(helper_id)
        if session_id is not None and obj.get("sessionId") != session_id:
            continue
        if not is_assistant(obj) or is_synthetic(obj):
            continue
        key = turn_key(obj)
        if key is not None:
            if key in seen_turns:
                continue
            seen_turns.add(key)
        counts["turns"] += 1
        message = obj.get("message")
        model = message.get("model") if isinstance(message, dict) else None
        if isinstance(model, str) and model:
            models[model] += 1
        usage = usage_of(obj)
        if usage is None:
            continue
        counts["billed_input"] += _optional_int(usage, "input_tokens")
        counts["cache_read_tokens"] += _optional_int(usage, "cache_read_input_tokens")
        counts["cache_write_tokens"] += cache_write(usage)
        counts["output_tokens"] += _optional_int(usage, "output_tokens")
    if len(seen_ids) > 1:
        raise ValueError("the transcript names more than one helper: %s" % ", ".join(sorted(seen_ids)))
    counts["ran_models"] = [model for model, _ in models.most_common()]
    return counts, skipped, seen_ids


def _stored(record):
    stored = {}
    for key in FIELDS:
        value = record.get(key)
        if isinstance(value, int) and not isinstance(value, bool):
            stored[key] = value
    return stored


def apply_counts(runs_path, helper_id, counts):
    """Store the new part on the last matching line. Return an error, or None."""
    path = Path(runs_path)
    with handback.runs_lock(path):
        return _apply_counts(path, helper_id, counts)


def _apply_counts(path, helper_id, counts):
    text = path.read_text(encoding="utf-8")
    lines = text.split("\n")
    if text.endswith("\n") and lines:
        lines.pop()
    matches = []
    for index, line in enumerate(lines):
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if isinstance(obj, dict) and obj.get("helper_id") == helper_id:
            matches.append((index, obj))
    if not matches:
        return "no line with helper_id %s" % helper_id
    earlier = {key: 0 for key in FIELDS}
    for _index, record in matches[:-1]:
        for key, value in _stored(record).items():
            earlier[key] += value
    delta = {}
    for key in FIELDS:
        delta[key] = counts[key] - earlier[key]
        if delta[key] < 0:
            return ("transcript %s is %d, but earlier lines already store %d"
                    % (key, counts[key], earlier[key]))
    index, record = matches[-1]
    record.update(delta)
    if counts.get("ran_models"):
        record["ran_models"] = counts["ran_models"]
    lines[index] = json.dumps(record, separators=(",", ":"), ensure_ascii=False)
    payload = "\n".join(lines) + ("\n" if lines else "")
    mode = stat.S_IMODE(path.stat().st_mode)
    handle = tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=str(path.parent),
                                         prefix=".runs.jsonl.", delete=False)
    tmp_name = handle.name
    try:
        handle.write(payload)
        handle.close()
        os.chmod(tmp_name, mode)
        os.replace(tmp_name, str(path))
    except Exception:
        handle.close()
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return None


def record_orchestrator(run_folder, transcript, model, effort, helper_id, now=None):
    """Write the line of one orchestrator session. Return (exit code, text)."""
    folder, message = handback.run_folder(run_folder)
    if message:
        return 2, message
    transcript = Path(transcript)
    if not transcript.is_file():
        return 2, "record-orchestrator: no transcript file at %s. No line was written." % transcript
    try:
        counts, _skipped, seen_ids = read_transcript(transcript, session_id=helper_id)
    except (OSError, ValueError) as error:
        return 2, "record-orchestrator: %s: %s. No line was written." % (transcript, error)
    if seen_ids:  # the lines of a subagent hold the session id of its parent, so they would count as the session
        return 2, ("record-orchestrator: %s is the transcript of a helper, not of a session. No line was written."
                   % transcript)
    if not counts["turns"]:
        return 2, ("record-orchestrator: %s holds no turn of the session %s. No line was written."
                   % (transcript, helper_id))
    record = {"schema_version": 1, "role": ORCHESTRATOR_ROLE, "model": model, "effort": effort, "pr": None,
              "helper_id": helper_id, "ended_at": handback.now_text(now)}
    record.update((key, counts[key]) for key in FIELDS)
    if counts["ran_models"]:
        record["ran_models"] = counts["ran_models"]
    schema = handback.load_schema(ORCHESTRATOR_ROLE)
    errors = handback.check_value(record, schema)
    if errors:
        return 1, "\n".join("record-orchestrator: %s" % error for error in errors)
    runs = folder / "runs.jsonl"
    try:
        with handback.runs_lock(runs):
            if any(line.get("role") == ORCHESTRATOR_ROLE and line.get("helper_id") == helper_id
                   for line in handback.read_lines(runs)):
                return 0, "already recorded: orchestrator %s. No line was written." % helper_id
            line = handback.line_for(record, schema)
            handback.append_line(runs, line)
    except (OSError, UnicodeError) as error:
        return 2, "record-orchestrator: %s: %s" % (runs, error)
    return 0, line


def main(argv):
    parser = argparse.ArgumentParser(description="Count billed tokens in a helper transcript.")
    sub = parser.add_subparsers(dest="command")
    count = sub.add_parser("count")
    count.add_argument("transcript")
    apply_ = sub.add_parser("apply")
    apply_.add_argument("runs")
    apply_.add_argument("transcript")
    apply_.add_argument("--helper-id", required=True)
    orchestrator = sub.add_parser("record-orchestrator")
    orchestrator.add_argument("run_folder")
    orchestrator.add_argument("transcript")
    for flag in ("--model", "--effort", "--helper-id"):
        orchestrator.add_argument(flag, required=True)
    args = parser.parse_args(argv)
    if not args.command:
        return 2, ("usage: transcript_cost.py count <transcript> | apply <runs.jsonl> <transcript> --helper-id <id> | "
                   "record-orchestrator <run folder> <transcript> --model <model> --effort <effort> "
                   "--helper-id <session id>")
    if args.command == "record-orchestrator":
        return record_orchestrator(args.run_folder, args.transcript, args.model, args.effort, args.helper_id)
    transcript = Path(args.transcript)
    if not transcript.is_file():
        return 2, "%s: no such file" % transcript
    try:
        counts, skipped, seen_ids = read_transcript(transcript)
    except (OSError, UnicodeError, ValueError) as error:
        return 2, "%s: %s" % (transcript, error)
    if args.command == "apply":
        if seen_ids and args.helper_id not in seen_ids:
            return 2, "%s names helper %s, not %s" % (transcript, next(iter(seen_ids)), args.helper_id)
        runs = Path(args.runs)
        if not runs.is_file():
            return 2, "%s: no such file" % runs
        try:
            error = apply_counts(runs, args.helper_id, counts)
        except (OSError, UnicodeError) as error:
            return 2, "%s: %s" % (runs, error)
        if error:
            return (1 if error.startswith("no line") else 2), error
    payload = dict(counts)
    payload["skipped_lines"] = skipped
    return 0, json.dumps(payload, separators=(",", ":"))


if __name__ == "__main__":
    code, message = main(sys.argv[1:])
    stream = sys.stdout if code == 0 else sys.stderr
    print(message, file=stream)
    sys.exit(code)
