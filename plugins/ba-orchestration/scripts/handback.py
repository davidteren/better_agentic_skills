#!/usr/bin/env python3
"""Check a helper's hand-back record and make its runs.jsonl line.

A helper (planner, builder or verifier) writes a record to returns/<group>-<role>.json
when it ends. The orchestrator turns that record into one line of runs.jsonl
and adds the cost numbers that only it can see.

Commands:

  handback.py check <record.json>
      Check one record against its schema. A read: it writes nothing.
  handback.py record <run-folder> <record.json> [--context-tokens N]
                     [--tool-uses N] [--duration-ms N] [--helper-id TEXT]
                     [--plan <plan.md>]
      Check the record, add the cost fields, and append the line. --plan is
      for a verifier record only: "verified" is refused unless the record has
      one row for each unit of the plan's "Units and files" table.
  handback.py record-missing <run-folder> --group G --role planner|builder|verifier
                     --model M --effort E --outcome TEXT [--verdict V]
                     [--plan-path P] [--pr N] [--parked-choice TEXT]...
                     [--parked-not-blocking TEXT]... [--complete]
                     [--tool-used LENS]... [--tool-skipped LENS=REASON]...
                     [--context-tokens N] [--tool-uses N]
                     [--duration-ms N] [--helper-id TEXT]
      Write the line for a helper that left no valid record. A complete builder
      line names each review lens with --tool-used (it ran) or --tool-skipped
      (DECISIONS.md waives it). Give each parked choice of a planner once: with
      --parked-choice (it blocks the build) or --parked-not-blocking. A verifier needs
      --pr and takes no --complete; its line gets the result "unknown".
  handback.py plan-ready <plan.md> [--validate-report <path>]
      Say whether a plan is complete, and print its verdict. A read. Complete means:
      a verdict, a "Planned by:" line, "Decisions for the owner", "Limits left open",
      a "Units and files" table with a file for each unit, and a second opinion.

Exit codes: 0 done, or the answer is yes. 1 the answer is no (a bad record,
a plan that is not ready). 2 wrong use, or something is broken.

Python 3.9 or later, standard library only.
"""

import argparse
import contextlib
import fcntl
import json
import re
import sys
import threading
from datetime import datetime, timezone
from pathlib import Path

import ba_config

SUPPORTED = {"$schema", "title", "description", "examples", "type", "properties", "required",
             "additionalProperties", "enum", "const", "items", "minLength", "maxLength",
             "minimum", "pattern", "dependentRequired"}
TYPES = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "null": lambda v: v is None,
}
ROLES = ("planner", "builder", "verifier")
GATE_EFFORTS = ("low", "medium", "high", "xhigh", "max")
SUBAGENT_REASON = "subagent: the orchestrator runs it"
CUBIC_FIRST_RETURN_REASON = "builder: runs after the orchestrator's findings"
COST_FIELDS = ("helper_id", "context_tokens", "tool_uses", "turns", "duration_ms")
BILLED_FIELDS = ("billed_input", "cache_read_tokens", "cache_write_tokens", "output_tokens")
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
VERDICT_LINE = re.compile(
    r"^[\s>*`_-]*(?:verdict\s*[:.]?\s*)?[*`_]*\s*"
    r"(no-go(?=[`*_]|[.,:;](?:\s|$)|\s+because\b|\s*$)"
    r"|go without [^`*\n]+?(?=[`*]|[.:;](?:\s|$)|\s+because\b|\s*$)"
    r"|go(?=[`*_]|[.,:;](?:\s|$)|\s+because\b|\s*$))",
    re.IGNORECASE,
)


class SchemaError(Exception):
    """The schema file is missing or uses a keyword this script does not know."""


def schema_dir():
    return Path(__file__).resolve().parent.parent / "schema"


def load_schema(role):
    path = schema_dir() / ("%s-return.schema.json" % role)
    if not path.is_file():
        raise SchemaError("schema file missing: %s" % path)
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError as error:
        raise SchemaError("schema file is not valid JSON: %s (%s)" % (path, error))


def check_value(value, schema, path="record"):
    errors = []
    unknown = set(schema) - SUPPORTED
    if unknown:
        raise SchemaError("unsupported schema keyword at %s: %s" % (path, ", ".join(sorted(unknown))))
    if "type" in schema:
        names = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        for name in names:
            if name not in TYPES:
                raise SchemaError("unsupported type at %s: %s" % (path, name))
        if not any(TYPES[name](value) for name in names):
            errors.append("%s: must be %s" % (path, " or ".join(names)))
            return errors
    if "const" in schema and value != schema["const"]:
        errors.append("%s: must be %s" % (path, json.dumps(schema["const"])))
    if "enum" in schema and value not in schema["enum"]:
        errors.append("%s: must be one of %s" % (path, ", ".join(json.dumps(v) for v in schema["enum"])))
    if isinstance(value, str):
        if "minLength" in schema and len(value) < schema["minLength"]:
            errors.append("%s: must have at least %d characters" % (path, schema["minLength"]))
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errors.append("%s: must have at most %d characters" % (path, schema["maxLength"]))
        if "pattern" in schema and not re.search(schema["pattern"], value):
            if schema.get("examples"):
                shown = " or ".join(json.dumps(v) for v in schema["examples"])
                errors.append("%s: must look like %s" % (path, shown))
            else:
                errors.append("%s: must match %s" % (path, schema["pattern"]))
    if TYPES["integer"](value) and "minimum" in schema and value < schema["minimum"]:
        errors.append("%s: must be %d or more" % (path, schema["minimum"]))
    if isinstance(value, list) and "items" in schema:
        for index, item in enumerate(value):
            errors.extend(check_value(item, schema["items"], "%s[%d]" % (path, index)))
    if isinstance(value, dict):
        props = schema.get("properties", {})
        for key in schema.get("required", []):
            if key not in value:
                errors.append("%s.%s: is required" % (path, key))
        for key, needed in schema.get("dependentRequired", {}).items():
            if key in value:
                for other in needed:
                    if other not in value:
                        errors.append("%s.%s: is required when %s is set" % (path, other, key))
        for key, item in value.items():
            if key in props:
                errors.extend(check_value(item, props[key], "%s.%s" % (path, key)))
            elif schema.get("additionalProperties") is False:
                errors.append("%s.%s: is not a known field" % (path, key))
    return errors


