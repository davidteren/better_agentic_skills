"""Checks for resources.py: the record of each process of a run, its state, and the close-out.

Every process that these tests signal is one that the test itself started. A cleanup stops a process
only after the script's own proof (process id, start time and token) says that it is the test's process.
"""
import contextlib
import fcntl
import io
import json
import os
import platform
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from script_loader import ROOT, SCRIPTS, load_script  # noqa: E402

resources = load_script("resources")
runstate = load_script("runstate")

SCRIPT = SCRIPTS / "resources.py"
P = ROOT / "plugins" / "ba-orchestration"
SLEEP = [sys.executable, "-c", "import time; time.sleep(120)"]
STUBBORN = [sys.executable, "-c",
            "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); print('ready', flush=True); "
            "time.sleep(120)"]
SUPPORTED = sys.platform.startswith("linux") or sys.platform == "darwin"
OLD_START = "Thu Jan 1 00:00:00 1970"


def run(*args):
    return subprocess.run([sys.executable, str(SCRIPT)] + [str(a) for a in args], capture_output=True, text=True)


def call(*args):
    """Run the script in this process. Return (exit code, stdout, stderr)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = resources.main([str(a) for a in args])
    return code, out.getvalue(), err.getvalue()


def wait_for(check, seconds=15):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        time.sleep(0.05)
    raise AssertionError("no result in %d seconds" % seconds)


class RunMixin:
    def new_run(self):
        folder = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, str(folder), ignore_errors=True)
        (folder / "WORKLIST.md").write_text("# Worklist\n", encoding="utf-8")
        self.addCleanup(self.stop_test_processes, folder)
        return folder

    def stop_test_processes(self, folder):
        """Stop what a test left. The proof of the script says that each one is a process of this test."""
        carrying = resources.carriers()
        for _name, record in resources.read_records(folder):
            if record and resources.record_state(folder, record, carrying)[0] == "live":
                os.killpg(record["pid"], signal.SIGKILL)

    def records(self, folder):
        return [record for _name, record in resources.read_records(folder) if record]

    def start(self, folder, command, helper="orchestrator", label="a test command"):
        """Start a wrapper. Return (wrapper, record) when the record is there."""
        before = len(self.records(folder))
        wrapper = subprocess.Popen([sys.executable, str(SCRIPT), "start", str(folder), "--helper", helper, "--label",
                                    label, "--"] + command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(self.reap, wrapper)
        wait_for(lambda: len(self.records(folder)) > before or wrapper.poll() is not None)
        return wrapper, self.records(folder)[-1]

    def reap(self, process):
        if process.poll() is None:
            process.kill()  # a child of this test
        process.wait()
        for stream in (process.stdout, process.stderr):
            if stream:
                stream.close()

    def own_child(self, env=None):
        """A process that this test starts with no wrapper, in a group of its own."""
        child = subprocess.Popen(SLEEP, env=dict(os.environ, **(env or {})), start_new_session=True)
        self.addCleanup(self.reap, child)
        wait_for(lambda: isinstance(resources.read_start(child.pid), str))
        token = (env or {}).get(resources.ENV_NAME)
        if token:
            wait_for(lambda: child.pid in (resources.carriers() or {}).get(token, ()))
        return child

    def write_record(self, folder, pid, start, token="ab" * 16, **changes):
        """A record in the form that `start` writes, with the changes of the test. Return its file name."""
        (folder / "resources").mkdir(exist_ok=True)
        record = {"schema_version": 1, "id": token[:8], "helper": "orchestrator", "label": "a hand-made record",
                  "command": ["x"], "pid": pid, "start": start, "token": token,
                  "started_at": "2026-12-23T10:00:00Z", "run": str(folder), "host": platform.node()}
        record.update(changes)
        runstate.write_json(folder / "resources" / (token[:8] + ".json"), record)
        return token[:8] + ".json"

    @contextlib.contextmanager
    def no_signal(self):
        real = os.killpg
        sent = []

        def killpg(pid, signum):
            """Signal 0 asks if the group has a process and delivers nothing. Any other one is a failure."""
            if signum == 0:
                return real(pid, 0)
            sent.append((pid, signum))

        with mock.patch.object(resources.os, "killpg", side_effect=killpg), \
                mock.patch.object(resources.os, "kill") as kill:
            yield
        self.assertEqual(sent, [])
        kill.assert_not_called()

    def helper(self, folder, moment, hours_ago=0):
        runstate.write_helper(folder, "alpha", "builder", moment, runstate.utc_now() - timedelta(hours=hours_ago))

    def alive(self, pid):
        return isinstance(resources.read_start(pid), str)


@unittest.skipUnless(SUPPORTED, "the script reads processes on Linux and macOS only")
class StartTest(RunMixin, unittest.TestCase):
    def test_start_records_the_process_and_its_exit_status(self):
        folder = self.new_run()
        wrapper, _record = self.start(folder, [sys.executable, "-c", "import sys; sys.exit(3)"], label="exits  with 3")
        self.assertEqual(wrapper.wait(timeout=15), 3)
        record = self.records(folder)[0]
        self.assertEqual((record["helper"], record["label"], record["exit_status"]),
                         ("orchestrator", "exits with 3", 3))
        self.assertRegex(record["token"], r"^[0-9a-f]{32}$")
        self.assertEqual(record["id"], record["token"][:8])
        self.assertEqual(record["command"][1:], ["-c", "import sys; sys.exit(3)"])
        runstate.parse_time(record["started_at"])
        runstate.parse_time(record["ended_at"])
        out = run("status", folder)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn('process: %s orchestrator "exits with 3" pid %d exited (exit status 3)'
                      % (record["id"], record["pid"]), out.stdout)

    def test_the_command_gets_the_token_and_a_group_of_its_own(self):
        folder = self.new_run()
        code = "import os; print(os.environ['%s'], os.getpgid(0) == os.getpid())" % resources.ENV_NAME
        wrapper, _record = self.start(folder, [sys.executable, "-c", code])
        out, _err = wrapper.communicate(timeout=15)
        self.assertEqual(out.split(), [self.records(folder)[0]["token"], "True"])

    def test_a_signal_to_the_wrapper_stops_the_command_and_the_status_is_recorded(self):
        folder = self.new_run()
        wrapper, record = self.start(folder, SLEEP)
        self.assertIsInstance(record["start"], str)
        wrapper.send_signal(signal.SIGTERM)  # the wrapper is a child of this test
        self.assertEqual(wrapper.wait(timeout=15), 128 + signal.SIGTERM)
        self.assertEqual(self.records(folder)[0]["exit_status"], -signal.SIGTERM)
        self.assertIn("exited (ended by signal %d)" % signal.SIGTERM, run("status", folder).stdout)
        self.assertFalse(self.alive(record["pid"]))

    def test_sigint_and_sighup_go_on_to_the_command(self):
        folder = self.new_run()
        code = ("import signal, time; signal.signal(signal.SIGINT, signal.SIG_DFL); print('ready', flush=True); "
                "time.sleep(120)")
        for signum in (signal.SIGINT, signal.SIGHUP):
            with self.subTest(signal=signum):
                wrapper, _record = self.start(folder, [sys.executable, "-c", code])
                self.assertEqual(wrapper.stdout.readline(), "ready\n")
                wrapper.send_signal(signum)  # the wrapper is a child of this test
                self.assertEqual(wrapper.wait(timeout=15), 128 + signum)
                self.assertIn(-signum, [record.get("exit_status") for record in self.records(folder)])

    def test_the_output_says_if_the_command_was_recorded(self):
        folder = self.new_run()
        wrapper, _record = self.start(folder, [sys.executable, "-c", "import sys; sys.exit(2)"])
        _out, err = wrapper.communicate(timeout=15)
        record = self.records(folder)[0]
        self.assertEqual((wrapper.returncode, err), (2, "recorded: %s pid %d\n" % (record["id"], record["pid"])))
        out = run("start", folder, "--helper", "orchestrator", "--label", "x", "--", "/no/such/command")
        self.assertEqual(out.returncode, 2)
        self.assertRegex(out.stderr, "^error: ")
        self.assertNotIn("recorded:", out.stderr)

    def test_a_closed_standard_error_does_not_stop_the_command(self):
        folder = self.new_run()
        read_end, write_end = os.pipe()
        os.close(read_end)
        self.addCleanup(os.close, write_end)
        wrapper = subprocess.Popen([sys.executable, str(SCRIPT), "start", str(folder), "--helper", "orchestrator",
                                    "--label", "x", "--", sys.executable, "-c", "import sys; sys.exit(3)"],
                                   stderr=write_end)
        self.addCleanup(self.reap, wrapper)
        wrapper.wait(timeout=15)
        self.assertEqual(self.records(folder)[0]["exit_status"], 3)

    def test_start_is_refused_when_the_system_cannot_be_read(self):
        folder = self.new_run()
        for name in ("read_start", "carriers"):
            with self.subTest(unreadable=name), mock.patch.object(resources, name, return_value=None):
                code, _out, err = call("start", folder, "--helper", "orchestrator", "--label", "x", "--",
                                       sys.executable, "-c", "open(%r, 'w').close()" % str(folder / "ran"))
                self.assertEqual(code, 2)
                self.assertIn("Nothing was started", err)
        self.assertFalse((folder / "ran").exists())
        self.assertFalse((folder / "resources").exists())

    def test_a_crash_is_exit_2(self):
        with mock.patch.object(resources, "carriers", side_effect=RuntimeError("a fault")):
            code, _out, err = call("close", self.new_run(), "--wait", "0")
        self.assertEqual(code, 2)
        self.assertIn("error: unexpected failure in close", err)

    def test_the_usage_line_shows_the_command(self):
        self.assertIn("--label TEXT -- COMMAND [ARG ...]", run("start", "--help").stdout)

    def test_wrong_use_starts_nothing(self):
        folder = self.new_run()
        marker = folder / "ran"
        command = ["--", sys.executable, "-c", "open(%r, 'w').close()" % str(marker)]
        (folder / "state").mkdir()
        (folder / "state" / "Bad Helper.json").write_text("{}", encoding="utf-8")  # the form is wrong, not the file
        for args in (["start", folder, "--helper", "orchestrator", "--label", "no command"],
                     ["start", folder, "--helper", "Bad Helper", "--label", "x"] + command,
                     ["start", folder, "--helper", "alpha-builder", "--label", "no state file"] + command,
                     ["start", folder, "--helper", "orchestrator", "--label", 'a "quote"'] + command,
                     ["start", folder, "--helper", "orchestrator", "--label", " "] + command,
                     ["start", folder, "--helper", "orchestrator", "--label", "a \x1b[2K line"] + command,
                     ["start", folder, "--helper", "orchestrator", "--label", "x" * 201] + command,
                     ["start", folder / "none", "--helper", "orchestrator", "--label", "x"] + command,
                     ["start", folder, "--helper", "orchestrator", "--label", "x", "--", "/no/such/command"],
                     ["status", folder] + command,
                     ["close", folder, "--wait", "-1"],
                     ["close", folder, "--wait", "301"],
                     ["close", folder, "--wait", "soon"],
                     ["close", folder / "none"],
                     ["close", folder, "--session", "no lock"],
                     ["status"],
                     []):
            with self.subTest(args=[str(a) for a in args][:6]):
                out = run(*args)
                self.assertEqual(out.returncode, 2, out.stdout + out.stderr)
                self.assertTrue(out.stderr.strip())
        self.assertFalse(marker.exists())
        self.assertEqual(self.records(folder), [])

    def test_the_command_stops_when_its_record_cannot_be_written(self):
        folder = self.new_run()
        seen = []

        def refuse(_path, data):
            seen.append(data["pid"])
            raise OSError("disk full")

        for signum in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):  # `start` sets handlers in this process
            self.addCleanup(signal.signal, signum, signal.getsignal(signum))
        with mock.patch.object(resources, "write_json", side_effect=refuse):
            began = time.monotonic()
            code, _out, err = call("start", folder, "--helper", "orchestrator", "--label", "x", "--", *SLEEP)
        self.assertLess(time.monotonic() - began, 60)  # the command did not end by itself
        self.assertEqual(code, 2)
        self.assertIn("The command gets SIGTERM", err)
        self.assertIn("The command was stopped", err)
        self.assertEqual(len(seen), 1)
        self.assertFalse(self.alive(seen[0]))
        self.assertEqual(self.records(folder), [])

    def test_the_exit_code_stays_when_the_end_cannot_be_written(self):
        folder = self.new_run()
        real = resources.write_json

        def refuse_the_end(path, data):
            if "ended_at" in data:
                raise OSError("disk full")
            real(path, data)

        for signum in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):  # `start` sets handlers in this process
            self.addCleanup(signal.signal, signum, signal.getsignal(signum))
        with mock.patch.object(resources, "write_json", side_effect=refuse_the_end):
            code, _out, err = call("start", folder, "--helper", "orchestrator", "--label", "x", "--",
                                   sys.executable, "-c", "import sys; sys.exit(5)")
        self.assertEqual(code, 5)
        self.assertIn("cannot write the end of the command", err)
        self.assertIn("exited (exit status not recorded)", run("status", folder).stdout)


@unittest.skipUnless(SUPPORTED, "the script reads processes on Linux and macOS only")
class StatusTest(RunMixin, unittest.TestCase):
    def test_status_of_a_live_process_writes_nothing_and_sends_no_signal(self):
        folder = self.new_run()
        _wrapper, record = self.start(folder, SLEEP)
        before = {path.name: path.read_bytes() for path in folder.rglob("*") if path.is_file()}
        with self.no_signal():
            code, out, _err = call("status", folder)
        self.assertEqual(code, 0)
        self.assertIn('process: %s orchestrator "a test command" pid %d live\n' % (record["id"], record["pid"]), out)
        self.assertEqual(before, {path.name: path.read_bytes() for path in folder.rglob("*") if path.is_file()})
        self.assertTrue(self.alive(record["pid"]))

    def test_no_records(self):
        out = run("status", self.new_run())
        self.assertEqual((out.returncode, out.stdout), (0, "process: none (no records)\n"))

    def test_a_helper_with_no_process_is_not_seen_and_never_exited(self):
        folder = self.new_run()
        self.helper(folder, "started", hours_ago=3)
        (folder / "state" / "beta-planner.json").write_text("{broken", encoding="utf-8")
        out = run("status", folder).stdout
        self.assertIn("helper process: alpha-builder (started, 3 h 0 min ago): not seen (no process record of it "
                      "is live. A helper inside the harness has no process of its own)", out)
        self.assertIn("helper process: beta-planner (state unreadable): not seen", out)
        self.helper(folder, "done")
        out = run("status", folder).stdout
        self.assertIn("helper process: alpha-builder (done, 0 min ago): not seen", out)
        self.assertNotIn("exited", out)

    def test_an_unreadable_record_is_unknown(self):
        folder = self.new_run()
        cases = [{"pid": value} for value in ("12", 1, 0, -5, True, 12.0, 2 ** 31, None)]  # never process 0 or 1
        cases += [{"start": value} for value in ("", "yesterday", 5)]
        cases += [{"id": "another1"}, {"token": "AB" * 16}, {"label": "a\nprocess: none"}, {"helper": "x\ny"},
                  {"run": None}, {"host": None}, {"started_at": "now"}, {"ended_at": True}, {"ended_at": "yes"}]
        self.write_record(folder, 12, OLD_START, token="ee" * 16)
        self.assertEqual(len(self.records(folder)), 1)  # with no change it is readable
        (folder / "resources" / "eeeeeeee.json").unlink()
        names = ["broken.json"]
        for index, change in enumerate(cases):
            fields = dict({"pid": 12, "start": OLD_START}, **change)
            token = fields.pop("token", "%02x" % index * 16)
            names.append(self.write_record(folder, fields.pop("pid"), fields.pop("start"), token=token, **fields))
        (folder / "resources" / "broken.json").write_text("{not json", encoding="utf-8")
        for key in ("pid", "start", "token", "id", "helper", "label", "run", "host", "started_at"):
            name = self.write_record(folder, os.getpid(), OLD_START, token="%02x" % (100 + len(names)) * 16)
            data = json.loads((folder / "resources" / name).read_text(encoding="utf-8"))
            del data[key]
            (folder / "resources" / name).write_text(json.dumps(data), encoding="utf-8")
            names.append(name)
        with self.no_signal():
            code, out, _err = call("status", folder)
            closed, _out, err = call("close", folder, "--wait", "0")
        self.assertEqual(code, 0)
        self.assertEqual(len(set(names)), len(cases) + 10)
        for name in names:
            self.assertIn("process: resources/%s unreadable record: unknown" % name, out)
        self.assertEqual(closed, 1)
        self.assertIn("close-out not complete", err)

    def test_an_unreadable_folder_is_not_the_same_as_no_records(self):
        folder = self.new_run()
        (folder / "resources").write_text("a file where the folder must be", encoding="utf-8")
        out = run("status", folder).stdout
        self.assertIn("process: resources/ folder unreadable: unknown", out)
        self.assertIn("Do not remove it", out)
        self.assertEqual(run("close", folder).returncode, 1)

    def test_a_file_name_makes_no_line_of_its_own(self):
        folder = self.new_run()
        for name in ("resources", "state"):
            (folder / name).mkdir()
            (folder / name / "x\nprocess: none.json").write_text("{broken", encoding="utf-8")
        out = run("status", folder).stdout
        self.assertEqual(len(out.splitlines()), 2, out)
        self.assertNotIn("\nprocess: none", "\n" + out)
        self.assertIn("process: resources/'x\\nprocess: none.json' unreadable record", out)

    def test_a_record_with_another_file_name_is_unreadable(self):
        folder = self.new_run()
        self.write_record(folder, 12, OLD_START, token="ab" * 16)
        self.write_record(folder, 12, OLD_START, token="cd" * 16, id="abababab")  # the id is not the file name
        token_of_another = json.loads((folder / "resources" / "abababab.json").read_text(encoding="utf-8"))
        runstate.write_json(folder / "resources" / "12121212.json", dict(token_of_another, id="12121212"))
        out = run("status", folder).stdout
        for name in ("cdcdcdcd", "12121212"):  # the second one has the id of its file, and the token of another
            self.assertIn("process: resources/%s.json unreadable record: unknown" % name, out)

    def test_an_ended_record_of_another_computer_or_with_no_start_time_is_exited(self):
        folder = self.new_run()
        child = self.own_child()
        ended = {"ended_at": "2026-12-23T11:00:00Z", "exit_status": 0}
        self.write_record(folder, child.pid, OLD_START, token="01" * 16, host="another computer", **ended)
        self.write_record(folder, child.pid, None, token="02" * 16, **ended)
        out = run("status", folder).stdout
        self.assertEqual(out.count("pid %d exited (exit status 0)" % child.pid), 2, out)

    def test_an_unreadable_process_list_with_no_record_is_not_a_complete_close(self):
        with mock.patch.object(resources, "carriers", return_value=None):
            code, out, _err = call("close", self.new_run(), "--wait", "0")
        self.assertEqual(code, 1)
        self.assertIn("process: list unreadable: unknown", out)

    def test_an_unreadable_process_list_makes_each_open_record_unknown(self):
        folder = self.new_run()
        _wrapper, record = self.start(folder, SLEEP)
        with self.no_signal(), mock.patch.object(resources, "carriers", return_value=None):
            code, out, _err = call("status", folder)
            closed, _out, _err = call("close", folder, "--wait", "0")
        self.assertEqual((code, closed), (0, 1))
        self.assertIn("pid %d unknown (the process list cannot be read: not signalled)" % record["pid"], out)
        self.assertIn("process: list unreadable: unknown", out)
        self.assertTrue(self.alive(record["pid"]))


@unittest.skipUnless(SUPPORTED, "the script reads processes on Linux and macOS only")
class CloseTest(RunMixin, unittest.TestCase):
    def test_close_stops_a_live_process_and_a_second_close_sends_no_signal(self):
        folder = self.new_run()
        wrapper, record = self.start(folder, SLEEP)
        out = run("close", folder)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("pid %d exited (ended by signal %d)" % (record["pid"], signal.SIGTERM), out.stdout)
        self.assertEqual(wrapper.wait(timeout=15), 128 + signal.SIGTERM)
        self.assertFalse(self.alive(record["pid"]))
        with self.no_signal():
            code, again, err = call("close", folder)
        self.assertEqual((code, again, err), (0, out.stdout, ""))

    def test_close_stops_a_process_whose_wrapper_was_killed(self):
        folder = self.new_run()
        wrapper, record = self.start(folder, SLEEP)
        wrapper.kill()  # the crash of a session: the wrapper is a child of this test
        wrapper.wait()
        self.assertIn("pid %d live" % record["pid"], run("status", folder).stdout)
        out = run("close", folder)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("pid %d exited (exit status not recorded)" % record["pid"], out.stdout)
        self.assertFalse(self.alive(record["pid"]))

    def test_close_waits_a_bounded_time_and_names_what_is_left(self):
        folder = self.new_run()
        wrapper, record = self.start(folder, STUBBORN)
        self.assertEqual(wrapper.stdout.readline(), "ready\n")  # the command now ignores SIGTERM
        began = time.monotonic()
        out = run("close", folder, "--wait", "1")
        self.assertLess(time.monotonic() - began, 10)
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
        self.assertIn("pid %d live (SIGTERM sent, still live after 1 s)" % record["pid"], out.stdout)
        self.assertIn("close-out not complete", out.stderr)
        self.assertTrue(self.alive(record["pid"]))

    def test_close_waits_for_a_command_that_ends_by_itself_after_sigterm(self):
        folder = self.new_run()
        code = ("import signal, sys, time\n"
                "def end(*_):\n    time.sleep(1)\n    sys.exit(0)\n"
                "signal.signal(signal.SIGTERM, end)\nprint('ready', flush=True)\ntime.sleep(120)")
        wrapper, record = self.start(folder, [sys.executable, "-c", code])
        self.assertEqual(wrapper.stdout.readline(), "ready\n")
        out = run("close", folder, "--wait", "10")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("pid %d exited (exit status 0)\n" % record["pid"], out.stdout)

    def test_close_stops_the_child_processes_of_a_command(self):
        folder = self.new_run()
        code = ("import subprocess, sys, time; print(subprocess.Popen([sys.executable, '-c', 'import time; "
                "time.sleep(60)']).pid, flush=True); time.sleep(120)")
        wrapper, _record = self.start(folder, [sys.executable, "-c", code])
        child = int(wrapper.stdout.readline())
        self.assertTrue(self.alive(child))
        out = run("close", folder)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertFalse(self.alive(child))

    def test_a_process_that_stays_in_the_group_with_no_token_is_left(self):
        folder = self.new_run()
        keep = folder / "keep"
        keep.write_text("", encoding="utf-8")
        self.addCleanup(lambda: keep.unlink() if keep.exists() else None)  # the child then ends with no signal
        child_code = ("import os, signal, sys, time\nsignal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
                      "print(os.getpid(), flush=True)\nend = time.time() + 60\n"
                      "while os.path.exists(sys.argv[1]) and time.time() < end: time.sleep(0.05)")
        code = ("import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', sys.argv[1], sys.argv[2]], "
                "env={}); time.sleep(120)")
        wrapper, record = self.start(folder, [sys.executable, "-c", code, child_code, str(keep)])
        child = int(wrapper.stdout.readline())
        out = run("close", folder, "--wait", "1")
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
        self.assertIn("pid %d exited (ended by signal %d). Its process group still has a process (SIGTERM sent, still "
                      "live after 1 s). `ps -A -o pid=,pgid=,command=` shows the members of group %d"
                      % (record["pid"], signal.SIGTERM, record["pid"]), out.stdout)
        with self.no_signal():
            code, again, _err = call("close", folder, "--wait", "0")
        self.assertEqual(code, 1)
        self.assertIn("Its process group still has a process (not signalled)", again)
        self.assertTrue(self.alive(child))
        keep.unlink()
        wait_for(lambda: resources.read_start(child) is resources.GONE)
        out = run("close", folder)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

    def test_close_waits_for_a_group_member_with_no_token(self):
        folder = self.new_run()
        child_code = ("import signal, sys, time\n"
                      "def end(*_):\n    time.sleep(1)\n    sys.exit(0)\n"
                      "signal.signal(signal.SIGTERM, end)\nprint('ready', flush=True)\ntime.sleep(60)")
        code = ("import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', sys.argv[1]], env={}); "
                "time.sleep(120)")
        wrapper, record = self.start(folder, [sys.executable, "-c", code, child_code])
        self.assertEqual(wrapper.stdout.readline(), "ready\n")
        out = run("close", folder, "--wait", "10")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("pid %d exited (ended by signal %d)\n" % (record["pid"], signal.SIGTERM), out.stdout)

    def test_close_waits_for_the_exit_status(self):
        folder = self.new_run()
        token = "cd" * 16
        child = self.own_child({resources.ENV_NAME: token})
        start = resources.read_start(child.pid)
        self.write_record(folder, child.pid, start, token)

        def write_the_end():
            code = child.wait()
            time.sleep(0.6)
            self.write_record(folder, child.pid, start, token, ended_at="2026-12-23T11:00:00Z", exit_status=code)

        writer = threading.Thread(target=write_the_end, daemon=True)
        writer.start()
        code, out, err = call("close", folder)
        writer.join(15)
        self.assertEqual(code, 0, out + err)
        self.assertIn("exited (ended by signal %d)" % signal.SIGTERM, out)

    def test_the_group_question_delivers_no_signal_and_a_refusal_is_a_process(self):
        with mock.patch.object(resources.os, "killpg") as killpg:
            self.assertTrue(resources.group_has_member(4242))
            killpg.assert_called_once_with(4242, 0)
            killpg.side_effect = PermissionError
            self.assertTrue(resources.group_has_member(4242))
            killpg.side_effect = ProcessLookupError
            self.assertFalse(resources.group_has_member(4242))

    def test_a_process_that_leads_no_group_gets_no_signal(self):
        folder = self.new_run()
        _wrapper, record = self.start(folder, SLEEP)
        with self.no_signal(), mock.patch.object(resources.os, "getpgid", return_value=record["pid"] + 1):
            self.assertIn("the proof or the permission was gone", resources.send_signal(folder, record))
        self.assertTrue(self.alive(record["pid"]))

    def test_close_stops_the_process_of_a_helper_that_is_done(self):
        folder = self.new_run()
        self.helper(folder, "done")
        _wrapper, record = self.start(folder, SLEEP, helper="alpha-builder")
        out = run("close", folder)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertFalse(self.alive(record["pid"]))

    def test_close_leaves_the_process_of_a_helper_that_resumed_in_the_meantime(self):
        folder = self.new_run()
        self.helper(folder, "done")
        self.start(folder, SLEEP, helper="alpha-builder")
        real, readings = resources.carriers, []

        def resume():
            """The second reading of the process list, just before the signal: the helper starts to work again."""
            found = real()
            readings.append(found)
            if len(readings) == 2:
                self.helper(folder, "started")
            return found

        with self.no_signal(), mock.patch.object(resources, "carriers", side_effect=resume):
            code, out, _ = call("close", folder, "--wait", 0)
        self.assertEqual(code, 1)
        self.assertIn("its helper has not said done or stopped (state: started)", out)

    def test_close_with_a_session_needs_its_lock(self):
        folder = self.new_run()
        _wrapper, record = self.start(folder, SLEEP)
        lock = folder / "LOCK"
        for text in (None, "{broken"):
            if text:
                lock.write_text(text, encoding="utf-8")
            with self.subTest(lock=text), self.no_signal():
                self.assertEqual(call("close", folder, "--session", "mine")[0], 2)
        lock.unlink()
        self.assertEqual(runstate.main(["acquire", str(folder), "--session", "session-other"]), 0)
        with self.no_signal():
            code, out, err = call("close", folder, "--session", "mine")
        self.assertEqual((code, out), (2, ""))
        self.assertIn("Nothing was stopped", err)
        self.assertTrue(self.alive(record["pid"]))
        self.assertEqual(run("close", folder, "--session", "session-other").returncode, 0)
        self.assertFalse(self.alive(record["pid"]))

    @staticmethod
    def take_over(folder):
        """What a second session does with a stale LOCK."""
        lock = json.loads((folder / "LOCK").read_text(encoding="utf-8"))
        runstate.write_json(folder / "LOCK", dict(lock, session="session-other"))

    @staticmethod
    def mutex_is_free(folder):
        with (folder / "LOCK.mutex").open("a") as handle:
            try:
                fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return False
            return True

    def test_close_sends_no_signal_when_the_lock_was_taken_over_before_the_first_one(self):
        folder = self.new_run()
        self.start(folder, SLEEP)
        self.assertEqual(runstate.main(["acquire", str(folder), "--session", "session-mine"]), 0)
        real = resources.carriers

        def carriers():
            """The first reading, before each signal: the other session does not have to wait."""
            self.assertTrue(self.mutex_is_free(folder))
            self.take_over(folder)
            return real()

        with self.no_signal(), mock.patch.object(resources, "carriers", side_effect=carriers):
            code, out, err = call("close", folder, "--session", "session-mine", "--wait", 0)
        self.assertEqual((code, out), (2, ""))
        self.assertIn("you do not hold the lock any more (held by session session-other)", err)
        self.assertIn("SIGTERM went to: no process.", err)

    def test_close_sends_no_signal_when_the_process_changes_while_it_waits_for_the_mutex(self):
        folder = self.new_run()
        self.start(folder, SLEEP)
        self.assertEqual(runstate.main(["acquire", str(folder), "--session", "session-mine"]), 0)
        real_mutex, real_start, waited = resources._mutex, resources.read_start, []

        @contextlib.contextmanager
        def mutex(run_folder):
            """After the wait, the process id belongs to a process with another start time."""
            with real_mutex(run_folder):
                waited.append(run_folder)
                yield

        with self.no_signal(), mock.patch.object(resources, "_mutex", mutex), \
                mock.patch.object(resources, "read_start", lambda pid: OLD_START if waited else real_start(pid)):
            code, _out, _err = call("close", folder, "--session", "session-mine", "--wait", 0)
        self.assertEqual((code, len(waited)), (1, 1))  # the token is still seen, so the record counts as left

    def test_close_sends_no_more_signals_when_the_lock_is_taken_over_between_two(self):
        folder = self.new_run()
        self.assertEqual(runstate.main(["acquire", str(folder), "--session", "session-mine"]), 0)
        for _ in range(2):
            self.start(folder, SLEEP)
        started = {record["pid"] for record in self.records(folder)}
        real, sent, free = os.killpg, [], []

        def killpg(pid, signum):
            if signum:
                sent.append(pid)
                free.append(self.mutex_is_free(folder))
                self.take_over(folder)
            return real(pid, signum)

        with mock.patch.object(resources.os, "killpg", side_effect=killpg):
            code, out, err = call("close", folder, "--session", "session-mine")
        self.assertEqual((code, out, len(sent)), (2, "", 1))
        self.assertLessEqual(set(sent), started)
        self.assertEqual(free, [False])  # no other session can take the lock between the check and the signal
        self.assertRegex(err, r"SIGTERM went to: [0-9a-f]{8} pid %d\. " % sent[0])
        self.assertTrue(self.alive((started - set(sent)).pop()))

    def test_a_reused_process_id_is_exited_and_gets_no_signal(self):
        folder = self.new_run()
        child = self.own_child()  # it stands for a process that got the process id of an old record
        self.write_record(folder, child.pid, OLD_START)
        with self.no_signal():
            code, out, _err = call("close", folder, "--wait", "0")
        self.assertEqual(code, 0)
        self.assertIn("pid %d exited (exit status not recorded)" % child.pid, out)
        self.assertIsNone(child.poll())

    def test_a_record_of_another_computer_is_unknown_and_not_exited(self):
        folder = self.new_run()
        child = self.own_child()
        self.write_record(folder, child.pid, OLD_START, token="01" * 16, host="another computer")
        gone = subprocess.Popen([sys.executable, "-c", ""])
        gone.wait()
        self.write_record(folder, gone.pid, OLD_START, token="02" * 16, host="another computer")
        with self.no_signal():
            code, out, _err = call("close", folder, "--wait", "0")
        self.assertEqual(code, 1)
        for pid in (child.pid, gone.pid):
            self.assertIn("pid %d unknown (the record names another computer: not signalled)\n" % pid, out)

    def test_a_record_with_no_start_time_is_unknown_and_gets_no_signal(self):
        folder = self.new_run()
        token = "cd" * 16
        child = self.own_child({resources.ENV_NAME: token})
        self.write_record(folder, child.pid, None, token=token, ended_at="2026-12-23T11:00:00Z")
        with self.no_signal():
            code, out, _err = call("close", folder, "--wait", "0")
        self.assertEqual(code, 1)
        self.assertIn("pid %d unknown (the record has no start time: not signalled). Next step: `ps -o ppid=,command= "
                      "-p %d` shows its parent" % (child.pid, child.pid), out)
        with mock.patch.object(resources, "carriers", return_value=None):  # the end in the record is a claim only
            self.assertIn("pid %d unknown (the record has no start time" % child.pid, call("status", folder)[1])

    def test_an_end_in_the_record_does_not_hide_a_process_that_cannot_be_read(self):
        folder = self.new_run()
        child = self.own_child()
        self.write_record(folder, child.pid, OLD_START, token="cd" * 16, ended_at="2026-12-23T11:00:00Z")
        with self.no_signal(), mock.patch.object(resources, "read_start", return_value=None):
            code, out, _err = call("close", folder, "--wait", "0")
        self.assertEqual(code, 1)
        self.assertIn("pid %d unknown (the start time cannot be read: not signalled)" % child.pid, out)

    def test_a_start_time_that_cannot_be_read_is_unknown_and_not_exited(self):
        folder = self.new_run()
        _wrapper, record = self.start(folder, SLEEP)
        with self.no_signal(), mock.patch.object(resources, "read_start", return_value=None):
            code, out, _err = call("close", folder, "--wait", "0")
        self.assertEqual(code, 1)
        self.assertIn("pid %d unknown (the start time cannot be read: not signalled)" % record["pid"], out)

    def test_a_copied_record_does_not_stop_the_process_of_the_first_run(self):
        first, second = self.new_run(), self.new_run()
        _wrapper, record = self.start(first, SLEEP)
        shutil.copytree(str(first / "resources"), str(second / "resources"))
        with self.no_signal():
            code, out, _err = call("close", second, "--wait", "0")
            self.assertIn("the proof or the permission was gone", resources.send_signal(second, record))
        self.assertEqual(code, 1)
        self.assertIn("pid %d unknown (the record names another run folder: not signalled)\n" % record["pid"], out)
        self.assertTrue(self.alive(record["pid"]))

    def test_an_end_in_the_record_does_not_hide_a_live_process(self):
        folder = self.new_run()
        _wrapper, record = self.start(folder, SLEEP)
        path = folder / "resources" / (record["id"] + ".json")
        runstate.write_json(path, dict(record, ended_at="2026-12-23T11:00:00Z", exit_status=0))
        self.assertIn("pid %d live" % record["pid"], run("status", folder).stdout)
        with mock.patch.object(resources, "carriers", return_value=None):
            self.assertIn("pid %d unknown" % record["pid"], call("status", folder)[1])

    def test_a_refused_signal_is_not_reported_as_sent(self):
        folder = self.new_run()
        _wrapper, record = self.start(folder, SLEEP)
        with mock.patch.object(resources.os, "killpg", side_effect=PermissionError):
            code, out, _err = call("close", folder, "--wait", "0")
        self.assertEqual(code, 1)
        self.assertIn("live (not signalled: the proof or the permission was gone at the second check)", out)

    def test_a_process_without_the_token_is_unknown_and_gets_no_signal(self):
        folder = self.new_run()
        child = self.own_child()  # the same process id and start time as the record, and no token
        self.write_record(folder, child.pid, resources.read_start(child.pid))
        out = run("close", folder, "--wait", "0")
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
        self.assertIn("pid %d unknown (the token is not in its environment: not signalled). Next step: `ps -o "
                      "ppid=,command= -p %d` shows its parent. If the parent is the `resources.py start` command of "
                      "this run, SIGTERM to the parent stops this process" % (child.pid, child.pid), out.stdout)
        self.assertIsNone(child.poll())
        self.assertIn("the proof or the permission was gone", resources.send_signal(folder, self.records(folder)[0]))
        self.assertIsNone(child.poll())

    def test_a_process_with_the_token_and_another_start_time_is_reported_and_gets_no_signal(self):
        folder = self.new_run()
        token = "cd" * 16
        child = self.own_child({resources.ENV_NAME: token})
        self.write_record(folder, child.pid, OLD_START, token=token)
        out = run("close", folder, "--wait", "0")
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
        self.assertIn("exited (exit status not recorded). Other processes with its token: pid %d" % child.pid,
                      out.stdout)
        self.assertIsNone(child.poll())

    def test_the_proof_is_read_again_just_before_the_signal(self):
        folder = self.new_run()
        _wrapper, record = self.start(folder, SLEEP)
        with mock.patch.object(resources.os, "killpg") as killpg, mock.patch.object(resources.os, "kill") as kill:
            with mock.patch.object(resources, "read_start", return_value=OLD_START):
                self.assertIn("the proof or the permission was gone", resources.send_signal(folder, record))
            with mock.patch.object(resources, "read_start", return_value=None):
                self.assertIn("the proof or the permission was gone", resources.send_signal(folder, record))
                self.assertIn("the proof or the permission was gone", resources.send_signal(folder, dict(record, start=None)))  # None is no proof
            with mock.patch.object(resources, "carriers", return_value=None):
                self.assertIn("the proof or the permission was gone", resources.send_signal(folder, record))
            with mock.patch.object(resources, "carriers", return_value={}):
                self.assertIn("the proof or the permission was gone", resources.send_signal(folder, record))
            killpg.assert_not_called()
            self.assertIsNone(resources.send_signal(folder, record))
        killpg.assert_called_once_with(record["pid"], signal.SIGTERM)
        kill.assert_not_called()

    def test_a_live_helper_with_an_old_state_file_keeps_its_process(self):
        folder = self.new_run()
        self.helper(folder, "started", hours_ago=3)
        wrapper, record = self.start(folder, SLEEP, helper="alpha-builder")
        status = run("status", folder).stdout
        self.assertIn("helper process: alpha-builder (started, 3 h 0 min ago): 1 live process record (this does "
                      "not prove that the helper still works)", status)
        out = run("close", folder, "--wait", "1")
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
        self.assertIn("pid %d live (not signalled: its helper has not said done or stopped (state: started)."
                      % record["pid"], out.stdout)
        self.assertTrue(self.alive(record["pid"]))
        self.helper(folder, "stopped")  # the orchestrator checked that the work of the helper is saved
        self.assertIn("(stopped, 0 min ago): 1 live process record (this does not prove",
                      run("status", folder).stdout)
        out = run("close", folder)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual(wrapper.wait(timeout=15), 128 + signal.SIGTERM)
        self.assertFalse(self.alive(record["pid"]))

    def test_a_helper_with_an_unreadable_state_keeps_its_process(self):
        folder = self.new_run()
        self.helper(folder, "done")
        _wrapper, record = self.start(folder, SLEEP, helper="alpha-builder")
        (folder / "state" / "alpha-builder.json").write_text("{broken", encoding="utf-8")
        out = run("close", folder, "--wait", "0")
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
        self.assertIn("(state: unreadable)", out.stdout)
        self.assertTrue(self.alive(record["pid"]))

    def test_a_helper_with_no_state_file_keeps_its_process(self):
        folder = self.new_run()
        self.helper(folder, "done")
        _wrapper, record = self.start(folder, SLEEP, helper="alpha-builder")
        (folder / "state" / "alpha-builder.json").unlink()
        out = run("close", folder, "--wait", "0")
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
        self.assertIn("(state: missing)", out.stdout)
        self.assertTrue(self.alive(record["pid"]))

    def test_close_leaves_the_processes_of_another_run(self):
        mine, other = self.new_run(), self.new_run()
        _wrapper, record = self.start(mine, SLEEP)
        _wrapper, theirs = self.start(other, SLEEP)
        self.assertEqual(run("close", mine).returncode, 0)
        self.assertFalse(self.alive(record["pid"]))
        self.assertIn("pid %d live" % theirs["pid"], run("status", other).stdout)

    def test_close_does_not_stop_the_process_that_it_runs_inside(self):
        folder = self.new_run()
        _wrapper, record = self.start(folder, SLEEP)
        with mock.patch.dict(os.environ, {resources.ENV_NAME: record["token"]}):
            out = run("close", folder, "--wait", "0")
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
        self.assertIn("not signalled: this command runs inside it", out.stdout)
        self.assertTrue(self.alive(record["pid"]))


class ReadTest(unittest.TestCase):
    """The text of /proc and of ps, read with no process: these run the Linux reading on every system."""

    STAT = "4242 (%s) %s 1 4242 4242 0 -1 4194560 150 0 0 0 2 1 0 0 20 0 1 0 987654 12345678 900 18446744073709551615"

    def test_linux_start_time_is_field_22_with_the_boot_id(self):
        self.assertEqual(resources.parse_linux_start(self.STAT % ("python3", "S"), "boot-1"), "boot-1 987654")
        self.assertEqual(resources.parse_linux_start(self.STAT % ("a (b) c) d", "R"), "boot-1"), "boot-1 987654")
        self.assertNotEqual(resources.parse_linux_start(self.STAT % ("python3", "S"), "boot-2"), "boot-1 987654")

    def test_linux_zombie_is_gone_and_broken_text_is_unreadable(self):
        self.assertIs(resources.parse_linux_start(self.STAT % ("python3", "Z"), "boot-1"), resources.GONE)
        self.assertIsNone(resources.parse_linux_start("4242 (python3) S 1 2 3", "boot-1"))
        self.assertIsNone(resources.parse_linux_start("", "boot-1"))
        self.assertIsNone(resources.parse_linux_start(self.STAT % ("python3", "S"), ""))
        self.assertIsNone(resources.parse_linux_start((self.STAT % ("python3", "S")).replace("987654", "x"), "b"))

    def test_ps_start_time(self):
        self.assertEqual(resources.parse_ps_start(0, "Ss   Wed Dec 23 20:38:19 2026\n"),
                         "Wed Dec 23 20:38:19 2026")
        self.assertIs(resources.parse_ps_start(0, "Z    Wed Dec 23 20:38:19 2026\n"), resources.GONE)
        self.assertIsNone(resources.parse_ps_start(1, ""))  # no answer is not the answer "gone"
        self.assertIsNone(resources.parse_ps_start(0, ""))
        self.assertIsNone(resources.parse_ps_start(2, "Ss   Wed Dec 23 20:38:19 2026\n"))

    def test_ps_token_search(self):
        one, two = "ab" * 16, "cd" * 16
        name = resources.ENV_NAME
        out = "\n".join(["  10 Ss   /bin/server --port 3000 HOME=/x %s=%s PATH=/bin" % (name, one),
                         "  11 S    worker %s=%s" % (name, one),
                         "  12 Z    (worker) %s=%s" % (name, one),
                         "  13 S    other %s=%s" % (name, two),
                         "  14 S    short %s=abc" % name,
                         "  15 S    long %s=%s" % (name, one + "ab"),
                         "  16 S    upper %s=%s" % (name, one.upper()),
                         "  99 S    this command %s=%s" % (name, one),
                         "garbage"])
        self.assertEqual(resources.parse_ps_carriers(out, 99), {one: {10, 11}, two: {13}})
        self.assertIsNone(resources.parse_ps_carriers(out, 98))  # a list without this script is not complete
        self.assertIsNone(resources.parse_ps_carriers("", 99))

    @unittest.skipUnless(SUPPORTED, "the script reads processes on Linux and macOS only")
    def test_gone_comes_from_the_kernel_and_not_from_an_empty_answer(self):
        for answer in (None, "", "a text that is no start time"):
            with self.subTest(answer=answer), mock.patch.object(resources, "_system_start", return_value=answer):
                self.assertIsNone(resources.read_start(os.getpid()))  # this process is not gone
                with mock.patch.object(resources.os, "getpgid", side_effect=PermissionError):
                    self.assertIsNone(resources.read_start(os.getpid()))
                with mock.patch.object(resources.os, "getpgid", side_effect=ProcessLookupError):
                    self.assertIs(resources.read_start(os.getpid()), resources.GONE)
        with mock.patch.object(resources.sys, "platform", "win32"):
            self.assertIsNone(resources.read_start(os.getpid()))
            self.assertIsNone(resources.carriers())

    def test_a_linux_process_list_without_this_script_is_unreadable(self):
        with mock.patch.object(resources.sys, "platform", "linux"):
            for names in ([], ["self", "1"]):
                with self.subTest(names=names), mock.patch.object(resources.os, "listdir", return_value=names):
                    self.assertIsNone(resources.carriers())

    @unittest.skipUnless(SUPPORTED, "the script reads processes on Linux and macOS only")
    def test_the_real_reading_of_this_computer(self):
        first = resources.read_start(os.getpid())
        self.assertIsInstance(first, str)
        self.assertEqual(first, resources.read_start(os.getpid()))
        with mock.patch.dict(os.environ, {"TZ": "Asia/Tokyo"}):  # the time zone of the caller does not change it
            self.assertEqual(first, resources.read_start(os.getpid()))
        token = "ef" * 16
        child = subprocess.Popen(SLEEP, env=dict(os.environ, **{resources.ENV_NAME: token}))
        try:
            wait_for(lambda: child.pid in (resources.carriers() or {}).get(token, ()))
            self.assertIsInstance(resources.read_start(child.pid), str)
        finally:
            child.kill()  # a child of this test
        wait_for(lambda: resources.read_start(child.pid) is resources.GONE)  # a zombie counts as gone
        child.wait()
        self.assertNotIn(token, resources.carriers())


class RuleTest(unittest.TestCase):
    """The safety rules that a reader of the code must be able to trust."""

    def test_only_resources_py_sends_a_signal_and_never_sigkill(self):
        for path in sorted(SCRIPTS.glob("*.py")):
            text = path.read_text(encoding="utf-8")
            with self.subTest(script=path.name):
                if path.name == "resources.py":
                    self.assertEqual(text.count("os.killpg("), 3)  # the wrapper to its own child, send_signal,
                    self.assertEqual(text.count("os.killpg(pid, 0)"), 1)  # and the question that delivers nothing
                    self.assertNotIn("os.kill(", text)
                    self.assertNotIn("SIGKILL", text)
                    self.assertNotIn(".terminate(", text)
                    self.assertNotIn(".kill(", text)
                else:
                    for word in ("os.kill", "SIGKILL", "SIGTERM", ".terminate(", ".send_signal("):
                        self.assertNotIn(word, text)

    def test_the_docs_name_the_folder_and_the_script(self):
        files = (P / "docs" / "FILES.md").read_text(encoding="utf-8")
        self.assertIn("\n## `resources/`\n", files)
        self.assertIn("| `resources/<id>.json` | `resources.py start`", files)
        self.assertIn("`resources.py` (", files)
        self.assertIn("| `resources/` |", (P / "docs" / "README.md").read_text(encoding="utf-8"))
        self.assertIn("| Script | `scripts/resources.py` |", (P / "README.md").read_text(encoding="utf-8"))
        self.assertIn("- `resources.py`: ", (ROOT / "ORCHESTRATION.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
