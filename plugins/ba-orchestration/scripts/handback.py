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
                     [--plan <plan.md>] [--gate-model M --gate-effort E]
      Check the record, add the cost fields, and append the line. It also reads
      the helper's transcript under the Claude Code config folder
      ($CLAUDE_CONFIG_DIR/projects, else ~/.claude/projects; see helper_usage.py)
      for turns and billed tokens. It reads token counts only. With no transcript
      those fields stay null and a note goes to stderr. --plan is
      for a verifier record only: "verified" is refused unless the record has
      one row for each unit of the plan's "Units and files" table. The gate
      flags are for a builder record only: the model and effort of the session
      that ran the review gate. A finished builder line that names a review
      needs them.
  handback.py record-missing <run-folder> --group G --role planner|builder|verifier
                     --model M --effort E --outcome TEXT [--verdict V]
                     [--plan-path P] [--pr N] [--parked-choice TEXT]...
                     [--complete] [--context-tokens N] [--tool-uses N]
                     [--duration-ms N] [--helper-id TEXT]
                     [--gate-model M --gate-effort E]
      Write the line for a helper that left no valid record. A verifier needs
      --pr and takes no --complete; its line gets the result "unknown".
  handback.py plan-ready <plan.md> [--validate-report <path>]
      Say whether a plan is complete, and print its verdict. A read. Complete means:
      a verdict, a "Planned by:" line, "Decisions for David", "Limits left open",
      a "Units and files" table with a file for each unit, and a second opinion.

Exit codes: 0 done, or the answer is yes. 1 the answer is no (a bad record,
a plan that is not ready). 2 wrong use, or something is broken.

Python 3.9 or later, standard library only.
"""

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

SUPPORTED = {"$schema", "title", "description", "examples", "type", "properties", "required",
             "additionalProperties", "enum", "const", "items", "minLength", "maxLength",
             "minimum", "pattern"}
TYPES = {
    "object": lambda v: isinstance(v, dict),
    "array": lambda v: isinstance(v, list),
    "string": lambda v: isinstance(v, str),
    "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
    "boolean": lambda v: isinstance(v, bool),
    "null": lambda v: v is None,
}
ROLES = ("planner", "builder", "verifier")
REVIEW_LENSES = ("ce-code-review", "fit-review")  # enforced: a finished builder record must name these two
REVIEW_NAMES = REVIEW_LENSES + ("cubic-loop",)  # every review name; the documents list these
SUBAGENT_REASON = "subagent: the orchestrator runs it"
COST_FIELDS = ("helper_id", "context_tokens", "tool_uses", "turns", "duration_ms")
USAGE_FIELDS = ("turns", "billed_input_tokens", "billed_cache_read_tokens", "billed_cache_write_tokens",
                "billed_output_tokens", "child_agents")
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
        for key, item in value.items():
            if key in props:
                errors.extend(check_value(item, props[key], "%s.%s" % (path, key)))
            elif schema.get("additionalProperties") is False:
                errors.append("%s.%s: is not a known field" % (path, key))
    return errors


def check_record(record):
    """Return (role, errors). role is None when it is not planner, builder or verifier."""
    role = record.get("role") if isinstance(record, dict) else None
    if role not in ROLES:
        return None, ['record.role: must be "planner", "builder" or "verifier"']
    errors = check_value(record, load_schema(role))
    if role == "verifier" and not errors:
        errors = verifier_rule_errors(record)
    if role == "builder" and not errors:
        errors = builder_review_errors(record)
    return role, errors


def tool_name(text):
    """Return a tool name in one form: "/compound-engineering:ce-code-review" gives "ce-code-review"."""
    return text.strip().lstrip("/").rsplit(":", 1)[-1].strip().lower()


def builder_review_errors(record):
    """A finished builder record names each review lens as used, or as skipped with a reason.

    A partial record (the builder stopped before the review gate) is not checked. A complete line
    that the orchestrator writes (record-missing --complete) needs the lenses too: it names them
    with --tool-used after it ran them or saw them run on the head commit.
    """
    if record["partial"]:
        return []
    used = {tool_name(name) for name in record.get("tools_used", []) + record["skills"]}
    skipped = {tool_name(row["tool"]) for row in record.get("tools_skipped", []) if row["reason"].strip()}
    errors = []
    for lens in REVIEW_LENSES:
        if lens not in used and lens not in skipped:
            errors.append('record.tools_used: must name "%s", or record.tools_skipped must name it with a reason. '
                          'A builder that runs as a subagent writes {"tool": "%s", "reason": "%s"}'
                          % (lens, lens, SUBAGENT_REASON))
    return errors


def lenses_left_to_run(record):
    """The review lenses a subagent builder left for the orchestrator to run (reason "subagent: ...")."""
    if record.get("role") != "builder" or record.get("partial") or record.get("written_by") != "helper":
        return []
    return [tool_name(row["tool"]) for row in record.get("tools_skipped", [])
            if tool_name(row["tool"]) in REVIEW_LENSES and row["reason"].strip().lower().startswith("subagent:")]


def verifier_rule_errors(record):
    errors = []
    if not record["partial"] and record["head"] is None:
        errors.append("record.head: must name the commit that was checked")
    for index, row in enumerate(record["units"]):
        if row["status"] in ("done", "partly") and not (row["evidence"] or "").strip():
            errors.append('record.units[%d].evidence: must quote a line of the diff when the status is "%s"'
                          % (index, row["status"]))
    for index, row in enumerate(record["out_of_scope"]):
        if row["noted"] and not (row["evidence"] or "").strip():
            errors.append("record.out_of_scope[%d].evidence: must quote the reason from the report when noted "
                          "is true" % index)
    causes = ['unit %s is "%s"' % (row["unit"], row["status"]) for row in record["units"] if row["status"] != "done"]
    causes += ["%s is outside the plan with no reason" % row["file"] for row in record["out_of_scope"] if not row["noted"]]
    causes += ["hard stop: %s" % text for text in record["hard_stops"]]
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


def with_cost(record, context_tokens, tool_uses, duration_ms, helper_id):
    """Return a copy with the orchestrator's cost fields set. A helper's guess is dropped.

    The transcript fields (USAGE_FIELDS) start as None; look_up_usage fills them.
    """
    result = dict(record)
    result["helper_id"] = helper_id
    result["context_tokens"] = context_tokens
    result["tool_uses"] = tool_uses
    for key in USAGE_FIELDS:
        result[key] = None
    result["duration_ms"] = duration_ms
    return result


def with_gate(record, gate_model, gate_effort):
    """Return a copy of a builder record with the two gate fields set. A helper's guess is dropped."""
    if record.get("role") != "builder":
        return record
    result = dict(record)
    result["gate_model"] = gate_model
    result["gate_effort"] = gate_effort
    return result