def lenses_of_run(run_folder):
    """The review lenses of a run, in gate order: from its run-config.yml, else the default list."""
    if run_folder is None:
        return ba_config.DEFAULT_REVIEW_LENSES
    return ba_config.gate_order(ba_config.settings_of_run(run_folder)[ba_config.LENSES_KEY])


def run_of_record(path):
    """The run folder of a record at <run folder>/returns/<file>, or None for a record at another place."""
    run = path.parent.parent
    return run if path.parent.name == "returns" and (run / "WORKLIST.md").is_file() else None


def parked_errors(record):
    """An entry that matches no parked choice would leave that choice blocking. A double one counts twice."""
    errors = ["record.parked_not_blocking[%d]: must repeat an entry of record.parked_choices, word for word" % index
              for index, choice in enumerate(record.get("parked_not_blocking", []))
              if choice not in record["parked_choices"]]
    for key in ("parked_choices", "parked_not_blocking"):
        choices = record.get(key, [])
        errors.extend("record.%s[%d]: name each parked choice once" % (key, index)
                      for index, choice in enumerate(choices) if choice in choices[:index])
    return errors


def check_record(record, lenses=ba_config.DEFAULT_REVIEW_LENSES):
    """Return (role, errors). role is None when it is not planner, builder or verifier."""
    role = record.get("role") if isinstance(record, dict) else None
    if role not in ROLES:
        return None, ['record.role: must be "planner", "builder" or "verifier"']
    errors = check_value(record, load_schema(role))
    if role == "planner" and not errors:
        errors = parked_errors(record)
    if role == "verifier" and not errors:
        errors = verifier_rule_errors(record)
    if role == "builder" and not errors:
        errors = builder_review_errors(record, lenses)
    return role, errors


def tool_name(text):
    """Return a tool name in one form: "/compound-engineering:ce-code-review" gives "ce-code-review"."""
    return text.strip().lstrip("/").rsplit(":", 1)[-1].strip().lower()


def builder_review_errors(record, lenses=ba_config.DEFAULT_REVIEW_LENSES):
    """A finished builder record names each review lens of its run as used, or as skipped with a reason.

    A partial record (the builder stopped before the review gate) is not checked. A complete line
    that the orchestrator writes (record-missing --complete) needs the lenses too: it names them
    with --tool-used after it ran them or saw them run. cubic-loop, when it is a lens of the run, is
    the builder's own step, so the subagent reason is not a reason to skip it.
    """
    if record["partial"]:
        return []
    used = {tool_name(name) for name in record.get("tools_used", []) + record["skills"]}
    skipped = {}
    for row in record.get("tools_skipped", []):
        if row["reason"].strip():
            skipped[tool_name(row["tool"])] = row["reason"].strip().lower()
    errors = []
    for lens in lenses:
        if lens not in used and lens not in skipped:
            reason = CUBIC_FIRST_RETURN_REASON if lens == ba_config.BUILDER_LENS else SUBAGENT_REASON
            errors.append('record.tools_used: must name "%s", or record.tools_skipped must name it with a reason. '
                          'A builder that runs as a subagent writes {"tool": "%s", "reason": "%s"}'
                          % (lens, lens, reason))
        elif lens == ba_config.BUILDER_LENS and lens not in used and skipped[lens].startswith("subagent:"):
            errors.append('record.tools_skipped: "%s" runs in the builder\'s own worktree, not in the orchestrator. '
                          'Run it, or skip it with the reason "%s" or the reason from "Skipped review lenses"'
                          % (lens, CUBIC_FIRST_RETURN_REASON))
    return errors


def lenses_left_to_run(record, lenses=ba_config.DEFAULT_REVIEW_LENSES):
    """The judging reviews a subagent builder left for the orchestrator to run (reason "subagent: ...").

    cubic-loop is never in this list: it edits and commits, and the builder owns every commit.
    """
    if record.get("role") != "builder" or record.get("partial") or record.get("written_by") != "helper":
        return []
    return [tool_name(row["tool"]) for row in record.get("tools_skipped", [])
            if tool_name(row["tool"]) in ba_config.judging_lenses(lenses)
            and row["reason"].strip().lower().startswith("subagent:")]


