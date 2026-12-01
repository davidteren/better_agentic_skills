"""Check the run state script (plugins/ba-orchestration/scripts/runstate.py) and the state rule text."""

import contextlib
import io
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

P = ROOT / "plugins" / "ba-orchestration"
T = P / "skills" / "ba-orchestration-prepare" / "references" / "templates"
SCRIPT = SCRIPTS / "runstate.py"
FIXTURE = ROOT / "tests" / "fixtures" / "orchestration" / "myapp" / "2026-01-15-billing-fixes"
NOW = datetime(2026, 1, 15, 15, 30, tzinfo=timezone.utc)
STATE_RULE = ("`STATE.md` is a log: the orchestrator adds one line at each state moment, and a full stop block "
              "before it stops for any reason.")


def run(*args, cwd=None):
    return subprocess.run([sys.executable, str(SCRIPT)] + [str(a) for a in args],
                          capture_output=True, text=True, cwd=cwd)


def minutes(n):
    return NOW + timedelta(minutes=n)


class RunMixin:
    def temp(self):
        folder = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, str(folder), True)
        return folder

    def make_run(self):
        folder = self.temp() / "run"
        folder.mkdir()
        (folder / "WORKLIST.md").write_text("")
        return folder

    def copy_fixture(self):
        target = self.temp() / "run"
        shutil.copytree(str(FIXTURE), str(target))
        return target

    def lock(self, folder):
        return json.loads((folder / "LOCK").read_text())