def look_up_usage(record):
    """Return (record copy, note). Reads the helper's transcript under the Claude Code config folder."""
    result = dict(record)
    helper_id = result.get("helper_id")
    if helper_id is None:
        return result, "no helper id: turns and billed tokens are not recorded"
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        import helper_usage
        usage, reason = helper_usage.usage_for(helper_id)
    except Exception as error:  # a fault in the lookup must never block the line
        usage, reason = None, "the transcript lookup failed (%s: %s)" % (type(error).__name__, error)
    finally:
        sys.path.pop(0)
    if usage is None:
        return result, "turns and billed tokens are not recorded: %s" % reason
    for key in USAGE_FIELDS:
        result[key] = usage[key]
    return result, reason and "turns and billed tokens are recorded, with a gap: %s" % reason


def gate_errors(record):
    """A finished builder line that names a review in tools_used needs the gate's model and effort."""
    if record.get("role") != "builder" or record.get("partial") is not False:
        return []
    used = {tool_name(name) for name in record.get("tools_used") or []}
    if not used & set(REVIEW_LENSES):
        return []
    if record.get("gate_model") and record.get("gate_effort"):
        return []
    return ["the line names %s as used. Add --gate-model and --gate-effort (low, medium, high, xhigh, max or "
            "unknown): the model and effort of the session that ran the review. Then run the same command again."
            % " or ".join(REVIEW_LENSES)]


def gate_flag_fault(role, args):
    """Return a fault text when the gate flags are used wrongly, else None."""
    if args.gate_model is None and args.gate_effort is None:
        return None
    if role != "builder":
        return "--gate-model and --gate-effort are for a builder record only."
    if args.gate_model is None or args.gate_effort is None:
        return "give --gate-model and --gate-effort together."
    return None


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


def recorded_state(runs_path, record):
    """Return (state, old_helper_id). state is "new", "same" or "earlier-helper".

    A line with the same group, role and ended_at is the same hand-back record. It is the record of an
    earlier helper when this call names a helper id and the line holds another id or none.
    When this call names no helper id, the two cannot be told apart, and the line counts as the same.
    """
    for line in read_lines(runs_path):
        if (line.get("group"), line.get("role"), line.get("ended_at")) != (
                record.get("group"), record.get("role"), record.get("ended_at")):
            continue
        old_id = line.get("helper_id")
        new_id = record.get("helper_id")
        if new_id is not None and old_id != new_id:
            return "earlier-helper", old_id
        return "same", old_id
    return "new", None


