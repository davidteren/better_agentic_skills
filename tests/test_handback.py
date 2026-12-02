"""Check the hand-back script (plugins/ba-orchestration/scripts/handback.py) and its schemas."""

import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from script_loader import ROOT, SCRIPTS, load_script  # noqa: E402

handback = load_script("handback")

P = ROOT / "plugins" / "ba-orchestration"
T = P / "skills" / "ba-orchestration-prepare" / "references" / "templates"
SCRIPT = SCRIPTS / "handback.py"
RETURNS = ROOT / "tests" / "fixtures" / "returns"
PLANS = ROOT / "tests" / "fixtures" / "plans"
TIME = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")

EXPECTED = {
    "planner-invalid-1": ["record.verdict: is required"],
    "planner-invalid-2": ['record.verdict: must look like "go" or "go without #104"'],
    "planner-invalid-3": ["record.pull_request: is not a known field", "record.written_by: must be one of"],
    "builder-invalid-1": ["record.pr: must be integer or null"],
    "builder-invalid-2": ["record.effort: must be one of", "record.partial: must be boolean",
                          'record.model: must look like "Opus 5.5"'],
    "builder-invalid-3": ["record.fix_rounds: must be integer or null",
                          'record.ended_at: must look like "2026-01-15T10:30:00Z"',
                          "record.schema_version: must be integer"],
    "verifier-invalid-1": ['record.result: must be "needs-fix" (unit U2 is "not done")'],
    "verifier-invalid-2": ["record.units[0].status: must be one of", "record.hard_stops: is required"],
    "verifier-invalid-3": ["record.units[0].evidence: must quote a line of the diff",
                           'record.result: must be "unknown" when partial is true'],
}
ROLES = ("planner", "builder", "verifier")
GATE = ("--gate-model", "Opus 5.5", "--gate-effort", "medium")
TRANSCRIPTS = ROOT / "tests" / "fixtures" / "transcripts"
FIXTURE_ENV = None  # set in setUpModule: the environment with the synthetic transcripts
USAGE_FIELDS = ("turns", "billed_input_tokens", "billed_cache_read_tokens", "billed_cache_write_tokens",
                "billed_output_tokens", "child_agents")
AAA111 = {"turns": 3, "billed_input_tokens": 126, "billed_cache_read_tokens": 12600,
          "billed_cache_write_tokens": 1260, "billed_output_tokens": 630, "child_agents": 2}
_saved_config = None
_empty_config = None


def setUpModule():
    # Keep every record call away from the developer's own transcripts.
    global FIXTURE_ENV, _saved_config, _empty_config
    _saved_config = os.environ.get("CLAUDE_CONFIG_DIR")
    _empty_config = tempfile.mkdtemp()
    os.environ["CLAUDE_CONFIG_DIR"] = _empty_config
    FIXTURE_ENV = dict(os.environ, CLAUDE_CONFIG_DIR=str(TRANSCRIPTS))


def tearDownModule():
    if _saved_config is None:
        os.environ.pop("CLAUDE_CONFIG_DIR", None)
    else:
        os.environ["CLAUDE_CONFIG_DIR"] = _saved_config
    shutil.rmtree(_empty_config, True)


def run(*args, cwd=None, env=None):
    return subprocess.run([sys.executable, str(SCRIPT)] + [str(a) for a in args],
                          capture_output=True, text=True, cwd=cwd, env=env)


def load(name):
    return json.loads((RETURNS / (name + ".json")).read_text())


def schema_keys(value):
    if isinstance(value, dict):
        for key, item in value.items():
            yield key
            if key not in ("properties", "examples", "enum", "const", "required"):
                yield from schema_keys(item)
            elif key == "properties":
                for prop in item.values():
                    yield from schema_keys(prop)


class TempRunMixin:
    def make_run(self):
        folder = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, str(folder), True)
        (folder / "WORKLIST.md").write_text("")
        return folder

    def returns_file(self, folder, name="builder-valid-1", **changes):
        """Copy a fixture record to returns/<group>-<role>.json in the run folder, as a helper writes it."""
        record = dict(load(name), **changes)
        path = folder / "returns" / ("%s-%s.json" % (record["group"], record["role"]))
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(record))
        return path

    def lines(self, folder):
        path = folder / "runs.jsonl"
        if not path.exists():
            return []
        return [json.loads(text) for text in path.read_text().splitlines() if text.strip()]