class LockTest(RunMixin, unittest.TestCase):
    def test_age_text(self):
        self.assertEqual(runstate.age_text(240), "4 min")
        self.assertEqual(runstate.age_text(7800), "2 h 10 min")
        self.assertEqual(runstate.age_text(259200), "3 d")
        self.assertEqual(runstate.age_text(-5), "0 min")

    def test_second_start_refuses(self):
        folder = self.make_run()
        self.assertEqual(runstate.acquire(folder, "session-1", NOW)[0], 0)
        code, message = runstate.acquire(folder, "session-2", minutes(10))
        self.assertEqual(code, 1)
        for part in ("locked by session session-1", "A second orchestrator must not start", "the owner deletes"):
            self.assertIn(part, message)
        self.assertEqual(self.lock(folder)["session"], "session-1")

    def test_release_waits_and_keeps_a_takeover(self):
        # A release that read LOCK must not delete a lock that another session took over meanwhile.
        import threading
        folder = self.make_run()
        self.assertEqual(runstate.acquire(folder, "session-1", NOW)[0], 0)
        results = []
        with runstate._mutex(folder):
            worker = threading.Thread(target=lambda: results.append(runstate.release(folder, "session-1")))
            worker.start()
            worker.join(0.3)
            self.assertTrue(worker.is_alive())
            runstate.write_json(folder / "LOCK", runstate._new_lock("session-2", minutes(200)))
        worker.join(5)
        self.assertEqual(results[0][0], 1)
        self.assertEqual(self.lock(folder)["session"], "session-2")

    def test_heartbeat_does_not_undo_a_takeover(self):
        folder = self.make_run()
        self.assertEqual(runstate.acquire(folder, "session-1", NOW)[0], 0)
        self.assertEqual(runstate.acquire(folder, "session-2", minutes(200))[0], 0)
        self.assertEqual(runstate.heartbeat(folder, "session-1", minutes(201))[0], 1)
        self.assertEqual(self.lock(folder)["session"], "session-2")

    def test_same_session_keeps_the_lock(self):
        folder = self.make_run()
        self.assertEqual(runstate.acquire(folder, "session-1", NOW)[0], 0)
        code, message = runstate.acquire(folder, "session-1", minutes(5))
        self.assertEqual(code, 0)
        self.assertIn("lock kept", message)
        self.assertEqual(self.lock(folder)["heartbeat_at"], runstate.time_text(minutes(5)))

    def test_helper_state_keeps_the_lock_fresh(self):
        folder = self.make_run()
        runstate.acquire(folder, "session-1", NOW)
        runstate.write_helper(folder, "A", "builder", "started", minutes(100))
        self.assertEqual(runstate.acquire(folder, "session-2", minutes(150))[0], 1)
        self.assertEqual(runstate.acquire(folder, "session-2", minutes(230))[0], 0)

    def test_stale_lock_is_taken_over_and_noted(self):
        folder = self.copy_fixture()
        code, message = runstate.acquire(folder, "new-session", minutes(200))
        self.assertEqual(code, 0, message)
        self.assertIn("stale lock taken over from old-session", message)
        self.assertEqual(self.lock(folder)["session"], "new-session")
        last = (folder / "STATE.md").read_text().splitlines()[-1]
        self.assertIn("Lock taken over by session new-session from session old-session", last)

    def test_takeover_loses_when_the_lock_changed(self):
        folder = self.make_run()
        runstate.acquire(folder, "session-1", NOW)
        stale = self.lock(folder)
        runstate.acquire(folder, "session-2", minutes(200))
        self.assertFalse(runstate._take_stale(folder / "LOCK", stale, "session-3", minutes(201)))
        self.assertEqual(self.lock(folder)["session"], "session-2")
        self.assertEqual(sorted(p.name for p in folder.iterdir() if p.name != "LOCK.mutex"), ["LOCK", "STATE.md", "WORKLIST.md"])

    def test_takeover_loses_when_the_lock_is_gone(self):
        folder = self.make_run()
        runstate.acquire(folder, "session-1", NOW)
        stale = self.lock(folder)
        (folder / "LOCK").unlink()
        self.assertFalse(runstate._take_stale(folder / "LOCK", stale, "session-3", minutes(201)))
        self.assertEqual(sorted(p.name for p in folder.iterdir() if p.name != "LOCK.mutex"), ["WORKLIST.md"])

    def test_takeover_loses_when_the_lock_is_made_again_during_it(self):
        folder = self.make_run()
        runstate.acquire(folder, "session-1", NOW)
        stale = self.lock(folder)
        module = load_script("runstate")
        real_link = module.os.link

        def other_start_first(source, target):
            if target.endswith("LOCK"):
                Path(target).write_text(json.dumps(module._new_lock("session-2", minutes(201))))
            real_link(source, target)

        module.os.link = other_start_first
        try:
            won = module._take_stale(folder / "LOCK", stale, "session-3", minutes(201))
        finally:
            module.os.link = real_link
        self.assertFalse(won)
        self.assertEqual(self.lock(folder)["session"], "session-2")
        self.assertEqual(sorted(p.name for p in folder.iterdir() if p.name != "LOCK.mutex"), ["LOCK", "WORKLIST.md"])

    def test_lost_takeover_names_a_next_step(self):
        folder = self.copy_fixture()
        module = load_script("runstate")
        module._take_stale = lambda *_args: False
        code, message = module.acquire(folder, "new-session", minutes(200))
        self.assertEqual(code, 1)
        self.assertIn("Do not start. Run the status command", message)

    def test_a_kill_while_taking_the_lock_leaves_no_broken_lock(self):
        folder = self.make_run()
        module = load_script("runstate")
        real_link = module.os.link

        def killed(_source, _target):
            raise KeyboardInterrupt("killed")

        module.os.link = killed
        try:
            with self.assertRaises(KeyboardInterrupt):
                module.acquire(folder, "session-1", NOW)
        finally:
            module.os.link = real_link
        self.assertEqual(sorted(p.name for p in folder.iterdir() if p.name != "LOCK.mutex"), ["WORKLIST.md"])
        self.assertEqual(runstate.acquire(folder, "session-1", NOW)[0], 0)
        self.assertEqual(self.lock(folder)["session"], "session-1")

    def test_release_of_an_unreadable_lock_says_so(self):
        folder = self.make_run()
        (folder / "LOCK").write_text("not json")
        code, message = runstate.release(folder, "session-1")
        self.assertEqual(code, 1)
        self.assertIn("LOCK cannot be read", message)
        self.assertIn("Only the owner deletes it", message)
        self.assertNotIn("not your lock", message)
        self.assertTrue((folder / "LOCK").exists())

    def test_unreadable_lock_refuses(self):
        folder = self.make_run()
        (folder / "LOCK").write_text("not json")
        code, message = runstate.acquire(folder, "session-1", NOW)
        self.assertEqual(code, 1)
        self.assertIn("LOCK cannot be read", message)
        self.assertEqual((folder / "LOCK").read_text(), "not json")

    def test_kill_and_restart_repeats_no_helper(self):
        folder = self.copy_fixture()
        code, message = runstate.acquire(folder, "new-session", minutes(200))
        self.assertEqual(code, 0, message)
        self.assertEqual(self.lock(folder)["session"], "new-session")
        lines = runstate.status_lines(folder, minutes(200))
        helpers = {" ".join(line.split()[1:3]): line for line in lines if line.startswith("helper:")}
        for name in ("A planner", "A builder", "B planner"):
            self.assertTrue(helpers[name].endswith("-> skip"), helpers[name])
        self.assertTrue(helpers["B builder"].endswith("-> continue"))
        self.assertIn("pr #13", helpers["B builder"])
        self.assertTrue(helpers["C planner"].endswith("-> continue"))
        for line in lines:
            if " done " in line:
                self.assertNotIn("continue", line)

    def test_heartbeat_and_release(self):
        folder = self.make_run()
        runstate.acquire(folder, "session-1", NOW)
        self.assertEqual(runstate.heartbeat(folder, "session-1", minutes(3))[0], 0)
        self.assertEqual(self.lock(folder)["heartbeat_at"], runstate.time_text(minutes(3)))
        code, message = runstate.heartbeat(folder, "session-2", minutes(4))
        self.assertEqual(code, 1)
        self.assertIn("You do not hold the lock", message)
        self.assertEqual(runstate.release(folder, "session-2")[0], 1)
        self.assertTrue((folder / "LOCK").exists())
        self.assertEqual(runstate.release(folder, "session-1")[0], 0)
        self.assertFalse((folder / "LOCK").exists())
        self.assertEqual(runstate.release(folder, "session-1"), (0, "no lock"))

    def test_helper_state_file(self):
        folder = self.make_run()
        runstate.write_helper(folder, "B", "builder", "started", NOW)
        runstate.write_helper(folder, "B", "builder", "branch-pushed", minutes(1), branch="fix/export")
        runstate.write_helper(folder, "B", "builder", "pr-opened", minutes(2), pr=13)
        state = json.loads((folder / "state" / "B-builder.json").read_text())
        self.assertEqual((state["moment"], state["pr"], state["branch"], len(state["history"])),
                         ("pr-opened", 13, "fix/export", 3))
        runstate.write_helper(folder, "B", "builder", "done", minutes(3))
        runstate.write_helper(folder, "B", "builder", "started", minutes(4))
        state = json.loads((folder / "state" / "B-builder.json").read_text())
        self.assertEqual(state["moment"], "started")
        line = [l for l in runstate.status_lines(folder, minutes(5)) if l.startswith("helper:")][0]
        self.assertTrue(line.endswith("-> continue"), line)

    def test_helper_makes_the_state_folder_and_write_json_does_not(self):
        folder = self.make_run()
        runstate.write_helper(folder, "B", "builder", "started", NOW)
        self.assertTrue((folder / "state" / "B-builder.json").is_file())
        with self.assertRaises(OSError):
            runstate.write_json(folder / "elsewhere" / "x.json", {})

    def test_bad_names_are_refused(self):
        folder = self.make_run()
        for group, role, moment in (("../x", "builder", "started"), ("A", "Builder", "started"),
                                    ("A", "builder", "finished")):
            result = run("helper", folder, group, role, moment)
            self.assertEqual(result.returncode, 2, (group, role, moment))
        self.assertFalse((folder / "state").exists())
        for session in ("", "${CLAUDE_SESSION_ID}"):
            result = run("acquire", folder, "--session", session)
            self.assertEqual(result.returncode, 2, session)
            self.assertIn("not filled by the harness", result.stderr)
        for session in ("s1", "bad id with spaces"):
            result = run("acquire", folder, "--session", session)
            self.assertEqual(result.returncode, 2, session)
            self.assertIn("bad session id", result.stderr)
            self.assertNotIn("harness", result.stderr)
        self.assertFalse((folder / "LOCK").exists())

    def test_not_a_run_folder(self):
        empty = self.temp()
        for args in (("acquire", empty, "--session", "session-1"), ("helper", empty, "A", "builder", "started"),
                     ("status", empty)):
            result = run(*args)
            self.assertEqual(result.returncode, 2, args)
            self.assertIn("not a run folder", result.stderr)
        result = run("status", ".", cwd=empty)
        self.assertEqual(result.returncode, 2)
        self.assertIn("not a run folder", result.stderr)
        self.assertEqual(list(empty.iterdir()), [])

    def test_status_reports_an_unreadable_file(self):
        folder = self.make_run()
        (folder / "state").mkdir()
        (folder / "state" / "X-builder.json").write_text("{")
        result = run("status", folder)
        self.assertEqual(result.returncode, 0)
        self.assertIn("helper: X-builder.json unreadable", result.stdout)

    def test_status_writes_nothing(self):
        before = {p: p.stat().st_mtime_ns for p in FIXTURE.rglob("*")}
        result = run("status", FIXTURE)
        self.assertEqual(result.returncode, 0, result.stderr)
        after = {p: p.stat().st_mtime_ns for p in FIXTURE.rglob("*")}
        self.assertEqual(before, after)

    def test_command_line(self):
        folder = self.make_run()
        elsewhere = self.temp()
        self.assertEqual(run("acquire", folder, "--session", "session-1", cwd=elsewhere).returncode, 0)
        self.assertEqual(run("helper", folder, "A", "builder", "started", cwd=elsewhere).returncode, 0)
        status = run("status", folder, cwd=elsewhere)
        self.assertEqual(status.returncode, 0)
        self.assertIn("lock: held", status.stdout)
        refused = run("release", folder, "--session", "session-2", cwd=elsewhere)
        self.assertEqual(refused.returncode, 1)
        self.assertEqual(refused.stdout, "")
        self.assertIn("not your lock", refused.stderr)
        self.assertEqual(run("release", folder, "--session", "session-1", cwd=elsewhere).returncode, 0)

    def test_unexpected_error_is_exit_2(self):
        folder = self.make_run()
        module = load_script("runstate")

        def broken(*_args):
            raise RuntimeError("disk full")

        module.heartbeat = broken
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            code = module.main(["heartbeat", str(folder), "--session", "session-1"])
        self.assertEqual(code, 2)
        self.assertIn("unexpected failure", err.getvalue())
        (folder / "LOCK").mkdir()
        self.assertEqual(runstate.heartbeat(folder, "session-1", NOW)[0], 1)
        self.assertTrue(runstate.status_lines(folder, NOW)[0].startswith("lock: unreadable"))


class StateDocsTest(unittest.TestCase):
    def test_state_rule_is_the_same_in_both_files(self):
        self.assertIn(STATE_RULE, (P / "docs" / "FILES.md").read_text())
        self.assertIn(STATE_RULE, (P / "skills" / "ba-orchestration-run" / "SKILL.md").read_text())

    def test_rule_text_is_present(self):
        rules = (T / "RULES.md").read_text()
        self.assertIn("## Helper state (every helper)", rules)
        for moment in runstate.MOMENTS:
            self.assertIn("`%s`" % moment, rules)
        skill = (P / "skills" / "ba-orchestration-run" / "SKILL.md").read_text()
        for part in ('runstate.py" acquire', "${CLAUDE_SESSION_ID}", "Never take it from `LOCK`",
                     "release the lock, and only then start the new session", "start nothing for this line",
                     "## Every start, in order"):
            self.assertIn(part, skill)
        status = (P / "skills" / "ba-orchestration-status" / "SKILL.md").read_text()
        self.assertIn('runstate.py" status', status)
        self.assertIn("the age of each source", status)


if __name__ == "__main__":
    unittest.main()
