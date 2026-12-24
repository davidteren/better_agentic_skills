"""Check the run state script (plugins/ba-orchestration/scripts/runstate.py) and the state rule text."""

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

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


class PlanClaimTest(RunMixin, unittest.TestCase):
    """The planning claim: one file for every run, at the top of the orchestration folder."""

    def two_runs(self):
        orch = self.temp()
        runs = []
        for name, session in (("2026-01-15-one", "session-1"), ("2026-01-15-two", "session-2")):
            run = orch / "myapp" / name
            run.mkdir(parents=True)
            (run / "WORKLIST.md").write_text("", encoding="utf-8")
            self.assertEqual(runstate.acquire(run, session, NOW)[0], 0)
            runs.append(run)
        return orch, runs[0], runs[1]

    def claim(self, orch):
        return json.loads((orch / "PLAN-CLAIM").read_text(encoding="utf-8"))

    def names(self, folder):
        return sorted(path.name for path in folder.iterdir())

    def test_the_second_run_is_refused(self):
        orch, one, two = self.two_runs()
        code, message = runstate.plan_claim(one, "session-1", NOW)
        self.assertEqual(code, 0, message)
        code, message = runstate.plan_claim(two, "session-2", minutes(5))
        self.assertEqual(code, 1)
        for text in ("Run myapp/2026-01-15-one holds the planning claim", "Start no planner now", "goes stale at"):
            self.assertIn(text, message)
        self.assertEqual(self.claim(orch)["run"], str(one))
        self.assertEqual(self.names(orch), ["PLAN-CLAIM", "PLAN-CLAIM.mutex", "myapp"])

    def test_two_claims_at_the_same_moment(self):
        import threading
        orch, one, two = self.two_runs()
        gate, results = threading.Barrier(2), []

        def take(run, session):
            gate.wait()
            results.append(runstate.plan_claim(run, session, NOW)[0])

        workers = [threading.Thread(target=take, args=pair) for pair in ((one, "session-1"), (two, "session-2"))]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join()
        self.assertEqual(sorted(results), [0, 1])

    def test_two_processes_claim_at_the_same_time(self):
        orch, one, two = self.two_runs()
        started = [(run_folder, subprocess.Popen(
            [sys.executable, str(SCRIPT), "plan-claim", str(run_folder), "--session", session],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
            for run_folder, session in ((one, "session-1"), (two, "session-2"))]
        codes = {process.wait(): run_folder for run_folder, process in started}
        self.assertEqual(sorted(codes), [0, 1])
        self.assertEqual(self.claim(orch)["run"], str(codes[0]))

    def test_the_create_is_one_step_also_without_the_mutex(self):
        orch, one, two = self.two_runs()
        path = orch / "PLAN-CLAIM"
        first = runstate._new_claim(one, "session-1", NOW)
        self.assertTrue(runstate._create_lock(path, "session-1", NOW, first))
        self.assertFalse(runstate._create_lock(path, "session-2", NOW, runstate._new_claim(two, "session-2", NOW)))
        self.assertEqual(self.claim(orch), first)
        self.assertEqual(self.names(orch), ["PLAN-CLAIM", "myapp"])

    def test_the_same_run_keeps_the_claim(self):
        orch, one, _two = self.two_runs()
        runstate.plan_claim(one, "session-1", NOW)
        code, message = runstate.plan_claim(one, "session-1", minutes(30))
        self.assertEqual((code, message), (0, "planning claim kept for run myapp/2026-01-15-one"))
        claim = self.claim(orch)
        self.assertEqual((claim["started_at"], claim["heartbeat_at"]), ("2026-01-15T15:30:00Z", "2026-01-15T16:00:00Z"))

    def test_a_new_session_of_the_same_run_keeps_the_claim(self):
        orch, one, _two = self.two_runs()
        runstate.plan_claim(one, "session-1", NOW)
        (one / "LOCK").unlink()  # the old session is gone and did not release
        runstate.acquire(one, "session-9", minutes(10))
        self.assertEqual(runstate.plan_claim(one, "session-9", minutes(10))[0], 0)
        self.assertEqual(self.claim(orch)["session"], "session-9")

    def test_a_session_without_the_run_lock_gets_no_claim(self):
        orch, one, _two = self.two_runs()
        code, message = runstate.plan_claim(one, "session-7", NOW)
        self.assertEqual(code, 1)
        self.assertIn("You do not hold the lock", message)
        self.assertEqual(self.names(orch), ["myapp"])

    def test_a_stale_claim_is_taken_over_and_noted(self):
        orch, one, two = self.two_runs()
        runstate.plan_claim(one, "session-1", NOW)
        runstate.heartbeat(two, "session-2", minutes(121))
        code, message = runstate.plan_claim(two, "session-2", minutes(121))
        self.assertEqual((code, message), (0, "stale planning claim taken over from run myapp/2026-01-15-one"))
        self.assertEqual(self.claim(orch)["run"], str(two))
        self.assertIn("Planning claim taken over from run myapp/2026-01-15-one",
                      (two / "STATE.md").read_text(encoding="utf-8"))
        self.assertEqual(self.names(orch), ["PLAN-CLAIM", "PLAN-CLAIM.mutex", "myapp"])

    def test_a_planner_state_write_keeps_the_claim_fresh_and_a_builder_does_not(self):
        orch, one, two = self.two_runs()
        runstate.plan_claim(one, "session-1", NOW)
        runstate.write_helper(one, "a-totals", "planner", "started", minutes(100))
        self.assertEqual(runstate.plan_claim(two, "session-2", minutes(121))[0], 1)
        runstate.write_helper(one, "a-totals", "builder", "started", minutes(220))
        self.assertEqual(runstate.plan_claim(two, "session-2", minutes(221))[0], 0)

    def test_a_claim_of_a_removed_run_goes_stale_by_its_heartbeat(self):
        orch, one, two = self.two_runs()
        runstate.plan_claim(one, "session-1", NOW)
        shutil.rmtree(str(one))
        self.assertEqual(runstate.plan_claim(two, "session-2", minutes(120))[0], 1)
        self.assertEqual(runstate.plan_claim(two, "session-2", minutes(121))[0], 0)

    def test_an_unreadable_claim_is_replaced_and_noted(self):
        orch, one, _two = self.two_runs()
        for text in ("not json", "{}"):
            (orch / "PLAN-CLAIM").write_text(text, encoding="utf-8")
            code, message = runstate.plan_claim(one, "session-1", NOW)
            self.assertEqual((code, message), (0, "unreadable planning claim replaced for run myapp/2026-01-15-one"))
            self.assertEqual(self.claim(orch)["run"], str(one))
        self.assertEqual((one / "STATE.md").read_text(encoding="utf-8").count("Planning claim replaced"), 2)

    def test_release_by_a_run_or_a_session_that_does_not_hold_it(self):
        orch, one, two = self.two_runs()
        runstate.plan_claim(one, "session-1", NOW)
        before = self.claim(orch)
        code, message = runstate.plan_release(two, "session-2")
        self.assertEqual(code, 1)
        self.assertIn("not your planning claim: run myapp/2026-01-15-one holds it", message)
        self.assertIn("Nothing to release: go on.", message)
        code, message = runstate.plan_release(one, "session-7")
        self.assertEqual(code, 1)
        self.assertIn("You do not hold the lock", message)
        self.assertEqual(self.claim(orch), before)
        self.assertEqual(runstate.plan_release(one, "session-1"), (0, "planning claim released"))
        self.assertFalse((orch / "PLAN-CLAIM").exists())
        self.assertEqual(runstate.plan_claim(two, "session-2", NOW)[0], 0)

    def test_release_with_no_claim_writes_nothing(self):
        orch, one, _two = self.two_runs()
        self.assertEqual(runstate.plan_release(one, "session-1"), (0, "no planning claim"))
        self.assertEqual(runstate.release(one, "session-1"), (0, "lock released"))
        self.assertEqual(self.names(orch), ["myapp"])

    def test_the_run_lock_release_drops_the_claim_of_this_run_only(self):
        orch, one, two = self.two_runs()
        runstate.plan_claim(one, "session-1", NOW)
        self.assertEqual(runstate.release(two, "session-2"), (0, "lock released"))
        self.assertEqual(self.claim(orch)["run"], str(one))
        self.assertEqual(runstate.release(one, "session-1"), (0, "lock released; planning claim released"))
        self.assertFalse((orch / "PLAN-CLAIM").exists())

    def test_a_release_waits_for_the_claim_mutex(self):
        import threading
        orch, one, two = self.two_runs()
        runstate.plan_claim(one, "session-1", NOW)
        results = []
        worker = threading.Thread(target=lambda: results.append(runstate.plan_release(one, "session-1")))
        with runstate._mutex(orch, runstate.CLAIM_MUTEX):
            worker.start()
            worker.join(0.3)
            self.assertTrue(worker.is_alive())
            runstate.write_json(orch / "PLAN-CLAIM", runstate._new_claim(two, "session-2", NOW))
        worker.join(10)
        self.assertEqual(results[0][0], 1)
        self.assertEqual(self.claim(orch)["run"], str(two))

    def test_a_release_leaves_an_unreadable_claim(self):
        orch, one, _two = self.two_runs()
        path = orch / "PLAN-CLAIM"
        path.write_text("not json", encoding="utf-8")
        code, message = runstate.plan_release(one, "session-1")
        self.assertEqual(code, 1)
        self.assertIn("cannot be read", message)
        self.assertEqual(path.read_text(encoding="utf-8"), "not json")
        code, message = runstate.release(one, "session-1")
        self.assertEqual(code, 0)
        self.assertIn("lock released", message)
        self.assertEqual(path.read_text(encoding="utf-8"), "not json")

    def test_the_run_lock_release_says_when_the_claim_stays(self):
        orch, one, _two = self.two_runs()
        runstate.plan_claim(one, "session-1", NOW)
        (orch / "PLAN-CLAIM.mutex").unlink()
        (orch / "PLAN-CLAIM.mutex").mkdir()  # opening it fails
        code, message = runstate.release(one, "session-1")
        self.assertEqual(code, 0)
        self.assertIn("lock released; the planning claim was not released (", message)
        self.assertFalse((one / "LOCK").exists())
        self.assertTrue((orch / "PLAN-CLAIM").is_file())

    def test_a_takeover_whose_state_line_fails_still_says_that_the_claim_is_taken(self):
        orch, one, two = self.two_runs()
        runstate.plan_claim(one, "session-1", NOW)
        (two / "STATE.md").mkdir()  # reading it fails
        code, message = runstate.plan_claim(two, "session-2", minutes(121))
        self.assertEqual(code, 0)
        self.assertIn("stale planning claim taken over from run myapp/2026-01-15-one\n", message)
        self.assertIn("The STATE.md line was not written (", message)
        self.assertEqual(self.claim(orch)["run"], str(two))

    def test_status_shows_the_claim_and_writes_nothing(self):
        orch, one, two = self.two_runs()
        self.assertFalse(any(line.startswith("plan claim:") for line in runstate.status_lines(one, NOW)))
        self.assertEqual(self.names(orch), ["myapp"])
        runstate.plan_claim(one, "session-1", NOW)
        self.assertEqual(runstate.status_lines(one, minutes(3))[1],
                         "plan claim: this run holds it, fresh, last sign of life 3 min ago (claim heartbeat)")
        self.assertEqual(runstate.status_lines(two, minutes(3))[1],
                         "plan claim: run myapp/2026-01-15-one holds it, fresh, last sign of life 3 min ago "
                         "(claim heartbeat) -> start no planner")
        self.assertTrue(runstate.status_lines(two, minutes(121))[1].endswith("-> plan-claim takes it over"))
        (orch / "PLAN-CLAIM").write_text("{}", encoding="utf-8")
        self.assertEqual(runstate.status_lines(two, NOW)[1],
                         "plan claim: unreadable (%s) -> plan-claim replaces it" % (orch / "PLAN-CLAIM"))
        self.assertEqual(self.names(orch), ["PLAN-CLAIM", "PLAN-CLAIM.mutex", "myapp"])

    def test_a_claim_that_is_a_folder_is_reported(self):
        orch, one, two = self.two_runs()
        (orch / "PLAN-CLAIM").mkdir()
        code, message = runstate.plan_claim(one, "session-1", NOW)
        self.assertEqual(code, 2)
        self.assertIn("PLAN-CLAIM cannot be replaced: ", message)
        self.assertIn("/PLAN-CLAIM (", message)
        self.assertIn("The owner removes it.", message)
        self.assertTrue((orch / "PLAN-CLAIM").is_dir())

    def test_status_says_what_a_stale_claim_of_this_run_means(self):
        orch, one, two = self.two_runs()
        self.assertEqual(runstate.plan_claim(one, "session-1", NOW)[0], 0)
        line = [text for text in runstate.status_lines(one, minutes(121)) if text.startswith("plan claim:")][0]
        self.assertTrue(line.startswith("plan claim: this run holds it, stale"), line)
        self.assertTrue(line.endswith("-> another run may take it over; plan-claim renews it"), line)

    def test_command_line(self):
        orch, one, two = self.two_runs()
        taken = run("plan-claim", one, "--session", "session-1")
        self.assertEqual(taken.returncode, 0, taken.stderr)
        self.assertIn("planning claim taken for run myapp/2026-01-15-one", taken.stdout)
        # The real clock is far past the lock of the test (NOW), so give run two a current heartbeat first.
        self.assertEqual(run("acquire", two, "--session", "session-2").returncode, 0)
        refused = run("plan-claim", two, "--session", "session-2")
        self.assertEqual(refused.returncode, 1)
        self.assertIn("Start no planner now", refused.stderr)
        self.assertEqual(run("plan-release", two, "--session", "session-2").returncode, 1)
        self.assertEqual(run("plan-release", one, "--session", "session-1").returncode, 0)
        self.assertEqual(run("plan-claim", one).returncode, 2)


class HandoffStatusTest(RunMixin, unittest.TestCase):
    def setUp(self):
        # An empty config folder: the settings of this computer must not change the result.
        self.config = self.temp()
        patch = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.config)})
        patch.start()
        self.addCleanup(patch.stop)
        self.folder = self.make_run()

    def write(self, name, at, text="text\n"):
        path = self.folder / name
        path.write_text(text, encoding="utf-8")
        os.utime(str(path), (at.timestamp(), at.timestamp()))

    def lines(self, now=NOW):
        return [line for line in runstate.status_lines(self.folder, now) if line.startswith("handoff:")]

    def project(self, setting, mode="main", home=False):
        """A git project with a project config file, named by an ORCHESTRATOR.md from the real template."""
        project = self.temp()
        subprocess.run(["git", "init", "-q", str(project)], check=True)
        (project / ".ba-orchestration.yml").write_text(setting, encoding="utf-8")
        name = "~/" + project.name if home else str(project)
        template = (T / ("ORCHESTRATOR.%s-branch.md" % mode)).read_text(encoding="utf-8")
        self.assertIn("<project folder>", template)
        (self.folder / "ORCHESTRATOR.md").write_text(template.replace("<project folder>", name), encoding="utf-8")
        return project

    def test_no_file(self):
        self.assertEqual(self.lines(), ["handoff: none (no HANDOFF.md)"])

    def test_the_age_of_a_current_file(self):
        self.write("STATE.md", minutes(-13))
        self.write("HANDOFF.md", minutes(-12))
        self.assertEqual(self.lines(), ["handoff: HANDOFF.md written 12 min ago"])
        self.write("STATE.md", minutes(-12))  # the same time is not older
        self.assertEqual(self.lines(), ["handoff: HANDOFF.md written 12 min ago"])

    def test_a_file_older_than_the_state_log_is_old(self):
        self.write("HANDOFF.md", minutes(-12))
        self.write("STATE.md", minutes(-11))
        self.assertEqual(self.lines(), ["handoff: HANDOFF.md written 12 min ago -> old: STATE.md changed after it"])

    def test_no_state_log_or_an_empty_one_marks_nothing(self):
        self.write("HANDOFF.md", minutes(-12))
        self.assertEqual(self.lines(), ["handoff: HANDOFF.md written 12 min ago"])
        self.write("STATE.md", minutes(-1), text="")
        self.assertEqual(self.lines(), ["handoff: HANDOFF.md written 12 min ago"])

    def test_an_empty_or_unreadable_file(self):
        self.write("HANDOFF.md", NOW, text="")
        self.assertEqual(self.lines(), ["handoff: HANDOFF.md is empty"])
        (self.folder / "HANDOFF.md").unlink()
        (self.folder / "HANDOFF.md").mkdir()
        self.assertEqual(self.lines(), ["handoff: unreadable (%s)" % (self.folder / "HANDOFF.md")])

    @unittest.skipIf(os.geteuid() == 0, "root reads every file")
    def test_a_file_with_no_read_permission_is_unreadable(self):
        self.write("HANDOFF.md", minutes(-12))
        (self.folder / "HANDOFF.md").chmod(0)
        self.assertEqual(self.lines(), ["handoff: unreadable (%s)" % (self.folder / "HANDOFF.md")])

    def test_the_setting_false_prints_no_line(self):
        for mode in ("main", "integration"):
            with self.subTest(mode=mode):
                self.project("handoff: false\n", mode)
                self.assertEqual(self.lines(), [])
        self.write("HANDOFF.md", minutes(-12))
        self.write("STATE.md", minutes(-11))
        self.assertEqual(self.lines(), [])
        self.project("handoff: true\n")
        self.assertEqual(len(self.lines()), 1)

    def test_a_project_folder_that_starts_with_a_tilde(self):
        project = self.project("handoff: false\n", home=True)
        with mock.patch.dict(os.environ, {"HOME": str(project.parent)}):
            self.assertEqual(self.lines(), [])

    def test_the_user_setting_counts_with_no_project_folder(self):
        (self.config / "ba-orchestration").mkdir()
        (self.config / "ba-orchestration" / "config.yml").write_text("handoff: false\n", encoding="utf-8")
        self.assertEqual(self.lines(), [])

    def test_a_config_that_is_not_valid_does_not_turn_the_line_off(self):
        self.project("handoff: maybe\n")
        self.assertEqual(self.lines(), ["handoff: none (no HANDOFF.md)"])
        self.assertEqual(run("status", self.folder).returncode, 0)

    def test_the_stop_order_leaves_a_current_file(self):
        """STATE.md, HANDOFF.md, then the release: the release adds nothing that makes the file old."""
        orch = self.temp()
        self.folder = orch / "myapp" / "2026-01-15-one"
        self.folder.mkdir(parents=True)
        (self.folder / "WORKLIST.md").write_text("")
        self.assertEqual(runstate.acquire(self.folder, "session-1", NOW)[0], 0)
        self.assertEqual(runstate.plan_claim(self.folder, "session-1", NOW)[0], 0)
        self.write("STATE.md", minutes(1), text="# State\n\n- the stop block\n")
        self.write("HANDOFF.md", minutes(2))
        self.assertEqual(runstate.release(self.folder, "session-1")[0], 0)
        self.assertEqual(self.lines(minutes(5)), ["handoff: HANDOFF.md written 3 min ago"])


