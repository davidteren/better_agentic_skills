"""Check the run pane snapshot (plugins/ba-orchestration/scripts/run_snapshot.py)."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from script_loader import ROOT, SCRIPTS, load_script  # noqa: E402

run_snapshot = load_script("run_snapshot")
runstate = load_script("runstate")

SCRIPT = SCRIPTS / "run_snapshot.py"
SAMPLE = ROOT / "evals" / "orchestration" / "run-folders"
NOW = "2026-02-01T12:00:00Z"

WORKLIST = """# demo

## Groups, in build order

| Order | Group | Items | Status |
|---|---|---|---|
{rows}
"""

QUEUE = """# Orchestration queue

| # | Project | Run | Status | Start after |
|---|---|---|---|---|
{rows}
"""


def snap(folder, now=NOW):
    result = subprocess.run([sys.executable, str(SCRIPT), "--folder", str(folder), "--now", now],
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


class RunSnapshotTest(unittest.TestCase):
    def temp(self):
        folder = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, str(folder), True)
        return folder

    def make_run(self, folder, rows="| 1 | A Totals | #1 | building |", project="myapp", name="2026-02-01-demo"):
        run = folder / project / name
        (run / "state").mkdir(parents=True)
        (run / "WORKLIST.md").write_text(WORKLIST.format(rows=rows), encoding="utf-8")
        return run

    def write_queue(self, folder, status, name="2026-02-01-demo"):
        (folder / "QUEUE.md").write_text(QUEUE.format(rows="| 1 | myapp | `%s` | %s | |" % (name, status)),
                                         encoding="utf-8")

    def write_lock(self, run, heartbeat):
        (run / "LOCK").write_text(json.dumps({"session": "abcdefgh", "started_at": heartbeat,
                                              "heartbeat_at": heartbeat}), encoding="utf-8")

    def write_state(self, run, group, role, moment, at, pr=None):
        (run / "state" / ("%s-%s.json" % (group, role))).write_text(json.dumps(
            {"group": group, "role": role, "moment": moment, "at": at, "pr": pr, "note": None}), encoding="utf-8")

    def write_record(self, run, **record):
        with (run / "runs.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record) + "\n")

    def only_run(self, folder):
        data = snap(folder)
        self.assertEqual(len(data["runs"]), 1, data)
        return data["runs"][0]

    # 1
    def test_sample_run(self):
        data = snap(SAMPLE)
        self.assertEqual(data["schema_version"], 1)
        self.assertEqual(data["errors"], [])
        run = data["runs"][0]
        self.assertEqual((run["project"], run["run"]), ("myapp", "2026-02-01-sample"))
        group = run["groups"][0]
        self.assertEqual((group["id"], group["title"], group["step"], group["pr"]), ("A", "Invoice totals", "pr", 1))
        roles = {h["role"]: h for h in group["helpers"]}
        self.assertEqual((roles["builder"]["model"], roles["builder"]["effort"]), ("Opus 5.5", "medium"))
        self.assertEqual((roles["planner"]["model"], roles["planner"]["effort"]), ("Fable 5.2", "high"))
        self.assertEqual(roles["builder"]["context_tokens"], 90000)
        self.assertEqual(roles["builder"]["cap"], 250000)
        self.assertEqual(run["budget"], {"used": 150000, "cap": 1875000})  # from the run's own Budget table
        self.assertEqual(run["counts"], {"groups": 4, "merged": 0, "active": 0})
        self.assertEqual(run["health"], "healthy")

    # 2
    def test_status_to_step(self):
        table = {"todo": "todo", "planning (19:40)": "plan", "plan-go": "plan", "building": "build",
                 "pr-open #4": "pr", "verified #4": "verify", "needs-fix #4": "verify", "merged (today)": "merged",
                 "plan-no-go": "stopped", "blocked: review-loop": "stopped", "parked": "stopped",
                 "skipped": "stopped", "waiting": "stopped", "DONE 2026-12-02": None}
        folder = self.temp()
        rows = "\n".join("| %d | G%d x | #%d | %s |" % (n, n, n, status) for n, status in enumerate(table))
        self.make_run(folder, rows)
        run = self.only_run(folder)
        groups = run["groups"]
        self.assertEqual([g["step"] for g in groups], list(table.values()))
        self.assertEqual(groups[4]["pr"], 4)
        parked = [item for item in run["needs_you"] if item["kind"] == "parked"]
        self.assertEqual([item["group"] for item in parked], ["G10"])

    def test_an_unanswered_parked_row_needs_you_while_the_group_keeps_building(self):
        folder = self.temp()
        run = self.make_run(folder)
        self.write_queue(folder, "running")
        (run / "DECISIONS.md").write_text(
            "# d\n\n## Parked (the run waits for the owner)\n\n"
            "| Group | From | Question | Default (the recommendation) | Why it is parked | Owner's answer |\n"
            "|---|---|---|---|---|---|\n"
            "| A | builder | Spend money? | do not | a public contract | |\n"
            "| B | builder | Delete the table? | do not | deletes data | skip |\n",
            encoding="utf-8")
        parked = [item for item in self.only_run(folder)["needs_you"] if item["kind"] == "parked"]
        self.assertEqual([(item["group"], item["text"]) for item in parked], [("A", "Spend money?")])

    def test_a_parked_group_still_shows_its_unanswered_question(self):
        folder = self.temp()
        run = self.make_run(folder, "| 1 | A Billing | #1 | parked |")
        self.write_queue(folder, "running")
        (run / "DECISIONS.md").write_text(
            "# d\n\n## Parked (the run waits for the owner)\n\n"
            "| Group | From | Question | Default (the recommendation) | Why it is parked | Owner's answer |\n"
            "|---|---|---|---|---|---|\n"
            "| A | planner | Drop the column? | do not | deletes data | |\n",
            encoding="utf-8")
        parked = [item for item in self.only_run(folder)["needs_you"] if item["kind"] == "parked"]
        self.assertIn(("A", "Drop the column?"), [(item["group"], item["text"]) for item in parked])

    # 3
    def test_stale_lock_is_a_problem_only_while_running(self):
        for queue, expected in (("running (second pass)", True), ("done", False)):
            folder = self.temp()
            run = self.make_run(folder)
            self.write_lock(run, "2026-02-01T08:00:00Z")
            self.write_queue(folder, queue)
            result = self.only_run(folder)
            self.assertEqual(result["lock"]["state"], "stale")
            self.assertEqual(any("lock is stale" in p for p in result["problems"]), expected, result["problems"])
        self.assertEqual(result["queue"], "done")

    def test_unknown_queue_status_warns_without_guessing_who_must_act(self):
        folder = self.temp()
        self.make_run(folder)
        self.write_queue(folder, "needs review: check the totals")
        result = self.only_run(folder)
        self.assertIsNone(result["queue"])
        self.assertEqual(result["queue_note"], "needs review: check the totals")
        self.assertEqual(result["problems"], ["Unknown status in QUEUE.md: needs review: check the totals"])
        self.assertEqual(result["health"], "problem")
        self.assertEqual(result["needs_you"], [])

    def test_missing_and_recognized_queue_statuses_do_not_warn(self):
        folder = self.temp()
        self.make_run(folder)
        self.assertEqual(self.only_run(folder)["problems"], [])
        for status in ("", "waiting: check the totals", "running (third pass)", "done"):
            with self.subTest(status=status):
                self.write_queue(folder, status)
                self.assertEqual(self.only_run(folder)["problems"], [])

    def test_fresh_lock_and_queue_note(self):
        folder = self.temp()
        run = self.make_run(folder)
        self.write_lock(run, "2026-02-01T11:50:00Z")
        self.write_queue(folder, "running (third pass, started 18:20): planning A")
        result = self.only_run(folder)
        self.assertEqual(result["lock"]["state"], "fresh")
        self.assertEqual(result["queue_note"], "third pass, started 18:20: planning A")
        self.assertEqual(result["health"], "healthy")

    # 4
    def test_needs_you(self):
        folder = self.temp()
        run = self.make_run(folder, "| 1 | A x | #1 | building |\n| 2 | B y | #2 | blocked: a helper failed twice |")
        (run / "DECISIONS.md").write_text(
            "# d\n\n## Open (owner)\n\nNo row blocks the run.\n\n| # | Question | Default | Group |\n|---|---|---|---|\n"
            "| 1 | Pick the rounding rule | half up | A |\n\n## Made\n\n| # | Decision | Date |\n|---|---|---|\n"
            "| 2 | Not open | today |\n", encoding="utf-8")
        self.write_queue(folder, "needs owner: merge #605")
        result = self.only_run(folder)
        self.assertEqual([(n["kind"], n["group"]) for n in result["needs_you"]], [("blocked", "B"), ("queue", None)])
        self.assertEqual(result["queue"], "needs owner")
        self.assertEqual(result["needs_you"][1]["text"], "merge #605")
        self.assertEqual(result["open_decisions"], [{"text": "Pick the rounding rule", "group": "A"}])
        self.assertEqual(result["problems"], [])
        self.assertEqual(result["health"], "needs-you")

    def test_open_decisions_alone_do_not_need_you(self):
        folder = self.temp()
        run = self.make_run(folder, "| 1 | A x | #1 | building |")
        (run / "DECISIONS.md").write_text("## Open (owner)\n\n- Pick a name\n", encoding="utf-8")
        result = self.only_run(folder)
        self.assertEqual(result["needs_you"], [])
        self.assertEqual(result["open_decisions"], [{"text": "Pick a name", "group": None}])
        self.assertEqual(result["health"], "healthy")

    def test_open_list_items_and_placeholders(self):
        text = "## Open (owner)\n\n- Pick a name\n- <question>\n\n## Made\n\n- Not open\n"
        self.assertEqual(run_snapshot.open_decisions(text), [("Pick a name", None)])

    def test_queue_status_reads_each_form_of_needs_owner(self):
        for text in ("needs owner: merge #605", "needs-owner: merge #605", "needs the owner: merge #605",
                     "needs David: merge #605"):  # the last one is the word of versions before 0.12.0
            with self.subTest(text=text):
                self.assertEqual(run_snapshot.queue_status(text), ("needs owner", "merge #605"))

    def test_queue_status_does_not_read_a_name(self):
        self.assertEqual(run_snapshot.queue_status("needs Sam: merge #605"), (None, "needs Sam: merge #605"))

    def test_a_queue_row_with_no_note_gives_the_fixed_text(self):
        folder = self.temp()
        self.make_run(folder)
        self.write_queue(folder, "needs owner")
        self.assertEqual([item["text"] for item in self.only_run(folder)["needs_you"]], ["The queue says needs owner."])

    def test_open_decisions_reads_the_older_heading(self):
        self.assertEqual(run_snapshot.open_decisions("## Open (David)\n\n- Pick a name\n"), [("Pick a name", None)])

    def test_unanswered_parked_reads_the_older_heading_and_column(self):
        # The answer column is not the last one, so the name of the column decides.
        text = ("## Parked (the run waits for David)\n\n| Group | Question | David's answer | Note |\n|---|---|---|---|\n"
                "| A | Spend money? | | later |\n| B | Delete it? | skip | |\n")
        self.assertEqual(run_snapshot.unanswered_parked(text), [("Spend money?", "A")])

    def test_decisions_with_both_headings_gives_the_rows_of_both(self):
        table = "\n\n| Group | Question | %s | Note |\n|---|---|---|---|\n| %s | %s | | x |\n\n"
        text = ("## Parked (the run waits for David)" + table % ("David's answer", "A", "Older?")
                + "## Parked (the run waits for the owner)" + table % ("Owner's answer", "B", "Newer?"))
        self.assertCountEqual(run_snapshot.unanswered_parked(text), [("Older?", "A"), ("Newer?", "B")])
        text = "## Open (David)\n\n- Older\n\n## Open (owner)\n\n- Newer\n"
        self.assertCountEqual(run_snapshot.open_decisions(text), [("Older", None), ("Newer", None)])

    def test_snapshot_of_a_run_folder_from_an_older_version(self):
        folder = self.temp()
        run = self.make_run(folder)
        self.write_queue(folder, "needs David: merge #605")
        (run / "DECISIONS.md").write_text(
            "# d\n\n## Open (David)\n\n- Pick a name\n\n## Parked (the run waits for David)\n\n"
            "| Group | Question | David's answer |\n|---|---|---|\n| A | Spend money? | |\n", encoding="utf-8")
        result = self.only_run(folder)
        self.assertEqual(result["queue"], "needs owner")
        self.assertCountEqual([(item["kind"], item["text"]) for item in result["needs_you"]],
                              [("queue", "merge #605"), ("parked", "Spend money?")])
        self.assertEqual(result["open_decisions"], [{"text": "Pick a name", "group": None}])

    # 5
    def test_skipped_lens(self):
        for listed, expected in (("", True), ("\n## Skipped review lenses\n\n- expectation-fit: gives fit-review.\n",
                                              False)):
            folder = self.temp()
            run = self.make_run(folder)
            (run / "DECISIONS.md").write_text("# d\n" + listed, encoding="utf-8")
            self.write_record(run, group="A", role="builder", tools_skipped=[{"tool": "/expectation-fit:fit-review",
                                                                             "reason": "none"}])
            problems = self.only_run(folder)["problems"]
            self.assertEqual(any("skipped fit-review" in p for p in problems), expected, problems)

    def test_skipped_lens_uses_the_lenses_of_the_run(self):
        folder = self.temp()
        run = self.make_run(folder)
        (run / "run-config.yml").write_text("review_lenses: gr-verify\n", encoding="utf-8")
        self.write_record(run, group="A", role="planner", tools_skipped=[
            {"tool": "fit-plan-assist", "reason": "fit-review is not a lens of this run"}])
        self.assertEqual(self.only_run(folder)["problems"], [])
        self.write_record(run, group="A", role="builder", tools_skipped=[{"tool": "gr-verify", "reason": "no time"}])
        problems = self.only_run(folder)["problems"]
        self.assertEqual(len(problems), 1, problems)
        self.assertIn("A builder skipped gr-verify", problems[0])

    def test_a_lens_that_a_routine_group_leaves_out_is_no_problem(self):
        folder = self.temp()
        run = self.make_run(folder)
        config = run / "run-config.yml"
        config.write_text("review_lenses: ce-code-review, fit-review, cubic-loop\nroutine_lenses: ce-code-review\n",
                          encoding="utf-8")
        self.write_record(run, group="A", role="builder", tools_skipped=[
            {"tool": "fit-review", "reason": "routine group"}, {"tool": "cubic-loop", "reason": "routine group"}])
        self.assertEqual(self.only_run(folder)["problems"], [])
        # The one lens of a routine group cannot be left out, and an older run lets a group leave out none.
        self.write_record(run, group="A", role="builder", tools_skipped=[
            {"tool": "ce-code-review", "reason": "routine group"}])
        self.assertIn("A builder skipped ce-code-review", " ".join(self.only_run(folder)["problems"]))
        config.write_text("review_lenses: ce-code-review, fit-review, cubic-loop\n", encoding="utf-8")
        self.assertIn("A builder skipped fit-review", " ".join(self.only_run(folder)["problems"]))

    def test_a_waiver_names_the_whole_lens(self):
        folder = self.temp()
        run = self.make_run(folder)
        (run / "run-config.yml").write_text("review_lenses: gr, gr-verify\n", encoding="utf-8")
        (run / "DECISIONS.md").write_text("# d\n\n## Skipped review lenses\n\n- `/gr-verify`: no group needs it.\n",
                                          encoding="utf-8")
        self.write_record(run, group="A", role="builder", tools_skipped=[
            {"tool": "gr", "reason": "none"}, {"tool": "gr-verify", "reason": "none"}])
        self.assertEqual(self.only_run(folder)["problems"], [
            "A builder skipped gr, and DECISIONS.md does not list it under Skipped review lenses."])

    def test_a_skipped_stage_skill_is_a_problem(self):
        folder = self.temp()
        run = self.make_run(folder)
        (run / "run-config.yml").write_text("review_lenses: gr-verify\nstage_plan: gr-spec\nstage_build: gr-build\n"
                                            "stage_verify: gr-check\n", encoding="utf-8")
        self.write_record(run, group="A", role="planner", tools_skipped=[{"tool": "gr-build", "reason": "no use"}])
        self.write_record(run, group="A", role="builder", partial=True, tools_skipped=[
            {"tool": "gr-build", "reason": "stopped before the main work"}])
        self.assertEqual(self.only_run(folder)["problems"], [])
        skills = {"planner": "gr-spec", "builder": "gr-build", "verifier": "gr-check"}
        for role, name in skills.items():
            self.write_record(run, group="B", role=role, tools_skipped=[
                {"tool": "/green:" + name, "reason": "subagent: a private reason"}])
        self.assertEqual(self.only_run(folder)["problems"],
                         ["B %s skipped the stage skill %s." % pair for pair in skills.items()])

    def test_a_bad_run_config_is_one_problem(self):
        folder = self.temp()
        run = self.make_run(folder)
        (run / "run-config.yml").write_text("review_lenses: [gr-verify]\n", encoding="utf-8")
        self.write_record(run, group="A", role="builder", tools_skipped=[{"tool": "cubic-loop", "reason": "no time"}])
        problems = self.only_run(folder)["problems"]
        self.assertEqual(len(problems), 1, problems)
        self.assertTrue(problems[0].startswith("run-config.yml cannot be read: "), problems)

    def test_subagent_skip_is_not_a_problem(self):
        folder = self.temp()
        run = self.make_run(folder)
        self.write_record(run, group="A", role="builder",
                          tools_skipped=[{"tool": "ce-code-review", "reason": "subagent: the orchestrator runs it"}])
        self.assertEqual(self.only_run(folder)["problems"], [])

    # 6
    def test_caps(self):
        folder = self.temp()
        run = self.make_run(folder)
        self.write_state(run, "A", "builder", "done", "2026-02-01T11:00:00Z")
        self.write_record(run, group="A", role="builder", context_tokens=300000)
        self.write_record(run, group="A", role="planner", context_tokens=500000)
        result = self.only_run(folder)
        self.assertIn("A builder is over its cap: 300000 of 250000 context tokens.", result["problems"])
        # No Budget table: (200,000 + 250,000) x 1 group x 1.5.
        self.assertEqual(result["budget"], {"used": 800000, "cap": 675000})
        self.assertIn("The run is over its cap: 800000 of 675000 context tokens.", result["problems"])
        self.assertEqual(result["health"], "problem")

    def test_an_orchestrator_line_changes_no_problem_and_no_budget(self):
        folder = self.temp()
        run = self.make_run(folder)
        self.write_record(run, group="A", role="planner", context_tokens=500000)
        before = self.only_run(folder)
        self.write_record(run, role="orchestrator", model="Opus 5.6", effort="medium", pr=None, helper_id="s1",
                          turns=42, billed_input=1200, ran_models=["claude-opus-5-6"])
        self.assertEqual(self.only_run(folder), before)

    def test_budget_row_the_pane_does_not_know(self):
        table = ("## Budget\n\n| Cap | Value | When it is passed |\n|---|---|---|\n"
                 "| One verifier | 70,000 context tokens | A valid result stands. |\n%s"
                 "| The whole run | 900,000 context tokens | No new helper. |\n")
        row = "| The reviews of one group | 250,000 context tokens | A measure, not a stop. |\n"
        self.assertEqual(run_snapshot.budget_caps(table % row, 2), run_snapshot.budget_caps(table % "", 2))
        self.assertEqual(run_snapshot.budget_caps(table % row, 2),
                         ({"planner": 200000, "builder": 250000, "verifier": 70000}, 900000))

    def test_silent_helper(self):
        folder = self.temp()
        run = self.make_run(folder)
        self.write_state(run, "A", "builder", "branch-pushed", "2026-02-01T08:00:00Z", pr=7)
        (run / "state" / "B-planner.json").write_text("{", encoding="utf-8")
        result = self.only_run(folder)
        self.assertIn("A builder has written no state for 4 h 0 min (last: branch-pushed).", result["problems"])
        self.assertIn("state/B-planner.json cannot be read.", result["problems"])
        self.assertEqual(result["groups"][0]["pr"], 7)
        self.assertEqual(result["counts"]["active"], 1)

    def test_more_problems_and_unverified(self):
        folder = self.temp()
        run = self.make_run(folder, "| 1 | A x | #1 | needs-fix #3 (final, not verified) |")
        (run / "LOCK").write_text("{", encoding="utf-8")
        (run / "runs.jsonl").write_text('{"group": "A"}\nnot json\n', encoding="utf-8")
        self.write_state(run, "Z", "builder", "done", "2026-02-01T11:00:00Z")
        result = self.only_run(folder)
        self.assertEqual(result["lock"]["state"], "unreadable")
        self.assertIn("LOCK cannot be read.", result["problems"])
        self.assertIn("runs.jsonl has unreadable lines: 2.", result["problems"])
        self.assertIn("state/Z-builder.json names group Z, which is not in WORKLIST.md.", result["problems"])
        self.assertEqual([(n["kind"], n["group"]) for n in result["needs_you"]], [("unverified", "A")])
        self.assertEqual(result["groups"][0]["word"], "needs-fix")

    def test_a_refused_verifier_model_needs_the_owner(self):
        folder = self.temp()
        self.make_run(folder, "| 1 | A x | #1 | pr-open #3 (not verified: model opus refused) |\n"
                              "| 2 | B x | #2 | pr-open #4 |")
        result = self.only_run(folder)
        self.assertEqual([(n["kind"], n["group"]) for n in result["needs_you"]], [("unverified", "A")])
        self.assertEqual(result["health"], "needs-you")

    def test_writes_nothing(self):
        folder = self.temp()
        run = self.make_run(folder)
        self.write_lock(run, "2026-02-01T11:50:00Z")
        self.write_queue(folder, "running")
        before = sorted((str(p), p.stat().st_mtime_ns) for p in folder.rglob("*"))
        snap(folder)
        self.assertEqual(sorted((str(p), p.stat().st_mtime_ns) for p in folder.rglob("*")), before)

    # 7
    def test_bad_run_does_not_hide_the_others(self):
        folder = self.temp()
        self.make_run(folder)
        bad = self.make_run(folder, name="2026-01-01-bad")
        (bad / "WORKLIST.md").write_text("# no table\n", encoding="utf-8")
        data = snap(folder)
        self.assertEqual([r["run"] for r in data["runs"]], ["2026-02-01-demo"])
        self.assertEqual(data["errors"], ["myapp/2026-01-01-bad: WORKLIST.md has no groups table"])

    # 8
    def test_no_folder(self):
        data = snap(self.temp() / "missing")
        self.assertEqual((data["runs"], data["errors"]), ([], []))

    def test_finished_run_drops_open_decisions(self):
        folder = self.temp()
        run = self.make_run(folder, "| 1 | A x | #1 | merged |")
        (run / "DECISIONS.md").write_text("## Open (owner)\n\n- Pick a name\n", encoding="utf-8")
        result = self.only_run(folder)
        self.assertEqual((result["needs_you"], result["open_decisions"], result["health"]), ([], [], "done"))

    def test_closed_run_with_old_problems_is_done(self):
        folder = self.temp()
        run = self.make_run(folder, "| 1 | A x | #1 | merged |")
        self.write_record(run, group="A", role="builder", context_tokens=800000)  # over the run cap of 675,000
        result = self.only_run(folder)
        self.assertEqual(result["health"], "done")
        self.assertTrue(result["problems"])

    def test_done_health(self):
        folder = self.temp()
        self.make_run(folder, "| 1 | A x | #1 | merged |\n| 2 | B y | #2 | skipped |")
        self.assertEqual(self.only_run(folder)["health"], "done")

    def test_bad_now(self):
        result = subprocess.run([sys.executable, str(SCRIPT), "--now", "yesterday"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)

    def test_the_planning_claim_files_are_not_a_run(self):
        folder = self.temp()
        self.make_run(folder)
        before = snap(folder)
        (folder / "PLAN-CLAIM").write_text("{}", encoding="utf-8")
        (folder / "PLAN-CLAIM.mutex").write_text("", encoding="utf-8")
        self.assertEqual(snap(folder), before)


if __name__ == "__main__":
    unittest.main()