def cubic_loop_pending(record, lenses=ba_config.DEFAULT_REVIEW_LENSES):
    """True when a helper builder record says cubic-loop waits for the orchestrator's findings.

    Always False in a run where cubic-loop is not a lens.
    """
    if ba_config.BUILDER_LENS not in lenses:
        return False
    if record.get("role") != "builder" or record.get("partial") or record.get("written_by") != "helper":
        return False
    return any(tool_name(row["tool"]) == ba_config.BUILDER_LENS
               and row["reason"].strip().lower() == CUBIC_FIRST_RETURN_REASON
               for row in record.get("tools_skipped", []))


def keep_lens_state(record, runs_path, lenses=ba_config.DEFAULT_REVIEW_LENSES):
    """Keep a review as used when an earlier line of the same builder holds it in tools_used.

    A later hand-back (a resume, a fix round) sometimes gives a first-return reason again. The review
    ran, so the line says used. A line of another helper does not count: a new builder can hold code that
    no review saw. A line or a record with no helper id counts. A review skipped for another reason (a
    DECISIONS.md waiver) stays skipped. A partial record is left as it is. Changes the record in place and
    returns each kept review with the latest line that holds it. The returns file is not changed.
    """
    waiting = lenses_left_to_run(record, lenses)
    if cubic_loop_pending(record, lenses):
        waiting.append(ba_config.BUILDER_LENS)
    if not waiting:
        return {}
    other_reason = {tool_name(row["tool"]) for row in record["tools_skipped"]
                    if row["reason"].strip().lower() not in (SUBAGENT_REASON, CUBIC_FIRST_RETURN_REASON)}
    holders = {}
    for line in read_lines(runs_path):
        new, old = record.get("helper_id"), line.get("helper_id")
        same_helper = not new or not old or new == old
        if (line.get("group"), line.get("role")) == (record.get("group"), "builder") and same_helper:
            holders.update((tool_name(name), line) for name in line.get("tools_used") or [] if isinstance(name, str))
    kept = {lens: holders[lens] for lens in lenses
            if lens in waiting and lens in holders and lens not in other_reason}
    if kept:
        used = record.get("tools_used", [])
        have = {tool_name(name) for name in used}
        record["tools_skipped"] = [row for row in record["tools_skipped"] if tool_name(row["tool"]) not in kept]
        record["tools_used"] = used + [lens for lens in kept if lens not in have]
    return kept


PLAN_COPY_CAUSES = {"differs": "differs from the plan", "missing": "is missing from the diff"}


def verifier_rule_errors(record):
    errors = []
    if not record["partial"] and record["head"] is None:
        errors.append("record.head: must name the commit that was checked")
    prs = record.get("prs")
    if prs is not None:
        if not prs:
            errors.append("record.prs: must name each pull request that was checked, or be left out")
        elif (prs[0]["pr"], prs[0]["head"]) != (record["pr"], record["head"]):
            errors.append("record.prs[0]: must repeat record.pr and record.head")
        seen = set()
        for index, row in enumerate(prs):
            if row["pr"] in seen:
                errors.append("record.prs[%d].pr: pull request #%d is named twice" % (index, row["pr"]))
            seen.add(row["pr"])
    for index, row in enumerate(record["units"]):
        if row["status"] in ("done", "partly") and not (row["evidence"] or "").strip():
            errors.append('record.units[%d].evidence: must quote a line of the diff when the status is "%s"'
                          % (index, row["status"]))
    for index, row in enumerate(record["out_of_scope"]):
        if row["noted"] and not (row["evidence"] or "").strip():
            errors.append("record.out_of_scope[%d].evidence: must quote the reason from the report when noted "
                          "is true" % index)
    copy = record.get("plan_copy")
    if copy is not None and copy["noted"] and not (copy["evidence"] or "").strip():
        errors.append("record.plan_copy.evidence: must quote the reason from the report when noted is true")
    causes = ['unit %s is "%s"' % (row["unit"], row["status"]) for row in record["units"] if row["status"] != "done"]
    causes += ["%s is outside the plan with no reason" % row["file"] for row in record["out_of_scope"] if not row["noted"]]
    causes += ["hard stop: %s" % text for text in record["hard_stops"]]
    if copy is not None and copy["state"] in PLAN_COPY_CAUSES and not copy["noted"]:
        causes.append("the plan copy %s %s, with no reason" % (copy["path"], PLAN_COPY_CAUSES[copy["state"]]))
    if not record["units"]:
        causes.append("no unit was checked")
    result = record["result"]
    if record["partial"]:
        if result != "unknown":
            errors.append('record.result: must be "unknown" when partial is true')
    elif result == "unknown":
        errors.append('record.result: must be "verified" or "needs-fix" when partial is false')
    elif result == "verified" and causes:
        errors.append('record.result: must be "needs-fix" (%s)' % causes[0])
    elif result == "needs-fix" and not causes:
        errors.append('record.result: must be "verified" (every unit is done and nothing else was found)')
    return errors


