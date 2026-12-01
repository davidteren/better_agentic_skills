"""Free checks of the sample project and the fixture run folder (evals/orchestration/). No model starts."""

import json
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from script_loader import ROOT, SCRIPTS, load_script  # noqa: E402

handback = load_script("handback")
runs_cost = load_script("runs_cost")
runstate = load_script("runstate")

EVAL = ROOT / "evals" / "orchestration"
SAMPLE = EVAL / "sample-repo"
PROBE = EVAL / "probe.py"
RUN = EVAL / "run-folders" / "myapp" / "2026-02-01-sample"
T = ROOT / "plugins" / "ba-orchestration" / "skills" / "ba-orchestration-prepare" / "references" / "templates"


def expected():
    return json.loads((EVAL / "expected.json").read_text(encoding="utf-8"))


def sample_copy(test):
    folder = Path(tempfile.mkdtemp()).resolve()
    test.addCleanup(shutil.rmtree, str(folder), True)
    copy = folder / "sample"
    shutil.copytree(str(SAMPLE), str(copy), ignore=shutil.ignore_patterns("__pycache__"))
    return copy


def run_probe(*args):
    return subprocess.run([sys.executable, str(PROBE)] + [str(a) for a in args],
                          capture_output=True, text=True)


def run_gate(copy):
    words = shlex.split(expected()["gate"])
    if words[0] == "python3":
        words = [sys.executable, "-B"] + words[1:]
    return subprocess.run(words, cwd=str(copy), capture_output=True, text=True)


def file_list(folder):
    return sorted(str(p.relative_to(folder)) for p in folder.rglob("*") if "__pycache__" not in p.parts)


def table_after(text, heading):
    """Rows (lists of cells) of the first table after the heading, without the header and the rule."""
    lines = text.splitlines()
    start = lines.index(heading)
    rows = []
    for line in lines[start + 1:]:
        if line.startswith("## "):
            break
        if line.startswith("|"):
            rows.append([cell.strip() for cell in line.strip().strip("|").split("|")])
    return rows[2:]


def headings(text):
    return [line for line in text.splitlines() if line.startswith("## ")]


class SampleProjectTest(unittest.TestCase):
    def test_expected_has_6_to_10_known_items(self):
        items = expected()["items"]
        self.assertTrue(6 <= len(items) <= 10)
        self.assertEqual(len({item["id"] for item in items}), len(items))
        for item in items:
            for key in ("title", "group", "files", "baseline", "fixed"):
                self.assertIn(key, item)
            self.assertNotEqual(item["baseline"], item["fixed"], item["id"])

    def test_each_item_has_a_text(self):
        items = expected()["items"]
        names = {"item-%d.md" % item["id"] for item in items}
        self.assertEqual({p.name for p in (EVAL / "items").iterdir()}, names)
        for name in names:
            text = (EVAL / "items" / name).read_text(encoding="utf-8")
            for heading in ("## What", "## Why", "## How"):
                self.assertIn(heading, text, name)

    def test_item_files_exist_in_the_sample(self):
        for item in expected()["items"]:
            for path in item["files"]:
                self.assertTrue((SAMPLE / path).is_file(), path)

    def test_sample_gate_passes(self):
        done = run_gate(sample_copy(self))
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_each_defect_is_real_at_the_baseline(self):
        done = run_probe(sample_copy(self))
        self.assertEqual(done.returncode, 0, done.stderr)
        seen = json.loads(done.stdout)
        for item in expected()["items"]:
            with self.subTest(item=item["id"]):
                self.assertEqual(seen[str(item["id"])], item["baseline"])

    def test_probe_exit_codes(self):
        done = run_probe(EVAL / "no-such-folder")
        self.assertEqual(done.returncode, 2)
        self.assertIn("use: probe.py", done.stderr)
        self.assertIn("not a folder: ", done.stderr)
        self.assertIn("got 0 arguments", subprocess.run([sys.executable, str(EVAL / "probe.py")],
                                                        capture_output=True, text=True).stderr)
        copy = sample_copy(self)
        before = file_list(copy)
        self.assertEqual(run_probe(copy).returncode, 0)
        self.assertEqual(file_list(copy), before)
        (copy / "myapp" / "invoice.py").unlink()
        done = run_probe(copy)
        self.assertEqual(done.returncode, 1)
        self.assertIn("the sample did not load", done.stderr)
        self.assertIn("ImportError: cannot import name 'invoice'", done.stderr)
        broken = sample_copy(self)
        with (broken / "myapp" / "invoice.py").open("a", encoding="utf-8") as handle:
            handle.write("raise RuntimeError('broken on purpose')\n")
        done = run_probe(broken)
        self.assertEqual(done.returncode, 1)
        self.assertRegex(done.stderr, r"RuntimeError: broken on purpose \(myapp/invoice\.py, line \d+\)")

    def test_two_groups_conflict(self):
        groups = {}
        for item in expected()["items"]:
            for path in item["files"]:
                groups.setdefault(path, set()).add(item["group"])
        shared = {path: sorted(names) for path, names in groups.items() if len(names) > 1}
        self.assertEqual(shared, expected()["shared_files"])
        self.assertEqual(shared["myapp/formatting.py"], ["A", "B"])


