"""gate_cost.py: each review step and each request counts once, for the right step.

The made-up sessions copy the record shapes of real Claude Code transcripts.
"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from script_loader import ROOT, SCRIPTS, load_script

gate_cost = load_script("gate_cost")

LENSES = ("ce-code-review", "fit-review", "cubic-loop")
USAGE = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")
S1, S2, S3, S4 = ("00000000-0000-4000-8000-00000000000%d" % n for n in (1, 2, 3, 4))


def at(minute, day=1):
    return "2026-01-%02dT10:%02d:00.000Z" % (day, minute)


def says(minute, rid, tokens=(1, 10, 100, 1000), tool=None, day=1, **given):
    """One request. tool is (tool call id, tool name)."""
    content = [{"type": "tool_use", "id": tool[0], "name": tool[1], "input": given}] if tool else []
    return {"type": "assistant", "timestamp": at(minute, day), "message": {
        "id": rid, "content": content, "usage": dict(zip(USAGE, tokens))}}


def prompt(minute, text="go on", day=1, **extra):
    return dict({"type": "user", "timestamp": at(minute, day), "message": {"content": text}}, **extra)


def result(minute, tid, error=False, **detail):
    return {"type": "user", "timestamp": at(minute), "toolUseResult": detail, "message": {"content": [
        {"type": "tool_result", "tool_use_id": tid, "content": detail.get("text", "ok"), "is_error": error}]}}


def write(path, rows, meta=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    if meta:
        path.with_suffix(".meta.json").write_text(json.dumps(meta), encoding="utf-8")


class Case(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root, self.run_folder = Path(tmp.name, "root"), Path(tmp.name, "run")
        self.root.mkdir()
        self.run_folder.mkdir()
        self.put("WORKLIST.md", "# Worklist\n")
        self.state(S1)

    def put(self, name, text):
        (self.run_folder / name).write_text(text, encoding="utf-8")

    def state(self, *sessions):
        self.put("STATE.md", "".join("- session %s\n" % name for name in sessions))

    def lenses(self, *names):
        self.put("run-config.yml", "review_lenses: %s\n" % ", ".join(names))

    def runs(self, *helper_ids):
        self.put("runs.jsonl", "".join(json.dumps({"group": "a", "helper_id": id_}) + "\n" for id_ in helper_ids))

    def session(self, name, rows, project="-x-sample"):
        write(self.root / project / (name + ".jsonl"), rows)

    def helper(self, name, rows, meta=None, folder=""):
        write(self.root / "-x-sample" / S1 / "subagents" / folder / ("agent-%s.jsonl" % name), rows, meta)

    def call(self, *args):
        return gate_cost.main([str(self.run_folder), "--root", str(self.root), *args])

    def text(self, *args):
        code, message = self.call(*args)
        self.assertEqual(code, 0, message)
        return message

    def measure(self, *args):
        found = json.loads(self.text("--json", *args))
        found["by_step"] = {step["lens"]: step for step in found["steps"]}
        return found

    def command(self, *args, env=None):
        return subprocess.run([sys.executable, str(SCRIPTS / "gate_cost.py"), *args], capture_output=True, text=True,
                              env=dict(os.environ, **(env or {})))

    def assert_exit_2(self, done, *parts):
        self.assertEqual((done.returncode, done.stdout), (2, ""), done.stderr)
        for part in parts:
            self.assertIn(part, done.stderr)


class TimedReviewTest(Case):
    def record(self, **times):
        folder = self.run_folder / "gates"
        folder.mkdir()
        entry = dict({"result": "ran", "head": "a" * 40}, **times)
        (folder / ("a" * 40 + ".json")).write_text(
            json.dumps({"head": "a" * 40, "open": {}, "lenses": {"fit-review": entry}}), encoding="utf-8")

    def rows(self):
        write_call = says(9, "m3", tool=("b1", "Bash"), command='gate_record.py write --time '
                          '"fit-review=2026-01-01T10:02:00Z,2026-01-01T10:05:00Z"')
        return [prompt(0), says(1, "m0"), says(3, "m1", tool=("a1", "Agent")), says(4, "m2"), write_call]

    def test_a_review_with_no_skill_call_is_read_from_the_record(self):
        self.session(S1, self.rows())
        self.helper("x", [prompt(3), says(8, "h1")], {"toolUseId": "a1"})
        self.record(started="2026-01-01T10:02:00Z", ended="2026-01-01T10:05:00Z")
        step = self.measure()["by_step"]["fit-review"]
        self.assertEqual((step["runs"], step["total_tokens"], step["helper_tokens"]), (1, 3333, 1111))

    def test_the_last_answer_in_the_end_second_counts(self):
        last = dict(says(5, "end"), timestamp="2026-01-01T10:05:00.500Z")
        self.session(S1, self.rows()[:-1] + [last, self.rows()[-1]])
        self.record(started="2026-01-01T10:02:00Z", ended="2026-01-01T10:05:00Z")
        self.assertEqual(self.measure()["by_step"]["fit-review"]["total_tokens"], 3333)

    def test_a_skill_call_inside_the_times_is_the_same_run(self):
        rows = self.rows()
        rows.insert(2, says(2, "s", tool=("t1", "Skill"), skill="fit-review"))
        self.session(S1, rows)
        self.record(started="2026-01-01T10:02:00Z", ended="2026-01-01T10:05:00Z")
        self.assertEqual(self.measure()["by_step"]["fit-review"]["runs"], 1)

    def test_a_record_with_no_times(self):
        self.session(S1, self.rows())
        self.record()
        found = self.measure()
        self.assertEqual(found["by_step"]["fit-review"]["runs"], 0)
        self.assertTrue(found["partial"])


class StepTest(Case):
    def test_two_steps_and_a_helper(self):
        self.session(S1, [
            prompt(0),
            says(1, "m0"),
            says(2, "m1", tool=("t1", "Skill"), skill="compound-engineering:ce-code-review"),
            says(3, "m2", tool=("a1", "Agent")),
            says(3, "m2", tool=("a2", "Agent")),  # the same request, written as two records
            says(12, "m3", tool=("t2", "Skill"), skill="fit-review"),
            says(15, "m4"),
            prompt(50),  # the person comes back later: the wait does not count
            says(51, "m5"),
        ])
        self.helper("x", [prompt(3), says(11, "h1", (2, 20, 200, 2000)), says(13, "h2")], {"toolUseId": "a1"})
        found = self.measure()
        review, fit = found["by_step"]["ce-code-review"], found["by_step"]["fit-review"]
        # m1, m2 and the helper, which still works after the next step starts at minute 12
        self.assertEqual(review["tokens"], {"input": 5, "cache_write": 50, "cache_read": 500, "output": 5000})
        self.assertEqual(review["helper_tokens"], 3333)
        self.assertEqual((review["runs"], review["runs_in_helpers"], review["minutes"]), (1, 0, 1.0))
        self.assertEqual((fit["total_tokens"], fit["minutes"]), (2222, 3.0))
        self.assertEqual(sum(found["all_work"].values()), 7 * 1111 + 2222)
        self.assertEqual((found["sessions_read"], found["helpers_read"], found["helpers_not_linked"]), (1, 1, 0))
        self.assertFalse(found["partial"])

    def test_step_in_a_helper_and_its_own_helpers(self):
        self.session(S1, [prompt(0), says(1, "m1", tool=("a1", "Agent"))])
        self.helper("builder", [
            prompt(1, "build it"),
            says(2, "b1"),
            says(3, "b2", tool=("t1", "Skill"), skill="ce-code-review"), result(3, "t1"),
            prompt(3, "Base directory for this skill: /x/skills/ce-code-review\n", isMeta=True, sourceToolUseID="t1"),
            says(4, "b3", tool=("a2", "Agent")),
            prompt(9, "next task", isMeta=True, origin={"kind": "coordinator"}),
            says(10, "b4"),
        ], {"toolUseId": "a1"})
        self.helper("lens", [prompt(4), says(5, "l1", tool=("a3", "Agent"))], {"toolUseId": "a2"})
        self.helper("deep", [prompt(5), says(6, "d1")], {"toolUseId": "a3"})
        # Another builder at the same time has nothing to do with the step.
        self.helper("other", [prompt(4), says(5, "o1")], {"toolUseId": "a1"})
        step = self.measure()["by_step"]["ce-code-review"]
        self.assertEqual((step["runs"], step["runs_in_helpers"]), (1, 1))
        self.assertEqual((step["total_tokens"], step["helper_tokens"]), (4444, 2222))

    def test_a_step_inside_a_step_counts_for_the_inner_one_only(self):
        self.lenses(*LENSES, "outer-lens")
        self.session(S1, [prompt(0), says(1, "m1", tool=("t1", "Skill"), skill="outer-lens"),
                          says(2, "m2", tool=("a1", "Agent"))])
        self.helper("x", [prompt(2), says(3, "h1"), says(4, "h2", tool=("t2", "Skill"), skill="cubic-loop"),
                          says(5, "h3")], {"toolUseId": "a1"})
        found = self.measure()
        self.assertEqual(found["by_step"]["outer-lens"]["total_tokens"], 3333)
        self.assertEqual(found["by_step"]["cubic-loop"]["total_tokens"], 2222)
        self.assertEqual(sum(found["all_work"].values()), 5555)

    def test_work_of_a_helper_after_its_step_ended_does_not_count(self):
        self.lenses(*LENSES, "outer-lens")
        self.session(S1, [prompt(0), says(1, "m1", tool=("t1", "Skill"), skill="outer-lens"),
                          says(2, "m2", tool=("a1", "Agent")), prompt(5), says(6, "m3")])
        self.helper("x", [prompt(2), says(3, "h1"),
                          prompt(9, "a new task", isMeta=True, origin={"kind": "coordinator"}),
                          says(10, "h2", (5, 50, 500, 5000), tool=("a2", "Agent"))], {"toolUseId": "a1"})
        self.helper("below", [prompt(10), says(11, "d1")], {"toolUseId": "a2"})
        found = self.measure()
        self.assertEqual(found["by_step"]["outer-lens"]["helper_tokens"], 1111)
        self.assertEqual(sum(found["all_work"].values()), 5 * 1111 + 5555)

    def test_an_earlier_task_still_counts_after_the_step_ended(self):
        self.session(S1, [prompt(0), says(1, "m1", tool=("t1", "Skill"), skill="fit-review"),
                          says(2, "m2", tool=("a1", "Agent")), prompt(5), says(6, "m3")])
        self.helper("x", [prompt(2), says(3, "h1"),
                          prompt(4, "an earlier task", isMeta=True, origin={"kind": "coordinator"}), says(7, "h2"),
                          prompt(9, "a new task", isMeta=True, origin={"kind": "coordinator"}), says(10, "h3")],
                    {"toolUseId": "a1"})
        self.assertEqual(self.measure()["by_step"]["fit-review"]["helper_tokens"], 2222)  # h1 and h2

    def test_after_an_inner_step_its_helper_counts_for_the_open_outer_step(self):
        self.lenses(*LENSES, "outer-lens")
        self.session(S1, [prompt(0), says(1, "m1", tool=("t1", "Skill"), skill="outer-lens"),
                          says(2, "m2", tool=("a1", "Agent"))])
        self.helper("x", [says(3, "h1", tool=("t2", "Skill"), skill="fit-review"),
                          says(4, "h2", tool=("a2", "Agent")),
                          prompt(6, "next", isMeta=True, origin={"kind": "coordinator"})], {"toolUseId": "a1"})
        self.helper("below", [says(5, "d1"), says(7, "d2")], {"toolUseId": "a2"})
        found = self.measure()
        # d2 is work on the task of the inner step, so it counts there until "below" gets a new task
        self.assertEqual(found["by_step"]["fit-review"]["total_tokens"], 4444)
        self.assertEqual(found["by_step"]["outer-lens"]["total_tokens"], 2222)

    def test_a_new_task_after_an_inner_step_counts_for_the_open_outer_step(self):
        self.lenses(*LENSES, "outer-lens")
        self.session(S1, [prompt(0), says(1, "m1", tool=("t1", "Skill"), skill="outer-lens"),
                          says(2, "m2", tool=("a1", "Agent"))])
        self.helper("x", [says(3, "h1", tool=("t2", "Skill"), skill="fit-review"),
                          prompt(6, "next", isMeta=True, origin={"kind": "coordinator"}),
                          says(8, "h2")], {"toolUseId": "a1"})
        found = self.measure()
        self.assertEqual(found["by_step"]["fit-review"]["total_tokens"], 1111)
        self.assertEqual(found["by_step"]["outer-lens"]["total_tokens"], 3333)  # m1, m2 and h2

    def test_hidden_record_of_a_skill_call_is_not_a_second_run(self):
        self.session(S1, [
            prompt(0, "<command-name>/cubic-loop</command-name>", origin={"kind": "human"}),
            says(1, "m1", tool=("t1", "Skill"), skill="cubic-loop"), result(1, "t1"),
            prompt(1, "Base directory for this skill: /x/skills/cubic-loop\n", isMeta=True, sourceToolUseID="t1",
                   uuid="u1"),
            says(2, "m2")])
        step = self.measure()["by_step"]["cubic-loop"]
        self.assertEqual((step["runs"], step["total_tokens"]), (1, 2222))

    def test_a_machine_turn_with_no_origin_does_not_end_a_step(self):
        self.session(S1, [prompt(0), says(1, "m1", tool=("t1", "Skill"), skill="cubic-loop"),
                          prompt(2, "plain text", turnOrigin="host_synthetic"), says(3, "m2"),
                          prompt(4, "typed", turnOrigin="human"), says(5, "m3")])
        self.assertEqual(self.measure()["by_step"]["cubic-loop"]["total_tokens"], 2222)

    def test_tagged_records_with_no_origin_do_not_end_a_step(self):
        self.session(S1, [prompt(0), says(1, "m1", tool=("t1", "Skill"), skill="cubic-loop"),
                          prompt(2, "<task-notification>done</task-notification>"),
                          prompt(3, [{"type": "text", "text": "<system-reminder>x</system-reminder>"}]),
                          says(4, "m2")])
        self.assertEqual(self.measure()["by_step"]["cubic-loop"]["total_tokens"], 2222)

    def test_helpers_linked_by_the_tool_result(self):
        self.session(S1, [
            prompt(0), says(1, "m1", tool=("t1", "Skill"), skill="fit-review"),
            says(2, "m2", tool=("a1", "Agent")), result(2, "a1", agentId="old"),
            says(3, "m3", tool=("w1", "Workflow")), result(3, "w1", text="Run ID: wf_12-ab"),
        ])
        self.helper("old", [says(4, "h1")])  # older versions write no .meta.json
        self.helper("wf", [says(5, "h2")], {"workflowPhase": "review"}, folder="workflows/wf_12-ab")
        self.helper("lost", [says(5, "h3")])
        found = self.measure()
        self.assertEqual(found["by_step"]["fit-review"]["helper_tokens"], 2222)
        self.assertEqual((found["helpers_read"], found["helpers_not_linked"], found["partial"]), (3, 1, True))
        self.assertIn("\npartial: helpers not linked: 1. The numbers are a lower bound.\n", self.text())

    def test_copies_in_a_forked_session_count_once(self):
        self.state(S1, S2)
        first = [prompt(0), says(1, "m1", tool=("t1", "Skill"), skill="cubic-loop"), says(5, "m2")]
        self.session(S2, first + [says(9, "m3")])
        self.session(S1, first + [prompt(20), says(21, "m4")])
        found = self.measure()
        step = found["by_step"]["cubic-loop"]
        self.assertEqual((step["runs"], step["minutes"], step["total_tokens"]), (1, 8.0, 3333))
        self.assertEqual(sum(found["all_work"].values()), 4444)

    def test_records_that_a_forked_helper_copied_count_for_the_session(self):
        starts = says(2, "m2", tool=("a1", "Agent"))
        self.session(S1, [prompt(0), says(1, "m1", tool=("t1", "Skill"), skill="cubic-loop"), starts])
        self.helper("x", [starts, says(3, "h1")], {"toolUseId": "a1"})
        files = [gate_cost.read(str(path), LENSES) for path in sorted(self.root.rglob("*.jsonl"))]
        for order in (files, files[::-1]):
            step = gate_cost.measure(order, LENSES, set())["steps"][2]
            self.assertEqual((step["minutes"], step["total_tokens"], step["helper_tokens"]), (1.0, 3333, 1111))

    def test_a_copy_continued_days_later_does_not_stretch_the_step(self):
        self.state(S1, S2)
        first = [prompt(0), says(1, "m1", tool=("t1", "Skill"), skill="cubic-loop"), says(5, "m2")]
        self.session(S1, first + [prompt(6), says(7, "m3")])
        self.session(S2, first + [says(5, "m4", day=3), prompt(6, day=3)])
        step = self.measure()["by_step"]["cubic-loop"]
        self.assertEqual((step["runs"], step["minutes"], step["total_tokens"]), (1, 4.0, 2222))

    def test_a_typed_step_in_a_fork_counts_once(self):
        self.state(S1, S2)
        first = [prompt(0, "Base directory for this skill: /x/skills/cubic-loop\n", isMeta=True, uuid="u1"),
                 says(1, "m1")]
        self.session(S1, first)
        self.session(S2, first + [prompt(20), says(21, "m2")])
        step = self.measure()["by_step"]["cubic-loop"]
        self.assertEqual((step["runs"], step["total_tokens"]), (1, 1111))

    def test_cubic_is_the_program_of_the_command(self):
        for command in ("cubic review", "cd x && cubic review -j", "timeout 600 cubic review", "VAR=1 cubic review",
                        "~/.cubic/bin/cubic review", "cd x\ncubic run", "out=$(cubic review -j)",
                        'out="$(cubic review -j)"', "# don't stop\ncubic review", 'A="x y" cubic review',
                        "cat > f <<'EOF'\ntext\nEOF\ncubic review"):
            self.assertTrue(gate_cost.runs_cubic(command), command)
        for command in ('git commit -m "fix local cubic review findings"', 'grep -rn "cubic run" docs/',
                        'gh pr comment 5 --body "hosted cubic review is pending"',
                        'git commit -m "$(cat <<\'EOF\'\nfix it\n\ncubic review found this\nEOF\n)"',
                        'git commit -m "fix (cubic review findings)"', 'git commit -m "fix\ncubic review findings"',
                        "echo 'a; cubic review'", "ls # x; cubic review"):
            self.assertFalse(gate_cost.runs_cubic(command), command)

    def test_typed_step_and_records_that_do_not_end_a_step(self):
        self.session(S1, [
            prompt(0, "<command-message>x</command-message><command-name>/cubic-loop</command-name>",
                   origin={"kind": "human"}),
            prompt(0, "Base directory for this skill: /x/skills/other-folder\n", isMeta=True, uuid="u1"),
            says(1, "m1"),
            prompt(2, "<task-notification>done</task-notification>", origin={"kind": "task-notification"}),
            prompt(3, "This session is being continued from an earlier one", isCompactSummary=True),
            prompt(4, "from another session", isMeta=True, origin={"kind": "peer"}),
            says(5, "m2", tool=("t1", "Skill"), skill="fit-review"),
            result(5, "t1", error=True),  # denied: it did not run and does not end the step
            says(6, "m3"),
            prompt(7, "<system-reminder>x</system-reminder> now do this", origin={"kind": "human"}),
            says(8, "m4"),
        ])
        found = self.measure()
        self.assertEqual([step["lens"] for step in found["steps"] if step["runs"]], ["cubic-loop"])
        step = found["by_step"]["cubic-loop"]
        self.assertEqual((step["runs"], step["minutes"], step["total_tokens"]), (1, 6.0, 3333))

    def test_cubic_cli_calls(self):
        self.session(S1, [
            says(1, "m3", tool=("c1", "Bash"), command="cubic review -j"), result(4, "c1"),
            says(5, "m4", tool=("c2", "Bash"), command="cubic review", run_in_background=True), result(5, "c2"),
        ])
        self.assertEqual(self.measure()["cubic_cli"], {"calls": 2, "timed_calls": 1, "minutes": 3.0})
        retro = self.text().split("retro lines:\n")[1]
        self.assertIn("\ncubic CLI: calls 2, minutes 3.0 in the foreground, tokens not known\n", retro)

    def test_table(self):
        self.session(S1, [prompt(0), says(1, "m1", (0, 0, 2500000, 0), tool=("t1", "Skill"), skill="fit-review")])
        lines = self.text().split("\n")
        self.assertEqual(lines[0], "review steps: sessions read: 1, helper transcripts read: 0 (sessions named: 1, "
                                   "with no transcript: 0, helpers with no transcript: 0, helpers not linked: 0, "
                                   "lines of runs.jsonl with no helper id: 0)")
        self.assertEqual([cell.strip() for cell in lines[1].split("  ") if cell.strip()],
                         ["step", "runs", "runs in helpers", "minutes", "total tokens", "helper tokens", "input",
                          "cache write", "cache read", "output"])
        self.assertEqual(lines[3].split(), ["fit-review", "1", "0", "0.0", "2,500,000", "0", "0", "0", "2,500,000", "0"])
        retro = lines[lines.index("retro lines:") + 1:lines.index("limits:")]
        self.assertIn("fit-review: runs 1, minutes 0.0, tokens 2,500,000 (all kinds, with cache reads)", retro)
        self.assertEqual(lines[lines.index("limits:") + 1:], ["- " + limit for limit in gate_cost.LIMITS])

    def test_table_with_no_step_run(self):
        self.session(S1, [prompt(0), says(1, "m1")])
        self.assertIn("retro lines:\nce-code-review: no run found\nfit-review: no run found\n"
                      "cubic-loop: no run found\nlimits:\n", self.text())


class RunHelperTest(Case):
    """In a session with no typed prompt, the start or the continuation of a helper of the run ends a step."""

    def steps(self, tool, *more, **given):
        self.session(S1, [prompt(0), says(1, "m1", tool=("t1", "Skill"), skill="ce-code-review"), says(4, "m2"),
                          says(6, "m3", tool=("a1", tool), **given), says(20, "m4"),
                          says(30, "m5", tool=("t2", "Skill"), skill="fit-review"), *more])
        self.helper("b1", [prompt(7), says(8, "h1", (2, 20, 200, 2000)), says(15, "h2")],
                    {"toolUseId": "a1" if tool == "Agent" else "a0"})
        return self.measure()

    def assert_first_step_ended(self, found):
        first = found["by_step"]["ce-code-review"]
        self.assertEqual((first["total_tokens"], first["helper_tokens"], first["minutes"]), (2222, 0, 3.0))
        self.assertEqual(found["by_step"]["fit-review"]["total_tokens"], 1111)
        self.assertEqual(sum(found["all_work"].values()), 6 * 1111 + 2222)

    def test_a_run_helper_started_after_a_step_ends_it(self):
        self.runs("b1")
        self.assert_first_step_ended(self.steps("Agent"))

    def test_a_message_to_a_run_helper_ends_the_step(self):
        self.runs("b1")
        self.assert_first_step_ended(self.steps("SendMessage", to="b1"))

    def test_the_first_message_ends_the_step(self):
        self.runs("b1")
        found = self.steps("SendMessage", says(12, "m6", tool=("a2", "SendMessage"), to="b1"), to="b1")
        self.assertEqual(found["by_step"]["ce-code-review"]["minutes"], 3.0)

    def test_a_denied_message_does_not_end_the_step(self):
        self.runs("b1")
        found = self.steps("SendMessage", result(6, "a1", error=True), to="b1")
        self.assertEqual(found["by_step"]["ce-code-review"]["minutes"], 19.0)

    def test_a_reviewer_agent_still_counts_for_its_step(self):
        self.runs()
        first = self.steps("Agent")["by_step"]["ce-code-review"]
        # m1 to m4, and both requests of the helper
        self.assertEqual((first["total_tokens"], first["helper_tokens"], first["minutes"]), (7777, 3333, 19.0))


class GateRecordTest(Case):
    """A review round with no new Skill call is no step. The gate records show that it is missing."""

    def setUp(self):
        super().setUp()
        self.session(S1, [prompt(0), says(1, "m1", tool=("t1", "Skill"), skill="ce-code-review"), says(2, "m2")])

    def record(self, head, **lenses):
        (self.run_folder / "gates").mkdir(exist_ok=True)
        entries = {name.replace("_", "-"): {"head": at, "result": result} for name, (at, result) in lenses.items()}
        self.put("gates/%s.json" % head, json.dumps({"head": head, "lenses": entries, "open": {}}))

    def not_found(self):
        found = self.measure()
        return [step["runs_not_found"] for step in found["steps"]], found["partial"]

    def test_more_reviewed_commits_than_steps_is_partial(self):
        self.record("aa", ce_code_review=("aa", "ran"), fit_review=("aa", "skipped"))
        self.record("bb", ce_code_review=("aa", "ran"), cubic_loop=("bb", "ran"))  # bb repeats the review of aa
        self.record("cc", ce_code_review=("cc", "ran"), cubic_loop=("cc", "ran"), old_lens=("cc", "ran"))
        self.assertEqual(self.not_found(), ([1, 0, 2], True))
        self.assertIn("\npartial: review runs in the gate records with no step: ce-code-review 1, cubic-loop 2 (their "
                      "work counts for no step or for another one). A step can hold work of such a run, so its "
                      "numbers can be too low or too high.\n", self.text())

    def test_a_missing_round_that_counts_for_the_open_step_is_no_lower_bound(self):
        self.record("aa", ce_code_review=("aa", "ran"), fit_review=("aa", "ran"))  # m2 is the work of fit-review
        self.assertEqual(self.not_found(), ([0, 1, 0], True))
        self.assertEqual(self.measure()["by_step"]["ce-code-review"]["total_tokens"], 2222)
        self.assertNotIn("lower bound", self.text())

    def test_the_stage_skill_of_a_verifier_or_planner_is_no_review_step(self):
        self.record("aa", ce_code_review=("aa", "ran"))
        self.record("bb", ce_code_review=("bb", "ran"))
        self.put("runs.jsonl", "".join(json.dumps({"role": role, "helper_id": id_}) + "\n" for role, id_ in
                                       (("verifier", "v"), ("planner", S2), ("builder", "b"))))
        call = [says(3, "v1", tool=("t2", "Skill"), skill="ce-code-review"), says(4, "v2")]
        self.helper("v", call)
        self.session(S2, [says(3, "p1", tool=("t3", "Skill"), skill="ce-code-review")])
        self.assertEqual(self.not_found(), ([1, 0, 0], True))  # the second review stays visible as missing
        step = self.measure()["by_step"]["ce-code-review"]
        self.assertEqual((step["runs"], step["total_tokens"]), (1, 2222))
        self.helper("b", [says(5, "b1", tool=("t4", "Skill"), skill="cubic-loop")])
        self.assertEqual(self.measure()["by_step"]["cubic-loop"]["runs"], 1)

    def test_as_many_steps_as_reviewed_commits_is_not_partial(self):
        self.record("aa", ce_code_review=("aa", "ran"))
        self.assertEqual(self.not_found(), ([0, 0, 0], False))

    def test_a_run_with_no_gates_folder_is_not_partial(self):
        self.assertEqual(self.not_found(), ([0, 0, 0], False))

    def test_a_gate_record_that_cannot_be_read_is_exit_2(self):
        self.record("aa")
        self.put("gates/aa.json", "{")
        self.assertEqual(self.call(), (2, "error: cannot read a gate record of the run"))


class SourceTest(Case):
    def one_step(self, rid, skill="fit-review"):
        return [says(1, "m" + rid, tool=("t" + rid, "Skill"), skill=skill)]

    def test_sessions_come_from_state_md_the_flag_and_a_helper_session(self):
        self.runs(S3)
        for name in (S1, S2, S3, S4):
            self.session(name, self.one_step(name), project="-x-other" if name == S2 else "-x-sample")
        found = self.measure("--session", S2)
        self.assertEqual((found["sessions_read"], found["sessions_named"], found["helpers_not_found"]), (3, 2, 0))
        self.assertEqual(found["by_step"]["fit-review"]["runs"], 3)

    def test_a_missing_session_marks_the_retro_lines_partial(self):
        self.state(S1, S2)
        self.session(S1, self.one_step("1"))
        found = self.measure()
        self.assertEqual((found["sessions_not_found"], found["partial"]), (1, True))
        self.assertIn("\nretro lines:\npartial: named sessions with no transcript: 1 of 2. The numbers are a lower "
                      "bound.\n", self.text())

    def test_a_helper_id_with_no_transcript_is_counted(self):
        self.runs("gone", "here")
        self.session(S1, [says(1, "m1", tool=("a1", "Agent"))])
        self.helper("here", [says(2, "h1")], {"toolUseId": "a1"})
        self.assertEqual(self.measure()["helpers_not_found"], 1)
        self.assertIn("\npartial: helpers with no transcript: 1. The numbers are a lower bound.\n", self.text())

    def test_a_line_with_no_helper_id_is_counted(self):
        self.put("runs.jsonl", '{"group": "a"}\n{"helper_id": null}\n{"helper_id": 7}\n{"helper_id": ""}\nnot JSON\n')
        self.session(S1, self.one_step("1"))
        found = self.measure()
        self.assertEqual((found["helpers_without_id"], found["helpers_not_found"], found["partial"]), (4, 0, False))

    def test_nothing_found_says_not_measured(self):
        missing = str(self.root / "missing")
        one = "not measured: none of the 1 named sessions has a transcript on this computer"
        self.assertTrue(self.text().startswith(one))
        found = self.measure()
        self.assertEqual((found["measured"], found["partial"]), (False, False))
        self.assertEqual([step["runs"] for step in found["steps"]], [0, 0, 0])
        done = self.command(str(self.run_folder), env={"CLAUDE_CONFIG_DIR": missing})
        self.assertEqual((done.returncode, done.stdout.startswith(one)), (0, True))
        (self.run_folder / "STATE.md").unlink()
        self.assertTrue(self.text().startswith("not measured: STATE.md names no session. Give one with --session ID.\n"
                                               "limits:\n"))

    def test_the_default_root_is_the_config_folder(self):
        config = self.root / "config"
        write(config / "projects" / "-x-sample" / (S1 + ".jsonl"), self.one_step("1"))
        done = self.command(str(self.run_folder), env={"CLAUDE_CONFIG_DIR": str(config)})
        self.assertIn("\nfit-review: runs 1,", done.stdout)

    def test_the_steps_are_the_lenses_of_the_run(self):
        self.lenses("ce-code-review", "outer-lens")
        self.session(S1, self.one_step("1") + self.one_step("2", "x:outer-lens"))
        self.assertEqual([(step["lens"], step["runs"]) for step in self.measure()["steps"]],
                         [("ce-code-review", 0), ("outer-lens", 1)])

    def test_a_bad_id_from_runs_jsonl_is_skipped(self):
        self.runs("../x", "*")
        self.session(S1, self.one_step("1"))
        self.session(S2, self.one_step("2"))
        self.assertEqual(self.measure()["sessions_read"], 1)

    def test_a_bad_record_is_skipped(self):
        bad_time = dict(says(2, "m2"), timestamp="x")
        self.session(S1, self.one_step("1") + [bad_time, says(3, "m3")])
        with (self.root / "-x-sample" / (S1 + ".jsonl")).open("a") as out:
            out.write('[]\n"text"\n' + json.dumps(says(4, "m4"))[:60])
        self.assertEqual(self.measure()["by_step"]["fit-review"]["total_tokens"], 2222)

    def test_a_transcript_cut_inside_a_character_is_skipped(self):
        self.session(S1, self.one_step("1"))
        with (self.root / "-x-sample" / (S1 + ".jsonl")).open("ab") as out:
            out.write('{"type": "user", "message": {"content": "\u00e9'.encode("utf-8")[:-1])
        self.assertEqual(self.measure()["by_step"]["fit-review"]["total_tokens"], 1111)

    def test_cache_write_is_the_number_of_transcript_cost(self):
        usage = {"cache_creation": {"ephemeral_5m_input_tokens": 30, "ephemeral_1h_input_tokens": 4}}
        record = self.one_step("1")[0]
        record["message"]["usage"] = usage
        self.session(S1, [record])
        self.assertEqual(self.measure()["by_step"]["fit-review"]["tokens"]["cache_write"],
                         load_script("transcript_cost").cache_write(usage))
        self.assertEqual(self.measure()["all_work"]["cache_write"], 34)

    def test_output_holds_counts_only(self):
        self.runs("b1")
        self.session(S1, [prompt(0, "MARKERWORD"), *self.one_step("1"),
                          says(2, "m2", tool=("c1", "Bash"), command="echo MARKERWORD; cubic review")],
                     project="-x-MARKERWORD")
        for output in (self.text(), self.text("--json")):
            for secret in ("MARKERWORD", str(self.root), str(self.run_folder), S1, "b1"):
                self.assertNotIn(secret, output)


class ExitTest(Case):
    def test_a_run_config_with_no_lenses_line_is_exit_2(self):
        self.put("run-config.yml", "stage_plan: planner\n")
        self.assert_exit_2(self.command(str(self.run_folder)), "error: run-config.yml is not valid. ")

    def test_a_config_error_holds_no_path_and_no_value(self):
        self.put("run-config.yml", "review_lenses: /x/secret\n")
        self.assertEqual(self.call(), (2, "error: run-config.yml is not valid (line 1). `ba_config.py run-settings` "
                                          "prints the reason."))

    def test_a_folder_with_no_worklist_is_exit_2(self):
        (self.run_folder / "WORKLIST.md").unlink()
        for folder in (str(self.run_folder), str(self.root / "missing")):
            done = self.command(folder)
            self.assert_exit_2(done, "error: the folder is not a run folder (no WORKLIST.md)")
            self.assertNotIn(folder, done.stderr)

    def test_a_bad_session_flag_is_exit_2(self):
        self.assert_exit_2(self.command(str(self.run_folder), "--session", "*"), "--session")

    def test_a_root_that_is_not_a_folder_is_exit_2(self):
        self.assert_exit_2(self.command(str(self.run_folder), "--root", str(self.root / "missing")), "--root")

    def test_a_state_file_that_is_not_text_is_exit_2(self):
        (self.run_folder / "STATE.md").write_bytes(b"\xff\xfe\xff")
        done = self.command(str(self.run_folder), "--root", str(self.root))
        self.assert_exit_2(done, "error: cannot read STATE.md: UnicodeDecodeError")
        self.assertNotIn(str(self.root), done.stderr)

    def test_a_transcript_that_cannot_be_read_is_exit_2(self):
        (self.root / "-x-sample" / (S1 + ".jsonl")).mkdir(parents=True)
        self.assertEqual(self.call(), (2, "error: cannot read a transcript: IsADirectoryError"))

    def test_a_crash_is_exit_2(self):
        with mock.patch.object(gate_cost, "measure", side_effect=RuntimeError("/x/secret")):
            self.assertEqual(self.call(), (2, "error: unexpected failure in gate_cost.py: RuntimeError"))


class GateCostDocsTest(unittest.TestCase):
    PLUGIN = ROOT / "plugins" / "ba-orchestration"
    TEMPLATES = PLUGIN / "skills" / "ba-orchestration-prepare" / "references" / "templates"

    def test_the_retro_has_a_part_for_the_review_steps(self):
        retro = (self.TEMPLATES / "RETRO.md").read_text(encoding="utf-8")
        section = retro.split("## What cost the most")[1].split("\n## ")[0]
        self.assertIn("\nReview steps: ", section)
        self.assertIn("`tools/scripts/gate_cost.py`", section)

    def test_the_close_out_copies_the_retro_lines(self):
        run = "<orchestration folder>/<project>/<run folder>"
        text = ('Copy each line under "retro lines" of `python3 %s/tools/scripts/gate_cost.py %s` into the retro, or '
                'write "not measured" with the reason it prints. If it exits 2, the report did not run: write "not '
                'measured: " and its message in the retro, and continue.' % (run, run))
        for name in ("ORCHESTRATOR.main-branch.md", "ORCHESTRATOR.integration-branch.md"):
            with self.subTest(name):
                template = (self.TEMPLATES / name).read_text(encoding="utf-8")
                step = next(line for line in template.splitlines() if line.startswith("6. Write `reports/RETRO.md`"))
                self.assertEqual((template.count(text), step.count(text)), (1, 1))

    def test_the_lists_name_the_script(self):
        readme = (self.PLUGIN / "README.md").read_text(encoding="utf-8")
        files = (self.PLUGIN / "docs" / "FILES.md").read_text(encoding="utf-8")
        manifest = json.loads((self.PLUGIN / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        scripts = next(line for line in files.splitlines() if line.startswith("The scripts are "))
        self.assertIn("\n| Script | `scripts/gate_cost.py` | ", readme)
        self.assertIn("`gate_cost.py`", scripts)
        self.assertIn("\n### The review step report\n", files)
        self.assertIn("gate_cost.py", manifest["description"])


if __name__ == "__main__":
    unittest.main()