def load_plan_coverage():
    """Return (module, fault). plan_coverage.py reads the plan's "Units and files" table."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import plan_coverage
    except ImportError as error:
        return None, "cannot load plan_coverage.py next to handback.py (%s)" % error
    finally:
        sys.path.pop(0)
    return plan_coverage, None


def verifier_plan_errors(record, plan_path):
    """Compare the unit ids of a verifier record with the plan's "Units and files" table.

    Return (errors, fault). fault is set when the plan cannot be read. A plan with no
    table gives no errors: the verifier found its units by reading the plan.
    """
    if not plan_path.is_file():
        return [], "no plan file at %s" % plan_path
    plan_coverage, fault = load_plan_coverage()
    if fault:
        return [], fault
    units = plan_coverage.plan_units(plan_path.read_text(encoding="utf-8"))
    if not units or record["result"] != "verified":
        return [], None
    planned = [unit for unit, _ in units]
    checked = [row["unit"] for row in record["units"]]
    missing = [unit for unit in planned if unit not in checked]
    extra = [unit for unit in checked if unit not in planned]
    if not missing and not extra:
        return [], None
    parts = []
    if missing:
        parts.append("no row for " + ", ".join(missing))
    if extra:
        parts.append("not in the plan: " + ", ".join(extra))
    return ['record.result: must not be "verified" when the units differ from the plan (%s)' % "; ".join(parts)], None


def read_record(path):
    """Return (record, error)."""
    path = Path(path)
    if not path.is_file():
        return None, "%s: no such file" % path
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as error:
        return None, "%s: not valid JSON (%s)" % (path, error)
    if not isinstance(record, dict):
        return None, "%s: not a JSON object" % path
    return record, None


def apply_gate(record, role, model, effort):
    """Set the gate model on a builder record. Return an error string, or None."""
    if model is None and effort is None:
        return None
    if role != "builder":
        return "--gate-model and --gate-effort are for a builder record only"
    if not (model and model.strip()) or not effort:
        return "pass both --gate-model and --gate-effort, or neither"
    if effort not in GATE_EFFORTS:
        return "--gate-effort must be one of %s" % ", ".join(GATE_EFFORTS)
    record["gate_model"] = model.strip()
    record["gate_effort"] = effort
    return None


def with_cost(record, context_tokens, tool_uses, duration_ms, helper_id):
    """Return a copy with the five orchestrator fields set. A helper's guess is dropped."""
    result = dict(record)
    for key in BILLED_FIELDS:
        result.pop(key, None)
    result.pop("ran_models", None)
    result["helper_id"] = helper_id
    result["context_tokens"] = context_tokens
    result["tool_uses"] = tool_uses
    result["turns"] = None
    result["duration_ms"] = duration_ms
    return result


def line_for(record, schema):
    order = list(schema.get("properties", {}))
    ordered = {key: record[key] for key in order if key in record}
    for key in record:
        if key not in ordered:
            ordered[key] = record[key]
    return json.dumps(ordered, separators=(",", ":"), ensure_ascii=False)


def read_lines(runs_path):
    """Yield each readable JSON object in runs.jsonl. Bad lines are skipped."""
    runs_path = Path(runs_path)
    if not runs_path.is_file():
        return
    for text in runs_path.read_text(encoding="utf-8").splitlines():
        try:
            value = json.loads(text)
        except ValueError:
            continue
        if isinstance(value, dict):
            yield value


def later_fix_round(record, line):
    """True when the record counts more fix rounds than the line: a later hand-back that kept its ended_at."""
    new, old = record.get("fix_rounds"), line.get("fix_rounds")
    return TYPES["integer"](new) and TYPES["integer"](old) and new > old


NOTICE_FIELDS = ("context_tokens", "tool_uses", "duration_ms")
# The orchestrator fills these, or edits them in the returns file before it records.
NOT_CONTENT = {"gate_model", "gate_effort", "pr", "tools_used", "tools_skipped", "ran_models",
               *COST_FIELDS, *BILLED_FIELDS}
# The "Verify step" of ORCHESTRATOR.md leaves out a verifier line whose outcome starts with this text.
SAME_RECORD = "same record:"
SAME_HINT = ("If you did not record this hand-back before, this file is the record of an earlier hand-back: "
             "write the line with record-missing. If the same helper wrote that earlier record, start --outcome with "
             "\"%s\"." % SAME_RECORD)
MISSING_REPEAT = ("already recorded: %s %s, no helper id. No line was written: runs.jsonl holds a record-missing line "
                  "with the same content. If this is another hand-back, add what is different at "
                  "the end of --outcome and run it again.")
MISSING_SAME = ("already recorded: %s %s %s. No line was written: runs.jsonl holds a line of this helper id with the "
                "same number flags. If no line there is for this hand-back (compare its outcome), run "
                "record-missing one time without --helper-id.")
OTHER_NUMBERS = ("%s: runs.jsonl holds a line with this group, role and ended_at (%s), and the cost numbers of this "
                 "call (context_tokens, tool_uses, duration_ms) differ from that line. record adds no line, so that "
                 "one hand-back does not count two times. Check the numbers of this call against the notice of "
                 "the helper. If runs.jsonl holds a line of this group, role and helper id with these numbers, this "
                 "hand-back is recorded: continue. If not, the helper handed back again with the same record: "
                 "write the line of this hand-back with record-missing, with the same number flags and the "
                 "helper id, and start its --outcome with \"" + SAME_RECORD + "\".")


def other_notice(record, line):
    """True when the call and the line both hold a number of the helper's notice, and one differs."""
    return any(record.get(key) is not None and line.get(key) is not None and record[key] != line[key]
               for key in NOTICE_FIELDS)