class HandbackTest(TempRunMixin, unittest.TestCase):
    def test_valid_fixtures_pass(self):
        for role in ROLES:
            files = sorted(RETURNS.glob("%s-valid-*.json" % role))
            self.assertEqual(len(files), 2)
            for path in files:
                self.assertEqual(handback.check_record(json.loads(path.read_text()))[1], [], path.name)

    def test_invalid_fixtures_fail_with_the_named_lines(self):
        for role in ROLES:
            self.assertEqual(len(list(RETURNS.glob("%s-invalid-*.json" % role))), 3)
        for name, wanted in EXPECTED.items():
            errors = handback.check_record(load(name))[1]
            for line in wanted:
                self.assertTrue(any(e.startswith(line) for e in errors), "%s: %s not in %s" % (name, line, errors))

    def test_builder_needs_both_review_lenses(self):
        record = dict(load("builder-valid-1"), skills=["cubic-loop"], tools_used=["cubic-loop"])
        errors = handback.check_record(record)[1]
        self.assertEqual(len(errors), 2)
        self.assertTrue(errors[0].startswith('record.tools_used: must name "ce-code-review", or record.tools_skipped'))
        self.assertTrue(errors[1].startswith('record.tools_used: must name "fit-review"'))
        self.assertIn('"reason": "subagent: the orchestrator runs it"', errors[0])
        no_field = {k: v for k, v in record.items() if k != "tools_used"}
        self.assertEqual(len(handback.check_record(no_field)[1]), 2)

    def test_a_lens_in_skills_counts(self):
        record = dict(load("builder-valid-1"), tools_used=[])
        self.assertEqual(record["skills"], ["ce-code-review", "fit-review", "cubic-loop"])
        self.assertEqual(handback.check_record(record)[1], [])

    def test_builder_lens_names_are_normalised(self):
        record = dict(load("builder-valid-1"), skills=[],
                      tools_used=["/compound-engineering:ce-code-review", "FIT-REVIEW"])
        self.assertEqual(handback.check_record(record)[1], [])

    def test_builder_skipped_lens_needs_a_reason(self):
        skipped = [{"tool": "ce-code-review", "reason": "subagent: the orchestrator runs it"},
                   {"tool": "fit-review", "reason": "  "}]
        record = dict(load("builder-valid-1"), skills=[], tools_used=[], tools_skipped=skipped)
        errors = handback.check_record(record)[1]
        self.assertEqual(len(errors), 1)
        self.assertTrue(errors[0].startswith('record.tools_used: must name "fit-review"'))
        skipped[1]["reason"] = "expectation-fit is not installed (DECISIONS.md)"
        self.assertEqual(handback.check_record(record)[1], [])
        bad = dict(record, tools_skipped=[{"tool": "fit-review"}])
        self.assertIn("record.tools_skipped[0].reason: is required", handback.check_record(bad)[1])

    def test_record_refuses_a_lens_left_for_the_orchestrator(self):
        folder = self.make_run()
        (folder / "returns").mkdir()
        path = folder / "returns" / "A-builder.json"
        skipped = [{"tool": "ce-code-review", "reason": "subagent: the orchestrator runs it"},
                   {"tool": "fit-review", "reason": "subagent: the orchestrator runs it"}]
        record = dict(load("builder-valid-1"), skills=["cubic-loop"], tools_used=["cubic-loop"],
                      tools_skipped=skipped)
        path.write_text(json.dumps(record))
        self.assertEqual(run("check", path).returncode, 0)
        result = run("record", folder, path)
        self.assertEqual(result.returncode, 1)
        self.assertIn("Run ce-code-review and fit-review yourself at the top level", result.stderr)
        self.assertNotIn("record-missing", result.stderr)
        self.assertFalse((folder / "runs.jsonl").exists())
        record.update(tools_used=["cubic-loop", "ce-code-review", "fit-review"], tools_skipped=[])
        path.write_text(json.dumps(record))
        self.assertEqual(run("record", folder, path, *GATE).returncode, 0)
        decided = dict(record, tools_used=["cubic-loop"],
                       tools_skipped=[{"tool": "ce-code-review", "reason": "owner skip (DECISIONS.md)"},
                                      {"tool": "fit-review", "reason": "owner skip (DECISIONS.md)"}])
        self.assertEqual(handback.lenses_left_to_run(decided), [])

    def test_lens_rule_skips_partial_and_orchestrator_records(self):
        partial = dict(load("builder-valid-1"), tools_used=[], partial=True)
        self.assertEqual(handback.check_record(partial)[1], [])
        written = dict(load("builder-valid-1"), tools_used=[], written_by="orchestrator")
        self.assertEqual(handback.check_record(written)[1], [])
        planner = dict(load("planner-valid-1"), tools_used=[])
        self.assertEqual(handback.check_record(planner)[1], [])

    def test_record_refuses_a_builder_without_the_lenses(self):
        folder = self.make_run()
        (folder / "returns").mkdir()
        path = folder / "returns" / "A-builder.json"
        path.write_text(json.dumps(dict(load("builder-valid-1"), skills=["cubic-loop"], tools_used=["cubic-loop"])))
        result = run("record", folder, path)
        self.assertEqual(result.returncode, 1)
        self.assertIn('must name "ce-code-review"', result.stderr)
        self.assertFalse((folder / "runs.jsonl").exists())

    def test_record_keeps_tools_used_in_the_line(self):
        folder = self.make_run()
        (folder / "returns").mkdir()
        path = folder / "returns" / "A-builder.json"
        path.write_text(json.dumps(load("builder-valid-1")))
        self.assertEqual(run("record", folder, path, *GATE).returncode, 0)
        line = json.loads((folder / "runs.jsonl").read_text().splitlines()[0])
        self.assertEqual(list(line)[5:8], ["skills", "tools_used", "pr"])
        self.assertIn("fit-review", line["tools_used"])

    def test_true_is_not_an_integer(self):
        self.assertEqual(len(handback.check_value(True, {"type": ["integer", "null"]})), 1)
        record = dict(load("planner-valid-1"), schema_version=True)
        self.assertIn("record.schema_version: must be integer", handback.check_record(record)[1])

    def test_unknown_schema_keyword_stops(self):
        with self.assertRaises(handback.SchemaError):
            handback.check_value({}, {"oneOf": []})

    def test_schemas_use_only_supported_keywords(self):
        files = sorted((P / "schema").glob("*.schema.json"))
        self.assertEqual(len(files), 3)
        for path in files:
            for key in schema_keys(json.loads(path.read_text())):
                self.assertIn(key, handback.SUPPORTED, "%s: %s" % (path.name, key))

    def test_shared_fields_are_equal(self):
        schemas = {role: handback.load_schema(role)["properties"] for role in ROLES}
        for one in ROLES:
            for other in ROLES:
                if one >= other:
                    continue
                for name in set(schemas[one]) & set(schemas[other]):
                    if name == "role" or (name == "pr" and "verifier" in (one, other)):
                        continue
                    a = {k: v for k, v in schemas[one][name].items() if k != "description"}
                    b = {k: v for k, v in schemas[other][name].items() if k != "description"}
                    self.assertEqual(a, b, "%s in %s and %s" % (name, one, other))

    def test_unknown_role(self):
        self.assertEqual(handback.check_record({"role": "reviewer"})[1],
                         ['record.role: must be "planner", "builder" or "verifier"'])

    def test_verifier_rules(self):
        good = load("verifier-valid-1")
        self.assertIn("record.pr: must be integer", handback.check_record(dict(good, pr=None))[1])
        self.assertIn("record.pr: must be 1 or more", handback.check_record(dict(good, pr=0))[1])
        self.assertIn("record.head: must name the commit that was checked",
                      handback.check_record(dict(good, head=None))[1])
        errors = handback.check_record(dict(good, result="needs-fix"))[1]
        self.assertTrue(any(e.startswith('record.result: must be "verified"') for e in errors), errors)

    def assert_needs_fix_cause(self, record, cause):
        errors = handback.check_record(record)[1]
        self.assertIn('record.result: must be "needs-fix" (%s)' % cause, errors)
        self.assertEqual(handback.check_record(dict(record, result="needs-fix"))[1], [])

    def test_verified_refused_for_an_unnoted_file_outside_the_plan(self):
        row = {"file": "README.md", "noted": False, "evidence": None}
        self.assert_needs_fix_cause(dict(load("verifier-valid-1"), out_of_scope=[row]),
                                    "README.md is outside the plan with no reason")
        noted = dict(row, noted=True, evidence="README: says how to run the export.")
        self.assertEqual(handback.check_record(dict(load("verifier-valid-1"), out_of_scope=[noted]))[1], [])

    def test_verified_refused_for_a_hard_stop(self):
        self.assert_needs_fix_cause(dict(load("verifier-valid-1"), hard_stops=["run-folder file: WORKLIST.md"]),
                                    "hard stop: run-folder file: WORKLIST.md")

    def test_verified_refused_with_no_unit(self):
        self.assert_needs_fix_cause(dict(load("verifier-valid-1"), units=[]), "no unit was checked")

    def test_noted_file_needs_evidence(self):
        for evidence in (None, " "):
            row = {"file": "README.md", "noted": True, "evidence": evidence}
            errors = handback.check_record(dict(load("verifier-valid-1"), out_of_scope=[row]))[1]
            self.assertTrue(any(e.startswith("record.out_of_scope[0].evidence: must quote the reason")
                                for e in errors), errors)

    def test_record_with_plan_refuses_a_verified_record_that_leaves_out_a_unit(self):
        folder = self.make_run()
        plan = ROOT / "evals" / "orchestration" / "run-folders" / "myapp" / "2026-02-01-sample" / "plans" / "A-plan.md"
        good = load("verifier-valid-1")
        short = folder / "short.json"
        short.write_text(json.dumps(dict(good, units=good["units"][:2])))
        self.assertEqual(handback.check_record(json.loads(short.read_text()))[1], [])
        result = run("record", folder, short, "--plan", plan)
        self.assertEqual(result.returncode, 1)
        self.assertIn("must not be \"verified\" when the units differ from the plan (no row for U3)", result.stderr)
        extra = folder / "extra.json"
        extra.write_text(json.dumps(dict(good, units=good["units"] + [dict(good["units"][0], unit="U9")])))
        self.assertIn("not in the plan: U9", run("record", folder, extra, "--plan", plan).stderr)
        self.assertEqual(self.lines(folder), [])
        no_plan = run("record", folder, self.returns_file(folder, "verifier-valid-1"), "--plan", folder / "none.md")
        self.assertEqual(no_plan.returncode, 2)
        self.assertIn("no plan file", no_plan.stderr)
        builder = run("record", folder, RETURNS / "builder-valid-1.json", "--plan", plan)
        self.assertEqual(builder.returncode, 2)
        self.assertIn("--plan is for a verifier record only", builder.stderr)
        result = run("record", folder, self.returns_file(folder, "verifier-valid-1"), "--plan", plan)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.lines(folder)), 1)

    def test_record_missing_verifier(self):
        folder = self.make_run()
        base = ["record-missing", folder, "--group", "A", "--role", "verifier", "--model", "Sonnet",
                "--effort", "medium", "--outcome", "no record"]
        result = run(*(base + ["--pr", "1"]))
        self.assertEqual(result.returncode, 0, result.stderr)
        line = self.lines(folder)[0]
        self.assertEqual(line["result"], "unknown")
        self.assertIs(line["partial"], True)
        self.assertEqual(line["units"], [])
        self.assertNotIn("items_closed", line)
        self.assertEqual(run(*base).returncode, 2)
        complete = run(*(base + ["--pr", "1", "--complete"]))
        self.assertEqual(complete.returncode, 2)
        self.assertIn("Leave out --complete", complete.stderr)
        self.assertEqual(len(self.lines(folder)), 1)

    def test_record_missing_complete_builder_needs_the_reviews(self):
        folder = self.make_run()
        base = ["record-missing", folder, "--group", "A", "--role", "builder", "--model", "Opus 5.5",
                "--effort", "medium", "--outcome", "no record", "--pr", "12", "--complete"]
        refused = run(*base)
        self.assertEqual(refused.returncode, 1)
        self.assertIn("--tool-used", refused.stderr)
        self.assertFalse((folder / "runs.jsonl").exists())
        reviewed = base + ["--tool-used", "ce-code-review", "--tool-used", "fit-review"]
        no_gate = run(*reviewed)
        self.assertEqual(no_gate.returncode, 2)
        self.assertIn("--gate-model", no_gate.stderr)
        self.assertFalse((folder / "runs.jsonl").exists())
        result = run(*(reviewed + list(GATE)))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.lines(folder)[0]["tools_used"], ["ce-code-review", "fit-review"])
        self.assertEqual(self.lines(folder)[0]["gate_model"], "Opus 5.5")

    def test_record_missing_refuses_gate_flags_for_a_planner(self):
        folder = self.make_run()
        result = self.missing(folder, "--plan-path", "plans/C-plan.md", *GATE)
        self.assertEqual(result.returncode, 2)
        self.assertIn("builder record only", result.stderr)

    def test_record_sets_the_gate_fields(self):
        folder = self.make_run()
        result = run("record", folder, self.returns_file(folder), *GATE)
        self.assertEqual(result.returncode, 0, result.stderr)
        line = self.lines(folder)[0]
        self.assertEqual((line["gate_model"], line["gate_effort"]), ("Opus 5.5", "medium"))
        keys = list(line)
        self.assertEqual(keys[keys.index("ended_at") + 1:keys.index("ended_at") + 3], ["gate_model", "gate_effort"])

    def test_record_refuses_a_reviewed_builder_line_without_the_gate(self):
        folder = self.make_run()
        result = run("record", folder, self.returns_file(folder))
        self.assertEqual(result.returncode, 2)
        self.assertIn("--gate-model", result.stderr)
        self.assertNotIn("record-missing", result.stderr)
        self.assertNotIn("leave out --complete", result.stderr)
        self.assertFalse((folder / "runs.jsonl").exists())

    def test_record_drops_a_helper_gate_guess(self):
        folder = self.make_run()
        guess = self.returns_file(folder, gate_model="Haiku 5", gate_effort="low")
        result = run("record", folder, guess, *GATE)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.lines(folder)[0]["gate_model"], "Opus 5.5")
        self.assertEqual(self.lines(folder)[0]["gate_effort"], "medium")

    def test_record_refuses_gate_flags_for_a_planner(self):
        folder = self.make_run()
        result = run("record", folder, self.returns_file(folder, "planner-valid-1"), *GATE)
        self.assertEqual(result.returncode, 2)
        self.assertIn("builder record only", result.stderr)
        self.assertFalse((folder / "runs.jsonl").exists())

    def test_partial_builder_line_needs_no_gate(self):
        folder = self.make_run()
        result = run("record", folder, self.returns_file(folder, partial=True))
        self.assertEqual(result.returncode, 0, result.stderr)
        line = self.lines(folder)[0]
        self.assertIsNone(line["gate_model"])
        self.assertIsNone(line["gate_effort"])

    def test_record_rejects_a_wrong_gate_effort(self):
        folder = self.make_run()
        result = run("record", folder, self.returns_file(folder), "--gate-model", "Opus 5.5", "--gate-effort", "fast")
        self.assertEqual(result.returncode, 2)
        self.assertFalse((folder / "runs.jsonl").exists())

    def test_record_accepts_an_unknown_gate(self):
        folder = self.make_run()
        result = run("record", folder, self.returns_file(folder), "--gate-model", "unknown",
                     "--gate-effort", "unknown")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_record_refuses_one_gate_flag_alone(self):
        folder = self.make_run()
        result = run("record", folder, self.returns_file(folder), "--gate-model", "Opus 5.5")
        self.assertEqual(result.returncode, 2)
        self.assertIn("together", result.stderr)
        self.assertFalse((folder / "runs.jsonl").exists())

    def test_only_tools_used_asks_for_the_gate(self):
        record = dict(load("builder-valid-1"), skills=["ce-code-review", "fit-review"], tools_used=["cubic-loop"])
        self.assertEqual(handback.gate_errors(record), [])
        used = dict(record, tools_used=["fit-review"])
        self.assertEqual(len(handback.gate_errors(used)), 1)
        self.assertEqual(handback.gate_errors(dict(used, gate_model="Opus 5.5", gate_effort="high")), [])

    def test_record_a_verifier_hand_back(self):
        folder = self.make_run()
        result = run("record", folder, self.returns_file(folder, "verifier-valid-1"), "--context-tokens", "41000")
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = self.lines(folder)
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["result"], "verified")
        order = list(handback.load_schema("verifier")["properties"])
        self.assertEqual(list(lines[0]), [k for k in order if k in lines[0]])

    def test_check_command(self):
        good = run("check", RETURNS / "builder-valid-1.json")
        self.assertEqual(good.returncode, 0, good.stderr)
        self.assertTrue(good.stdout.startswith("ok:"))
        bad = run("check", RETURNS / "builder-invalid-1.json")
        self.assertEqual(bad.returncode, 1)
        self.assertIn(str(RETURNS / "builder-invalid-1.json"), bad.stderr)
        self.assertIn("record.pr", bad.stderr)
        self.assertIn("run the check again", bad.stderr)
        gone = run("check", RETURNS / "no-such-record.json")
        self.assertEqual(gone.returncode, 1)
        self.assertIn("no such file", gone.stderr)

    def record_valid(self, folder, helper_id="a1b2c3"):
        args = ["record", folder, self.returns_file(folder), "--context-tokens", "262000",
                "--tool-uses", "140", "--duration-ms", "5400000", *GATE]
        if helper_id:
            args += ["--helper-id", helper_id]
        return run(*args)

    def test_record_appends_one_line_in_schema_order(self):
        folder = self.make_run()
        result = self.record_valid(folder)
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = self.lines(folder)
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["context_tokens"], 262000)
        self.assertIsNone(lines[0]["turns"])
        self.assertIsNone(lines[0]["billed_input_tokens"])
        self.assertEqual(lines[0]["written_by"], "helper")
        order = list(handback.load_schema("builder")["properties"])
        self.assertEqual(list(lines[0]), [k for k in order if k in lines[0]])

    def test_record_same_hand_back_twice(self):
        folder = self.make_run()
        self.record_valid(folder)
        second = self.record_valid(folder)
        self.assertEqual(second.returncode, 0)
        self.assertIn("already recorded", second.stdout)
        third = self.record_valid(folder, helper_id=None)
        self.assertEqual(third.returncode, 0)
        no_gate = run("record", folder, self.returns_file(folder), "--helper-id", "a1b2c3")
        self.assertIn("already recorded", no_gate.stdout)
        self.assertEqual(len(self.lines(folder)), 1)

    def test_record_finds_the_record_of_an_earlier_helper(self):
        folder = self.make_run()
        self.record_valid(folder)
        result = self.record_valid(folder, helper_id="z9y8x7")
        self.assertEqual(result.returncode, 1)
        self.assertIn("record of an earlier helper", result.stderr)
        self.assertIn("Use record-missing", result.stderr)
        self.assertEqual(len(self.lines(folder)), 1)

    def test_record_refuses_a_bad_record(self):
        folder = self.make_run()
        result = run("record", folder, RETURNS / "builder-invalid-1.json")
        self.assertEqual(result.returncode, 1)
        self.assertFalse((folder / "runs.jsonl").exists())

    def test_record_drops_a_helper_cost_guess(self):
        folder = self.make_run()
        guess = self.returns_file(folder, context_tokens=5, billed_output_tokens=5, child_agents=9)
        result = run("record", folder, guess, *GATE)
        self.assertEqual(result.returncode, 0, result.stderr)
        line = self.lines(folder)[0]
        self.assertIsNone(line["context_tokens"])
        self.assertIsNone(line["billed_output_tokens"])
        self.assertIsNone(line["child_agents"])

    def test_record_fills_turns_and_billed_tokens_from_the_transcript(self):
        folder = self.make_run()
        result = run("record", folder, self.returns_file(folder), "--helper-id", "aaa111", *GATE, env=FIXTURE_ENV)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("note:", result.stderr)
        line = self.lines(folder)[0]
        self.assertEqual({key: line[key] for key in USAGE_FIELDS}, AAA111)
        order = list(handback.load_schema("builder")["properties"])
        self.assertEqual(list(line), [k for k in order if k in line])
        keys = list(line)
        self.assertLess(keys.index("turns"), keys.index("duration_ms"))
        self.assertLess(keys.index("duration_ms"), keys.index("billed_input_tokens"))

    def test_record_with_a_gap_fills_the_numbers_and_prints_a_note(self):
        folder = self.make_run()
        result = run("record", folder, self.returns_file(folder), "--helper-id", "jjj000", *GATE, env=FIXTURE_ENV)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("note: turns and billed tokens are recorded, with a gap: ", result.stderr)
        line = self.lines(folder)[0]
        self.assertEqual((line["turns"], line["billed_input_tokens"], line["child_agents"]), (1, 2, None))

    def test_record_without_numbers_keeps_the_line_and_prints_a_note(self):
        cases = (("zzz999", "note: turns and billed tokens are not recorded: no transcript"),
                 ("fff000", "note: turns and billed tokens are not recorded: the transcript for helper id fff000"),
                 (None, "note: no helper id: turns and billed tokens are not recorded"))
        for helper_id, note in cases:
            folder = self.make_run()
            args = ["record", folder, self.returns_file(folder), *GATE]
            if helper_id:
                args += ["--helper-id", helper_id]
            result = run(*args, env=FIXTURE_ENV)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(note, result.stderr)
            self.assertTrue(result.stdout.startswith("{"), helper_id)
            line = self.lines(folder)[0]
            for key in USAGE_FIELDS:
                self.assertIsNone(line[key], (helper_id, key))

    def test_record_missing_fills_the_numbers_and_stays_safe_to_repeat(self):
        folder = self.make_run()
        first = self.missing(folder, "--plan-path", "plans/C-plan.md", "--helper-id", "aaa111", env=FIXTURE_ENV)
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual({key: self.lines(folder)[0][key] for key in USAGE_FIELDS}, AAA111)
        again = self.missing(folder, "--plan-path", "plans/C-plan.md", "--helper-id", "aaa111", env=FIXTURE_ENV)
        self.assertIn("already recorded", again.stdout)
        self.assertEqual(len(self.lines(folder)), 1)

    def test_record_adds_a_newline_to_an_old_file(self):
        folder = self.make_run()
        (folder / "runs.jsonl").write_text('{"group":"X"}')
        self.record_valid(folder)
        self.assertEqual(len((folder / "runs.jsonl").read_text().splitlines()), 2)

    def test_record_refuses_a_file_named_for_another_group(self):
        folder = self.make_run()
        wrong = folder / "returns" / "Z-builder.json"
        wrong.parent.mkdir()
        wrong.write_text(json.dumps(load("builder-valid-1")))
        result = run("record", folder, wrong, "--helper-id", "a1b2c3", *GATE)
        self.assertEqual(result.returncode, 1)
        self.assertIn("must be named A-builder.json", result.stderr)
        self.assertIn("record-missing", result.stderr)
        self.assertFalse((folder / "runs.jsonl").exists())

    def test_record_error_points_at_record_missing(self):
        folder = self.make_run()
        bad = self.returns_file(folder, pr="seven")
        result = run("record", folder, bad)
        self.assertEqual(result.returncode, 1)
        self.assertIn("record.pr", result.stderr)
        self.assertIn("Write the line with record-missing.", result.stderr)
        self.assertNotIn("run the check again", result.stderr)

    def test_record_without_a_stored_helper_id_is_an_earlier_helper(self):
        folder = self.make_run()
        self.record_valid(folder, helper_id=None)
        result = self.record_valid(folder, helper_id="n3w1d")
        self.assertEqual(result.returncode, 1)
        self.assertIn("record of an earlier helper (no helper id", result.stderr)
        self.assertEqual(len(self.lines(folder)), 1)

    def test_recorded_state_returns_the_old_helper_id(self):
        folder = self.make_run()
        self.record_valid(folder)
        record = dict(load("builder-valid-1"), helper_id="z9y8x7")
        self.assertEqual(handback.recorded_state(folder / "runs.jsonl", record), ("earlier-helper", "a1b2c3"))
        record["helper_id"] = "a1b2c3"
        self.assertEqual(handback.recorded_state(folder / "runs.jsonl", record), ("same", "a1b2c3"))
        self.assertEqual(handback.recorded_state(folder / "nothing.jsonl", record), ("new", None))

    def missing(self, folder, *extra, env=None):
        return run("record-missing", folder, "--group", "C", "--role", "planner", "--model", "Fable 5.2",
                   "--effort", "high", "--outcome", "limit stop, plan complete", *extra, env=env)

    def test_record_missing_planner(self):
        folder = self.make_run()
        result = self.missing(folder, "--verdict", "go", "--plan-path", "plans/C-plan.md", "--complete",
                              "--context-tokens", "150000", "--parked-choice", "Drop the column")
        self.assertEqual(result.returncode, 0, result.stderr)
        line = self.lines(folder)[0]
        self.assertEqual(line["written_by"], "orchestrator")
        self.assertFalse(line["partial"])
        self.assertEqual(line["verdict"], "go")
        self.assertEqual(line["parked_choices"], ["Drop the column"])
        self.assertRegex(line["ended_at"], TIME)
        self.missing(folder, "--verdict", "go", "--plan-path", "plans/C-plan.md")
        self.assertTrue(self.lines(folder)[1]["partial"])
        self.assertEqual(self.missing(folder).returncode, 2)

    def test_record_missing_complete_planner_needs_a_verdict(self):
        folder = self.make_run()
        result = self.missing(folder, "--plan-path", "plans/C-plan.md", "--complete")
        self.assertEqual(result.returncode, 2)
        self.assertIn("needs --verdict", result.stderr)
        self.assertFalse((folder / "runs.jsonl").exists())

    def test_record_that_is_not_an_object_is_a_bad_record(self):
        folder = self.make_run()
        bad = folder / "returns" / "A-builder.json"
        bad.parent.mkdir()
        bad.write_text("[1, 2]")
        result = run("record", folder, bad)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("not a JSON object", result.stderr)

    def test_heading_must_match_exactly(self):
        self.assertTrue(handback._has_heading(["## Decisions for David"], "Decisions for David"))
        self.assertTrue(handback._has_heading(["### decisions for david  "], "Decisions for David"))
        self.assertFalse(handback._has_heading(["## Not Decisions for David"], "Decisions for David"))

    def test_record_missing_is_safe_to_repeat_with_a_helper_id(self):
        folder = self.make_run()
        self.missing(folder, "--plan-path", "plans/C-plan.md", "--helper-id", "a1b2c3")
        again = self.missing(folder, "--plan-path", "plans/C-plan.md", "--helper-id", "a1b2c3")
        self.assertIn("already recorded", again.stdout)
        self.assertEqual(len(self.lines(folder)), 1)
        resumed = self.missing(folder, "--plan-path", "plans/C-plan.md", "--helper-id", "a1b2c3",
                               "--context-tokens", "90000")
        self.assertNotIn("already recorded", resumed.stdout)
        self.assertEqual(len(self.lines(folder)), 2)
        again = self.missing(folder, "--plan-path", "plans/C-plan.md", "--helper-id", "a1b2c3",
                             "--context-tokens", "90000")
        self.assertIn("already recorded", again.stdout)
        self.assertEqual(len(self.lines(folder)), 2)
        other = self.make_run()
        self.missing(other, "--plan-path", "plans/C-plan.md")
        self.missing(other, "--plan-path", "plans/C-plan.md")
        self.assertEqual(len(self.lines(other)), 2)

    def test_record_missing_builder_defaults(self):
        folder = self.make_run()
        result = run("record-missing", folder, "--group", "A", "--role", "builder", "--model", "Opus 5.5",
                     "--effort", "medium", "--outcome", "no record")
        self.assertEqual(result.returncode, 0, result.stderr)
        line = self.lines(folder)[0]
        self.assertIsNone(line["pr"])
        self.assertIsNone(line["head"])
        self.assertEqual(line["items_closed"], [])
        self.assertEqual(line["parked_choices"], [])
        self.assertEqual((line["tools_used"], line["tools_skipped"]), ([], []))

    def test_plan_ready(self):
        report = PLANS / "finished-validate-report.md"
        one = run("plan-ready", PLANS / "finished-plan.md", "--validate-report", report)
        self.assertEqual((one.returncode, one.stdout.strip()), (0, "ready: go without #104"))
        two = run("plan-ready", PLANS / "finished-second-opinion-plan.md")
        self.assertEqual((two.returncode, two.stdout.strip()), (0, "ready: go"))
        three = run("plan-ready", PLANS / "no-verdict-plan.md", "--validate-report", report)
        self.assertEqual(three.returncode, 1)
        self.assertIn("not ready: no verdict", three.stderr)
        four = run("plan-ready", PLANS / "no-second-opinion-plan.md")
        self.assertEqual(four.returncode, 1)
        self.assertIn("no second opinion", four.stderr)
        absent = PLANS / "no-such-report.md"
        five = run("plan-ready", PLANS / "no-second-opinion-plan.md", "--validate-report", absent)
        self.assertEqual(five.returncode, 1)
        self.assertIn(str(absent), five.stderr)
        six = run("plan-ready", PLANS / "no-second-opinion-plan.md", "--validate-report", report)
        self.assertEqual((six.returncode, six.stdout.strip()), (0, "ready: no-go"))
        worklist = (T / "WORKLIST.md").read_text()
        self.assertIn("Passes means the plan is complete, not that it is a go: a `no-go` verdict still sets "
                      "`plan-no-go`.", worklist)

    def test_plan_ready_needs_the_units_and_files_table(self):
        report = PLANS / "finished-validate-report.md"
        folder = self.make_run()
        text = (PLANS / "finished-plan.md").read_text()
        table_start = text.index("## Units and files")
        table_end = text.index("## Decisions for David")
        no_table = folder / "no-table.md"
        no_table.write_text(text[:table_start] + text[table_end:])
        one = run("plan-ready", no_table, "--validate-report", report)
        self.assertEqual(one.returncode, 1)
        self.assertIn('not ready: no section "Units and files"', one.stderr)
        empty_unit = folder / "empty-unit.md"
        empty_unit.write_text(text.replace("| U1 | #101 | `lib/billing.py`, `tests/test_billing.py` |",
                                           "| U1 | #101 | |\n| U2 | #102 | `lib/tax.py` |"))
        two = run("plan-ready", empty_unit, "--validate-report", report)
        self.assertEqual(two.returncode, 1)
        self.assertIn('the "Units and files" table names no file for U1', two.stderr)
        no_rows = folder / "no-rows.md"
        no_rows.write_text(text.replace("| U1 | #101 | `lib/billing.py`, `tests/test_billing.py` |\n", ""))
        three = run("plan-ready", no_rows, "--validate-report", report)
        self.assertIn('the "Units and files" table has no unit', three.stderr)
        sample = ROOT / "evals" / "orchestration" / "run-folders" / "myapp" / "2026-02-01-sample"
        four = run("plan-ready", sample / "plans" / "A-plan.md", "--validate-report",
                   sample / "reports" / "A-fit-validate-plan.md")
        self.assertEqual(four.returncode, 0, four.stderr)

    def test_verdict_first_lines(self):
        cases = [
            ("`go without U6 (#125)`. It is too large.", "go without U6 (#125)"),
            ("go without U6 (#125). It is too large.", "go without U6 (#125)"),
            ("Go without #548 and #549. Reason.", "go without #548 and #549"),
            ("`go without U5 (#122), U6 (#125)`. Too large.", "go without U5 (#122), U6 (#125)"),
            ("go without the export_column item. Reason.", "go without the export_column item"),
            ("**Verdict:** go. All units are small.", "go"),
            ("`no-go`. Too risky.", "no-go"),
            ("go because the units are small.", "go"),
            ("No-go because the data is missing.", "no-go"),
            ("go without #104: it is too large.", "go without #104"),
            ("go without #104 because it is too large.", "go without #104"),
            ("go, all units are small.", "go"),
            ("go becausewhy", None),
            ("Go/no-go: no-go. The data is missing.", None),
            ("go ahead only after the owner answers", None),
            ("The plan cannot go ahead yet.", None),
            ("(Set after validation.)", None),
        ]
        for line, wanted in cases:
            self.assertEqual(handback.plan_verdict_text("# Plan\n\n## Verdict\n\n%s\n" % line), wanted, line)
        self.assertIsNone(handback.plan_verdict_text("# Plan\n\nVerdict: go\n"))
        later = "# Plan\n\n## Verdict\n\ngo. Small.\n\n## Notes on the verdict\n\nThe owner asked why.\n"
        self.assertEqual(handback.plan_verdict_text(later), "go")
        self.assertIsNone(handback.plan_verdict_text("# Plan\n\n## Notes on the verdict\n\ngo.\n"))

    def test_not_a_run_folder(self):
        empty = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, str(empty), True)
        one = run("record", empty, RETURNS / "builder-valid-1.json")
        two = run("record-missing", empty, "--group", "A", "--role", "builder", "--model", "Opus 5.5",
                  "--effort", "medium", "--outcome", "x")
        for result in (one, two):
            self.assertEqual(result.returncode, 2)
            self.assertIn("not a run folder", result.stderr)
        self.assertEqual(list(empty.iterdir()), [])

    def test_commands_do_not_depend_on_the_working_directory(self):
        folder = self.make_run()
        elsewhere = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, str(elsewhere), True)
        result = run("record", folder, self.returns_file(folder), *GATE, cwd=elsewhere)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_unexpected_error_is_exit_2(self):
        folder = self.make_run()
        module = load_script("handback")

        def broken(*_args):
            raise RuntimeError("disk full")

        module.append_line = broken
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            code = module.main(["record", str(folder), str(self.returns_file(folder))] + list(GATE))
        self.assertEqual(code, 2)
        self.assertIn("unexpected failure", err.getvalue())

    def test_reads_do_not_write(self):
        before = {p: p.stat().st_mtime_ns for d in (RETURNS, PLANS) for p in d.iterdir()}
        run("check", RETURNS / "builder-valid-1.json")
        run("check", RETURNS / "builder-invalid-1.json")
        run("plan-ready", PLANS / "finished-plan.md", "--validate-report", PLANS / "finished-validate-report.md")
        after = {p: p.stat().st_mtime_ns for d in (RETURNS, PLANS) for p in d.iterdir()}
        self.assertEqual(before, after)