def append_line(runs_path, line):
    runs_path = Path(runs_path)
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
    if not _has_heading(lines, "Decisions for David"):
        missing.append('no section "Decisions for David"')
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
        "tools_skipped": [],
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
        "parked_choices": list(args.parked_choice or []),
        "review_findings": None,
        "fix_rounds": None,
        "outcome": args.outcome,
        "partial": not args.complete,
        "written_by": "orchestrator",
        "ended_at": now_text(now),
    })
    return with_gate(with_cost(record, args.context_tokens, args.tool_uses, args.duration_ms, args.helper_id),
                     args.gate_model, args.gate_effort)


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
    role, errors = check_record(record)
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
    fault = gate_flag_fault(record.get("role"), args)
    if fault:
        return 2, "record: %s" % fault
    record = with_gate(record, args.gate_model, args.gate_effort)
    role, errors = check_record(record)
    if args.plan and role != "verifier":
        return 2, "record: --plan is for a verifier record only (this record is a %s)." % role
    if args.plan and not errors:
        errors, fault = verifier_plan_errors(record, Path(args.plan).expanduser().resolve())
        if fault:
            return 2, "record: %s" % fault
    if errors:
        return 1, _errors_message(path, errors, USE_MISSING)
    left = lenses_left_to_run(record)
    if left:
        return 1, ("%s: the builder left %s for the orchestrator (reason \"subagent: ...\"). Run %s yourself at "
                   "the top level on the head commit, move %s from tools_skipped to tools_used in this file, and "
                   "record again." % (path, ", ".join(left), " and ".join(left), "them" if len(left) > 1 else "it"))
    wanted = "%s-%s.json" % (record["group"], record["role"])
    if path.name != wanted:
        return 1, ("%s: the record says group %s, role %s, so its file must be named %s. %s"
                   % (path, record["group"], record["role"], wanted, USE_MISSING))
    runs = folder / "runs.jsonl"
    state, old_id = recorded_state(runs, record)
    if state == "same":
        return 0, "already recorded: %s %s %s" % (record["group"], record["role"], record["ended_at"])
    if state == "earlier-helper":
        return 1, ("%s is the record of an earlier helper (%s, ended %s). This helper left no record. "
                   "Use record-missing." % (path, old_id or "no helper id", record["ended_at"]))
    errors = gate_errors(record)
    if errors:
        return 2, "\n".join("%s: %s" % (path, error) for error in errors)
    record, note = look_up_usage(record)
    if note:
        print("note: %s" % note, file=sys.stderr)
    line = line_for(record, load_schema(role))
    append_line(runs, line)
    return 0, line


def cmd_record_missing(args, now=None):
    folder, message = run_folder(args.run_folder)
    if message:
        return 2, message
    if args.role == "planner" and not args.plan_path:
        return 2, "record-missing: a planner needs --plan-path (the plan file in the run folder)."
    if args.role == "verifier" and args.pr is None:
        return 2, "record-missing: a verifier needs --pr (the pull request it checked)."
    if args.role == "verifier" and args.complete:
        return 2, ("record-missing: a verifier line written here is never complete. Leave out --complete: "
                   "the line gets the result \"unknown\".")
    if args.role == "planner" and args.complete and not args.verdict:
        return 2, "record-missing: --complete for a planner needs --verdict (the verdict line of the plan)."
    fault = gate_flag_fault(args.role, args)
    if fault:
        return 2, "record-missing: %s" % fault
    record = missing_record(args, now)
    role, errors = check_record(record)
    if errors:
        text = "\n".join("record-missing: %s" % error for error in errors)
        if args.role == "builder" and args.complete:
            text += ("\nrecord-missing: add --tool-used <lens> for each review that ran on the head commit, "
                     "or leave out --complete.")
        return 1, text
    errors = gate_errors(record)
    if errors:
        return 2, "\n".join("record-missing: %s" % error for error in errors)
    runs = folder / "runs.jsonl"
    if args.helper_id is not None:
        # A resumed helper keeps its id but ends again with new numbers: that is a new line.
        key = (args.group, args.role, args.helper_id, args.context_tokens, args.tool_uses, args.duration_ms)
        for line in read_lines(runs):
            if (line.get("group"), line.get("role"), line.get("helper_id"), line.get("context_tokens"),
                    line.get("tool_uses"), line.get("duration_ms")) == key:
                return 0, "already recorded: %s %s %s" % (args.group, args.role, args.helper_id)
    record, note = look_up_usage(record)
    if note:
        print("note: %s" % note, file=sys.stderr)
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


def _add_gate(parser):
    parser.add_argument("--gate-model", help="builder: the model of the session that ran the review gate")
    parser.add_argument("--gate-effort", choices=("low", "medium", "high", "xhigh", "max", "unknown"),
                        help="builder: the effort of that session")


def build_parser():
    parser = argparse.ArgumentParser(description="Check hand-back records and write runs.jsonl lines.")
    sub = parser.add_subparsers(dest="command")
    check = sub.add_parser("check")
    check.add_argument("record")
    record = sub.add_parser("record")
    record.add_argument("run_folder")
    record.add_argument("record")
    _add_cost(record)
    _add_gate(record)
    record.add_argument("--plan")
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
    missing.add_argument("--complete", action="store_true")
    missing.add_argument("--tool-used", action="append",
                         help="a review lens that ran on the head commit (builder; repeat for each)")
    _add_cost(missing)
    _add_gate(missing)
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
    except Exception as error:  # a crash must never look like exit 1
        print("error: unexpected failure in %s: %r" % (args.command, error), file=sys.stderr)
        return 2
    if message:
        print(message, file=sys.stdout if code == 0 else sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
