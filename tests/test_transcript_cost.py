"""Check transcript_cost.py against a fixture transcript. No model and no live run."""

import json
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from script_loader import ROOT, SCRIPTS, load_script  # noqa: E402

transcript_cost = load_script("transcript_cost")

SCRIPT = SCRIPTS / "transcript_cost.py"
FIXTURE = ROOT / "tests" / "fixtures" / "transcripts" / "helper.jsonl"


def run(*args):
    return subprocess.run([sys.executable, str(SCRIPT)] + list(args), capture_output=True, text=True)


def turn(message_id, model=None, **fields):
    """One assistant line of a transcript, with 1 token in each billed field."""
    message = {"id": message_id, "role": "assistant",
               "usage": {"input_tokens": 1, "cache_read_input_tokens": 1,
                         "cache_creation_input_tokens": 1, "output_tokens": 1}}
    if model:
        message["model"] = model
    return json.dumps(dict(fields, type="assistant", message=message))


class TranscriptCostTest(unittest.TestCase):
    def temp(self):
        folder = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, str(folder), True)
        return folder

    def write(self, folder, *lines):
        path = folder / "transcript.jsonl"
        path.write_text("\n".join(lines) + "\n")
        return path

    def test_ran_models_most_turns_first(self):
        path = self.write(self.temp(), turn("m1", "claude-sonnet-5-6"), turn("m1", "claude-sonnet-5-6"),
                          turn("m1", "claude-sonnet-5-6"), turn("m2", "claude-opus-5-6"),
                          turn("m3", "<synthetic>"), turn("m4", "claude-opus-5-6"))
        counts, _skipped, _seen = transcript_cost.read_transcript(path)
        self.assertEqual(counts["ran_models"], ["claude-opus-5-6", "claude-sonnet-5-6"])
        self.assertEqual(counts["turns"], 3)

    def test_apply_writes_ran_models(self):
        folder = self.temp()
        path = self.write(folder, turn("m1", "claude-opus-5-6"), turn("m2", "claude-opus-5-6"))
        runs = folder / "runs.jsonl"
        earlier = {"helper_id": "h1", "turns": 1}
        runs.write_text(json.dumps(earlier) + "\n" + json.dumps({"helper_id": "h1"}) + "\n")
        result = run("apply", runs, path, "--helper-id", "h1")
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = [json.loads(line) for line in runs.read_text().splitlines()]
        self.assertEqual(lines[0], earlier)
        self.assertEqual(lines[1]["ran_models"], ["claude-opus-5-6"])

    def test_apply_without_a_model_writes_no_field(self):
        runs = self.temp() / "runs.jsonl"
        runs.write_text('{"helper_id":"h1"}\n')
        result = run("apply", runs, FIXTURE, "--helper-id", "h1")
        self.assertEqual(result.returncode, 0, result.stderr)
        line = json.loads(runs.read_text())
        self.assertEqual(line["turns"], 3)
        self.assertNotIn("ran_models", line)

    def two_sessions(self, folder):
        return self.write(folder, *(
            [turn("a%d" % n, "claude-sonnet-5-6", sessionId="A") for n in range(2)]
            + [turn("b%d" % n, "claude-opus-5-6", sessionId="B") for n in range(3)]))

    def orchestrator(self, run_folder, transcript, session, model="Opus 5.6", effort="medium"):
        return run("record-orchestrator", run_folder, transcript, "--model", model, "--effort", effort,
                   "--helper-id", session)

    def run_folder(self):
        folder = self.temp()
        (folder / "WORKLIST.md").write_text("")
        return folder

    def test_a_session_id_leaves_out_the_lines_of_another_session(self):
        path = self.two_sessions(self.temp())
        for session, turns, models in (("B", 3, ["claude-opus-5-6"]), ("A", 2, ["claude-sonnet-5-6"]),
                                       (None, 5, ["claude-opus-5-6", "claude-sonnet-5-6"])):
            counts, _skipped, _seen = transcript_cost.read_transcript(path, session_id=session)
            self.assertEqual((counts["turns"], counts["ran_models"]), (turns, models), session)

    def test_record_orchestrator_writes_one_line_for_each_session(self):
        folder = self.run_folder()
        path, runs = self.two_sessions(folder), folder / "runs.jsonl"
        result = self.orchestrator(folder, path, "B")
        self.assertEqual(result.returncode, 0, result.stderr)
        line = json.loads(runs.read_text())
        self.assertRegex(line.pop("ended_at"), r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertEqual(line, {
            "schema_version": 1, "role": "orchestrator", "model": "Opus 5.6", "effort": "medium", "pr": None,
            "helper_id": "B", "turns": 3, "billed_input": 3, "cache_read_tokens": 3, "cache_write_tokens": 3,
            "output_tokens": 3, "ran_models": ["claude-opus-5-6"]})
        before = runs.read_text()
        again = self.orchestrator(folder, path, "B")
        self.assertEqual((again.returncode, again.stdout),
                         (0, "already recorded: orchestrator B. No line was written.\n"))
        self.assertEqual(runs.read_text(), before)
        self.assertEqual(self.orchestrator(folder, path, "A").returncode, 0)
        self.assertEqual([json.loads(text)["helper_id"] for text in runs.read_text().splitlines()], ["B", "A"])

    def test_record_orchestrator_accepts_an_unknown_model_and_effort(self):
        folder = self.run_folder()
        result = self.orchestrator(folder, self.two_sessions(folder), "B", model="unknown", effort="unknown")
        self.assertEqual(result.returncode, 0, result.stderr)
        line = json.loads((folder / "runs.jsonl").read_text())
        self.assertEqual((line["model"], line["effort"], line["turns"], line["billed_input"]),
                         ("unknown", "unknown", 3, 3))
        typo = self.orchestrator(folder, self.two_sessions(folder), "A", effort="hihg")
        self.assertEqual(typo.returncode, 1, typo.stdout)

    def test_record_orchestrator_holds_the_runs_lock_from_the_check_to_the_write(self):
        import handback
        folder = self.run_folder()
        path, runs = self.two_sessions(folder), folder / "runs.jsonl"
        with handback.runs_lock(runs):
            process = subprocess.Popen(
                [sys.executable, str(SCRIPT), "record-orchestrator", str(folder), str(path), "--model", "Opus 5.6",
                 "--effort", "medium", "--helper-id", "B"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.addCleanup(process.kill)
            with self.assertRaises(subprocess.TimeoutExpired):
                process.wait(2)
            line = '{"role":"orchestrator","helper_id":"B"}\n'
            runs.write_text(line)
        self.assertEqual(process.wait(30), 0)
        self.assertEqual(runs.read_text(), line)

    def test_record_orchestrator_without_a_model_writes_no_ran_models(self):
        folder = self.run_folder()
        result = self.orchestrator(folder, self.write(folder, turn("m1", sessionId="B")), "B")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("ran_models", json.loads((folder / "runs.jsonl").read_text()))

    def test_record_orchestrator_refuses_and_writes_nothing(self):
        folder = self.run_folder()
        path, runs = self.two_sessions(folder), folder / "runs.jsonl"
        runs.write_text('{"group":"A"}\n')
        before = runs.read_text()
        helper = folder / "helper.jsonl"
        helper.write_text(turn("m1", sessionId="B", agentId="h1") + "\n")
        bad = folder / "bad.jsonl"
        bad.write_text('{"type":"assistant","sessionId":"B","message":{"usage":{"input_tokens":true}}}\n')
        for transcript, session, model, code, text in (
                (path, "C", "Opus 5.6", 2, "holds no turn of the session C"),
                (path, "", "Opus 5.6", 2, "holds no turn of the session"),
                (FIXTURE, "B", "Opus 5.6", 2, "holds no turn of the session B"),
                (helper, "B", "Opus 5.6", 2, "is the transcript of a helper"),
                (folder / "none.jsonl", "B", "Opus 5.6", 2, "no transcript file at"),
                (bad, "B", "Opus 5.6", 2, "input_tokens must be an integer"),
                (path, "B", "<model>", 1, "record-orchestrator: record.model: ")):
            result = self.orchestrator(folder, transcript, session, model)
            self.assertEqual(result.returncode, code, result.stderr)
            self.assertIn(text, result.stderr)
            self.assertEqual(runs.read_text(), before, text)
        result = self.orchestrator(self.temp(), path, "B")
        self.assertEqual(result.returncode, 2)
        self.assertIn("not a run folder", result.stderr)
        runs.write_bytes(b"\xff\n")
        result = self.orchestrator(folder, path, "B")
        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("runs.jsonl", result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        self.assertEqual(runs.read_bytes(), b"\xff\n")

    def test_fixture_sums_assistant_usage_once(self):
        counts, skipped, seen = transcript_cost.read_transcript(FIXTURE)
        self.assertEqual(counts, {
            "turns": 3,
            "billed_input": 12,
            "cache_read_tokens": 10,
            "cache_write_tokens": 42,
            "output_tokens": 10,
            "ran_models": [],
        })
        self.assertEqual(skipped, [8])
        self.assertEqual(seen, set())

    def test_count_command_writes_nothing(self):
        result = run("count", FIXTURE)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {
            "turns": 3,
            "billed_input": 12,
            "cache_read_tokens": 10,
            "cache_write_tokens": 42,
            "output_tokens": 10,
            "ran_models": [],
            "skipped_lines": [8],
        })

    def test_a_named_helper_must_match(self):
        folder = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, str(folder), True)
        path = folder / "one.jsonl"
        path.write_text('{"type":"assistant","agentId":"other","message":{"role":"assistant","usage":{"input_tokens":1,"output_tokens":1}}}\n')
        result = run("apply", folder / "runs.jsonl", path, "--helper-id", "mine")
        self.assertEqual(result.returncode, 2)
        self.assertIn("not mine", result.stderr)

    def test_apply_fills_the_last_matching_line_only(self):
        folder = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, str(folder), True)
        runs = folder / "runs.jsonl"
        first = {"helper_id": "h1", "turns": None, "group": "A"}
        second = {"helper_id": "h1", "turns": None, "group": "A"}
        other = {"helper_id": "h2", "turns": None}
        runs.write_text("\n".join(json.dumps(row) for row in (first, other, second)) + "\nnot json\n")
        result = run("apply", runs, FIXTURE, "--helper-id", "h1")
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = runs.read_text().splitlines()
        self.assertEqual(len(lines), 4)
        self.assertIsNone(json.loads(lines[0])["turns"])
        self.assertEqual(json.loads(lines[1])["helper_id"], "h2")
        filled = json.loads(lines[2])
        self.assertEqual(filled["turns"], 3)
        self.assertEqual(filled["billed_input"], 12)
        self.assertEqual(filled["cache_write_tokens"], 42)
        self.assertEqual(lines[3], "not json")

    def test_a_later_hand_back_stores_only_the_new_part(self):
        folder = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, str(folder), True)
        runs = folder / "runs.jsonl"
        earlier = {"helper_id": "h1", "turns": 1, "billed_input": 10, "cache_read_tokens": 0,
                   "cache_write_tokens": 0, "output_tokens": 4}
        later = {"helper_id": "h1", "turns": None}
        runs.write_text(json.dumps(earlier) + "\n" + json.dumps(later) + "\n")
        result = run("apply", runs, FIXTURE, "--helper-id", "h1")
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = [json.loads(line) for line in runs.read_text().splitlines()]
        self.assertEqual(lines[0]["turns"], 1)
        self.assertEqual(lines[1]["turns"], 2)
        self.assertEqual(lines[1]["billed_input"], 2)
        self.assertEqual(lines[1]["cache_read_tokens"], 10)
        self.assertEqual(lines[1]["cache_write_tokens"], 42)
        self.assertEqual(lines[1]["output_tokens"], 6)
        self.assertEqual(lines[0]["billed_input"] + lines[1]["billed_input"], 12)

    def test_a_smaller_transcript_is_not_written(self):
        folder = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, str(folder), True)
        runs = folder / "runs.jsonl"
        earlier = {"helper_id": "h1", "turns": 9, "billed_input": 100}
        later = {"helper_id": "h1"}
        runs.write_text(json.dumps(earlier) + "\n" + json.dumps(later) + "\n")
        before = runs.read_text()
        result = run("apply", runs, FIXTURE, "--helper-id", "h1")
        self.assertEqual(result.returncode, 2)
        self.assertIn("earlier lines already store", result.stderr)
        self.assertEqual(runs.read_text(), before)

    def test_apply_miss_exits_1(self):
        folder = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, str(folder), True)
        runs = folder / "runs.jsonl"
        runs.write_text('{"helper_id":"other"}\n')
        result = run("apply", runs, FIXTURE, "--helper-id", "h1")
        self.assertEqual(result.returncode, 1)
        self.assertIn("no line with helper_id h1", result.stderr)
        self.assertEqual(runs.read_text(), '{"helper_id":"other"}\n')

    def test_a_line_separator_inside_json_stays_one_record(self):
        folder = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, str(folder), True)
        path = folder / "one.jsonl"
        path.write_text(
            '{"type":"assistant","message":{"role":"assistant","content":"a\u2028b",'
            '"usage":{"input_tokens":3,"output_tokens":1}}}\r\n'
        )
        counts, skipped, seen = transcript_cost.read_transcript(path)
        self.assertEqual(skipped, [])
        self.assertEqual(seen, set())
        self.assertEqual(counts["turns"], 1)
        self.assertEqual(counts["billed_input"], 3)
        self.assertEqual(counts["output_tokens"], 1)

    def test_apply_keeps_the_file_mode(self):
        folder = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, str(folder), True)
        runs = folder / "runs.jsonl"
        runs.write_text('{"helper_id":"h1"}\n')
        runs.chmod(0o640)
        result = run("apply", runs, FIXTURE, "--helper-id", "h1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(stat.S_IMODE(runs.stat().st_mode), 0o640)

    def test_a_runs_file_that_cannot_be_read_exits_2(self):
        folder = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, str(folder), True)
        runs = folder / "runs.jsonl"
        runs.write_text('{"helper_id":"h1"}\n')
        runs.chmod(0)
        self.addCleanup(runs.chmod, 0o644)
        try:
            runs.read_bytes()
        except PermissionError:
            pass
        else:
            self.skipTest("this user can read a file with no permissions (root)")
        result = run("apply", runs, FIXTURE, "--helper-id", "h1")
        self.assertEqual(result.returncode, 2)
        self.assertIn(str(runs), result.stderr)
        self.assertNotIn("Traceback", result.stderr)
        runs.chmod(0o644)
        self.assertEqual(runs.read_text(), '{"helper_id":"h1"}\n')

    def test_apply_waits_while_the_handback_lock_is_held(self):
        import handback
        folder = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, str(folder), True)
        runs = folder / "runs.jsonl"
        original = json.dumps({"helper_id": "h1"}) + "\n"
        runs.write_text(original)
        started = threading.Event()
        release = threading.Event()

        def hold():
            with handback.runs_lock(runs):
                started.set()
                release.wait(5)

        holder = threading.Thread(target=hold)
        holder.start()
        self.assertTrue(started.wait(2))
        done = threading.Event()

        def apply():
            transcript_cost.apply_counts(runs, "h1", {key: 1 for key in transcript_cost.FIELDS})
            done.set()

        worker = threading.Thread(target=apply)
        worker.start()
        blocked = False
        for _ in range(20):
            if done.is_set():
                break
            worker.join(0.05)
            if worker.is_alive():
                blocked = True
                break
        self.assertTrue(blocked)
        self.assertEqual(runs.read_text(), original)
        release.set()
        self.assertTrue(done.wait(2))
        holder.join(2)
        worker.join(2)
        self.assertEqual(json.loads(runs.read_text())["turns"], 1)

    def test_bad_usage_exits_2(self):
        folder = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, str(folder), True)
        path = folder / "bad.jsonl"
        path.write_text('{"type":"assistant","message":{"role":"assistant","usage":{"input_tokens":true}}}\n')
        result = run("count", path)
        self.assertEqual(result.returncode, 2)
        self.assertIn("input_tokens", result.stderr)


if __name__ == "__main__":
    unittest.main()
