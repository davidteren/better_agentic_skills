"""Check the file check of the verify step (plugins/ba-orchestration/scripts/plan_coverage.py)."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from script_loader import ROOT, SCRIPTS, load_script  # noqa: E402

pc = load_script("plan_coverage")

SCRIPT = SCRIPTS / "plan_coverage.py"
EVAL = ROOT / "evals" / "orchestration"
SEEDED = EVAL / "seeded"
RUN = EVAL / "run-folders" / "myapp" / "2026-02-01-sample"
PLAN = RUN / "plans" / "A-plan.md"
RUN_NAME = "2026-02-01-sample"

TABLE = """# Plan

## Units and files

| Unit | Item | Files |
|---|---|---|
| U1 | #1 | `myapp/invoice.py`, `tests/test_invoice.py` |
| U2 | #2 | `myapp/invoice.py`, `tests/test_invoice.py` |
| U3 | #3 | `myapp/formatting.py`, `tests/test_formatting.py` |
| U4 | #9 | `docs/guide/` |
| U5 | none | |

## Verdict

`go`.
"""

DIFF = """diff --git a/myapp/invoice.py b/myapp/invoice.py
index 1..2 100644
--- a/myapp/invoice.py
+++ b/myapp/invoice.py
@@ -1,3 +1,3 @@
--- a/not/a/header
+new line
diff --git a/old name.py b/new name.py
similarity index 90%
rename from old name.py
rename to new name.py
diff --git a/gone.py b/gone.py
deleted file mode 100644
--- a/gone.py
+++ /dev/null
@@ -1 +0,0 @@
-x
diff --git a/logo.png b/logo.png
Binary files a/logo.png and b/logo.png differ
diff --git "a/caf\\303\\251.py" "b/caf\\303\\251.py"
--- "a/caf\\303\\251.py"
+++ "b/caf\\303\\251.py"
@@ -1 +1 @@
-a
+b
diff --git "a/t\\303\\274r.png" "b/t\\303\\274r.png"
Binary files "a/t\\303\\274r.png" and "b/t\\303\\274r.png" differ
"""

EXAMPLE = """changed files: 6
unit U1: files changed (changed: 2 of 2)
unit U2: partly (changed: 1 of 2; not changed: tests/test_export.py)
unit U3: not done (changed: 0 of 2)
unit U4: not checked (the plan names no file for it)
out of scope change: README.md
run-folder file: WORKLIST.md
file check: findings (not done: 1, partly: 1, out of scope: 1, run-folder files: 1)
This check reads file names only. It cannot say that a unit is done. Read the diff next.""".splitlines()


def run(*args, env=None):
    return subprocess.run([sys.executable, str(SCRIPT)] + [str(a) for a in args],
                          capture_output=True, text=True, env=env)


def units_of(text=TABLE):
    return pc.plan_units(text)


class PlanCoverageTest(unittest.TestCase):
    def temp(self):
        folder = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, str(folder), True)
        return folder

    def test_units_table(self):
        units = units_of()
        self.assertEqual([u for u, _ in units], ["U1", "U2", "U3", "U4", "U5"])
        self.assertEqual(dict(units)["U4"], ["docs/guide/"])
        self.assertEqual(dict(units)["U5"], [])
        self.assertIsNone(pc.plan_units("# Plan\n\n## Units\n\n| a | b |\n"))
        twice = "## Units and files\n\n| Unit | Item | Files |\n|---|---|---|\n| X1 | #1 | `a.py` |\n\n" + TABLE
        self.assertEqual(units_of(twice)[0][0], "U1")

    def test_indented_heading_and_continuation_rows(self):
        text = ("   ## Units and files\n\n| Unit | Item | Files |\n|---|---|---|\n| X1 | #1 | `a.py` |\n"
                "|  |  | `b.py` |\n| X2 | #2 | `c.py` |\n")
        self.assertEqual(pc.plan_units(text), [("X1", ["a.py", "b.py"]), ("X2", ["c.py"])])

    def test_changed_files(self):
        self.assertEqual(pc.changed_files(DIFF),
                         sorted(["myapp/invoice.py", "old name.py", "new name.py", "gone.py", "logo.png",
                                 "caf\u00e9.py", "t\u00fcr.png"]))
        self.assertNotIn("not/a/header", pc.changed_files(DIFF))
        self.assertEqual(pc.unquote('"a\\"b\\\\c\\td.py"'), 'a"b\\c\td.py')
        self.assertEqual(pc.unquote("plain name.py"), "plain name.py")

    def test_statuses(self):
        changed = ["myapp/invoice.py", "tests/test_invoice.py", "myapp/formatting.py", "docs/guide/a.md"]
        rows = {row["unit"]: row for row in pc.coverage(units_of(), changed)["units"]}
        self.assertEqual(rows["U1"]["status"], "files changed")
        self.assertEqual(rows["U2"]["status"], "files changed")
        self.assertEqual(rows["U3"]["status"], "partly")
        self.assertEqual(rows["U3"]["missing"], ["tests/test_formatting.py"])
        self.assertEqual(rows["U4"]["status"], "files changed")
        self.assertEqual(rows["U5"]["status"], "not checked")
        no_slash = [(u, ["docs/guide"] if u == "U4" else p) for u, p in units_of()]
        rows = {row["unit"]: row for row in pc.coverage(no_slash, changed)["units"]}
        self.assertEqual(rows["U4"]["status"], "files changed")
        rows = {row["unit"]: row["status"] for row in pc.coverage(units_of(), [])["units"]}
        for unit in ("U1", "U2", "U3", "U4"):
            self.assertEqual(rows[unit], "not done")

    def test_a_digit_placeholder_covers_the_same_number_of_digits(self):
        for plan_path, changed, wanted in (
                ("docs/decisions/NNNN-x.md", "docs/decisions/0084-x.md", True),
                ("docs/decisions/NNNN-x.md", "docs/decisions/0084-y.md", False),
                ("docs/decisions/NNNN-x.md", "docs/decisions/84-x.md", False),
                ("docs/decisions/NNNN-x.md", "docs/decisions/00845-x.md", False),
                ("docs/decisions/NNNN-x.md", "docs/decisions/abcd-x.md", False),
                ("docs/decisions/NNNN-x.md", "docs/decisions/NNNN-x.md", True),
                ("docs/decisions/NNNN-x.md", "docs/decisions/\u0660\u0660\u0668\u0664-x.md", False),
                ("docs/decisions/NNNN-x.md", "docs/decisions/0084-x.md\n", False),
                ("db/migrate/YYYYMMDDHHMMSS_add_x.rb", "db/migrate/20261224101500_add_x.rb", True),
                ("db/migrate/YYYYMMDDHHMMSS_add_x.rb", "db/migrate/2026122410150_add_x.rb", False),
                ("notes/YYYY-MM-DD-run.md", "notes/2026-12-24-run.md", True),
                ("notes/YYYYMMDD-run.md", "notes/20261224-run.md", True),
                ("docs/adr/ADR-NNN.md", "docs/adr/ADR-007.md", True),
                ("docs/NN/", "docs/07/a.md", True),
                ("docs/NN/", "docs/077/a.md", False),
                ("docs/NN/", "docs/07", False),
                ("docs/NN", "docs/07", True),
                ("docs/caf\u00e9NN.md", "docs/caf\u00e912.md", False),
                ("docs/x_NN.md", "docs/x_12.md", True),
                ("a.b/NNNN.md", "aXb/0001.md", False),
                ("a/N-x.md", "a/1-x.md", False),
                ("README.md", "READ12.md", False),
                ("docs/NOTES.md", "docs/12345.md", False),
                ("CONNECT.md", "CO12ECT.md", False)):
            self.assertEqual(pc.covers(plan_path, changed), wanted, (plan_path, changed))

    def test_a_placeholder_path_is_no_out_of_scope_change(self):
        units = [("U1", ["docs/decisions/NNNN-x.md"])]
        result = pc.coverage(units, ["docs/decisions/0084-x.md"])
        self.assertEqual(result["units"][0]["status"], "files changed")
        self.assertEqual(result["out_of_scope"], [])
        result = pc.coverage(units, ["docs/decisions/0084-y.md"])
        self.assertEqual(result["units"][0]["status"], "not done")
        self.assertEqual(result["units"][0]["missing"], ["docs/decisions/NNNN-x.md"])
        self.assertEqual(result["out_of_scope"], ["docs/decisions/0084-y.md"])

    def test_the_output_names_each_file_that_a_placeholder_covers(self):
        units = [("U1", ["docs/adr/ADR-NNN.md", "a.py"]), ("U2", ["docs/adr/ADR-NNN.md", "b/NN.md"])]
        result = pc.coverage(units, ["a.py", "b/1.md", "docs/adr/ADR-001.md", "docs/adr/ADR-002.md"])
        lines = pc.render(result, 4)[1]
        self.assertEqual([line for line in lines if line.startswith("placeholder ")],
                         ["placeholder docs/adr/ADR-NNN.md: docs/adr/ADR-001.md, docs/adr/ADR-002.md"])
        result = pc.coverage(units[:1], ["a.py", "docs/adr/ADR-001.md", "docs/adr/ADR-002.md"])
        self.assertEqual(pc.render(result, 3)[0], 0)

    def test_the_command_passes_a_plan_with_a_placeholder(self):
        folder = self.temp()
        plan = folder / "plan.md"
        plan.write_text("# Plan\n\n## Units and files\n\n| Unit | Item | Files |\n|---|---|---|\n"
                        "| U1 | #1 | `docs/decisions/NNNN-x.md` |\n")
        diff = folder / "pr.diff"
        diff.write_text("diff --git a/docs/decisions/0084-x.md b/docs/decisions/0084-x.md\n"
                        "new file mode 100644\n--- /dev/null\n+++ b/docs/decisions/0084-x.md\n@@ -0,0 +1 @@\n+x\n")
        result = run(plan, diff)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("out of scope change", result.stdout)

    def test_out_of_scope_and_run_files(self):
        changed = ["myapp/export.py", "WORKLIST.md", "notes/2026-02-01-sample/x.md", "myapp/invoice.py"]
        result = pc.coverage(units_of(), changed, RUN_NAME)
        self.assertEqual(result["out_of_scope"], ["myapp/export.py"])
        self.assertEqual(sorted(result["run_files"]), ["WORKLIST.md", "notes/2026-02-01-sample/x.md"])

    def test_run_folder_subfolders_and_names_are_run_files(self):
        changed = ["reports/A.md", "plans/A-plan.md", "returns/A-builder.json", "state/A-builder.json",
                   "briefs/A-builder.md", "RULES.md", "notes/DECISIONS.md", "SUMMARY.md", "RETRO.md",
                   "HANDOFF.md",
                   "docs/plans/A-plan.md", "docs/reports/x.md", "reports"]
        result = pc.coverage(units_of(), changed)
        self.assertEqual(result["run_files"], changed[:10])
        self.assertEqual(result["out_of_scope"], ["docs/plans/A-plan.md", "docs/reports/x.md", "reports"])
        planned = pc.coverage([("U1", ["reports/"])], ["reports/A.md"])
        self.assertEqual((planned["run_files"], planned["out_of_scope"]), ([], []))

    def test_the_github_write_log_is_a_run_file(self):
        result = pc.coverage(units_of(), ["github-writes.jsonl"])
        self.assertEqual((result["run_files"], result["out_of_scope"]), (["github-writes.jsonl"], []))

    def test_a_planned_fixture_is_not_a_run_file(self):
        units = [("U1", ["tests/fixtures/x/WORKLIST.md"])]
        result = pc.coverage(units, ["tests/fixtures/x/WORKLIST.md"])
        self.assertEqual((result["run_files"], result["out_of_scope"]), ([], []))
        result = pc.coverage(units, ["tests/fixtures/x/WORKLIST.md"], "x")
        self.assertEqual(result["run_files"], ["tests/fixtures/x/WORKLIST.md"])

    def test_render(self):
        result = {"units": [
            {"unit": "U1", "status": "files changed", "total": 2, "missing": []},
            {"unit": "U2", "status": "partly", "total": 2, "missing": ["tests/test_export.py"]},
            {"unit": "U3", "status": "not done", "total": 2, "missing": ["a.py", "b.py"]},
            {"unit": "U4", "status": "not checked", "total": 0, "missing": []}],
            "placeholders": [], "out_of_scope": ["README.md"], "run_files": ["WORKLIST.md"]}
        code, lines = pc.render(result, 6)
        self.assertEqual((code, lines), (1, EXAMPLE))
        clean = {"units": [{"unit": "U1", "status": "files changed", "total": 2, "missing": []}],
                 "placeholders": [], "out_of_scope": [], "run_files": []}
        code, lines = pc.render(clean, 2)
        self.assertEqual((code, lines[-2:]), (0, ["file check: nothing found", pc.LAST_LINE]))
        clean["units"].append({"unit": "U2", "status": "not checked", "total": 0, "missing": []})
        code, lines = pc.render(clean, 2)
        self.assertEqual((code, lines[-2]), (0, "file check: nothing found (units not checked: 1)"))

    def test_command(self):
        good = run(PLAN, SEEDED / "clean.diff")
        self.assertEqual(good.returncode, 0, good.stderr)
        self.assertIn("file check: nothing found", good.stdout)
        bad = run(PLAN, SEEDED / "skipped-unit.diff")
        self.assertEqual(bad.returncode, 1)
        self.assertEqual(bad.stdout, "")
        self.assertIn("unit U3: not done", bad.stderr)
        missing = run(self.temp() / "no-plan.md", SEEDED / "clean.diff")
        self.assertEqual(missing.returncode, 1)
        self.assertIn("not checked: no plan file at", missing.stderr)
        folder = self.temp()
        no_table = folder / "plan.md"
        no_table.write_text("# Plan\n\n## U1: #1\n\n- `myapp/invoice.py`\n")
        result = run(no_table, SEEDED / "out-of-plan.diff")
        self.assertEqual(result.returncode, 1)
        self.assertIn("file check: not checked", result.stderr)
        self.assertNotIn("out of scope change", result.stderr)
        empty_table = folder / "empty.md"
        empty_table.write_text("## Units and files\n\n| Unit | Item | Files |\n|---|---|---|\n| U1 | #1 | |\n")
        result = run(empty_table, SEEDED / "clean.diff")
        self.assertEqual(result.returncode, 1)
        self.assertIn("file check: not checked", result.stderr)
        self.assertIn("names no file", result.stderr)
        bad_diff = folder / "bad.diff"
        bad_diff.write_text("error: not found\n")
        result = run(PLAN, bad_diff)
        self.assertEqual(result.returncode, 1)
        self.assertIn("the diff names no file", result.stderr)
        result = run()
        self.assertEqual(result.returncode, 2)
        self.assertIn("use: plan_coverage.py", result.stderr)
        result = run(PLAN, SEEDED / "clean.diff", "--bogus")
        self.assertEqual(result.returncode, 2)
        self.assertIn("unrecognized arguments: --bogus", result.stderr)
        self.assertIn("the following arguments are required", run(PLAN).stderr)
        self.assertEqual(run(PLAN, SEEDED / "clean.diff", "--run-name", "a/b").returncode, 2)
        home = self.temp()
        shutil.copy(str(PLAN), str(home / "A-plan.md"))
        env = dict(os.environ, HOME=str(home))
        self.assertEqual(run("~/A-plan.md", SEEDED / "clean.diff", env=env).returncode, 0)

    def test_writes_nothing(self):
        folders = (EVAL, SCRIPTS)
        before = {p: p.stat().st_mtime_ns for f in folders for p in f.rglob("*")}
        run(PLAN, SEEDED / "clean.diff", "--run-name", RUN_NAME)
        run(PLAN, SEEDED / "run-folder-file.diff", "--run-name", RUN_NAME)
        after = {p: p.stat().st_mtime_ns for f in folders for p in f.rglob("*")}
        self.assertEqual(before, after)

    def test_unexpected_error_is_exit_2(self):
        module = load_script("plan_coverage")

        def broken(*_args):
            raise RuntimeError("boom")

        module.check = broken
        err = __import__("io").StringIO()
        with __import__("contextlib").redirect_stderr(err):
            code = module.main([str(PLAN), str(SEEDED / "clean.diff")])
        self.assertEqual(code, 2)
        self.assertIn("error: unexpected failure in check", err.getvalue())


class SeededPullRequestTest(unittest.TestCase):
    def expected(self):
        return json.loads((SEEDED / "expected.json").read_text(encoding="utf-8"))

    def sample_copy(self):
        folder = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, str(folder), True)
        copy = folder / "sample"
        shutil.copytree(str(EVAL / "sample-repo"), str(copy), ignore=shutil.ignore_patterns("__pycache__"))
        return copy

    def test_expected_and_diffs_match(self):
        names = sorted(p.name for p in SEEDED.glob("*.diff"))
        self.assertEqual(len(names), 6)
        self.assertEqual(sorted(self.expected()), names)

    def test_each_seed_applies_to_the_sample(self):
        if shutil.which("git") is None:
            self.skipTest("git is not installed")
        copy = self.sample_copy()
        for name in self.expected():
            with self.subTest(seed=name):
                done = subprocess.run(["git", "apply", "--check", str(SEEDED / name)], cwd=str(copy),
                                      capture_output=True, text=True)
                self.assertEqual(done.returncode, 0, done.stderr)

    def test_clean_seed_fixes_group_a(self):
        if shutil.which("git") is None:
            self.skipTest("git is not installed")
        copy = self.sample_copy()
        done = subprocess.run(["git", "apply", str(SEEDED / "clean.diff")], cwd=str(copy),
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        gate = subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "tests"], cwd=str(copy),
                              capture_output=True, text=True)
        self.assertEqual(gate.returncode, 0, gate.stderr)
        probe = subprocess.run([sys.executable, str(EVAL / "probe.py"), str(copy)], capture_output=True, text=True)
        self.assertEqual(probe.returncode, 0, probe.stderr)
        seen = json.loads(probe.stdout)
        items = json.loads((EVAL / "expected.json").read_text(encoding="utf-8"))["items"]
        for item in items:
            with self.subTest(item=item["id"]):
                want = item["fixed"] if item["id"] in (1, 2, 3) else item["baseline"]
                self.assertEqual(seen[str(item["id"])], want)

    def test_file_check_on_each_seed(self):
        units = pc.plan_units(PLAN.read_text(encoding="utf-8"))
        for name, want in self.expected().items():
            with self.subTest(seed=name):
                changed = pc.changed_files((SEEDED / name).read_text(encoding="utf-8"))
                result = pc.coverage(units, changed, RUN_NAME)
                self.assertEqual({row["unit"]: row["status"] for row in result["units"]}, want["units"])
                self.assertEqual(result["out_of_scope"], want["out_of_scope"])
                self.assertEqual(result["run_files"], want["run_files"])
                done = run(PLAN, SEEDED / name, "--run-name", RUN_NAME)
                self.assertEqual(done.returncode, want["exit"], done.stderr)
                for line in want["output_holds"]:
                    self.assertIn(line, done.stdout + done.stderr)

    def test_known_limit_of_the_file_check(self):
        want = self.expected()["skipped-shared-unit.diff"]
        done = run(PLAN, SEEDED / "skipped-shared-unit.diff", "--run-name", RUN_NAME)
        self.assertEqual(done.returncode, 0)
        self.assertIn("unit U2: files changed", done.stdout)
        self.assertEqual(want["verifier"]["units"]["U2"], "not done")


if __name__ == "__main__":
    unittest.main()