class FixtureRunFolderTest(unittest.TestCase):
    def test_worklist_groups_match_the_items(self):
        groups, skipped = runs_cost.worklist_groups(RUN / "WORKLIST.md")
        self.assertEqual(skipped, 0)
        self.assertEqual(sorted(groups), ["A", "B", "C", "D"])
        counts = {}
        for item in expected()["items"]:
            counts[item["group"]] = counts.get(item["group"], 0) + 1
        for name, group in groups.items():
            self.assertEqual(group["items"], counts[name], name)
            self.assertFalse(group["merged"], name)

    def test_worklist_names_each_shared_file(self):
        text = (RUN / "WORKLIST.md").read_text(encoding="utf-8")
        rows = table_after(text, "## Files that more than one group changes")
        found = {row[0].strip("`"): [g.strip() for g in row[1].split(",")] for row in rows}
        self.assertEqual(found, expected()["shared_files"])

    def test_worklist_follows_the_template(self):
        template = (T / "WORKLIST.md").read_text(encoding="utf-8")
        fixture = (RUN / "WORKLIST.md").read_text(encoding="utf-8")
        header = "| Order | Group | Items |"
        self.assertEqual([l for l in fixture.splitlines() if l.startswith(header)],
                         [l for l in template.splitlines() if l.startswith(header)])
        self.assertEqual(headings(fixture), headings(template))
        self.assertNotIn("<", fixture)
        status_line = next(l for l in template.splitlines() if l.startswith("Status values:"))
        allowed = {word.split()[0] for word in re.findall(r"`([^`]+)`", status_line)}
        for row in table_after(fixture, "## Groups, in build order"):
            self.assertIn(row[-1].split()[0], allowed, row[-1])

    def test_hand_back_records_are_valid(self):
        files = sorted((RUN / "returns").glob("*.json"))
        for path in files:
            role, errors = handback.check_record(json.loads(path.read_text(encoding="utf-8")))
            self.assertEqual(errors, [], path.name)
        lines = (RUN / "runs.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), len(files))
        for line in lines:
            role, errors = handback.check_record(json.loads(line))
            self.assertEqual(errors, [], line)

    def test_plan_is_ready(self):
        self.assertEqual(handback.plan_ready(RUN / "plans" / "A-plan.md",
                                             RUN / "reports" / "A-fit-validate-plan.md"), ("go", []))

    def test_state_lines(self):
        lines = runstate.status_lines(RUN, datetime(2026, 2, 1, 12, 0, tzinfo=timezone.utc))
        self.assertEqual(lines[0], "lock: none")
        self.assertTrue(any(l.startswith("helper: A planner done") and l.endswith("-> skip") for l in lines))
        self.assertTrue(any(l.startswith("helper: A builder done pr #1") and l.endswith("-> skip") for l in lines))
        self.assertFalse(any(l.endswith("-> continue") for l in lines))

    def test_cost_report(self):
        done = subprocess.run([sys.executable, str(SCRIPTS / "runs_cost.py"), str(EVAL / "run-folders")],
                              capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("== myapp/2026-02-01-sample", done.stdout)
        self.assertIn("lines: 2", done.stdout)
        self.assertIn("no group is merged in WORKLIST.md", done.stdout)

    def test_no_private_paths(self):
        for path in EVAL.rglob("*"):
            if path.is_file() and "__pycache__" not in path.parts:
                text = path.read_text(encoding="utf-8", errors="replace")
                self.assertNotIn("/Users/", text, path)
                self.assertNotIn("/home/", text, path)


if __name__ == "__main__":
    unittest.main()
