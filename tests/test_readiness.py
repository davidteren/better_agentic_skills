"""Check readiness.py, its fixture, the worklist template and the readiness rule text."""

import contextlib
import io
import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from script_loader import ROOT, load_script  # noqa: E402
from test_fit_wiring import missing  # noqa: E402

readiness = load_script("readiness")

FIXTURE = ROOT / "evals" / "orchestration" / "readiness"
RUN_FOLDER = FIXTURE / "run-folder"
SAMPLE = ROOT / "evals" / "orchestration" / "run-folders" / "myapp" / "2026-02-01-sample"
PLUGIN = ROOT / "plugins" / "ba-orchestration"
TEMPLATES = ROOT / "plugins" / "ba-orchestration" / "skills" / "ba-orchestration-prepare" / "references" / "templates"
PREPARE = PLUGIN / "skills" / "ba-orchestration-prepare" / "SKILL.md"
WORKLIST = (RUN_FOLDER / "WORKLIST.md").read_text(encoding="utf-8")
DECISIONS = (RUN_FOLDER / "DECISIONS.md").read_text(encoding="utf-8")

ITEMS_9_10 = "| A Export | #9, #10 |"
ROW_9 = "| #9 | ready | none |"
ROW_10 = "Default: `Total` (D1). |"
ROW_11 = "| #11 | not ready | Missing: what \"better\" means for the export (the goal), and how to know that the work is done. |"
LEFT_11 = "- #11: not ready. See \"Readiness of each item\"."