def section_text(text, heading):
    """Return the text under a heading line, up to the next heading of the same or a higher level."""
    lines = text.splitlines()
    level = len(heading) - len(heading.lstrip("#"))
    out, inside = [], False
    for line in lines:
        if line.strip() == heading:
            inside = True
            continue
        if inside and line.startswith("#"):
            this = len(line) - len(line.lstrip("#"))
            if this <= level:
                break
        if inside:
            out.append(line)
    return "\n".join(out)


def json_blocks(text):
    return re.findall(r"```json\n(.*?)\n```", text, re.DOTALL)


class HandbackDocsTest(unittest.TestCase):
    def test_docs_examples_are_valid(self):
        rules = section_text((T / "RULES.md").read_text(), "## Hand-back record (every helper)")
        files = section_text((P / "docs" / "FILES.md").read_text(), "## `runs.jsonl`")
        blocks = json_blocks(rules) + json_blocks(files)
        self.assertGreaterEqual(len(json_blocks(rules)), 2)
        self.assertEqual(len(json_blocks(files)), 1)
        for block in blocks:
            self.assertEqual(handback.check_record(json.loads(block))[1], [], block)

    def test_rule_text_is_present(self):
        sentence = "Make no change to `WORKLIST.md` for this helper before step 4, step 5 or step 6 is done."
        for name in ("ORCHESTRATOR.main-branch.md", "ORCHESTRATOR.integration-branch.md"):
            self.assertIn(sentence, (T / name).read_text(), name)
        self.assertIn("Do not write to `runs.jsonl`.", (T / "RULES.md").read_text())
        prepare = P / "skills" / "ba-orchestration-prepare" / "SKILL.md"
        self.assertIn("Leave every other angle-bracket word", prepare.read_text())

    def test_named_tools_exist(self):
        sources = list((P / "skills").rglob("*.md")) + [P / "docs" / "FILES.md"]
        for path in sources:
            text = path.read_text()
            for name in re.findall(r"tools/scripts/([A-Za-z0-9_]+)\.py", text):
                self.assertTrue((P / "scripts" / (name + ".py")).is_file(), "%s names %s" % (path, name))
            for name in re.findall(r"tools/schema/([A-Za-z0-9_.-]+)\.json", text):
                self.assertTrue((P / "schema" / (name + ".json")).is_file(), "%s names %s" % (path, name))
        run_skill = (P / "skills" / "ba-orchestration-run" / "SKILL.md").read_text()
        self.assertIn("${CLAUDE_PLUGIN_ROOT}/scripts", run_skill)
        self.assertIn("${CLAUDE_PLUGIN_ROOT}/schema", run_skill)


if __name__ == "__main__":
    unittest.main()