def same_notice(record, line):
    """True when the call and the line hold the same three numbers: they are from one notice."""
    return all(record.get(key) is not None and record[key] == line.get(key) for key in NOTICE_FIELDS)


def other_content(record, line):
    """True when a field that only the helper fills differs: the helper wrote its record again."""
    return any(record.get(key) != line.get(key) for key in (set(record) | set(line)) - NOT_CONTENT)


def same_message(record):
    return "already recorded: %s %s %s. %s" % (
        record.get("group"), record.get("role"), record.get("ended_at"), SAME_HINT)


def recorded_state(runs_path, record):
    """Return (state, old_helper_id). state is "new", "same", "earlier-helper" or "other-numbers".

    A line with the same group, role and ended_at is the same hand-back record, unless its fix_rounds, its
    content or a cost number says otherwise (see below). It is the record of an earlier helper when this
    call names a helper id and the line holds another id or none. When this call names no helper id, the
    two helpers cannot be told apart, and the line counts as a line of the same helper.
    A line with the same ended_at and a lower fix_rounds is an earlier hand-back, not this one. This holds
    for any helper id.
    A line with other content (other_content) is an earlier hand-back too, when no helper id says that the
    record is from another helper, and the three cost numbers do not show one and the same notice.
    It is "other-numbers" when the content is the same, the call and the line both hold a cost number of
    the helper's notice (context_tokens, tool_uses, duration_ms), and one differs: one hand-back has one
    notice, so this is another hand-back that left the same record.
    Each line is read before the answer: a line that is the same wins over an earlier line that is not.
    """
    found = None
    for line in read_lines(runs_path):
        if (line.get("group"), line.get("role"), line.get("ended_at")) != (
                record.get("group"), record.get("role"), record.get("ended_at")):
            continue
        if later_fix_round(record, line):
            continue  # a fix-round hand-back that kept its ended_at: this line is an earlier hand-back
        old_id = line.get("helper_id")
        new_id = record.get("helper_id")
        if new_id is not None and old_id != new_id:
            found = found or ("earlier-helper", old_id)
        elif other_content(record, line) and not same_notice(record, line):
            continue  # the helper wrote its record again and kept its ended_at: this line is an earlier hand-back
        elif other_notice(record, line):
            found = found or ("other-numbers", old_id)
        else:
            return "same", old_id
    return found or ("new", None)


_runs_lock_depth = threading.local()


@contextlib.contextmanager
def runs_lock(runs_path):
    """Hold the lock beside runs.jsonl for one change to that file.

    This script appends a line and transcript_cost.py replaces the file. Both
    hold this lock from the read through the write, so one cannot drop the
    other's line. Replacing the file changes its inode, so the lock is a
    sidecar, not the file itself. The lock file stays beside runs.jsonl and
    holds no data. A second take on the same thread waits for nothing: the
    outer take still holds it.
    """
    depth = getattr(_runs_lock_depth, "n", 0)
    if depth:
        _runs_lock_depth.n = depth + 1
        try:
            yield
        finally:
            _runs_lock_depth.n = depth
        return
    path = Path(runs_path)
    lock_path = path.with_name(path.name + ".lock")
    with open(str(lock_path), "a") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        _runs_lock_depth.n = 1
        try:
            yield
        finally:
            _runs_lock_depth.n = 0
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def append_line(runs_path, line):
    runs_path = Path(runs_path)
    with runs_lock(runs_path):
        prefix = ""
        if runs_path.is_file():
            data = runs_path.read_bytes()
            if data and not data.endswith(b"\n"):
                prefix = "\n"
        with runs_path.open("a", encoding="utf-8") as handle:
            handle.write(prefix + line + "\n")


def _heading_text(line):
    """Return the text of a Markdown heading line, or None when the line is not a heading."""
    text = line.strip()
    if not text.startswith("#"):
        return None
    return text.strip("#").strip().strip("*_`:").strip()


def plan_verdict_text(plan_text):
    lines = plan_text.splitlines()
    heading = None
    for index, line in enumerate(lines):
        name = _heading_text(line)
        if name is not None and name.lower() == "verdict":
            heading = index
            break
    if heading is None:
        return None
    for line in lines[heading + 1:]:
        if not line.strip():
            continue
        match = VERDICT_LINE.match(line)
        if not match:
            return None
        found = match.group(1)
        if found.lower().startswith("go without "):
            return "go without " + found[len("go without "):].strip()
        return found.lower()
    return None


DECISIONS_HEADING = "Decisions for the owner"
# Written by plugin versions before 0.12.0. The plan check still accepts it.
LEGACY_DECISIONS_HEADING = "Decisions for David"


def _has_heading(lines, title):
    """True when a Markdown heading is exactly the title (any level, any case)."""
    return any(line.lstrip().startswith("#") and line.strip().lstrip("#").strip().lower() == title.lower()
               for line in lines)


def _second_opinion_in_plan(lines):
    for index, line in enumerate(lines):
        if line.lstrip().startswith("#") and "second opinion" in line.lower():
            for below in lines[index + 1:]:
                if below.lstrip().startswith("#"):
                    break
                if below.strip():
                    return True
    return False