class CheckTest(unittest.TestCase):
    def folder(self, worklist, decisions=DECISIONS):
        """Make a temporary run folder with WORKLIST.md and, unless None, DECISIONS.md."""
        path = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, path)
        (path / "WORKLIST.md").write_text(worklist, encoding="utf-8")
        if decisions is not None:
            (path / "DECISIONS.md").write_text(decisions, encoding="utf-8")
        return path

    def changed(self, old, new, decisions=DECISIONS):
        """Return check() on the fixture worklist with one text replaced."""
        self.assertIn(old, WORKLIST)
        return readiness.check(self.folder(WORKLIST.replace(old, new), decisions))

    def findings(self, lines):
        return [line for line in lines if line.startswith("finding: ")]

    def test_fixture_passes(self):
        code, lines = readiness.check(RUN_FOLDER)
        expected = json.loads((FIXTURE / "expected.json").read_text(encoding="utf-8"))["items"]
        self.assertEqual(code, 0, lines)
        self.assertEqual(lines[:len(expected)], ["%s: %s" % (item["id"], item["verdict"]) for item in expected])
        self.assertEqual(lines[-2], "readiness: items 3, ready 1, ready with defaults 1, not ready 1, findings 0")
        self.assertEqual(lines[-1], readiness.LAST_LINE)

    def test_fixture_items_exist(self):
        for item in json.loads((FIXTURE / "expected.json").read_text(encoding="utf-8"))["items"]:
            self.assertTrue((FIXTURE / item["file"]).is_file(), item["file"])
            self.assertIn(item["verdict"], readiness.VERDICTS)

    def test_sample_run_folder_passes(self):
        code, lines = readiness.check(SAMPLE)
        self.assertEqual(code, 0, lines)
        self.assertTrue(lines[-2].startswith("readiness: items 8, ready 8"), lines[-2])

    def test_unknown_verdict(self):
        code, lines = self.changed(ROW_9, "| #9 | maybe | none |")
        self.assertEqual(code, 1)
        self.assertTrue(any("#9" in line and all(v in line for v in readiness.VERDICTS)
                            for line in self.findings(lines)), lines)

    def test_verdict_form(self):
        code, lines = self.changed(ROW_9, "| #9 | `Ready` | none |")
        self.assertEqual(code, 0, lines)

    def test_ready_with_a_gap(self):
        code, lines = self.changed(ROW_9, "| #9 | ready | Missing: the goal. |")
        self.assertEqual(code, 1)
        self.assertTrue(any(line.startswith("finding: #9: ready, but the row names a gap") for line in lines), lines)
        for gaps in ("none", "", "-"):
            code, lines = self.changed(ROW_9, "| #9 | ready | %s |" % gaps)
            self.assertEqual(code, 0, (gaps, lines))

    def test_linked_ids(self):
        linked = re.sub(r"#(9|10|11)\b", r"[#\1](https://github.com/o/r/issues/\1)", WORKLIST)
        code, lines = readiness.check(self.folder(linked, DECISIONS))
        self.assertEqual(code, 0, lines)
        self.assertIn("#9: ready", lines)

    def test_wrong_use_message(self):
        error = io.StringIO()
        with contextlib.redirect_stderr(error):
            readiness.main([])
        self.assertIn("(got: nothing)", error.getvalue())

    def test_two_rows(self):
        code, lines = self.changed(ROW_9, ROW_9 + "\n" + ROW_9)
        self.assertEqual(code, 1)
        self.assertIn("finding: #9 has two rows. Keep one.", lines)

    def test_default_names_no_decision(self):
        code, lines = self.changed(ROW_10, "Default: `Total`. |")
        self.assertEqual(code, 1, lines)

    def test_decision_not_in_file(self):
        code, lines = self.changed(ROW_10, "Default: `Total` (D7). |")
        self.assertEqual(code, 1)
        self.assertIn("has no row D7", self.findings(lines)[0])
        code, lines = readiness.check(self.folder(WORKLIST, decisions=None))
        self.assertEqual(code, 1)
        self.assertIn("the run folder has no DECISIONS.md", self.findings(lines)[0])

    def test_decision_under_made(self):
        open_row = next(line for line in DECISIONS.splitlines() if line.startswith("| D1 |"))
        moved = DECISIONS.replace(open_row + "\n", "") + "| D1 | `Total` | 2026-02-01 |\n"
        code, lines = readiness.check(self.folder(WORKLIST, moved))
        self.assertEqual(code, 0, lines)

    def test_not_ready_without_facts(self):
        for gaps in ("none", ""):
            code, lines = self.changed(ROW_11, "| #11 | not ready | %s |" % gaps)
            self.assertEqual(code, 1, gaps)

    def test_not_ready_in_a_group(self):
        code, lines = self.changed(ITEMS_9_10, "| A Export | #9, #10, #11 |")
        self.assertEqual(code, 1)
        self.assertIn("finding: #11: not ready, but group A holds it. Take it out of the group, or rate it again.",
                      lines)

    def test_not_ready_not_left_out(self):
        code, lines = self.changed(LEFT_11, "- Nothing.")
        self.assertEqual(code, 1, lines)

    def test_item_named_in_another_line(self):
        code, lines = self.changed(LEFT_11, "- #7: waits for #11.")
        self.assertEqual(code, 1, lines)

    def test_longer_id_is_another_item(self):
        worklist = (WORKLIST.replace(ROW_11, "| #1 | not ready | Missing: the goal. |")
                    .replace(LEFT_11, "- #12: not ready."))
        code, lines = readiness.check(self.folder(worklist))
        self.assertEqual(code, 1)
        self.assertIn('finding: #1: not ready, but "Not in this run" does not list it', lines)

    def test_group_item_without_row(self):
        code, lines = self.changed(ITEMS_9_10, "| A Export | #9, #10, #12 (part 1) |")
        self.assertEqual(code, 1)
        self.assertIn("finding: #12 (group A) has no row", lines)

    def test_note_with_a_comma(self):
        code, lines = self.changed(ITEMS_9_10, "| A Export | #9 (no replay, no cache change), #10 |")
        self.assertEqual(code, 0, lines)

    def test_ready_item_in_no_group(self):
        code, lines = self.changed(ITEMS_9_10, "| A Export | #10 |")
        self.assertEqual(code, 1)
        self.assertTrue(any(line.startswith("finding: #9 ") for line in lines), lines)

    def test_extra_column(self):
        worklist = (WORKLIST.replace("| Build: model and effort | Status |",
                                     "| Build: model and effort | Plan fallback | Status |")
                    .replace("|---|---|---|---|---|---|---|", "|---|---|---|---|---|---|---|---|")
                    .replace("| Opus 5.5, `medium` | todo |", "| Opus 5.5, `medium` | none | todo |"))
        self.assertNotEqual(worklist, WORKLIST)
        code, lines = readiness.check(self.folder(worklist))
        self.assertEqual(code, 0, lines)

    def test_no_groups_table(self):
        code, lines = self.changed("## Groups, in build order", "## Groups")
        self.assertEqual(code, 1)
        self.assertEqual(len(self.findings(lines)), 1, lines)
        self.assertIn("so the groups are not checked", self.findings(lines)[0])

    def test_no_section(self):
        code, lines = self.changed("## Readiness of each item", "## Readiness")
        self.assertEqual(code, 1)
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith("readiness: not checked"), lines)

    def test_no_worklist(self):
        path = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, path)
        code, lines = readiness.check(path)
        self.assertEqual(code, 1)
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith("readiness: not checked: no WORKLIST.md"), lines)

    def test_unreadable_worklist(self):
        path = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, path)
        (path / "WORKLIST.md").write_bytes(b"\xff")
        error = io.StringIO()
        with contextlib.redirect_stderr(error):
            self.assertEqual(readiness.main(["check", str(path)]), 2)
        self.assertIn("UTF-8 Markdown", error.getvalue())

    def test_wrong_use(self):
        for args in ([], ["check"], ["rate", "x"]):
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(readiness.main(args), 2, args)

    def test_writes_nothing(self):
        path = Path(tempfile.mkdtemp()) / "run"
        self.addCleanup(shutil.rmtree, path.parent)
        shutil.copytree(RUN_FOLDER, path)

        def snapshot():
            return {child.name: child.read_bytes() for child in sorted(path.iterdir())}

        before = snapshot()
        readiness.check(path)
        self.assertEqual(snapshot(), before)


