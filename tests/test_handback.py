"""Check the hand-back script (plugins/ba-orchestration/scripts/handback.py) and its schemas."""

import argparse
import contextlib
import fcntl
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


def run(*args, cwd=None):
    return subprocess.run([sys.executable, str(SCRIPT)] + [str(a) for a in args],
                          capture_output=True, text=True, cwd=cwd)


def load(name):
    return json.loads((RETURNS / (name + ".json")).read_text())


def schema_keys(value):
    if isinstance(value, dict):
        for key, item in value.items():
            yield key
            if key not in ("properties", "examples", "enum", "const", "required", "dependentRequired"):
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


LATER = dict(ended_at="2026-01-15T16:00:00Z", fix_rounds=3, skills=[], tools_used=["cubic"])
SKIPS = [{"tool": "ce-code-review", "reason": handback.SUBAGENT_REASON},
         {"tool": "fit-review", "reason": handback.SUBAGENT_REASON},
         {"tool": "cubic-loop", "reason": handback.CUBIC_FIRST_RETURN_REASON}]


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
                      tools_used=["/compound-engineering:ce-code-review", "FIT-REVIEW", "cubic-loop"])
        self.assertEqual(handback.check_record(record)[1], [])

    def test_builder_skipped_lens_needs_a_reason(self):
        skipped = [{"tool": "ce-code-review", "reason": "subagent: the orchestrator runs it"},
                   {"tool": "fit-review", "reason": "  "}]
        record = dict(load("builder-valid-1"), skills=[], tools_used=["cubic-loop"], tools_skipped=skipped)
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
        self.assertEqual(run("record", folder, path).returncode, 0)
        decided = dict(record, tools_used=["cubic-loop"],
                       tools_skipped=[{"tool": "ce-code-review", "reason": "owner skip (DECISIONS.md)"},
                                      {"tool": "fit-review", "reason": "owner skip (DECISIONS.md)"}])
        self.assertEqual(handback.lenses_left_to_run(decided), [])

    def test_cubic_loop_is_never_left_for_the_orchestrator(self):
        skipped = [{"tool": "ce-code-review", "reason": "subagent: the orchestrator runs it"},
                   {"tool": "fit-review", "reason": "subagent: the orchestrator runs it"},
                   {"tool": "cubic-loop", "reason": "subagent: the orchestrator runs it"}]
        record = dict(load("builder-valid-1"), skills=[], tools_used=[], tools_skipped=skipped)
        self.assertEqual(handback.lenses_left_to_run(record), ["ce-code-review", "fit-review"])
        errors = handback.check_record(record)[1]
        self.assertEqual(len(errors), 1)
        self.assertTrue(errors[0].startswith('record.tools_skipped: "cubic-loop" runs in the builder\'s own worktree'))
        waived = dict(record, tools_skipped=skipped[:2] + [{"tool": "cubic-loop", "reason": "no cubic account"}])
        self.assertEqual(handback.check_record(waived)[1], [])

    def test_a_first_return_waits_for_cubic_loop(self):
        folder = self.make_run()
        skipped = [{"tool": "ce-code-review", "reason": "subagent: the orchestrator runs it"},
                   {"tool": "fit-review", "reason": "subagent: the orchestrator runs it"},
                   {"tool": "cubic-loop", "reason": handback.CUBIC_FIRST_RETURN_REASON}]
        path = self.returns_file(folder, skills=[], tools_used=[], tools_skipped=skipped)
        self.assertEqual(run("check", path).returncode, 0)
        first = run("record", folder, path)
        self.assertEqual(first.returncode, 1)
        self.assertIn("Run ce-code-review and fit-review yourself", first.stderr)
        self.assertNotIn("Run cubic-loop", first.stderr)
        path.write_text(json.dumps(dict(load("builder-valid-1"), skills=[], tools_used=["ce-code-review", "fit-review"],
                                        tools_skipped=skipped[2:])))
        pending = run("record", folder, path)
        self.assertEqual(pending.returncode, 1)
        self.assertIn("the builder has not run cubic-loop yet", pending.stderr)
        self.assertFalse((folder / "runs.jsonl").exists())

    def test_a_later_record_keeps_the_reviews_an_earlier_line_holds_as_used(self):
        folder = self.make_run()
        self.record_valid(folder)
        path = self.returns_file(folder, tools_skipped=SKIPS, **LATER)
        text = path.read_text()
        later = run("record", folder, path, "--helper-id", "a1b2c3")
        self.assertEqual(later.returncode, 0, later.stderr)
        self.assertEqual(len(self.lines(folder)), 2)
        line = self.lines(folder)[1]
        self.assertEqual(line["tools_skipped"], [])
        self.assertEqual(line["tools_used"], ["cubic", "ce-code-review", "fit-review", "cubic-loop"])
        self.assertIn("kept ce-code-review, fit-review, cubic-loop as used", later.stderr)
        self.assertIn('helper id "a1b2c3", head %s' % json.dumps(self.lines(folder)[0]["head"]), later.stderr)
        self.assertEqual(path.read_text(), text)
        path = self.returns_file(folder, partial=True, tools_skipped=SKIPS,
                                 **dict(LATER, ended_at="2026-01-15T17:00:00Z"))
        partial = run("record", folder, path, "--helper-id", "a1b2c3")
        self.assertEqual(partial.returncode, 0, partial.stderr)
        self.assertEqual(len(self.lines(folder)), 3)
        self.assertEqual(self.lines(folder)[2]["tools_skipped"], SKIPS)
        self.assertNotIn("kept", partial.stderr)

    def test_a_later_record_with_no_earlier_line_is_still_refused(self):
        empty, other = self.make_run(), self.make_run()
        first = run("record", other, self.returns_file(other, group="B"), "--helper-id", "a1b2c3")
        self.assertEqual(first.returncode, 0, first.stderr)
        for folder, count in ((empty, 0), (other, 1)):
            path = self.returns_file(folder, tools_skipped=SKIPS, **LATER)
            result = run("record", folder, path, "--helper-id", "a1b2c3")
            self.assertEqual(result.returncode, 1)
            self.assertIn("for the orchestrator", result.stderr)
            self.assertEqual(len(self.lines(folder)), count)

    def test_a_line_of_another_helper_does_not_keep_the_reviews(self):
        folder = self.make_run()
        self.record_valid(folder)
        path = self.returns_file(folder, tools_skipped=SKIPS, **LATER)
        other = run("record", folder, path, "--helper-id", "d4e5f6")
        self.assertEqual(other.returncode, 1)
        self.assertIn("for the orchestrator", other.stderr)
        self.assertEqual(len(self.lines(folder)), 1)
        no_id = run("record", folder, path)
        self.assertEqual(no_id.returncode, 0, no_id.stderr)
        self.assertEqual(self.lines(folder)[1]["tools_skipped"], [])

    def test_a_line_with_no_helper_id_keeps_the_reviews(self):
        folder = self.make_run()
        first = run("record", folder, self.returns_file(folder))
        self.assertEqual(first.returncode, 0, first.stderr)
        path = self.returns_file(folder, tools_skipped=SKIPS, **LATER)
        result = run("record", folder, path, "--helper-id", "a1b2c3")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("helper id null", result.stderr)

    def test_only_the_exact_first_return_reason_is_kept(self):
        for reasons in (["subagent: other words"], [handback.SUBAGENT_REASON, "not installed (DECISIONS.md)"]):
            with self.subTest(reasons=reasons):
                folder = self.make_run()
                self.record_valid(folder)
                skips = [{"tool": "ce-code-review", "reason": reason} for reason in reasons]
                path = self.returns_file(folder, tools_skipped=skips,
                                         **dict(LATER, tools_used=["fit-review", "cubic-loop"]))
                result = run("record", folder, path, "--helper-id", "a1b2c3")
                self.assertEqual(result.returncode, 1)
                self.assertEqual(len(self.lines(folder)), 1)

    def test_kept_reviews_have_one_entry_each_in_a_fixed_order(self):
        folder = self.make_run()
        self.record_valid(folder)
        path = self.returns_file(folder, tools_skipped=SKIPS[::-1] + SKIPS[:1], **LATER)
        result = run("record", folder, path, "--helper-id", "a1b2c3")
        self.assertEqual(result.returncode, 0, result.stderr)
        line = self.lines(folder)[1]
        self.assertEqual(line["tools_used"], ["cubic", "ce-code-review", "fit-review", "cubic-loop"])
        self.assertEqual(line["tools_skipped"], [])

    def test_the_rule_text_agrees_with_the_kept_reviews(self):
        templates = P / "skills" / "ba-orchestration-prepare" / "references" / "templates"
        for name in ("ORCHESTRATOR.main-branch.md", "ORCHESTRATOR.integration-branch.md"):
            text = (templates / name).read_text(encoding="utf-8")
            for words in ("the same helper id, or one of the two has none",
                          "A new builder of the group is not this case: `record` refuses its record.",
                          'Step 3 refuses the record while a "subagent:" skip is left that the exception above does not cover.',
                          "this holds only when `prs` of the line names each pull request of the group with its "
                          "current head. If it does not, leave the group at `pr-open #N` and go to step 2.",
                          'copy the brief to `briefs/<group>-verifier-2.md` and replace each "Pull request:" line there.'):
                self.assertIn(words, text, name)
            self.assertNotIn("replace all of these lines", text, name)
        rules = (templates / "RULES.md").read_text(encoding="utf-8")
        for words in ("write `fix_rounds` as 0, not null, when no fix round ran",
                      "an earlier line of your group from the same helper holds",
                      '...<head commit of the highest>" --jq .behind_by` prints 0 for each lower one',
                      '`(umask 077; gh api "repos/<repository>/compare/<base of the lowest>...<head commit of the highest>" '
                      '-H "Accept: application/vnd.github.diff" > '
                      '"${TMPDIR:-/tmp}/<project>-<run folder>-<group>-all.diff")`',
                      '`(umask 077; cat "<diff 1>" "<diff 2>" > "<that file>")`'):
            self.assertIn(words, rules)

    def test_a_group_is_merged_only_when_each_of_its_pull_requests_is(self):
        templates = P / "skills" / "ba-orchestration-prepare" / "references" / "templates"
        text = (templates / "ORCHESTRATOR.integration-branch.md").read_text(encoding="utf-8")
        self.assertIn("The group is `merged` only when every one of its pull requests prints `MERGED`.", text)
        self.assertIn("`gh pr edit <N> --base <integration branch>`", text)
        for name in ("ORCHESTRATOR.main-branch.md", "ORCHESTRATOR.integration-branch.md"):
            text = (templates / name).read_text(encoding="utf-8")
            self.assertIn("a group's pull request (each one, for a group with more than one) is merged", text)

    def test_a_waived_review_stays_skipped_on_a_later_record(self):
        folder = self.make_run()
        self.record_valid(folder)
        waived = [{"tool": "fit-review", "reason": "not installed (DECISIONS.md)"}]
        path = self.returns_file(folder, **dict(LATER, tools_used=["ce-code-review", "cubic-loop"],
                                                tools_skipped=waived))
        result = run("record", folder, path, "--helper-id", "a1b2c3")
        self.assertEqual(result.returncode, 0, result.stderr)
        line = self.lines(folder)[1]
        self.assertEqual(line["tools_skipped"], waived)
        self.assertNotIn("fit-review", line["tools_used"])
        self.assertNotIn("kept", result.stderr)

    def test_a_fix_round_record_with_the_old_ended_at_keeps_the_reviews(self):
        folder = self.make_run()
        first = run("record", folder, self.returns_file(folder, fix_rounds=0), "--helper-id", "a1b2c3")
        self.assertEqual(first.returncode, 0, first.stderr)
        path = self.returns_file(folder, fix_rounds=1, skills=[], tools_used=["cubic"], tools_skipped=SKIPS)
        result = run("record", folder, path, "--helper-id", "a1b2c3")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(self.lines(folder)), 2)
        line = self.lines(folder)[1]
        self.assertEqual(line["fix_rounds"], 1)
        self.assertEqual(line["tools_used"], ["cubic", "ce-code-review", "fit-review", "cubic-loop"])

    def test_a_review_named_only_in_skills_is_not_kept(self):
        folder = self.make_run()
        path = self.returns_file(folder, partial=True, ended_at="2026-01-15T09:00:00Z", tools_used=[],
                                 skills=["ce-code-review", "fit-review", "cubic-loop"], tools_skipped=SKIPS)
        first = run("record", folder, path, "--helper-id", "a1b2c3")
        self.assertEqual(first.returncode, 0, first.stderr)
        path = self.returns_file(folder, tools_skipped=SKIPS, **LATER)
        result = run("record", folder, path, "--helper-id", "a1b2c3")
        self.assertEqual(result.returncode, 1)
        self.assertIn("for the orchestrator", result.stderr)
        self.assertEqual(len(self.lines(folder)), 1)

    def test_an_older_recorded_line_is_still_already_recorded(self):
        folder = self.make_run()
        old = dict(load("builder-valid-1"), skills=[], tools_used=["ce-code-review", "fit-review"])
        (folder / "runs.jsonl").write_text(json.dumps(old) + "\n")
        path = self.returns_file(folder, skills=[], tools_used=["ce-code-review", "fit-review"])
        self.assertEqual(run("check", path).returncode, 1)
        result = run("record", folder, path)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(result.stdout.startswith("already recorded"))
        self.assertEqual(len(self.lines(folder)), 1)

    def test_the_gate_pair_is_both_or_neither(self):
        record = dict(load("builder-valid-1"), gate_model="Fable 5.2")
        self.assertIn("record.gate_effort: is required when gate_model is set", handback.check_record(record)[1])
        record = dict(load("builder-valid-1"), gate_effort="high")
        self.assertIn("record.gate_model: is required when gate_effort is set", handback.check_record(record)[1])
        both = dict(load("builder-valid-1"), gate_model="Fable 5.2", gate_effort="high")
        self.assertEqual(handback.check_record(both)[1], [])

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
        self.assertEqual(run("record", folder, path).returncode, 0)
        line = json.loads((folder / "runs.jsonl").read_text().splitlines()[0])
        self.assertEqual(list(line)[5:8], ["skills", "tools_used", "pr"])
        self.assertIn("fit-review", line["tools_used"])

    def test_record_reads_the_earlier_reviews_under_the_runs_lock(self):
        folder = self.make_run()
        path = self.returns_file(folder)
        depths = []
        real = handback.keep_lens_state

        def spy(record, runs_path, lenses):
            depths.append(getattr(handback._runs_lock_depth, "n", 0))
            return real(record, runs_path, lenses)

        handback.keep_lens_state = spy
        self.addCleanup(setattr, handback, "keep_lens_state", real)
        code, message = handback.cmd_record(argparse.Namespace(
            run_folder=str(folder), record=str(path), context_tokens=None, tool_uses=None,
            duration_ms=None, helper_id="h1", plan=None, gate_model=None, gate_effort=None))
        self.assertEqual(code, 0, message)
        self.assertEqual(depths, [1])

    def test_record_holds_the_runs_lock_across_the_duplicate_check(self):
        folder = self.make_run()
        path = self.returns_file(folder)
        seen = {}
        real = handback.recorded_state

        def spy(runs_path, record):
            lock_path = Path(runs_path).with_name(Path(runs_path).name + ".lock")
            fd = os.open(str(lock_path), os.O_CREAT | os.O_RDWR)
            try:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    seen["held"] = True
                else:
                    seen["held"] = False
                    fcntl.flock(fd, fcntl.LOCK_UN)
            finally:
                os.close(fd)
            return real(runs_path, record)

        handback.recorded_state = spy
        self.addCleanup(setattr, handback, "recorded_state", real)
        code, message = handback.cmd_record(argparse.Namespace(
            run_folder=str(folder), record=str(path), context_tokens=None, tool_uses=None,
            duration_ms=None, helper_id="h1", plan=None, gate_model=None, gate_effort=None))
        self.assertEqual(code, 0, message)
        self.assertTrue(seen["held"])
        self.assertTrue((folder / "runs.jsonl.lock").is_file())

    def test_record_drops_billed_fields_a_helper_wrote(self):
        folder = self.make_run()
        (folder / "returns").mkdir()
        path = folder / "returns" / "A-builder.json"
        record = dict(load("builder-valid-1"), billed_input=9, cache_read_tokens=8,
                      cache_write_tokens=7, output_tokens=6, turns=4)
        path.write_text(json.dumps(record))
        self.assertEqual(run("record", folder, path, "--helper-id", "h1").returncode, 0)
        line = json.loads((folder / "runs.jsonl").read_text().splitlines()[0])
        self.assertIsNone(line["turns"])
        for key in ("billed_input", "cache_read_tokens", "cache_write_tokens", "output_tokens"):
            self.assertNotIn(key, line)

    def test_record_drops_ran_models_a_helper_wrote(self):
        folder = self.make_run()
        path = self.returns_file(folder, ran_models=["claude-opus-5-6"])
        self.assertEqual(run("check", path).returncode, 0)
        self.assertEqual(run("record", folder, path, "--helper-id", "h1").returncode, 0)
        self.assertNotIn("ran_models", self.lines(folder)[0])

    def test_a_line_filled_from_the_transcript_is_still_the_same_record(self):
        folder = self.make_run()
        path = self.returns_file(folder)
        self.assertEqual(run("record", folder, path, "--helper-id", "h1").returncode, 0)
        line = dict(self.lines(folder)[0], turns=3, billed_input=9, cache_read_tokens=8, cache_write_tokens=7,
                    output_tokens=6, ran_models=["claude-opus-5-6"])
        (folder / "runs.jsonl").write_text(json.dumps(line) + "\n")
        again = run("record", folder, path, "--helper-id", "h1")
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertTrue(again.stdout.startswith("already recorded:"), again.stdout)
        self.assertEqual(self.lines(folder), [line])

    def test_true_is_not_an_integer(self):
        self.assertEqual(len(handback.check_value(True, {"type": ["integer", "null"]})), 1)
        record = dict(load("planner-valid-1"), schema_version=True)
        self.assertIn("record.schema_version: must be integer", handback.check_record(record)[1])

    def test_unknown_schema_keyword_stops(self):
        with self.assertRaises(handback.SchemaError):
            handback.check_value({}, {"oneOf": []})

    def test_schemas_use_only_supported_keywords(self):
        files = sorted((P / "schema").glob("*.schema.json"))
        self.assertEqual(len(files), 4)
        for path in files:
            for key in schema_keys(json.loads(path.read_text())):
                self.assertIn(key, handback.SUPPORTED, "%s: %s" % (path.name, key))

    def test_shared_fields_are_equal(self):
        roles = ROLES + ("orchestrator",)
        schemas = {role: handback.load_schema(role)["properties"] for role in roles}
        # A terminal session can run with an effort that it cannot read. A helper always has one from its brief.
        self.assertEqual(schemas["orchestrator"]["effort"]["enum"].pop(), "unknown")
        for one in roles:
            for other in roles:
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

    def test_verifier_record_can_list_each_pull_request(self):
        good = load("verifier-valid-1")
        first, second = {"pr": good["pr"], "head": good["head"]}, {"pr": 2, "head": "1b2c3d4"}
        for prs in ([first, second], [first]):
            self.assertEqual(handback.check_record(dict(good, prs=prs))[1], [])
        for prs, wanted in (
                ([], "record.prs: must name each pull request that was checked, or be left out"),
                ([second, first], "record.prs[0]: must repeat record.pr and record.head"),
                ([first, second, dict(second, head="2c3d4e5")],
                 "record.prs[2].pr: pull request #2 is named twice"),
                ([first, {"pr": 2, "head": "XYZ"}], 'record.prs[1].head: must look like "0a1b2c3"')):
            self.assertIn(wanted, handback.check_record(dict(good, prs=prs))[1])
        for prs, start in (([first, {"pr": 2}], "record.prs[1].head:"),
                           ([first, {"pr": 0, "head": "1b2c3d4"}], "record.prs[1].pr:"),
                           ([first, dict(second, title="x")], "record.prs[1].title:")):
            errors = handback.check_record(dict(good, prs=prs))[1]
            self.assertTrue(any(e.startswith(start) for e in errors), errors)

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

    def plan_copy(self, state, noted=False, evidence=None):
        copy = {"path": "docs/plans/R-A-plan.md", "state": state, "noted": noted, "evidence": evidence}
        return dict(load("verifier-valid-1"), plan_copy=copy)

    def test_verified_refused_for_a_plan_copy_with_no_reason(self):
        for state, phrase in (("missing", "is missing from the diff"), ("differs", "differs from the plan")):
            with self.subTest(state=state):
                self.assert_needs_fix_cause(self.plan_copy(state),
                                            "the plan copy docs/plans/R-A-plan.md %s, with no reason" % phrase)

    def test_a_noted_plan_copy_is_no_cause(self):
        record = self.plan_copy("differs", True, "the hook wrapped the lines")
        self.assertEqual(handback.check_record(record)[1], [])

    def test_a_noted_plan_copy_needs_the_reason(self):
        for evidence in (None, " "):
            self.assertIn("record.plan_copy.evidence: must quote the reason from the report when noted is true",
                          handback.check_record(self.plan_copy("differs", True, evidence))[1])

    def test_a_plan_copy_that_is_the_same_or_not_compared_is_no_cause(self):
        for state in ("same", "not compared"):
            self.assertEqual(handback.check_record(self.plan_copy(state))[1], [], state)

    def test_a_plan_copy_state_outside_the_list_is_refused(self):
        errors = handback.check_record(self.plan_copy("unknown"))[1]
        self.assertTrue(any(e.startswith("record.plan_copy.state:") for e in errors), errors)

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
        result = run(*(base + ["--tool-used", "ce-code-review", "--tool-used", "fit-review",
                               "--tool-used", "cubic-loop", "--gate-model", "Fable 5.2", "--gate-effort", "high"]))
        self.assertEqual(result.returncode, 0, result.stderr)
        line = self.lines(folder)[0]
        self.assertEqual(line["tools_used"], ["ce-code-review", "fit-review", "cubic-loop"])
        self.assertEqual((line["gate_model"], line["gate_effort"]), ("Fable 5.2", "high"))
        half = run(*(base + ["--tool-used", "ce-code-review", "--tool-used", "fit-review",
                             "--tool-used", "cubic-loop", "--gate-model", "Fable 5.2"]))
        self.assertEqual(half.returncode, 2)
        self.assertIn("pass both --gate-model and --gate-effort", half.stderr)
        waived_folder = self.make_run()
        waived_base = ["record-missing", waived_folder, "--group", "A", "--role", "builder",
                       "--model", "Opus 5.5", "--effort", "medium", "--outcome", "no record",
                       "--pr", "12", "--complete"]
        waived = run(*(waived_base + ["--tool-used", "ce-code-review", "--tool-used", "cubic-loop",
                                      "--tool-skipped", "fit-review=owner skip (DECISIONS.md)",
                                      "--gate-model", "Fable 5.2", "--gate-effort", "high"]))
        self.assertEqual(waived.returncode, 0, waived.stderr)
        waived_line = self.lines(waived_folder)[0]
        self.assertEqual(waived_line["tools_used"], ["ce-code-review", "cubic-loop"])
        self.assertEqual(waived_line["tools_skipped"],
                         [{"tool": "fit-review", "reason": "owner skip (DECISIONS.md)"}])
        refused_skip = run(*(waived_base + ["--tool-used", "ce-code-review", "--tool-used", "cubic-loop",
                                            "--tool-skipped", "fit-review=subagent: the orchestrator runs it",
                                            "--gate-model", "Fable 5.2", "--gate-effort", "high"]))
        self.assertEqual(refused_skip.returncode, 2)
        self.assertIn("subagent reason", refused_skip.stderr)
        cubic_first = run(*(waived_base + ["--tool-used", "ce-code-review", "--tool-used", "fit-review",
                                           "--tool-skipped", "cubic-loop=builder: runs after the orchestrator's findings"]))
        self.assertEqual(cubic_first.returncode, 2)
        self.assertIn("cubic-loop before the findings", cubic_first.stderr)
        both = run(*(waived_base + ["--tool-used", "ce-code-review", "--tool-used", "cubic-loop",
                                    "--tool-used", "fit-review", "--tool-skipped", "fit-review=owner skip"]))
        self.assertEqual(both.returncode, 2)
        self.assertIn("not both", both.stderr)
        verifier = run("record-missing", waived_folder, "--group", "A", "--role", "verifier", "--model", "Opus 5.5",
                       "--effort", "medium", "--outcome", "no record", "--pr", "12",
                       "--tool-skipped", "fit-review=owner skip")
        self.assertEqual(verifier.returncode, 2)
        self.assertIn("for a builder line only", verifier.stderr)
        self.assertEqual(len(self.lines(waived_folder)), 1)

    def test_a_helper_cannot_set_the_gate_model(self):
        folder = self.make_run()
        (folder / "returns").mkdir()
        path = folder / "returns" / "A-builder.json"
        path.write_text(json.dumps(dict(load("builder-valid-1"), gate_model="Haiku", gate_effort="low")))
        result = run("record", folder, path)
        self.assertEqual(result.returncode, 0, result.stderr)
        line = self.lines(folder)[0]
        self.assertNotIn("gate_model", line)
        self.assertNotIn("gate_effort", line)

    def test_record_a_verifier_hand_back(self):
        folder = self.make_run()
        result = run("record", folder, self.returns_file(folder, "verifier-valid-1"), "--context-tokens", "41000")
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = self.lines(folder)
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["result"], "verified")
        order = list(handback.load_schema("verifier")["properties"])
        self.assertEqual(list(lines[0]), [k for k in order if k in lines[0]])

    def test_record_a_verifier_hand_back_with_two_pull_requests(self):
        folder = self.make_run()
        prs = [{"pr": 1, "head": "0a1b2c3"}, {"pr": 2, "head": "1b2c3d4"}]
        result = run("record", folder, self.returns_file(folder, "verifier-valid-1", prs=prs))
        self.assertEqual(result.returncode, 0, result.stderr)
        line = self.lines(folder)[0]
        self.assertEqual(line["prs"], prs)
        order = list(handback.load_schema("verifier")["properties"])
        self.assertEqual(list(line), [k for k in order if k in line])
        self.assertEqual(list(line).index("prs"), list(line).index("head") + 1)

    def run_with_lenses(self, lenses):
        folder = self.make_run()
        (folder / "run-config.yml").write_text("review_lenses: %s\n" % lenses)
        return folder

    def test_a_run_with_its_own_lens_needs_only_that_lens(self):
        folder = self.run_with_lenses("gr-verify")
        path = self.returns_file(folder, skills=[], tools_used=["gr-verify"])
        checked = run("check", path)
        self.assertEqual(checked.returncode, 0, checked.stderr)
        recorded = run("record", folder, path)
        self.assertEqual(recorded.returncode, 0, recorded.stderr)
        self.assertEqual(self.lines(folder)[0]["tools_used"], ["gr-verify"])

    def test_a_run_with_its_own_lens_refuses_a_record_without_it(self):
        folder = self.run_with_lenses("gr-verify")
        for used in ([], ["ce-code-review", "fit-review", "cubic-loop"]):
            result = run("check", self.returns_file(folder, skills=[], tools_used=used))
            self.assertEqual(result.returncode, 1, used)
            self.assertIn('must name "gr-verify"', result.stderr)
            self.assertIn("subagent: the orchestrator runs it", result.stderr)
            self.assertNotIn("cubic-loop", result.stderr)

    def test_a_run_with_its_own_lens_leaves_it_for_the_orchestrator(self):
        folder = self.run_with_lenses("gr-verify")
        path = self.returns_file(folder, skills=[], tools_used=[],
                                 tools_skipped=[{"tool": "gr-verify", "reason": handback.SUBAGENT_REASON}])
        self.assertEqual(run("check", path).returncode, 0)
        result = run("record", folder, path)
        self.assertEqual(result.returncode, 1)
        self.assertIn("the builder left gr-verify for the orchestrator", result.stderr)
        self.assertIn("makes its builder call", result.stderr)
        self.assertNotIn("cubic-loop", result.stderr)
        self.assertFalse((folder / "runs.jsonl").exists())

    def test_a_later_record_keeps_a_lens_of_the_run_as_used(self):
        folder = self.run_with_lenses("gr-verify")
        first = run("record", folder, self.returns_file(folder, skills=[], tools_used=["gr-verify"]),
                    "--helper-id", "a1b2c3")
        self.assertEqual(first.returncode, 0, first.stderr)
        path = self.returns_file(folder, tools_skipped=[{"tool": "gr-verify", "reason": handback.SUBAGENT_REASON}],
                                 **LATER)
        later = run("record", folder, path, "--helper-id", "a1b2c3")
        self.assertEqual(later.returncode, 0, later.stderr)
        self.assertIn("kept gr-verify as used", later.stderr)
        self.assertEqual(len(self.lines(folder)), 2)
        self.assertIn("gr-verify", self.lines(folder)[1]["tools_used"])
        self.assertEqual(self.lines(folder)[1]["tools_skipped"], [])

    def test_a_run_with_no_cubic_loop_does_not_wait_for_it(self):
        folder = self.run_with_lenses("gr-verify")
        path = self.returns_file(folder, skills=[], tools_used=["gr-verify"], tools_skipped=[
            {"tool": "cubic-loop", "reason": handback.CUBIC_FIRST_RETURN_REASON}])
        result = run("record", folder, path)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_a_run_folder_with_no_run_config_uses_the_default_lenses(self):
        folder = self.make_run()
        self.assertFalse((folder / "run-config.yml").exists())
        refused = run("check", self.returns_file(folder, skills=[], tools_used=["gr-verify"]))
        self.assertEqual(refused.returncode, 1)
        for lens in ("ce-code-review", "fit-review", "cubic-loop"):
            self.assertIn('must name "%s"' % lens, refused.stderr)
        self.assertEqual(run("check", self.returns_file(folder)).returncode, 0)

    def test_a_record_outside_a_run_folder_uses_the_default_lenses(self):
        folder = self.run_with_lenses("gr-verify")
        record = json.dumps(dict(load("builder-valid-1"), skills=[], tools_used=["gr-verify"]))
        other = folder / "drafts"
        other.mkdir()
        no_run = self.make_run()
        (no_run / "WORKLIST.md").unlink()
        (no_run / "run-config.yml").write_text("review_lenses: gr-verify\n")
        (no_run / "returns").mkdir()
        for place in (other, no_run / "returns"):
            path = place / "A-builder.json"
            path.write_text(record)
            result = run("check", path)
            self.assertEqual(result.returncode, 1, place)
            self.assertIn('must name "cubic-loop"', result.stderr)

    def test_a_bad_run_config_is_a_tool_fault(self):
        folder = self.run_with_lenses("[gr-verify]")
        path = self.returns_file(folder)
        for args in (("check", path), ("record", folder, path)):
            result = run(*args)
            self.assertEqual(result.returncode, 2, args[0])
            self.assertIn("run-config.yml", result.stderr)
        self.assertFalse((folder / "runs.jsonl").exists())

    def test_record_missing_asks_for_the_lenses_of_the_run(self):
        folder = self.run_with_lenses("gr-verify")
        base = ["record-missing", folder, "--group", "A", "--role", "builder", "--model", "Opus 5.5",
                "--effort", "medium", "--outcome", "no record", "--pr", "12", "--complete"]
        refused = run(*base)
        self.assertEqual(refused.returncode, 1)
        self.assertIn("(gr-verify on the builder's pushed head)", refused.stderr)
        for lens in ("ce-code-review", "fit-review", "cubic-loop"):
            self.assertNotIn(lens, refused.stderr)
        passed = run(*(base + ["--tool-used", "gr-verify"]))
        self.assertEqual(passed.returncode, 0, passed.stderr)

    def test_the_default_record_missing_hint(self):
        self.assertEqual(handback.lenses_hint(("ce-code-review", "fit-review", "cubic-loop")),
                         "ce-code-review and fit-review on the builder's pushed head, "
                         "cubic-loop in its worktree after the findings")

    def test_cubic_loop_stays_the_builders_lens_next_to_an_own_lens(self):
        folder = self.run_with_lenses("cubic-loop, gr-verify")
        left = {"tool": "gr-verify", "reason": handback.SUBAGENT_REASON}
        path = self.returns_file(folder, skills=[], tools_used=[], tools_skipped=[left])
        self.assertIn(handback.CUBIC_FIRST_RETURN_REASON, run("check", path).stderr)
        path = self.returns_file(folder, skills=[], tools_used=[],
                                 tools_skipped=[left, {"tool": "cubic-loop", "reason": handback.SUBAGENT_REASON}])
        self.assertIn("runs in the builder's own worktree", run("check", path).stderr)
        pending = {"tool": "cubic-loop", "reason": handback.CUBIC_FIRST_RETURN_REASON}
        path = self.returns_file(folder, skills=[], tools_used=[], tools_skipped=[left, pending])
        self.assertEqual(run("check", path).returncode, 0)
        first = run("record", folder, path)
        self.assertEqual(first.returncode, 1)
        self.assertIn("runs cubic-loop in its own worktree", first.stderr)
        second = run("record", folder, self.returns_file(folder, skills=[], tools_used=["gr-verify"],
                                                         tools_skipped=[pending]))
        self.assertEqual(second.returncode, 1)
        self.assertIn("the builder has not run cubic-loop yet", second.stderr)

    def test_a_run_with_cubic_loop_alone_leaves_nothing_for_the_orchestrator(self):
        folder = self.run_with_lenses("cubic-loop")
        path = self.returns_file(folder, skills=[], tools_used=[], tools_skipped=[
            {"tool": "cubic-loop", "reason": handback.CUBIC_FIRST_RETURN_REASON}])
        self.assertEqual(run("check", path).returncode, 0)
        result = run("record", folder, path)
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("for the orchestrator (reason", result.stderr)
        self.assertIn("the builder has not run cubic-loop yet", result.stderr)
        missing = run("record-missing", folder, "--group", "A", "--role", "builder", "--model", "Opus 5.5",
                      "--effort", "medium", "--outcome", "no record", "--pr", "12", "--complete")
        self.assertEqual(missing.returncode, 1)
        self.assertIn("(cubic-loop in its worktree)", missing.stderr)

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
        return self.record_numbers(folder, 262000, 140, 5400000, helper_id)

    def test_record_appends_one_line_in_schema_order(self):
        folder = self.make_run()
        result = self.record_valid(folder)
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = self.lines(folder)
        self.assertEqual(len(lines), 1)
        self.assertEqual(lines[0]["context_tokens"], 262000)
        self.assertIsNone(lines[0]["turns"])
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
        self.assertEqual(len(self.lines(folder)), 1)

    def record_numbers(self, folder, tokens, uses, ms, helper_id="a1b2c3"):
        args = ["record", folder, self.returns_file(folder), "--context-tokens", tokens,
                "--tool-uses", uses, "--duration-ms", ms]
        if helper_id:
            args += ["--helper-id", helper_id]
        return run(*args)

    def test_a_second_hand_back_with_the_old_ended_at_and_other_numbers_is_refused(self):
        folder = self.make_run()
        first = self.record_numbers(folder, 100000, 40, 600000)
        self.assertEqual(first.returncode, 0, first.stderr)
        second = self.record_numbers(folder, 180000, 95, 1500000)
        self.assertEqual(second.returncode, 1, second.stdout)
        self.assertEqual(len(self.lines(folder)), 1)
        for words in ("ended_at (2026-01-15T14:05:00Z)", "cost numbers", "continue", "record-missing", "same record:"):
            self.assertIn(words, second.stderr)
        again = self.record_numbers(folder, 100000, 40, 600000)
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertTrue(again.stdout.startswith("already recorded"), again.stdout)
        self.assertIn("record-missing", again.stdout)
        self.assertEqual(len(self.lines(folder)), 1)

    def test_one_other_number_is_enough_and_no_number_is_the_same(self):
        folder = self.make_run()
        self.record_numbers(folder, 100000, 40, 600000)
        one = self.record_numbers(folder, 100000, 40, 600001)
        self.assertEqual(one.returncode, 1, one.stdout)
        none = run("record", folder, self.returns_file(folder))
        self.assertEqual(none.returncode, 0, none.stderr)
        self.assertTrue(none.stdout.startswith("already recorded"), none.stdout)
        self.assertIn("write the line with record-missing", none.stdout)
        self.assertEqual(len(self.lines(folder)), 1)

    def test_a_line_with_no_numbers_is_the_same_for_a_call_with_numbers(self):
        folder = self.make_run()
        first = run("record", folder, self.returns_file(folder), "--helper-id", "a1b2c3")
        self.assertEqual(first.returncode, 0, first.stderr)
        second = self.record_numbers(folder, 180000, 95, 1500000)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertTrue(second.stdout.startswith("already recorded"), second.stdout)
        self.assertEqual(len(self.lines(folder)), 1)

    def test_record_missing_writes_the_refused_hand_back_one_time(self):
        folder = self.make_run()
        self.record_numbers(folder, 100000, 40, 600000)
        self.assertEqual(self.record_numbers(folder, 180000, 95, 1500000).returncode, 1)
        args = ["record-missing", folder, "--group", "A", "--role", "builder", "--model", "Opus 5.5",
                "--effort", "medium", "--outcome", "second hand-back with the old ended_at",
                "--context-tokens", 180000, "--tool-uses", 95, "--duration-ms", 1500000, "--helper-id", "a1b2c3"]
        self.assertEqual(run(*args).returncode, 0)
        again = run(*args)
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertIn("already recorded", again.stdout)
        refused = self.record_numbers(folder, 180000, 95, 1500000)
        self.assertEqual(refused.returncode, 1, refused.stdout)
        self.assertIn("with these numbers, this hand-back is recorded: continue", refused.stderr)
        self.assertEqual([line["context_tokens"] for line in self.lines(folder)], [100000, 180000])

    def test_record_missing_with_no_numbers_and_the_same_helper_id_writes_no_line(self):
        folder = self.make_run()
        run("record", folder, self.returns_file(folder), "--helper-id", "a1b2c3")
        args = ["record-missing", folder, "--group", "A", "--role", "builder", "--model", "Opus 5.5",
                "--effort", "medium", "--outcome", "second hand-back with the old ended_at"]
        guarded = run(*args, "--helper-id", "a1b2c3")
        self.assertEqual(guarded.returncode, 0, guarded.stderr)
        self.assertIn("already recorded", guarded.stdout)
        self.assertEqual(len(self.lines(folder)), 1)
        self.assertEqual(run(*args).returncode, 0)
        self.assertEqual(len(self.lines(folder)), 2)

    def test_record_missing_with_the_numbers_of_an_older_line_says_that_it_wrote_nothing(self):
        folder = self.make_run()
        self.record_numbers(folder, 100000, 40, 600000)
        args = ["record-missing", folder, "--group", "A", "--role", "builder", "--model", "Opus 5.5",
                "--effort", "medium", "--outcome", "second hand-back with the same numbers",
                "--context-tokens", 100000, "--tool-uses", 40, "--duration-ms", 600000]
        guarded = run(*args, "--helper-id", "a1b2c3")
        self.assertEqual(guarded.returncode, 0, guarded.stderr)
        for words in ("already recorded", "No line was written", "one time without --helper-id"):
            self.assertIn(words, guarded.stdout)
        self.assertEqual(len(self.lines(folder)), 1)
        self.assertEqual(run(*args).returncode, 0)
        self.assertEqual(len(self.lines(folder)), 2)

    def test_a_record_that_fails_the_check_with_other_numbers_gets_the_errors(self):
        folder = self.make_run()
        self.record_numbers(folder, 100000, 40, 600000)
        path = self.returns_file(folder, outcome=None)
        numbers = ["--context-tokens", "100000", "--tool-uses", "40", "--helper-id", "a1b2c3"]
        same = run("record", folder, path, *numbers, "--duration-ms", "600000")
        self.assertEqual(same.returncode, 0, same.stderr)
        self.assertTrue(same.stdout.startswith("already recorded"), same.stdout)
        other = run("record", folder, path, *numbers, "--duration-ms", "600001")
        self.assertEqual(other.returncode, 1, other.stdout)
        self.assertIn("outcome", other.stderr)
        self.assertIn("record-missing", other.stderr)
        self.assertEqual(len(self.lines(folder)), 1)

    def test_recorded_state_other_numbers(self):
        folder = self.make_run()
        runs = folder / "runs.jsonl"
        line = dict(load("builder-valid-1"), helper_id="a1b2c3", context_tokens=100000, tool_uses=40,
                    duration_ms=600000)
        runs.write_text(json.dumps(line) + "\n")
        self.assertEqual(handback.recorded_state(runs, dict(line, context_tokens=180000)),
                         ("other-numbers", "a1b2c3"))
        self.assertEqual(handback.recorded_state(runs, dict(line, tool_uses=None)), ("same", "a1b2c3"))
        self.assertEqual(handback.recorded_state(runs, dict(line, helper_id="z9y8x7", context_tokens=180000)),
                         ("earlier-helper", "a1b2c3"))
        later = dict(line, context_tokens=180000)
        runs.write_text(json.dumps(line) + "\n" + json.dumps(later) + "\n")
        self.assertEqual(handback.recorded_state(runs, later), ("same", "a1b2c3"))

    def test_the_rule_text_names_a_kept_ended_at_with_other_numbers(self):
        rules = (T / "RULES.md").read_text(encoding="utf-8")
        self.assertIn("says the same as that line counts as recorded before. If it comes with other cost numbers "
                      "than that line, `record` refuses it", rules)
        for name in ("ORCHESTRATOR.main-branch.md", "ORCHESTRATOR.integration-branch.md"):
            text = (T / name).read_text(encoding="utf-8")
            self.assertIn("If `record` says that the cost numbers of the call differ from a line with this "
                          "`ended_at`, look at `runs.jsonl` first.", text, name)
            self.assertIn('If `record-missing` answers "already recorded", it wrote no line', text, name)
            self.assertIn('start `--outcome` with "%s"' % handback.SAME_RECORD, text, name)
            verify = text[text.index("## Verify step"):]
            self.assertIn('Leave out a line whose outcome starts with "%s" too' % handback.SAME_RECORD, verify, name)
            self.assertIn("If `runs.jsonl` holds a line for this hand-back (compare its `outcome`), continue. "
                          "If not, then run it one time without the helper id", text, name)
        files = (P / "docs" / "FILES.md").read_text(encoding="utf-8")
        self.assertIn("A second exception is a record whose content differs from the line", files)
        self.assertIn("A third exception is a record with the same content", files)

    def test_a_fix_round_record_with_the_old_ended_at_adds_a_line(self):
        folder = self.make_run()
        first = run("record", folder, self.returns_file(folder, fix_rounds=0), "--helper-id", "a1b2c3")
        self.assertEqual(first.returncode, 0, first.stderr)
        path = self.returns_file(folder, fix_rounds=1, head="9f8e7d6")
        second = run("record", folder, path, "--helper-id", "a1b2c3")
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertFalse(second.stdout.startswith("already recorded"), second.stdout)
        lines = self.lines(folder)
        self.assertEqual([(line["fix_rounds"], line["head"]) for line in lines], [(0, "0a1b2c3"), (1, "9f8e7d6")])
        again = run("record", folder, path, "--helper-id", "a1b2c3")
        self.assertEqual(again.returncode, 0, again.stderr)
        self.assertTrue(again.stdout.startswith("already recorded"), again.stdout)
        self.assertEqual(self.lines(folder), lines)

    def test_a_record_with_the_old_ended_at_and_other_content_adds_a_full_line(self):
        for numbers in ([], ["--context-tokens", 180000, "--tool-uses", 95, "--duration-ms", 1500000]):
            for helper in (["--helper-id", "a1b2c3"], []):
                folder = self.make_run()
                first = run("record", folder, self.returns_file(folder), *helper)
                self.assertEqual(first.returncode, 0, first.stderr)
                path = self.returns_file(folder, review_findings=9, head="9f8e7d6")
                second = run("record", folder, path, *numbers, *helper)
                self.assertEqual(second.returncode, 0, second.stderr)
                self.assertFalse(second.stdout.startswith("already recorded"), second.stdout)
                lines = self.lines(folder)
                self.assertEqual([line["head"] for line in lines], ["0a1b2c3", "9f8e7d6"])
                self.assertEqual((lines[1]["review_findings"], lines[1]["written_by"]), (9, "helper"))
                again = run("record", folder, path, *numbers, *helper)
                self.assertTrue(again.stdout.startswith("already recorded"), again.stdout)
                self.assertEqual(self.lines(folder), lines)

    def test_a_verifier_that_hands_back_again_with_other_numbers_keeps_its_result(self):
        folder = self.make_run()
        first = self.returns_file(folder, "verifier-valid-1", unchecked_claims=["one"])
        run("record", folder, first, "--helper-id", "v1", "--context-tokens", 1000)
        path = self.returns_file(folder, "verifier-valid-1", unchecked_claims=["two"])
        second = run("record", folder, path, "--helper-id", "v1", "--context-tokens", 2000)
        self.assertEqual(second.returncode, 0, second.stderr)
        lines = self.lines(folder)
        self.assertEqual([line["unchecked_claims"] for line in lines], [["one"], ["two"]])
        self.assertEqual(lines[1]["result"], load("verifier-valid-1")["result"])

    def test_what_the_orchestrator_changes_is_not_other_content(self):
        folder = self.make_run()
        run("record", folder, self.returns_file(folder, pr=None), "--helper-id", "a1b2c3", "--gate-model", "Opus 5.5",
            "--gate-effort", "high")
        line = dict(self.lines(folder)[0], billed_input=5, turns=3)
        (folder / "runs.jsonl").write_text(json.dumps(line) + "\n")
        path = self.returns_file(folder, pr=12, tools_used=["ce-code-review", "fit-review", "cubic-loop"])
        again = run("record", folder, path, "--helper-id", "a1b2c3")
        self.assertTrue(again.stdout.startswith("already recorded"), again.stdout + again.stderr)
        self.assertEqual(len(self.lines(folder)), 1)

    def test_a_file_edited_after_its_recording_with_the_same_numbers_adds_no_line(self):
        folder = self.make_run()
        self.record_valid(folder)
        numbers = ["--context-tokens", 262000, "--tool-uses", 140, "--duration-ms", 5400000, "--helper-id", "a1b2c3"]
        again = run("record", folder, self.returns_file(folder, outcome="edited"), *numbers)
        self.assertTrue(again.stdout.startswith("already recorded"), again.stdout + again.stderr)
        self.assertEqual(len(self.lines(folder)), 1)

    def test_a_second_record_that_fails_the_check_is_not_called_recorded(self):
        folder = self.make_run()
        run("record", folder, self.returns_file(folder), "--helper-id", "a1b2c3")
        bad = run("record", folder, self.returns_file(folder, outcome=None), "--helper-id", "a1b2c3")
        self.assertEqual(bad.returncode, 1, bad.stdout)
        self.assertIn("Write the line with record-missing.", bad.stderr)

    def test_recorded_state_reads_other_fix_rounds_as_other_content(self):
        runs = self.make_run() / "runs.jsonl"
        key = {"group": "A", "role": "builder", "ended_at": "2026-01-15T12:00:00Z"}
        for old, new, wanted in ((None, 1, "new"), (0, None, "new"), (1, 0, "new"), (0, 1, "new"), (1, 1, "same")):
            runs.write_text(json.dumps(dict(key, fix_rounds=old)) + "\n")
            self.assertEqual(handback.recorded_state(runs, dict(key, fix_rounds=new))[0], wanted, (old, new))
        runs.write_text(json.dumps(dict(key, fix_rounds=0, helper_id="a1b2c3")) + "\n")
        for new, wanted in ((1, "new"), (0, "earlier-helper")):
            record = dict(key, fix_rounds=new, helper_id="zz9")
            self.assertEqual(handback.recorded_state(runs, record)[0], wanted, new)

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
        guess = self.returns_file(folder, context_tokens=5)
        result = run("record", folder, guess)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIsNone(self.lines(folder)[0]["context_tokens"])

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
        result = run("record", folder, wrong, "--helper-id", "a1b2c3")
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

    def missing(self, folder, *extra):
        return run("record-missing", folder, "--group", "C", "--role", "planner", "--model", "Fable 5.2",
                   "--effort", "high", "--outcome", "limit stop, plan complete", *extra)

    def test_an_orchestrator_line_is_no_hand_back_and_stops_none(self):
        folder = self.make_run()
        session = {"schema_version": 1, "role": "orchestrator", "helper_id": "s1", "pr": None, "turns": 3}
        self.assertEqual(handback.check_record(session)[1],
                         ['record.role: must be "planner", "builder" or "verifier"'])
        (folder / "runs.jsonl").write_text(json.dumps(session) + "\n")
        recorded = run("record", folder, self.returns_file(folder))
        self.assertEqual(recorded.returncode, 0, recorded.stderr)
        missing = self.missing(folder, "--plan-path", "plans/C-plan.md")
        self.assertEqual(missing.returncode, 0, missing.stderr)
        self.assertEqual([line["role"] for line in self.lines(folder)], ["orchestrator", "builder", "planner"])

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

    def test_a_parked_choice_blocks_unless_the_record_repeats_it(self):
        record = load("planner-valid-2")
        choice = record["parked_choices"][0]
        self.assertEqual(handback.check_record(record), ("planner", []))
        for texts in ([], [choice]):
            self.assertEqual(handback.check_record(dict(record, parked_not_blocking=texts)), ("planner", []))
        wrong = "record.parked_not_blocking[%d]: must repeat an entry of record.parked_choices, word for word"
        for texts, index in (([choice + "."], 0), ([choice, "Another one"], 1)):
            self.assertEqual(handback.check_record(dict(record, parked_not_blocking=texts))[1], [wrong % index])
        self.assertEqual(handback.check_record(dict(record, parked_choices=[], parked_not_blocking=[choice]))[1],
                         [wrong % 0])
        double = "record.%s[1]: name each parked choice once"
        self.assertEqual(handback.check_record(dict(record, parked_choices=[choice, choice]))[1],
                         [double % "parked_choices"])
        self.assertEqual(handback.check_record(dict(record, parked_not_blocking=[choice, choice]))[1],
                         [double % "parked_not_blocking"])
        self.assertTrue(handback.check_record(dict(record, parked_not_blocking=choice))[1])
        self.assertTrue(handback.check_record(dict(load("builder-valid-1"), parked_not_blocking=[]))[1])

    def test_record_missing_takes_a_choice_that_does_not_block(self):
        folder = self.make_run()
        flags = ("--verdict", "go", "--plan-path", "plans/C-plan.md", "--complete")
        result = self.missing(folder, *flags, "--parked-choice", "Drop the column",
                              "--parked-not-blocking", "Delete the old files")
        self.assertEqual(result.returncode, 0, result.stderr)
        line = self.lines(folder)[0]
        self.assertEqual(line["parked_choices"], ["Drop the column", "Delete the old files"])
        self.assertEqual(line["parked_not_blocking"], ["Delete the old files"])
        self.missing(folder, *flags, "--parked-choice", "Drop the column")
        self.assertNotIn("parked_not_blocking", self.lines(folder)[1])

    def test_record_missing_refuses_a_wrong_use_of_the_flag(self):
        folder = self.make_run()
        both = self.missing(folder, "--plan-path", "plans/C-plan.md", "--parked-choice", "Drop the column",
                            "--parked-not-blocking", "Drop the column")
        self.assertEqual(both.returncode, 2)
        self.assertIn("name each parked choice once", both.stderr)
        for flag in ("--parked-choice", "--parked-not-blocking"):
            twice = self.missing(folder, "--plan-path", "plans/C-plan.md", flag, "Drop the column", flag, "Drop the column")
            self.assertEqual(twice.returncode, 2, flag)
            self.assertIn("name each parked choice once", twice.stderr)
        builder = run("record-missing", folder, "--group", "C", "--role", "builder", "--model", "Opus 5.5",
                      "--effort", "medium", "--outcome", "stopped", "--parked-not-blocking", "Drop the column")
        self.assertEqual(builder.returncode, 2)
        self.assertIn("--parked-not-blocking is for a planner line only", builder.stderr)
        self.assertFalse((folder / "runs.jsonl").exists())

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
        self.assertTrue(handback._has_heading(["## Limits left open"], "Limits left open"))
        self.assertTrue(handback._has_heading(["### limits left OPEN  "], "Limits left open"))
        self.assertFalse(handback._has_heading(["## Not Limits left open"], "Limits left open"))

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
        lines = [dict(line, ended_at="2026-01-15T14:05:00Z") for line in self.lines(other)]
        (other / "runs.jsonl").write_text(json.dumps(lines[0]) + "\n")
        again = self.missing(other, "--plan-path", "plans/C-plan.md")
        self.assertIn("already recorded", again.stdout)
        self.assertIn("No line was written", again.stdout)
        self.assertEqual(self.lines(other), lines)
        self.missing(other, "--plan-path", "plans/C-plan.md", "--context-tokens", "90000")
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

    def test_record_missing_always_says_the_orchestrator_wrote_the_line(self):
        folder = self.make_run()
        builder = ["--tool-used", "ce-code-review", "--tool-used", "fit-review", "--tool-used", "cubic-loop",
                   "--gate-model", "Fable 5.2", "--gate-effort", "high", "--pr", "12", "--complete"]
        for role, flags in (("planner", ["--plan-path", "/x/A-plan.md"]), ("builder", builder),
                            ("verifier", ["--pr", "1"])):
            result = run("record-missing", folder, "--group", "A", "--role", role, "--model", "Opus 5.5",
                         "--effort", "medium", "--outcome", "no record", *flags)
            self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([(line["role"], line["written_by"]) for line in self.lines(folder)],
                         [(role, "orchestrator") for role in ("planner", "builder", "verifier")])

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

    def test_plan_ready_reads_the_decisions_heading(self):
        report = PLANS / "finished-validate-report.md"
        text = (PLANS / "finished-plan.md").read_text()
        self.assertIn("## Decisions for the owner\n", text)
        plan = self.make_run() / "plan.md"
        # The heading of versions before 0.12.0 still passes.
        plan.write_text(text.replace("## Decisions for the owner", "## Decisions for David"))
        older = run("plan-ready", plan, "--validate-report", report)
        self.assertEqual((older.returncode, older.stdout.strip()), (0, "ready: go without #104"))
        plan.write_text(text.replace("## Decisions for the owner", "## Decisions"))
        missing = run("plan-ready", plan, "--validate-report", report)
        self.assertEqual(missing.returncode, 1)
        self.assertIn('not ready: no section "Decisions for the owner"', missing.stderr)

    def test_plan_ready_needs_the_units_and_files_table(self):
        report = PLANS / "finished-validate-report.md"
        folder = self.make_run()
        text = (PLANS / "finished-plan.md").read_text()
        table_start = text.index("## Units and files")
        table_end = text.index("## Decisions for the owner")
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
        result = run("record", folder, self.returns_file(folder), cwd=elsewhere)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_unexpected_error_is_exit_2(self):
        folder = self.make_run()
        module = load_script("handback")

        def broken(*_args):
            raise RuntimeError("disk full")

        module.append_line = broken
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            code = module.main(["record", str(folder), str(self.returns_file(folder))])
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
        self.assertEqual(len(json_blocks(files)), 2)
        for block in blocks:
            record = json.loads(block)
            errors = (handback.check_value(record, handback.load_schema("orchestrator"))
                      if record["role"] == "orchestrator" else handback.check_record(record)[1])
            self.assertEqual(errors, [], block)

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