def plan_ready(plan_path, validate_report):
    """Return (verdict_or_None, missing_list)."""
    plan_path = Path(plan_path)
    if not plan_path.is_file():
        return None, ["no plan file at %s" % plan_path]
    text = plan_path.read_text(encoding="utf-8")
    lines = text.splitlines()
    missing = []
    verdict = plan_verdict_text(text)
    if verdict is None:
        missing.append('no verdict (add a "## Verdict" section whose first line starts with go, '
                       'go without <item>, or no-go)')
    if not any(line.startswith("Planned by:") for line in lines):
        missing.append('no "Planned by:" line')
    if not any(_has_heading(lines, title) for title in (DECISIONS_HEADING, LEGACY_DECISIONS_HEADING)):
        missing.append('no section "%s"' % DECISIONS_HEADING)
    if not _has_heading(lines, "Limits left open"):
        missing.append('no section "Limits left open"')
    plan_coverage, fault = load_plan_coverage()
    if fault:
        raise RuntimeError(fault)
    units = plan_coverage.plan_units(text)
    if units is None:
        missing.append('no section "Units and files" (one table row per unit: the unit id, the item, and every '
                       'file the unit changes, each in back-ticks; the verify step reads it)')
    elif not units:
        missing.append('the "Units and files" table has no unit')
    else:
        empty = [unit for unit, files in units if not files]
        if empty:
            missing.append('the "Units and files" table names no file for %s' % ", ".join(empty))
    report_ok = False
    if validate_report:
        report = Path(validate_report)
        report_ok = report.is_file() and report.stat().st_size > 0
    if not report_ok and not _second_opinion_in_plan(lines):
        missing.append('no second opinion (no validate report at %s, and no "Second opinion" '
                       'section with text in the plan)' % (validate_report or "no path given"))
    return verdict, missing


def now_text(now=None):
    now = now or datetime.now(timezone.utc)
    return now.strftime(TIME_FORMAT)


def missing_record(args, now):
    if args.role == "verifier":
        record = {
            "schema_version": 1,
            "group": args.group,
            "role": args.role,
            "model": args.model,
            "effort": args.effort,
            "skills": [],
            "tools_used": [],
            "tools_skipped": [],
            "pr": args.pr,
            "head": None,
            "result": "unknown",
            "units": [],
            "out_of_scope": [],
            "hard_stops": [],
            "unchecked_claims": [],
            "open_questions": [],
            "outcome": args.outcome,
            "partial": not args.complete,
            "written_by": "orchestrator",
            "ended_at": now_text(now),
        }
        return with_cost(record, args.context_tokens, args.tool_uses, args.duration_ms, args.helper_id)
    record = {
        "schema_version": 1,
        "group": args.group,
        "role": args.role,
        "model": args.model,
        "effort": args.effort,
        "skills": [],
        "tools_used": list(args.tool_used or []),
        "tools_skipped": [{"tool": tool, "reason": reason} for tool, reason in skipped_pairs(args.tool_skipped)],
    }
    if args.role == "planner":
        record["verdict"] = args.verdict or "unknown"
        record["plan_path"] = args.plan_path
        record["pr"] = args.pr
    else:
        record["pr"] = args.pr
        record["head"] = None
        record["items_closed"] = []
        record["items_dropped"] = []
    record.update({
        "files": [],
        "open_questions": [],
        "parked_choices": (args.parked_choice or []) + (args.parked_not_blocking or []),
        "review_findings": None,
        "fix_rounds": None,
        "outcome": args.outcome,
        "partial": not args.complete,
        "written_by": "orchestrator",
        "ended_at": now_text(now),
    })
    if args.parked_not_blocking:
        record["parked_not_blocking"] = args.parked_not_blocking
    return with_cost(record, args.context_tokens, args.tool_uses, args.duration_ms, args.helper_id)


def run_folder(text):
    """Return (path, message). message is set when the folder is not a run folder."""
    path = Path(text).expanduser().resolve()
    if not (path / "WORKLIST.md").is_file():
        return path, "not a run folder: %s (no WORKLIST.md)" % path
    return path, None


def _errors_message(path, errors, next_step=None):
    lines = ["%s: %s" % (path, error) for error in errors]
    lines.append(next_step or "Fix %s and run the check again." % path)
    return "\n".join(lines)


USE_MISSING = "Do not send the helper back for this. Write the line with record-missing."


def cmd_check(args):
    path = Path(args.record).expanduser().resolve()
    record, error = read_record(path)
    if error:
        return 1, error
    role, errors = check_record(record, lenses_of_run(run_of_record(path)))
    if errors:
        return 1, _errors_message(path, errors)
    return 0, "ok: %s (%s)" % (path, role)


