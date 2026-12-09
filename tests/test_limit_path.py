"""Check the usage-limit path of a run: the `runstate.py limit` command, the status line and a fixture walk."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from script_loader import ROOT, SCRIPTS, load_script  # noqa: E402

runstate = load_script("runstate")

FIXTURE = ROOT / "tests" / "fixtures" / "limit"
RUN_NAME = "2026-03-02-limit-stop"
NOW = datetime(2026, 3, 2, 10, 5, tzinfo=timezone.utc)
UNTIL = "2026-03-07T08:00:00Z"
AFTER = datetime(2026, 3, 7, 9, 0, tzinfo=timezone.utc)


def script(name, *args):
    return subprocess.run([sys.executable, str(SCRIPTS / name)] + [str(a) for a in args],
                          capture_output=True, text=True)


class LimitPathTest(unittest.TestCase):
    def setUp(self):
        folder = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, str(folder), True)
        self.root = folder / "orchestration"
        shutil.copytree(str(FIXTURE), str(self.root))
        self.run_folder = self.root / "myapp" / RUN_NAME
        self.queue = self.root / "QUEUE.md"

    def row(self, run_cell):
        return [line for line in self.queue.read_text().splitlines() if "`%s`" % run_cell in line]

    def limit(self, message="limit\nreached"):
        return runstate.write_limit(self.run_folder, UNTIL, "Fable 5.2", message, NOW)

    def test_limit_writes_the_state_and_the_queue_row(self):
        before = self.queue.read_text().splitlines()
        code, text = self.limit()
        self.assertEqual(code, 0, text)
        data = json.loads((self.run_folder / "LIMIT").read_text())["Fable 5.2"]
        self.assertEqual((data["model"], data["until"], data["message"]), ("Fable 5.2", UNTIL, "limit reached"))
        self.assertEqual(data["written_at"], "2026-03-02T10:05:00Z")
        last = (self.run_folder / "STATE.md").read_text().splitlines()[-1]
        self.assertIn("Usage limit", last)
        self.assertIn(UNTIL, last)
        after = self.queue.read_text().splitlines()
        row = self.row(RUN_NAME)[0]
        self.assertIn("waiting (limit until 2026-03-07T08:00:00Z)", row)
        self.assertIn("Fable 5.2 is limited until 2026-03-07T08:00:00Z", row)
        self.assertIn("(three groups)", row)
        changed = [i for i, (old, new) in enumerate(zip(before, after)) if old != new]
        self.assertEqual(len(before), len(after))
        self.assertEqual([after[i] for i in changed], [row])

    def test_status_shows_the_wait_and_nothing_after_the_reset(self):
        self.limit()
        lines = [line for line in runstate.status_lines(self.run_folder, NOW) if line.startswith("limit:")]
        self.assertEqual(len(lines), 1)
        self.assertTrue(lines[0].startswith("limit: Fable 5.2 until"), lines[0])
        self.assertIn("(limit reached)", lines[0])
        self.assertTrue(lines[0].endswith("-> wait"), lines[0])
        later = runstate.status_lines(self.run_folder, AFTER)
        self.assertFalse([line for line in later if line.startswith("limit:")])
        self.assertTrue((self.run_folder / "LIMIT").exists())
        (self.run_folder / "LIMIT").unlink()
        self.assertFalse([line for line in runstate.status_lines(self.run_folder, NOW) if line.startswith("limit:")])

    def test_a_limit_on_the_fallback_model_keeps_the_first_limit(self):
        self.limit()
        later = "2026-03-08T08:00:00Z"
        code, text = runstate.write_limit(self.run_folder, later, "Opus 5.5", "fallback limit", NOW)
        self.assertEqual(code, 0, text)
        data = json.loads((self.run_folder / "LIMIT").read_text())
        self.assertEqual((data["Fable 5.2"]["until"], data["Opus 5.5"]["until"]), (UNTIL, later))
        lines = [line for line in runstate.status_lines(self.run_folder, NOW) if line.startswith("limit:")]
        self.assertEqual(len(lines), 2, lines)
        self.assertTrue(lines[0].startswith("limit: Fable 5.2 until " + UNTIL), lines)
        self.assertTrue(lines[1].startswith("limit: Opus 5.5 until " + later), lines)
        # After the first reset only the fallback limit holds.
        lines = [line for line in runstate.status_lines(self.run_folder, AFTER) if line.startswith("limit:")]
        self.assertEqual(len(lines), 1, lines)
        self.assertIn("Opus 5.5", lines[0])
        # A new limit on the same model replaces that entry only.
        runstate.write_limit(self.run_folder, "2026-03-09T08:00:00Z", "Fable 5.2", "again", NOW)
        data = json.loads((self.run_folder / "LIMIT").read_text())
        self.assertEqual((data["Fable 5.2"]["until"], data["Opus 5.5"]["until"]), ("2026-03-09T08:00:00Z", later))

    def test_an_unreadable_limit_file_is_named(self):
        for text in ("{", json.dumps({"model": "Fable 5.2", "until": "tomorrow"})):
            (self.run_folder / "LIMIT").write_text(text)
            lines = runstate.status_lines(self.run_folder, NOW)
            self.assertTrue([line for line in lines if line.startswith("limit: unreadable")], lines)
            result = script("runstate.py", "status", self.run_folder)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("limit: unreadable", result.stdout)

    def test_a_missing_queue_row_still_writes_the_state(self):
        text = self.queue.read_text()
        row = self.row(RUN_NAME)[0]
        for queue_text in (text.replace(row + "\n", ""), text.replace(row + "\n", row + "\n" + row + "\n")):
            self.queue.write_text(queue_text)
            code, message = self.limit()
            self.assertEqual(code, 1)
            self.assertIn("Set the row by hand", message)
            self.assertIn("Do not run this command again", message)
            self.assertTrue((self.run_folder / "LIMIT").exists())
            self.assertIn("Usage limit", (self.run_folder / "STATE.md").read_text())
            (self.run_folder / "LIMIT").unlink()

    def test_a_bad_reset_time_writes_nothing(self):
        for until in ("tomorrow", "2020-01-01T00:00:00Z"):
            result = script("runstate.py", "limit", self.run_folder, "--until", until, "--model", "Fable 5.2")
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertFalse((self.run_folder / "LIMIT").exists())

    def test_resume_takes_the_finished_plan_and_plans_the_next_group(self):
        self.assertEqual(self.limit()[0], 0)
        lines = runstate.status_lines(self.run_folder, AFTER)
        self.assertFalse([line for line in lines if line.startswith("limit:")])
        helpers = [line.split() for line in lines if line.startswith("helper: ")]
        self.assertEqual([(words[1], words[2], words[-1]) for words in helpers],
                         [("A", "planner", "continue"), ("B", "planner", "continue")])
        plans, reports = self.run_folder / "plans", self.run_folder / "reports"
        to_plan = []
        for _helper, group, _role, *_rest in helpers:
            args = [plans / ("%s-plan.md" % group)]
            report = reports / ("%s-fit-validate-plan.md" % group)
            if report.exists():
                args += ["--validate-report", report]
            ready = script("handback.py", "plan-ready", *args)
            if ready.returncode != 0:
                self.assertEqual(ready.returncode, 1, ready.stderr)
                to_plan.append(group)
                continue
            verdict = ready.stdout.strip()
            self.assertTrue(verdict.startswith("ready: "), verdict)
            record = script("handback.py", "record-missing", self.run_folder, "--group", group, "--role", "planner",
                            "--model", "Fable 5.2", "--effort", "high",
                            "--outcome", "plan finished before the limit stop",
                            "--plan-path", "plans/%s-plan.md" % group,
                            "--verdict", verdict[len("ready: "):], "--complete")
            self.assertEqual(record.returncode, 0, record.stderr)
        runs = [json.loads(line) for line in (self.run_folder / "runs.jsonl").read_text().splitlines() if line]
        self.assertEqual([(line["group"], line["verdict"], line["partial"]) for line in runs],
                         [("A", "go without #204", False)])
        self.assertEqual(to_plan, ["B"])

    def test_the_full_limit_message_is_kept(self):
        message = "You have reached the usage limit. " * 12
        self.assertEqual(self.limit(message)[0], 0)
        data = json.loads((self.run_folder / "LIMIT").read_text())["Fable 5.2"]
        self.assertEqual(data["message"], message.strip())
        self.assertGreater(len(data["message"]), 200)

    def test_a_queue_that_cannot_be_read_gives_the_hand_set_path(self):
        self.queue.write_bytes(b"\xff\xfe not text")
        code, message = self.limit()
        self.assertEqual(code, 1, message)
        self.assertIn("QUEUE.md cannot be read", message)
        self.assertIn('Start after "Fable 5.2 is limited until %s"' % UNTIL, message)
        self.assertTrue((self.run_folder / "LIMIT").exists())


PLUGIN = ROOT / "plugins" / "ba-orchestration"
SKILLS = PLUGIN / "skills"
TEMPLATES = SKILLS / "ba-orchestration-prepare" / "references" / "templates"
RUN_FILES = [TEMPLATES / "ORCHESTRATOR.main-branch.md", TEMPLATES / "ORCHESTRATOR.integration-branch.md"]
FILES_DOC = PLUGIN / "docs" / "FILES.md"


def flat(path):
    return " ".join(path.read_text().split())


def limit_steps(path):
    lines = path.read_text().splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith("- **If the usage limit stops a helper,**"))
    end = next(i for i in range(start + 1, len(lines)) if lines[i].startswith("- ") or lines[i].startswith("#"))
    return "\n".join(lines[start:end])


class LimitRuleTextTest(unittest.TestCase):
    def test_two_planners_and_never_two_runs(self):
        for path in RUN_FILES:
            text = flat(path)
            for phrase in ("Run at most two planners at the same time", "Never plan while another run plans",
                           "Plan the risky groups first",                            "A usage limit is for the whole account",
                           "releases its lock", "-> wait"):
                self.assertIn(phrase, text, path.name)
        paths = list(TEMPLATES.rglob("*.md")) + [SKILLS / "ba-orchestration-prepare" / "SKILL.md", FILES_DOC]
        for path in paths:
            text = flat(path).lower()
            self.assertNotIn("three planners", text, path.name)
            self.assertNotIn("at most three", text, path.name)

    def test_the_limit_stop_steps_are_the_same_in_both_run_files(self):
        main, integration = (limit_steps(path) for path in RUN_FILES)
        self.assertEqual(main, integration)
        for phrase in ("runstate.py limit", "waiting (limit until <date>)", "plan-ready", "end the turn",
                       'stopped --note "usage limit"'):
            self.assertIn(phrase, main)

    def test_the_worklist_has_the_fallback_column(self):
        self.assertIn("| Plan fallback | Status |", (TEMPLATES / "WORKLIST.md").read_text())
        self.assertTrue([line for line in FILES_DOC.read_text().splitlines() if line.startswith("| Plan fallback |")])

    def test_the_retro_asks_for_the_limit_cost(self):
        self.assertIn("how many hours did the limit cost?", (TEMPLATES / "RETRO.md").read_text())

    def test_the_skills_name_the_limit_wait(self):
        run = flat(SKILLS / "ba-orchestration-run" / "SKILL.md")
        status = flat(SKILLS / "ba-orchestration-status" / "SKILL.md")
        for text in (run, status):
            self.assertIn("waiting (limit until <date>)", text)
        self.assertIn("waits for the usage limit until <date>", status)
        self.assertIn("rule 7 of `QUEUE.md` allows it", status)
        self.assertIn("A fresh lock wins", status)
        self.assertIn("limit: unreadable", run)
        self.assertIn("step 4 of", run)
        self.assertIn('pass each "(parked)" row', run)
        self.assertIn("steps 3 to 6", run)
        self.assertIn("it prints no `limit:` line", flat(FILES_DOC))


if __name__ == "__main__":
    unittest.main()