class PlanClaimDocsTest(unittest.TestCase):
    def claim_rule(self, name):
        text = (T / name).read_text(encoding="utf-8")
        start = text.index("- Then take the planning claim")
        end = text.index("- Do the work that needs no planner.", start)
        return " ".join(text[start:end].split())

    def test_the_claim_rule_is_the_same_in_both_run_files(self):
        rule = self.claim_rule("ORCHESTRATOR.main-branch.md")
        self.assertEqual(rule, self.claim_rule("ORCHESTRATOR.integration-branch.md"))
        for text in ('runstate.py" plan-claim "<orchestration folder>/<project>/<run folder>" --session "<session>"',
                     "Exit 0", "add the line it prints to `STATE.md` first", "Exit 1", "Exit 2", "runstate.py plan-release", "`runstate.py release` also removes",
                     "before each `SendMessage` that resumes a planner"):
            self.assertIn(text, rule)

    def test_the_merge_order_planner_also_waits_for_the_claim(self):
        text = (T / "ORCHESTRATOR.integration-branch.md").read_text(encoding="utf-8")
        item = next(line for line in text.splitlines() if "one planner for the merge order" in line)
        self.assertIn("The checks of item 3, with the planning claim, come first for this planner too.", item)

    def test_the_docs_name_the_claim(self):
        files = (P / "docs" / "FILES.md").read_text(encoding="utf-8")
        for text in ("## `PLAN-CLAIM` (orchestration root)", "PLAN-CLAIM.mutex", "plan-claim", "plan-release",
                     "plan claim:", "| `PLAN-CLAIM` (root) |"):
            self.assertIn(text, files)
        status = (P / "skills" / "ba-orchestration-status" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("plan claim:", status)


if __name__ == "__main__":
    unittest.main()
