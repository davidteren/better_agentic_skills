"""Check the cost report (plugins/ba-orchestration/scripts/runs_cost.py) and the cost rule text."""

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
            {"group": "A", "items": 2, "context_tokens": 220000, "tool_uses": 100, "minutes": 57.5}])
        text = runs_cost.report((NEW / "runs.jsonl").resolve())
        self.assertIn("run total: context_tokens 560000 (from 3 of 4 lines) | tool_uses 250 | minutes 165.0", text)
        self.assertIn("not merged, left out: B", text)

    def test_a_resumed_helper_counts_one_time(self):
        line = {"group": "A", "role": "builder", "helper_id": "h1"}
        records = [dict(line, context_tokens=100, tool_uses=10, duration_ms=60000),
                   dict(line, context_tokens=150, tool_uses=25, duration_ms=120000),
                   dict(line, context_tokens=None),
                   {"group": "A", "role": "planner", "context_tokens": 5, "tool_uses": 1, "duration_ms": 60000}]
        summary = runs_cost.summarise(records, None)
        self.assertEqual(summary["total"], {"context_tokens": 155, "tool_uses": 26, "minutes": 3.0})
        self.assertEqual([r["context_tokens"] for r in summary["largest"]], [150, 5])
        self.assertEqual((summary["counts"]["lines"], summary["counts"]["repeats"]), (4, 2))
        self.assertIn("(from 2 of 2 helpers)", runs_cost.render("run", summary, [], 0))

    def test_a_new_worklist_names_no_pull_request(self):
        text = (T / "WORKLIST.md").read_text(encoding="utf-8")
        cells = load_script("learn").LISTED.findall(text)
        self.assertIn("`pr-open #N #M`", text)
        self.assertEqual([n for cell in cells for n in re.findall(r"#\d+", cell)], [])

    def test_old_shape_run(self):
        text = runs_cost.report((OLD / "runs.jsonl").resolve())
        counts = text.splitlines()[1]
        self.assertTrue(counts.startswith("lines: 2"), counts)
        self.assertIn("unreadable: 1 (line 3)", counts)
        self.assertIn("with context_tokens: 0", counts)
        self.assertIn("none (no line has context_tokens)", text)
        self.assertIn("run total: context_tokens - (from 0 of 2 lines)", text)
        self.assertIn("no WORKLIST.md beside this runs.jsonl", text)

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

    def test_model_differs(self):
        for asked, ran, differs in (
                ("Fable 5.2", ["claude-fable-5-2"], False),
                ("Opus 5.5", ["claude-opus-5-6"], True),
                ("Opus 5.5", ["claude-opus-5-1"], True),
                ("Sonnet 3.5", ["claude-3-5-sonnet-20241022"], False),
                ("Opus 5.6", ["claude-opus-5-6", "claude-sonnet-5-6"], True),
                ("Opus 5", ["claude-opus-5-5"], True),
                ("Opus 5", ["claude-opus-4-5-20251101"], True),
                ("Opus 5.4", ["claude-opus-4-5"], True),
                ("Opus 5", ["claude-opus-5"], False),
                ("Opus", ["claude-opus-5-6"], False),
                ("Opus 4.5", ["us.anthropic.claude-opus-4-5-20251101-v1:0"], False),
                ("Opus 5.6", ["claude-opus-5-6[1m]"], False),
                (None, ["claude-opus-5-6"], True),
                ("", ["claude-opus-5-6"], True)):
            self.assertIs(runs_cost.model_differs(asked, ran), differs, (asked, ran))

    def test_real_model_block(self):
        ran = ["claude-sonnet-5-6", "claude-opus-5-6"]
        base = {"group": "A", "role": "builder", "model": "Opus 5.6"}
        summary = runs_cost.summarise([
            dict(base, role="planner", ran_models=["claude-opus-5-6"], turns=2),
            dict(base, ran_models=ran, turns=9),
            dict(base),
            dict(base, turns=3),
            dict(base, ran_models=[], turns=None),
            dict(base, ran_models=None),
        ], None)
        self.assertEqual(summary["differs"], [dict(base, ran_models=ran)])
        counts = summary["counts"]
        self.assertEqual((counts["with_ran_models"], counts["no_transcript"], counts["read_no_model"]), (2, 3, 1))
        text = runs_cost.render("myapp/run", summary, [], 0)
        self.assertIn("\nreal model: ran_models on 2 of 6 lines | differs on 1\n"
                      "  A builder: asked Opus 5.6, ran claude-sonnet-5-6, claude-opus-5-6\n"
                      "  not known on 4: no transcript read 3 | transcript read, no model 1\n", text)
        table = [line for line in text.splitlines() if re.match(r"A  +(planner|builder) ", line)]
        self.assertEqual([re.split(r"  +", line)[-1] for line in table],
                         ["claude-opus-5-6", ", ".join(ran), "-", "-", "-", "-"])

    def test_real_model_block_with_each_line_known(self):
        text = runs_cost.render("myapp/run", runs_cost.summarise(
            [{"group": "A", "model": "Opus 5.6", "ran_models": ["claude-opus-5-6"]}], None), [], 0)
        self.assertIn("\nreal model: ran_models on 1 of 1 lines | differs on 0\n\n", text)

    def test_real_model_block_with_no_list(self):
        text = runs_cost.report((NEW / "runs.jsonl").resolve())
        self.assertIn("\nreal model: ran_models on 0 of 4 lines\n  not known on 4: ", text)
        self.assertNotIn("differs on", text)

    def test_orchestrator_sessions_are_apart_from_the_helpers(self):
        groups = {"A": {"merged": True, "items": 1}, "B": {"merged": False, "items": 1}}
        helpers = [{"group": group, "role": role, "model": "Opus 5.6", "written_by": "helper", "partial": False,
                    "context_tokens": tokens, "tool_uses": 5, "duration_ms": 60000}
                   for group, role, tokens in (("A", "planner", 10), ("A", "builder", 30), ("B", "planner", 20))]
        session = {"role": "orchestrator", "model": "Opus 5.6", "effort": "medium", "pr": None, "helper_id": "s1",
                   "turns": 42, "billed_input": 1200, "cache_read_tokens": 900000, "cache_write_tokens": 80000,
                   "ran_models": ["claude-opus-5-6", "claude-sonnet-5-6"]}
        plain = runs_cost.summarise(helpers, groups)
        with_session = runs_cost.summarise([session] + helpers, groups)
        self.assertEqual((plain.pop("orchestrator"), with_session.pop("orchestrator")), ([], [session]))
        self.assertEqual(with_session, plain)
        text = runs_cost.render("myapp/run", dict(plain, orchestrator=[session]), [], 0)
        block = ("orchestrator sessions: 1 (not in the lines count, not in the run total)\n"
                 "  s1 | Opus 5.6, effort medium | ran claude-opus-5-6, claude-sonnet-5-6 | turns 42 | "
                 "billed_input 1200 | cache_read_tokens 900000 | cache_write_tokens 80000 | output_tokens -\n")
        self.assertIn(block, text)
        none = "orchestrator sessions: none recorded\n"
        self.assertEqual(runs_cost.render("myapp/run", dict(plain, orchestrator=[]), [], 0),
                         text.replace(block, none))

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

    def test_real_model_and_orchestrator_text(self):
        for name in ("ORCHESTRATOR.main-branch.md", "ORCHESTRATOR.integration-branch.md"):
            text = (T / name).read_text()
            step = text.split("\n8. ", 1)[1].split("\n9. ", 1)[0]
            self.assertIn("`ran_models` holds the model ids of the transcript", step, name)
            close = section(text, "## Phase 3: close")
            self.assertIn("copy the whole `real model:` block", close, name)
            self.assertIn("record-orchestrator", close, name)
            self.assertIn("Give `unknown` for a model or an effort", close, name)
        self.assertIn("Orchestrator session:", section((T / "RETRO.md").read_text(), "## What cost the most"))
        runs = section((P / "docs" / "FILES.md").read_text(), "## `runs.jsonl`")
        for name in ("`ran_models`", "record-orchestrator", "`real model:`", "`orchestrator sessions:`"):
            self.assertIn(name, runs)


if __name__ == "__main__":
    unittest.main()
