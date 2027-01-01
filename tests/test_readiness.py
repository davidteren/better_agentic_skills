"""readiness.py: the verdict follows from the marks, and the readiness table fits the groups and the decisions."""
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from script_loader import ROOT, load_script  # noqa: E402

readiness = load_script("readiness")
EVAL = ROOT / "evals" / "orchestration"
FIXTURE = EVAL / "readiness"
SAMPLE_RUN = EVAL / "run-folders" / "myapp" / "2026-02-01-sample"
PLUGIN = ROOT / "plugins" / "ba-orchestration"
PREPARE = PLUGIN / "skills" / "ba-orchestration-prepare"
TEMPLATES = PREPARE / "references" / "templates"
WORKLIST = TEMPLATES / "WORKLIST.md"
ITEMS = json.loads((FIXTURE / "expected.json").read_text(encoding="utf-8"))["items"]
HEADER = "| %s |" % " | ".join(readiness.COLUMNS)
GROUPS_HEADER = ("| Order | Group | Items | Plan file (in `plans/`) | Plan: model and effort | Build: model and effort "
                 "| Plan fallback | Status |")


def call(*argv):
    """Run readiness.py. Return (exit code, standard output, standard error)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = readiness.main([str(part) for part in argv])
    return code, out.getvalue(), err.getvalue()


def item_row(item):
    """The row that prepare writes for an item of the fixture. Item 2 has the defaults 1 and 2."""
    defaults = ", ".join(str(n + 1) for n in range(len(item["defaults"]))) or "none"
    return (["#%d" % item["id"]] + [item["marks"][name] for name in readiness.CRITERIA]
            + [item["verdict"], defaults, " ".join(item["missing"]) or "none"])


def flat(path):
    return " ".join(path.read_text(encoding="utf-8").split())


def line(cells):
    return "| %s |" % " | ".join(cells)


class VerdictRuleTest(unittest.TestCase):
    def test_the_marks_of_each_fixture_item_give_its_verdict(self):
        for item in ITEMS:
            with self.subTest(item=item["id"]):
                self.assertEqual(readiness.verdict(item["marks"][name] for name in readiness.CRITERIA),
                                 item["verdict"])

    def test_the_rule(self):
        self.assertEqual(readiness.verdict(["ok", "ok", "n/a", "ok", "ok", "ok"]), "ready")
        self.assertEqual(readiness.verdict(["ok", "default", "ok", "ok", "ok", "ok"]), "ready with defaults")
        self.assertEqual(readiness.verdict(["ok", "default", "missing", "ok", "ok", "ok"]), "not ready")


class FixtureTest(unittest.TestCase):
    def test_each_item_has_a_text(self):
        files = {path.name: path for path in (FIXTURE / "items").iterdir()}
        self.assertEqual(set(files), {"item-%d.md" % item["id"] for item in ITEMS})
        for item in ITEMS:
            text = files["item-%d.md" % item["id"]].read_text(encoding="utf-8")
            self.assertTrue(text.startswith("# %s\n" % item["title"]), item["id"])
            self.assertGreater(len(text.splitlines()), 2, item["id"])

    def test_the_lists_fit_the_marks(self):
        for item in ITEMS:
            with self.subTest(item=item["id"]):
                self.assertEqual(tuple(item["marks"]), readiness.CRITERIA)
                for name, mark in item["marks"].items():
                    allowed = {"ok", "missing"}
                    if name not in ("Goal", "Links"):
                        allowed.add("default")
                    if name == "Reproduce":
                        allowed.add("n/a")
                    self.assertIn(mark, allowed, name)
                defaults = list(item["marks"].values()).count("default")
                if item["verdict"] == "not ready":
                    self.assertTrue(item["missing"])
                    self.assertEqual(item["defaults"], [])
                else:
                    self.assertEqual(item["missing"], [])
                    self.assertEqual(len(item["defaults"]), defaults)


class CheckTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.run_folder = Path(folder.name)
        self.rows = {item["id"]: item_row(item) for item in ITEMS}
        self.group_cells = ["#1, #2"]
        self.header, self.groups_header = HEADER, GROUPS_HEADER
        self.decisions = ["1", "2"]

    def put(self, item, column, value):
        self.rows[item][readiness.COLUMNS.index(column)] = value

    def write(self, rows=None):
        groups = [line([str(n), "G%d Name" % n, cell, "none", "none", "Opus, `medium`", "-", "todo"])
                  for n, cell in enumerate(self.group_cells, 1)]
        rows = [line(row) for row in (self.rows.values() if rows is None else rows)]
        (self.run_folder / "WORKLIST.md").write_text("\n".join(
            ["# A run", "", "## Groups, in build order", "", self.groups_header, "|---" * 8 + "|"] + groups
            + ["", "## Readiness of each item", "", self.header, "|---" * 10 + "|"] + rows
            + ["", "## Not in this run", "", "- none", ""]), encoding="utf-8")
        if self.decisions is not None:
            (self.run_folder / "DECISIONS.md").write_text("\n".join(
                ["# A run", "", "## Open (owner)", "", "| # | Question | Default | Group |", "|---|---|---|---|"]
                + [line([n, "What?", "This.", "G1"]) for n in self.decisions]
                + ["", "## Made", "", "| # | Decision | Date |", "|---|---|---|", "| 9 | That. | today |", ""]),
                encoding="utf-8")

    def check(self, rows=None):
        self.write(rows)
        return call("check", "--run", self.run_folder)

    def refused(self, *parts, rows=None):
        """The check ends with 1 and each part is in its message. Return the message."""
        code, out, err = self.check(rows)
        self.assertEqual((code, out), (1, ""), err)
        for part in parts:
            self.assertIn(part, err)
        for text in err.splitlines():
            self.assertTrue(text.startswith("readiness: "), text)
        return err

    def accepted(self, *parts, rows=None):
        code, out, err = self.check(rows)
        self.assertEqual((code, err), (0, ""))
        for part in parts:
            self.assertIn(part, out)

    def test_a_good_folder(self):
        self.accepted("readiness: ok. 4 items: 1 ready, 1 ready with defaults, 2 not ready.\n")

    def test_one_row(self):
        self.group_cells = ["#1"]
        self.accepted("1 item: 1 ready,", rows=[self.rows[1]])

    def test_no_row_is_good_only_when_no_group_has_an_item(self):
        self.refused('readiness: #1: is in the group "G1 Name", but it has no row', rows=[])
        self.group_cells = []
        self.accepted("0 items:", rows=[])

    def test_no_table(self):
        self.write()
        path = self.run_folder / "WORKLIST.md"
        path.write_text(path.read_text(encoding="utf-8").replace("## Readiness of each item", "## Other"),
                        encoding="utf-8")
        code, _, err = call("check", "--run", self.run_folder)
        self.assertEqual(code, 1)
        self.assertEqual(err, 'readiness: no table with the header "%s" under "## Readiness of each item" in '
                              "WORKLIST.md\n" % HEADER)

    def test_another_header(self):
        self.header = HEADER.replace("Area", "Place")
        self.refused("readiness: no table with the header", "| Item | Goal |")

    def test_a_row_with_nine_cells_gives_only_that_problem(self):
        self.rows[1].pop(3)
        self.assertEqual(self.refused(), "readiness: #1: the row has 9 cells, it needs 10\n")

    def test_a_verdict_that_differs_from_its_marks(self):
        self.put(1, "Area", "missing")
        self.assertEqual(self.refused(),
                         'readiness: #1: the verdict is "ready", but the marks give "not ready"\n')

    def test_a_mark_that_the_column_does_not_allow(self):
        for column, mark, message in (
            ("Area", "maybe", 'Area holds "maybe", it takes only: ok, default, missing'),
            ("Area", "", 'Area holds "", it takes only: ok, default, missing'),
            ("Area", "n/a", 'Area holds "n/a", it takes only: ok, default, missing'),
            ("Goal", "n/a", 'Goal holds "n/a", it takes only: ok, missing'),
            ("Reproduce", "maybe", 'Reproduce holds "maybe", it takes only: ok, default, missing, n/a'),
        ):
            with self.subTest(column=column, mark=mark):
                self.rows[1] = item_row(ITEMS[0])
                self.put(1, column, mark)
                self.assertEqual(self.refused(), "readiness: #1: %s\n" % message)

    def test_goal_and_links_never_take_a_default(self):
        for column in ("Goal", "Links"):
            with self.subTest(column=column):
                self.rows[1] = item_row(ITEMS[0])
                self.put(1, column, "default")
                self.refused('#1: %s never takes "default": rate it "ok" or "missing"' % column)

    def test_an_item_with_two_rows(self):
        self.refused("readiness: #1: the item has two rows", rows=[*self.rows.values(), self.rows[1]])

    def test_a_not_ready_item_names_its_missing_facts(self):
        for cell in ("none", "`none`", "-", ""):
            with self.subTest(cell=cell):
                self.put(3, "Missing facts", cell)
                self.assertEqual(self.refused(),
                                 'readiness: #3: is not ready, but "Missing facts" names no fact\n')

    def test_the_groups_table_has_an_items_column(self):
        self.groups_header = GROUPS_HEADER.replace("| Items |", "| Issues |")
        self.accepted("4 items:")
        self.groups_header = GROUPS_HEADER.replace("| Items |", "| Work |")
        self.assertEqual(self.refused(),
                         'readiness: no column "Items" under "## Groups, in build order" in WORKLIST.md\n')

    def test_a_groups_row_with_one_more_cell(self):
        self.group_cells = ["#1 | #2"]
        self.refused('readiness: the groups row that starts with "1 | G1 Name" has 9 cells, it needs 8')

    def test_a_not_ready_item_in_a_group(self):
        self.group_cells = ["#1, #2", "#3"]
        self.assertEqual(self.refused(), 'readiness: #3: is not ready, but it is in the group "G2 Name": '
                                         "take it out of the group\n")

    def test_an_item_number_is_compared_as_a_whole(self):
        self.rows[3][0] = "#2"
        self.rows[1][0] = "#23 The title"
        self.group_cells = ["#23"]
        self.accepted("2 items: 1 ready,", rows=[self.rows[1], self.rows[3]])

    def test_an_item_with_no_number(self):
        self.rows[3][0] = "The docs fix"
        self.group_cells = ["#1, the docs fix"]
        self.refused('the docs fix: is not ready, but it is in the group "G1 Name"')

    def test_two_items_in_one_part_need_a_comma(self):
        for cell in ("#1 #2", "#1 and #2", "#1 + #2", "#1; #2", "#1/#2", "#1<br>#2"):
            with self.subTest(table="groups", cell=cell):
                self.group_cells = [cell]
                self.assertEqual(self.refused(),
                                 'readiness: the group "G1 Name": "%s" holds more than one item number: '
                                 "write a comma between the items, and no other number\n" % cell)

    def test_a_readiness_row_holds_one_item(self):
        for cell in ("#1, #4", "#1 #4", "#1 and #4", "the docs fix, the export"):
            with self.subTest(cell=cell):
                self.rows[1][0] = cell
                self.assertIn('readiness: %s: the row holds more than one item: write one row for each item, '
                              "with no comma and no other number in the cell\n" % cell, self.refused())

    def test_an_escaped_pipe_does_not_end_a_cell(self):
        self.group_cells = ["#1, #2 (a \\| b)"]
        self.put(3, "Missing facts", "Is it `a \\| b`?")
        self.accepted("4 items:")

    def test_one_number_two_times_is_one_item(self):
        self.group_cells = ["[#1](https://example.com/1) (see #1), #2"]
        self.accepted("4 items:")

    def test_a_row_with_no_item(self):
        for cell in ("", "`", "-", "none", ","):
            with self.subTest(cell=cell):
                row = [cell] + self.rows[1][1:]
                self.assertEqual(self.refused(rows=[*self.rows.values(), row]),
                                 "readiness: row 5 of the readiness table has no item\n")

    def test_an_item_of_a_group_with_no_row(self):
        self.group_cells = ["#1, #2, #5"]
        self.assertEqual(self.refused(),
                         'readiness: #5: is in the group "G1 Name", but it has no row in the readiness table\n')

    def test_a_default_with_no_row_in_the_decisions(self):
        message = 'readiness: #2: the default 2 has no row under "Open (owner)" in DECISIONS.md\n'
        self.decisions = ["1"]
        self.assertEqual(self.refused(), message)
        (self.run_folder / "DECISIONS.md").unlink()
        self.decisions = None
        self.refused("the default 1 has no row", message)

    def test_only_the_open_table_holds_a_default(self):
        self.put(2, "Defaults", "1, 9")
        self.refused("#2: the default 9 has no row")
        self.put(2, "Defaults", "1, #")  # the header is not a row
        self.refused('#2: has 2 default marks, but "Defaults" names 1 rows')

    def test_a_default_row_names_its_defaults(self):
        for cell in ("none", "-", ""):
            with self.subTest(cell=cell):
                self.put(2, "Defaults", cell)
                self.assertEqual(self.refused(),
                                 'readiness: #2: is ready with defaults, but "Defaults" names no row\n')
        for cell in ("1", "1, 1"):
            with self.subTest(cell=cell):
                self.put(2, "Defaults", cell)
                self.assertEqual(self.refused(),
                                 'readiness: #2: has 2 default marks, but "Defaults" names 1 rows\n')

    def test_the_forms_of_an_id(self):
        for cell in ("#1, #2", "1 2", "`1`, `#2`"):
            with self.subTest(cell=cell):
                self.put(2, "Defaults", cell)
                self.accepted("4 items:")
        self.decisions = ["#1", "`2`"]
        self.accepted("4 items:")

    def test_the_defaults_of_another_verdict_are_not_read(self):
        self.put(1, "Defaults", "7")
        self.decisions = ["1", "2"]
        self.accepted("4 items:")

    def test_marks_and_header_in_back_ticks_or_bold(self):
        self.header = line("**%s**" % name for name in readiness.COLUMNS)
        self.rows[1][1:8] = ["`%s`" % cell for cell in self.rows[1][1:8]]
        self.rows[2][1:8] = ["**%s**" % cell.title() for cell in self.rows[2][1:8]]
        self.accepted("4 items: 1 ready, 1 ready with defaults, 2 not ready")

    def test_the_check_did_not_run(self):
        code, out, err = call("check", "--run", self.run_folder)
        self.assertEqual((code, out), (2, ""))
        self.assertTrue(err.startswith("error: no WORKLIST.md in "), err)
        (self.run_folder / "WORKLIST.md").write_bytes(b"\xff\xfe\xfa")
        code, out, err = call("check", "--run", self.run_folder)
        self.assertEqual((code, out), (2, ""))
        self.assertTrue(err.startswith("error: unexpected failure in check: UnicodeDecodeError"), err)
        with mock.patch.object(readiness, "problems", side_effect=RuntimeError("x")):
            self.assertEqual(call("check", "--run", self.run_folder)[0], 2)

    def test_wrong_use(self):
        for argv in ((), ("check",), ("rate", "--run", self.run_folder)):
            with self.subTest(argv=argv):
                code, _, err = call(*argv)
                self.assertEqual(code, 2)
                self.assertIn("error:", err)
        self.assertEqual(call("--help")[0], 0)


class SampleRunTest(unittest.TestCase):
    def test_the_sample_run_passes(self):
        code, out, err = call("check", "--run", SAMPLE_RUN)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, "readiness: ok. 8 items: 8 ready, 0 ready with defaults, 0 not ready.\n")

    def test_the_template_and_the_sample_hold_the_header(self):
        for path in (WORKLIST, SAMPLE_RUN / "WORKLIST.md"):
            self.assertIn(HEADER, path.read_text(encoding="utf-8").splitlines(), path)


class PrepareWiringTest(unittest.TestCase):
    def test_the_prepare_skill_rates_and_records(self):
        text = flat(PREPARE / "SKILL.md")
        for part in ("4. **Rate each item for readiness.**", "5. **Group.**",
                     "One `missing` or more: `not ready`.",
                     "A `not ready` item is in no group.",
                     "Prepare may ask. The run may not.",
                     "is not a readiness gap",
                     "The planner starts from the notes. The owner can change a row before the run starts",
                     "only to make the check pass",
                     "or the place where the new code goes",
                     "Step 3 found no code and no place for the item.",
                     "take it out of its group and out of each brief of that group",
                     "remove the row of the group, its notes and its briefs",
                     "When no group is left, stop before the step",
                     "When the two differ, the row wins",
                     "For a `not ready` item, give its exact missing facts"):
            self.assertIn(part, text)
        step = text.split("4. **Rate each item for readiness.**")[1].split("5. **Group.**")[0]
        for name in readiness.CRITERIA:
            self.assertIn("| %s |" % name, step)
        self.assertIn("the check did not run", text.split('readiness.py" check --run')[1])

    def test_the_worklist_template_has_the_section_and_the_note(self):
        text = WORKLIST.read_text(encoding="utf-8")
        self.assertLess(text.index("\n## Readiness of each item\n"), text.index("\n## Not in this run\n"))
        self.assertIn("Readiness, <item>, <point>:", text)
        self.assertIn("When the two differ, the row wins", text)


class PlannerRecheckTest(unittest.TestCase):
    def test_the_planner_rule_holds_the_recheck(self):
        text = (TEMPLATES / "RULES.md").read_text(encoding="utf-8")
        section = text.split("\n## Rules for a planner\n")[1].split("\n## ")[0]
        for start in ("1. **Read first.**", "   - **Readiness re-check.**", "12. A planner changes no code"):
            self.assertIn("\n" + start, section)
        for part in ("Read the row in `DECISIONS.md` that each one names. When the two differ, the row wins.",
                     '"readiness gap: <item>, <point>, default: <the default>"',
                     "is not a readiness gap: park it as rule 7 says",
                     "Take a default only when the item, the code or the project's rules support one option",
                     "or nothing supports one option (for example, the goal allows two results",
                     "take no default: prepare marks such a gap `missing`",
                     '"<item> left out: not ready. Missing: <the facts>"',
                     '"readiness gap: <item>, <point>, not ready. Missing: <the facts>"'):
            self.assertIn(part, " ".join(section.split()))

    def test_the_agent_file_and_the_retro_name_it(self):
        self.assertIn("readiness re-check", flat(PLUGIN / "agents" / "ba-planner.md"))
        retro = flat(TEMPLATES / "RETRO.md")
        self.assertIn("Readiness gaps that the planners found:", retro)
        self.assertIn("Count each different entry one time", retro)
        places = [retro.index(part) for part in ("Choices the run took:", "- <for each changed choice:",
                                                 "Readiness gaps that the planners found:", "- <for each gap:",
                                                 "## What to change next run")]
        self.assertEqual(places, sorted(places))


class DocsTest(unittest.TestCase):
    def test_the_docs_describe_the_check_as_built(self):
        for name in ("ORCHESTRATION.md", "docs/orchestration.html", "plugins/ba-orchestration/docs/IMPROVEMENTS.md",
                     "plugins/ba-orchestration/docs/README.md"):
            with self.subTest(name=name):
                text = flat(ROOT / name)
                self.assertNotIn("Coming: a readiness check", text)
                self.assertIn("readiness check", text.lower())
        self.assertIn("\n## A readiness check for each issue\n", (ROOT / "ORCHESTRATION.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