def cmd_record(args):
    folder, message = run_folder(args.run_folder)
    if message:
        return 2, message
    path = Path(args.record).expanduser().resolve()
    record, error = read_record(path)
    if error:
        return 1, error
    record = with_cost(record, args.context_tokens, args.tool_uses, args.duration_ms, args.helper_id)
    record.pop("gate_model", None)
    record.pop("gate_effort", None)
    gate_error = apply_gate(record, record.get("role"), args.gate_model, args.gate_effort)
    if gate_error:
        return 2, "record: %s" % gate_error
    lenses = lenses_of_run(folder)
    role, errors = check_record(record, lenses)
    if args.plan and role != "verifier":
        return 2, "record: --plan is for a verifier record only (this record is a %s)." % role
    if args.plan and not errors:
        errors, fault = verifier_plan_errors(record, Path(args.plan).expanduser().resolve())
        if fault:
            return 2, "record: %s" % fault
    runs = folder / "runs.jsonl"
    if errors:
        # A line recorded under older rules stays recorded, even if today's check would refuse its file.
        if isinstance(record, dict) and recorded_state(runs, record)[0] == "same":
            return 0, same_message(record)
        return 1, _errors_message(path, errors, USE_MISSING)
    with runs_lock(runs):
        kept = keep_lens_state(record, runs, lenses)
        left = lenses_left_to_run(record, lenses)
        if left:
            builder_step = "the builder applies the findings and runs cubic-loop in its own worktree"
            if ba_config.BUILDER_LENS not in lenses:
                builder_step = ("the builder applies the findings, commits, and makes its builder call, which writes "
                                "the gate record of the new head")
            return 1, ("%s: the builder left %s for the orchestrator (reason \"subagent: ...\"). Run %s yourself at "
                       "the top level on the head commit, then send the builder the path of the gate report. "
                       "Then %s. Move %s from tools_skipped to tools_used in this file, "
                       "and record again." % (path, ", ".join(left), " and ".join(left), builder_step,
                                              "them" if len(left) > 1 else "it"))
        if cubic_loop_pending(record, lenses):
            return 1, ("%s: the builder has not run cubic-loop yet (reason \"%s\"). Resume the builder to apply the "
                       "findings and run cubic-loop in its worktree, move cubic-loop to tools_used in this file, and "
                       "record again." % (path, CUBIC_FIRST_RETURN_REASON))
        wanted = "%s-%s.json" % (record["group"], record["role"])
        if path.name != wanted:
            return 1, ("%s: the record says group %s, role %s, so its file must be named %s. %s"
                       % (path, record["group"], record["role"], wanted, USE_MISSING))
        state, old_id = recorded_state(runs, record)
        if state == "same":
            return 0, same_message(record)
        if state == "other-numbers":
            return 1, OTHER_NUMBERS % (path, record["ended_at"])
        if state == "earlier-helper":
            return 1, ("%s is the record of an earlier helper (%s, ended %s). This helper left no record. "
                       "Use record-missing." % (path, old_id or "no helper id", record["ended_at"]))
        line = line_for(record, load_schema(role))
        append_line(runs, line)
        if kept:
            holders = dict.fromkeys("helper id %s, head %s" % tuple(json.dumps(old.get(key)) for key in ("helper_id", "head"))
                                    for old in kept.values())
            print("note: kept %s as used, from an earlier builder line of group %s (%s). The returns file is "
                  "not changed." % (", ".join(kept), record["group"], "; ".join(holders)), file=sys.stderr)
    return 0, line


def skipped_pairs(values):
    """Split each --tool-skipped "LENS=REASON" into (lens, reason). A value with no "=" or no reason is dropped."""
    pairs = []
    for value in values or []:
        tool, _, reason = value.partition("=")
        if tool.strip() and reason.strip():
            pairs.append((tool.strip(), reason.strip()))
    return pairs


def lenses_hint(lenses):
    """Say where each lens of the run runs, for the record-missing refusal."""
    judging = " and ".join(ba_config.judging_lenses(lenses))
    if not judging:
        return "%s in its worktree" % ba_config.BUILDER_LENS
    builder = ", %s in its worktree after the findings" % ba_config.BUILDER_LENS \
        if ba_config.BUILDER_LENS in lenses else ""
    return "%s on the builder's pushed head%s" % (judging, builder)