class TemplateTest(unittest.TestCase):
    TEXT = (TEMPLATES / "WORKLIST.md").read_text(encoding="utf-8")

    def test_section_and_header(self):
        self.assertIn("\n## Readiness of each item\n", self.TEXT)
        self.assertIn("| Item | Verdict | Gaps: the default taken, or the missing facts |", self.TEXT)

    def test_names_each_verdict(self):
        for verdict in readiness.VERDICTS:
            self.assertIn("`%s`" % verdict, self.TEXT)


class RuleTextTest(unittest.TestCase):
    def test_prepare_skill(self):
        needles = ["## Readiness check", "Then rate each item for readiness before you group", 'readiness.py" check',
                   "A `not ready` item goes in no group.", "Ask once", "the item stays out. Do not ask again.",
                   "The run folder does not exist yet", "rates each issue for readiness",
                   "For each item that is not ready: the missing facts."]
        needles += ["`%s`" % verdict for verdict in readiness.VERDICTS]
        self.assertEqual(missing(PREPARE.read_text(encoding="utf-8"), needles), [])

    def test_planner_rechecks(self):
        needles = ["Readiness gaps: <number>", "Readiness gaps: 0", '"## Readiness gaps"', "go without <item>",
                   "the plan verdict is `no-go`", "A design choice of the plan is not a gap"]
        for path in (TEMPLATES / "RULES.md", PLUGIN / "agents" / "ba-planner.md"):
            self.assertEqual(missing(path.read_text(encoding="utf-8"), needles), [], path.name)

    def test_orchestrator_records_a_dropped_item(self):
        for name in ("ORCHESTRATOR.main-branch.md", "ORCHESTRATOR.integration-branch.md"):
            text = (TEMPLATES / name).read_text(encoding="utf-8")
            self.assertEqual(missing(text, ["If a plan's verdict is `go without <item>`", "to `not ready`"]), [], name)


if __name__ == "__main__":
    unittest.main()
