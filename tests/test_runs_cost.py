"""Check the cost report (plugins/ba-orchestration/scripts/runs_cost.py) and the cost rule text."""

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

runs_cost = load_script("runs_cost")

P = ROOT / "plugins" / "ba-orchestration"
T = P / "skills" / "ba-orchestration-prepare" / "references" / "templates"
SCRIPT = SCRIPTS / "runs_cost.py"
ORCH = ROOT / "tests" / "fixtures" / "orchestration"
NEW = ORCH / "myapp" / "2026-01-15-billing-fixes"
OLD = ORCH / "myapp" / "2026-01-10-old-shape"


def run(*args, cwd=None, env=None):
    return subprocess.run([sys.executable, str(SCRIPT)] + [str(a) for a in args],
                          capture_output=True, text=True, cwd=cwd, env=env)


def summary_for(folder):
    records, _bad = runs_cost.read_lines(folder / "runs.jsonl")
    groups, _skipped = runs_cost.worklist_groups(folder / "WORKLIST.md")
    return runs_cost.summarise(records, groups)


class RunsCostTest(unittest.TestCase):
    def temp(self):
        folder = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, str(folder), True)
        return folder

    def test_finds_both_runs(self):
        found = runs_cost.find_runs([ORCH])
        self.assertEqual(found, sorted([(OLD / "runs.jsonl").resolve(), (NEW / "runs.jsonl").resolve()]))

    def config_env(self, text):
        xdg = self.temp()
        (xdg / "ba-orchestration").mkdir()
        (xdg / "ba-orchestration" / "config.yml").write_text(text, encoding="utf-8")
        return dict(os.environ, XDG_CONFIG_HOME=str(xdg))

    def test_no_folder_reads_the_configured_folder(self):
        result = run(cwd=self.temp(), env=self.config_env("orchestration_folder: %s\n" % ORCH))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("myapp/2026-01-15-billing-fixes", result.stdout)

    def test_no_folder_with_a_bad_config(self):
        result = run(cwd=self.temp(), env=self.config_env("orchestration_folder: relative\n"))
        self.assertEqual(result.returncode, 2)
        self.assertIn("config.yml:1:", result.stderr)

    def test_new_shape_run(self):
        summary = summary_for(NEW)
        counts = summary["counts"]
        self.assertEqual((counts["lines"], counts["by_orchestrator"], counts["with_tokens"], counts["partial"]),
                         (4, 1, 3, 1))
        total = summary["total"]
        self.assertEqual((total["context_tokens"], total["tool_uses"], total["minutes"]), (560000, 250, 165.0))
        self.assertNotIn("with_tokens", total)
        largest = [(r["group"], r["role"], r["context_tokens"]) for r in summary["largest"]]
        self.assertEqual(largest, [("A", "builder", 260000), ("A", "planner", 180000), ("B", "builder", 120000)])
        self.assertEqual(summary["per_item"], [
            {"group": "A", "items": 2, "context_tokens": 220000, "tool_uses": 100, "minutes": 57.5,
             "billed_input_tokens": 75, "billed_cache_read_tokens": 4000000,
             "billed_cache_write_tokens": 140000, "billed_output_tokens": 19500}])
        text = runs_cost.report((NEW / "runs.jsonl").resolve())
        self.assertIn("run total: context_tokens 560000 (from 3 of 4 lines) | tool_uses 250 | minutes 165.0", text)
        self.assertIn("not merged, left out: B", text)
        self.assertIn("billed total: input 150 | cache_read 8000000 | cache_write 280000 | output 39000"
                      " (from 2 of 4 lines)", text)
        self.assertNotIn("resumed helper", text)
        self.assertIn(runs_cost.NOTE, text)

    def billed_block(self, text, title):
        lines = text.splitlines()
        start = lines.index(title)
        end = next((i for i in range(start + 1, len(lines)) if not lines[i].strip()), len(lines))
        return [line.split() for line in lines[start + 1:end]]

    def test_billed_tables(self):
        text = runs_cost.report((NEW / "runs.jsonl").resolve())
        rows = self.billed_block(text, "billed tokens per helper:")
        self.assertEqual(rows[0], ["group", "role", "model", "turns", "child_agents",
                                   "input", "cache_read", "cache_write", "output"])
        body = [r for r in rows[1:] if not set(r[0]) <= {"-"}]
        self.assertEqual(body, [
            ["A", "planner", "Fable", "5.2", "40", "1", "50", "2000000", "80000", "9000"],
            ["A", "builder", "Opus", "5.5", "90", "2", "100", "6000000", "200000", "30000"],
            ["B", "planner", "Fable", "5.2", "-", "-", "-", "-", "-", "-"],
            ["B", "builder", "Opus", "5.5", "-", "-", "-", "-", "-", "-"]])
        rows = self.billed_block(text, "billed tokens per merged item:")
        self.assertEqual(rows[0], ["group", "items", "input", "cache_read", "cache_write", "output"])
        self.assertIn(["A", "2", "75", "4000000", "140000", "19500"], rows)

    def run_lines(self, records):
        folder = self.temp()
        (folder / "runs.jsonl").write_text("".join(json.dumps(r) + "\n" for r in records))
        return summary_for(folder), runs_cost.report((folder / "runs.jsonl").resolve())

    def line(self, helper_id, billed, partial=False):
        record = {"group": "A", "role": "builder", "model": "Opus 5.5", "helper_id": helper_id,
                  "partial": partial, "turns": None, "child_agents": None}
        for key, value in zip(runs_cost.BILLED, billed or (None,) * 4):
            record[key] = value
        return record

    def test_a_resumed_helper_counts_its_last_line(self):
        summary, text = self.run_lines([self.line("h1", (1, 10, 2, 3), partial=True),
                                        self.line("h1", (5, 50, 6, 7))])
        self.assertEqual(summary["billed_total"], dict(zip(runs_cost.BILLED, (5, 50, 6, 7))))
        self.assertEqual(len([r for r in summary["rows"] if r["counted"]]), 1)
        self.assertEqual(len(self.billed_block(text, "billed tokens per helper:")), 2)
        self.assertIn("(from 1 of 1 lines) | earlier lines of a resumed helper left out: 1", text)
        self.assertIn("| includes earlier lines of a resumed helper: 1", text)

    def test_a_later_line_without_numbers_does_not_hide_the_numbers(self):
        summary, _text = self.run_lines([self.line("h1", (1, 10, 2, 3)), self.line("h1", None)])
        self.assertEqual(summary["billed_total"], dict(zip(runs_cost.BILLED, (1, 10, 2, 3))))

    def test_lines_without_a_helper_id_all_count(self):
        summary, _text = self.run_lines([self.line(None, (1, 10, 2, 3)), self.line(None, (1, 10, 2, 3))])
        self.assertEqual(summary["billed_total"], dict(zip(runs_cost.BILLED, (2, 20, 4, 6))))
        self.assertEqual(summary["counts"]["repeat_helpers"], 0)

    def test_old_shape_run(self):
        text = runs_cost.report((OLD / "runs.jsonl").resolve())
        counts = text.splitlines()[1]
        self.assertTrue(counts.startswith("lines: 2"), counts)
        self.assertIn("unreadable: 1 (line 3)", counts)
        self.assertIn("with context_tokens: 0", counts)
        self.assertIn("none (no line has context_tokens)", text)
        self.assertIn("run total: context_tokens - (from 0 of 2 lines)", text)
        self.assertIn("no WORKLIST.md beside this runs.jsonl", text)
        self.assertIn("billed tokens per helper: none (no line has them)", text)
        self.assertIn("billed total: input - | cache_read - | cache_write - | output - (from 0 of 2 lines)", text)
        self.assertNotIn("billed tokens per merged item:", text)

    def test_worklist_reader(self):
        groups, skipped = runs_cost.worklist_groups(NEW / "WORKLIST.md")
        self.assertEqual(groups["A"], {"merged": True, "items": 2, "status": "merged (2026-01-15 16:00)",
                                       "title": "Invoice totals"})
        self.assertEqual(groups["B"], {"merged": False, "items": 1, "status": "pr-open #13", "title": "Export"})
        self.assertFalse(groups["C"]["merged"])
        self.assertFalse(groups["D"]["merged"])
        self.assertEqual(skipped, 0)
        folder = self.temp()
        text = (NEW / "WORKLIST.md").read_text().replace("| Items |", "| Issues |")
        text = text.replace("| 4 | D Reports", "| 5 | E |\n| 4 | D Reports")
        (folder / "WORKLIST.md").write_text(text)
        groups, skipped = runs_cost.worklist_groups(folder / "WORKLIST.md")
        self.assertIn("A", groups)
        self.assertEqual(skipped, 1)
        (folder / "WORKLIST.md").write_text(
            "| Group | Items | Status |\n|---|---|---|\n| X Sync | ABC-12, ABC-13 | merged |\n")
        groups, _ = runs_cost.worklist_groups(folder / "WORKLIST.md")
        self.assertIsNone(groups["X"]["items"])

    def test_group_id_title_split(self):
        folder = self.temp()
        (folder / "WORKLIST.md").write_text(
            "| Group | Items | Status |\n|---|---|---|\n| A: Review gate | #1 | **Blocked: PR** |\n"
            "| 20-B `x` verdicts | #2 | todo |\n| C | #3 | todo |\n")
        groups, _ = runs_cost.worklist_groups(folder / "WORKLIST.md")
        self.assertEqual(groups["A"]["title"], "Review gate")
        self.assertEqual(groups["A"]["status"], "Blocked: PR")
        self.assertEqual(groups["20-B"]["title"], "`x` verdicts")
        self.assertIsNone(groups["C"]["title"])

    def test_report_unchanged_for_the_sample_run(self):
        # Guards the worklist_groups change: the old keys drive the report exactly as before.
        result = run(ROOT / "evals" / "orchestration" / "run-folders")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("run total: context_tokens 150000 (from 2 of 2 lines) | tool_uses 65 | minutes 40.0",
                      result.stdout)
        self.assertIn("per merged item: no group is merged in WORKLIST.md", result.stdout)

    def test_items_come_from_items_closed(self):
        records = [{"group": "A", "role": "builder", "items_closed": ["#1", "#2", "#3", "#4"],
                    "context_tokens": 400000}]
        summary = runs_cost.summarise(records, {"A": {"merged": True, "items": 2}})
        self.assertEqual(summary["per_item"][0]["items"], 4)
        self.assertEqual(summary["per_item"][0]["context_tokens"], 100000)

    def test_items_unknown(self):
        records = [{"group": "X", "role": "builder", "items_closed": [], "context_tokens": 1000}]
        summary = runs_cost.summarise(records, {"X": {"merged": True, "items": None}})
        row = summary["per_item"][0]
        self.assertEqual((row["context_tokens"], row["tool_uses"], row["minutes"]), (None, None, None))
        text = runs_cost.render("myapp/run", summary, [], 0)
        self.assertIn("items unknown for: X", text)
        self.assertRegex(text, r"\nX\s+-\s+-\s+-\s+-")

    def test_command(self):
        result = run(ORCH)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("== myapp/2026-01-15-billing-fixes", result.stdout)
        self.assertIn("== myapp/2026-01-10-old-shape", result.stdout)
        self.assertIn(runs_cost.NOTE, result.stdout)
        empty = run(self.temp())
        self.assertEqual(empty.returncode, 1)
        self.assertIn("no runs.jsonl under", empty.stderr)
        gone = run(ORCH / "no-such-folder")
        self.assertEqual(gone.returncode, 2)
        self.assertIn("not a folder", gone.stderr)

    def test_an_unreadable_run_does_not_stop_the_report(self):
        folder = self.temp()
        (folder / "a-bad").mkdir()
        (folder / "a-bad" / "runs.jsonl").write_bytes(b"\xff\xfe not text")
        shutil.copytree(str(NEW), str(folder / "b-good"))
        result = run(folder)
        self.assertEqual(result.returncode, 2, result.stderr)
        self.assertIn("unreadable: ", result.stdout)
        self.assertIn("run total: context_tokens 560000", result.stdout)
        self.assertIn("1 runs.jsonl could not be read", result.stderr)
        self.assertNotIn("unexpected failure", result.stderr)

    def test_dot_as_the_folder(self):
        result = run(".", cwd=NEW)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("== myapp/2026-01-15-billing-fixes", result.stdout)
        self.assertRegex(result.stdout, r"\nA\s+2\s+220000\s+100\s+57\.5")

    def test_writes_nothing(self):
        before = {p: p.stat().st_mtime_ns for p in ORCH.rglob("*")}
        run(ORCH)
        after = {p: p.stat().st_mtime_ns for p in ORCH.rglob("*")}
        self.assertEqual(before, after)


def section(text, heading):
    lines = text.splitlines()
    start = lines.index(heading)
    out = []
    for line in lines[start + 1:]:
        if line.startswith("## "):
            break
        out.append(line)
    return "\n".join(out)


class CostDocsTest(unittest.TestCase):
    def test_rule_text_is_present(self):
        rules = (T / "RULES.md").read_text()
        self.assertIn("## Triage file (builder)", rules)
        self.assertIn("150,000", section(rules, "## Triage file (builder)"))
        worklist = (T / "WORKLIST.md").read_text()
        budget = section(worklist, "## Budget")
        for row in ("| One planner |", "| One builder |", "| The whole run |"):
            self.assertIn(row, budget)
        retro = (T / "RETRO.md").read_text()
        self.assertIn("Cost per merged item", retro)
        self.assertIn("The three most expensive helpers", retro)
        runs = section((P / "docs" / "FILES.md").read_text(), "## `runs.jsonl`")
        for name in ("context_tokens", "tool_uses", "turns", "duration_ms", "partial"):
            self.assertIn(name, runs)


if __name__ == "__main__":
    unittest.main()