def cmd_record_missing(args, now=None):
    folder, message = run_folder(args.run_folder)
    if message:
        return 2, message
    if len(skipped_pairs(args.tool_skipped)) != len(args.tool_skipped or []):
        return 2, ('record-missing: --tool-skipped takes "LENS=REASON", for example '
                   '"fit-review=<the reason from Skipped review lenses in DECISIONS.md>".')
    if (args.tool_used or args.tool_skipped) and args.role != "builder":
        return 2, "record-missing: --tool-used and --tool-skipped are for a builder line only."
    if any(reason.lower().startswith("subagent:") or reason == CUBIC_FIRST_RETURN_REASON
           for _, reason in skipped_pairs(args.tool_skipped)):
        return 2, ("record-missing: --tool-skipped is for a review that DECISIONS.md waives. A review with the "
                   "subagent reason, or cubic-loop before the findings, did not run: run it, or leave out "
                   "--complete.")
    lenses = list(args.tool_used or []) + [tool for tool, _ in skipped_pairs(args.tool_skipped)]
    if len(set(lenses)) != len(lenses):
        return 2, "record-missing: name each review lens once, in --tool-used or in --tool-skipped, not both."
    if args.parked_not_blocking and args.role != "planner":
        return 2, "record-missing: --parked-not-blocking is for a planner line only."
    parked = list(args.parked_choice or []) + list(args.parked_not_blocking or [])
    if len(set(parked)) != len(parked):
        return 2, ("record-missing: name each parked choice once, in --parked-choice (it blocks the build) or in "
                   "--parked-not-blocking, not both.")
    if args.role == "planner" and not args.plan_path:
        return 2, "record-missing: a planner needs --plan-path (the plan file in the run folder)."
    if args.role == "verifier" and args.pr is None:
        return 2, "record-missing: a verifier needs --pr (the pull request it checked)."
    if args.role == "verifier" and args.complete:
        return 2, ("record-missing: a verifier line written here is never complete. Leave out --complete: "
                   "the line gets the result \"unknown\".")
    if args.role == "planner" and args.complete and not args.verdict:
        return 2, "record-missing: --complete for a planner needs --verdict (the verdict line of the plan)."
    record = missing_record(args, now)
    gate_error = apply_gate(record, args.role, args.gate_model, args.gate_effort)
    if gate_error:
        return 2, "record-missing: %s" % gate_error
    lenses = lenses_of_run(folder)
    role, errors = check_record(record, lenses)
    if errors:
        text = "\n".join("record-missing: %s" % error for error in errors)
        if args.role == "builder" and args.complete:
            text += ("\nrecord-missing: add --tool-used <lens> for each review that ran (%s), "
                     "--tool-skipped <lens>=<reason> for each review that DECISIONS.md waives, "
                     "or leave out --complete." % lenses_hint(lenses))
        return 1, text
    runs = folder / "runs.jsonl"
    with runs_lock(runs):
        if args.helper_id is not None:
            # A resumed helper keeps its id but ends again with new numbers: that is a new line.
            key = (args.group, args.role, args.helper_id, args.context_tokens, args.tool_uses, args.duration_ms)
            for line in read_lines(runs):
                if (line.get("group"), line.get("role"), line.get("helper_id"), line.get("context_tokens"),
                        line.get("tool_uses"), line.get("duration_ms")) == key:
                    return 0, MISSING_SAME % (args.group, args.role, args.helper_id)
        elif any(dict(line, ended_at=record["ended_at"]) == record for line in read_lines(runs)):
            return 0, MISSING_REPEAT % (args.group, args.role)
        line = line_for(record, load_schema(role))
        append_line(runs, line)
    return 0, line


def cmd_plan_ready(args):
    report = Path(args.validate_report).expanduser().resolve() if args.validate_report else None
    verdict, missing = plan_ready(Path(args.plan).expanduser().resolve(), report)
    if missing:
        return 1, "\n".join("not ready: %s" % item for item in missing)
    return 0, "ready: %s" % verdict


def _count(text):
    value = int(text)
    if value < 0:
        raise argparse.ArgumentTypeError("must be 0 or more")
    return value


def _add_cost(parser):
    parser.add_argument("--context-tokens", type=_count)
    parser.add_argument("--tool-uses", type=_count)
    parser.add_argument("--duration-ms", type=_count)
    parser.add_argument("--helper-id")


def build_parser():
    parser = argparse.ArgumentParser(description="Check hand-back records and write runs.jsonl lines.")
    sub = parser.add_subparsers(dest="command")
    check = sub.add_parser("check")
    check.add_argument("record")
    record = sub.add_parser("record")
    record.add_argument("run_folder")
    record.add_argument("record")
    _add_cost(record)
    record.add_argument("--plan")
    record.add_argument("--gate-model")
    record.add_argument("--gate-effort")
    missing = sub.add_parser("record-missing")
    missing.add_argument("run_folder")
    missing.add_argument("--group", required=True)
    missing.add_argument("--role", required=True, choices=ROLES)
    missing.add_argument("--model", required=True)
    missing.add_argument("--effort", required=True)
    missing.add_argument("--outcome", required=True)
    missing.add_argument("--verdict")
    missing.add_argument("--plan-path")
    missing.add_argument("--pr", type=int)
    missing.add_argument("--parked-choice", action="append")
    missing.add_argument("--parked-not-blocking", action="append",
                         help="a parked choice that does not block the build (planner; repeat for each)")
    missing.add_argument("--complete", action="store_true")
    missing.add_argument("--tool-used", action="append",
                         help="a review lens that ran for this builder (repeat for each)")
    missing.add_argument("--tool-skipped", action="append",
                         help='LENS=REASON for a review that DECISIONS.md waives (builder; repeat for each)')
    missing.add_argument("--gate-model")
    missing.add_argument("--gate-effort")
    _add_cost(missing)
    ready = sub.add_parser("plan-ready")
    ready.add_argument("plan")
    ready.add_argument("--validate-report")
    return parser


COMMANDS = {
    "check": cmd_check,
    "record": cmd_record,
    "record-missing": cmd_record_missing,
    "plan-ready": cmd_plan_ready,
}


def main(argv=None):
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as stop:
        return 2 if stop.code else 0
    if not args.command:
        parser.print_usage(sys.stderr)
        return 2
    try:
        code, message = COMMANDS[args.command](args)
    except SchemaError as error:
        print("error: %s. This is a fault of the tools, not of the record." % error, file=sys.stderr)
        return 2
    except ba_config.ConfigError as error:
        print("error: %s. This is a fault of the run settings, not of the record." % error, file=sys.stderr)
        return 2
    except Exception as error:  # a crash must never look like exit 1
        print("error: unexpected failure in %s: %r" % (args.command, error), file=sys.stderr)
        return 2
    if message:
        print(message, file=sys.stdout if code == 0 else sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
