"""Check the parked status: the rules, the run files, the templates, the schemas and the skills."""

import json
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "ba-orchestration"
SKILLS = PLUGIN / "skills"
TEMPLATES = SKILLS / "ba-orchestration-prepare" / "references" / "templates"
RUN_FILES = [TEMPLATES / "ORCHESTRATOR.main-branch.md", TEMPLATES / "ORCHESTRATOR.integration-branch.md"]
FILES_DOC = PLUGIN / "docs" / "FILES.md"
FIXTURE = ROOT / "tests" / "fixtures" / "parked"
NOT_BLOCKING_MARK = '"(parked, does not block the build)"'
SCHEMAS = [PLUGIN / "schema" / "planner-return.schema.json", PLUGIN / "schema" / "builder-return.schema.json"]


def read(path):
    return " ".join(path.read_text(encoding="utf-8").split())


def section(path, heading):
    return path.read_text(encoding="utf-8").split(heading + "\n", 1)[1].split("\n## ", 1)[0]


class ParkedStatusTest(unittest.TestCase):
    def test_parked_is_a_documented_status(self):
        lines = [line for line in (TEMPLATES / "WORKLIST.md").read_text(encoding="utf-8").splitlines()
                 if line.startswith("Status values:")]
        self.assertEqual(len(lines), 1)
        self.assertIn("`parked`", lines[0])
        self.assertTrue([line for line in FILES_DOC.read_text(encoding="utf-8").splitlines()
                         if line.startswith("| `parked` |")])

    def test_the_rules_list_what_cannot_be_undone(self):
        text = (TEMPLATES / "RULES.md").read_text(encoding="utf-8")
        self.assertLess(text.index("## What cannot be undone"), text.index("## Hard stops"))
        rules = section(TEMPLATES / "RULES.md", "## What cannot be undone")
        for word in ("money", "deletes data", "public contract", "visibility", "release"):
            self.assertIn(word, rules)
        planner = section(TEMPLATES / "RULES.md", "## Rules for a planner")
        self.assertIn("parked_choices", planner)
        self.assertIn("(parked)", planner)

    def test_the_parked_section_is_the_same_in_both_run_files(self):
        main, integration = (section(path, "## Parked groups") for path in RUN_FILES)
        self.assertEqual(main, integration)
        text = " ".join(main.split())
        for phrase in ("set the group to `parked`", "A `no-go` verdict wins", "A builder's row stops nothing",
                       "Continue with the other groups", "Never guess", "answer sent: <group> builder: <the question>", 'Never write "Owner\'s answer"'):
            self.assertIn(phrase, text)

    def test_the_summary_lists_parked_groups_first(self):
        for path in RUN_FILES:
            self.assertIn("first the parked groups, each with its question and its default", read(path), path.name)

    def test_the_decisions_template_has_the_parked_table(self):
        text = (TEMPLATES / "DECISIONS.md").read_text(encoding="utf-8")
        heading = "## Parked (the run waits for the owner)"
        self.assertLess(text.index("## Open (owner)"), text.index(heading))
        self.assertLess(text.index(heading), text.index("## Made"))
        parked = section(TEMPLATES / "DECISIONS.md", heading)
        for needle in ("Owner's answer", "`default`", "`skip`"):
            self.assertIn(needle, parked)

    def test_the_exception_is_named_where_the_rule_is(self):
        for path in RUN_FILES:
            self.assertIn("The one exception is a parked choice", read(path), path.name)
        for path in (TEMPLATES / "RULES.md", TEMPLATES / "BRIEF.md", PLUGIN / "agents" / "ba-builder.md"):
            self.assertIn('The one exception is a choice from "What cannot be undone"', read(path), path.name)

    def test_parked_choices_has_one_meaning(self):
        for path in SCHEMAS + [FILES_DOC]:
            self.assertNotIn("touch money", read(path), path.name)
        for path in SCHEMAS:
            self.assertIn("What cannot be undone", read(path), path.name)

    def test_the_skills_know_parked(self):
        self.assertIn("A `parked` row", read(SKILLS / "ba-orchestration-run" / "SKILL.md"))
        status = read(SKILLS / "ba-orchestration-status" / "SKILL.md")
        for phrase in ("A `parked` group is not a problem", "`YOU` wins over `QUIET`", "Parked questions first"):
            self.assertIn(phrase, status)


class NotBlockingTest(unittest.TestCase):
    """A parked choice that does not block the build (issue #100)."""

    def items(self):
        text = section(RUN_FILES[0], "## Parked groups")
        return {number: " ".join(body.split()) for number, body in
                re.findall(r"^(\d)\. (.*?)(?=^\d\. |\Z)", text, re.M | re.S)}

    def test_only_the_planner_schema_has_the_field_and_it_is_optional(self):
        planner, builder = (json.loads(path.read_text(encoding="utf-8")) for path in SCHEMAS)
        self.assertIn("parked_not_blocking", planner["properties"])
        self.assertNotIn("parked_not_blocking", planner["required"])
        self.assertNotIn("parked_not_blocking", builder["properties"])

    def test_the_planner_rule_says_when_a_choice_does_not_block(self):
        planner = " ".join(section(TEMPLATES / "RULES.md", "## Rules for a planner").split())
        for phrase in ("A parked choice blocks the build, unless you say that it does not", NOT_BLOCKING_MARK,
                       "`parked_not_blocking`", "Count what the merge starts", "When you are not sure, it blocks",
                       "Put the action in no unit"):
            self.assertIn(phrase, planner)

    def test_the_builder_rule_leaves_the_action_out(self):
        rules = " ".join(section(TEMPLATES / "RULES.md", "## What cannot be undone").split())
        self.assertIn("For a builder, a choice that the plan marks " + NOT_BLOCKING_MARK + " is not yours to take", rules)
        self.assertIn("so do not write it in `parked_choices`", rules)

    def test_only_a_choice_that_blocks_the_build_parks_the_group(self):
        items = self.items()
        for phrase in ("unless `parked_not_blocking` of the same record holds the same text",
                       "One choice or more blocks the build", "set the group to `parked`",
                       "No choice blocks the build: the group gets `plan-go`", "you still add the rows of item 2"):
            self.assertIn(phrase, items["1"])
        self.assertIn('"Blocks the build": `yes` or `no`', items["2"])
        self.assertIn("A builder's row always says `no`", items["2"])
        self.assertIn("A question that has a row gets no second row", items["2"])
        for path in RUN_FILES:
            self.assertIn("A group whose planner's record has a parked choice that blocks the build, and a `go` or "
                          "`go without <item>` verdict, gets `parked`", read(path), path.name)
            self.assertNotIn("record has `parked_choices` and a `go`", read(path), path.name)

    def test_an_empty_cell_blocks_the_build(self):
        self.assertIn("A planner's row blocks the build, unless its cell \"Blocks the build\" says `no`",
                      self.items()["5"])
        self.assertIn('A planner\'s row with no "Blocks the build" cell counts too',
                      read(SKILLS / "ba-orchestration-run" / "SKILL.md"))

    def test_only_the_rows_that_block_hold_a_group(self):
        text = self.items()["5"]
        for phrase in ("A `parked` group whose rows that block the build all have an answer",
                       "A `parked` group with some of these answers stays `parked`",
                       "a planner row that blocks the build and has no answer sets `parked`",
                       "a planner row that blocks the build and has a `skip` answer sets `skipped`",
                       "with the answers to its planner rows that block the build added to the builder's brief"):
            self.assertIn(phrase, text)

    def test_an_answer_that_blocks_nothing_reaches_one_builder(self):
        text = self.items()["5"]
        for phrase in ("A row that does not block the build, with an answer other than `skip`",
                       "The group has no pull request yet: add the answer to the brief of the builder that starts or "
                       "continues the work",
                       "start one builder on the same branch",
                       "The group is not built (`plan-no-go` or `skipped`): name the answer in the summary",
                       "The pull request is merged, or the answer needs no change on the branch",
                       "An answer that you first see at the summary starts no builder",
                       "It does not relax a hard stop"):
            self.assertIn(phrase, text)

    def test_the_table_has_the_column_before_the_answer(self):
        for path in (TEMPLATES / "DECISIONS.md", FIXTURE / "myapp" / "2026-03-01-parked" / "DECISIONS.md"):
            parked = section(path, "## Parked (the run waits for the owner)")
            header = [line for line in parked.splitlines() if line.startswith("| Group |")]
            self.assertEqual(len(header), 1, path)
            self.assertTrue(header[0].endswith("| Blocks the build | Owner's answer |"), path)
        self.assertNotIn("A planner's row stops its group", read(TEMPLATES / "DECISIONS.md"))
        self.assertNotIn("a planner's row stops its group", read(FILES_DOC))

    def test_a_missing_record_keeps_the_mark(self):
        for path in RUN_FILES + [SKILLS / "ba-orchestration-run" / "SKILL.md"]:
            text = read(path)
            self.assertIn('"(parked)"', text, path.name)
            self.assertRegex(text, re.escape(NOT_BLOCKING_MARK) + r" (row )?as `--parked-not-blocking`", path.name)
        for path in RUN_FILES:
            self.assertEqual(read(path).count("as `--parked-not-blocking`"), 1, path.name)
            self.assertIn("a row that does not block the build has its own", read(path), path.name)

    def test_the_owner_reads_what_a_new_start_does(self):
        for path in RUN_FILES:
            text = " ".join(section(path, "## After the run (the owner)").split())
            self.assertIn("It builds a group that waited for the answer", text, path.name)
            self.assertIn("A question that does not block the build already has its pull request", text, path.name)
        self.assertIn("do step 5 before you merge its pull request", read(RUN_FILES[0]))
        self.assertIn("before the pull request of its group is merged", read(TEMPLATES / "DECISIONS.md"))

    def test_each_builder_text_leaves_a_listed_choice_out_of_the_record(self):
        for path in (TEMPLATES / "RULES.md", TEMPLATES / "BRIEF.md", PLUGIN / "agents" / "ba-builder.md"):
            self.assertRegex(read(path), "[Aa] choice that the plan marks " + re.escape(NOT_BLOCKING_MARK) +
                             ", with no answer in (your|this) brief, is listed already: leave the action out, and do "
                             "not write it in `parked_choices`", path.name)
        self.assertIn("Only for a builder: a choice that the plan marks", read(TEMPLATES / "RULES.md"))

    def test_a_waiting_group_keeps_its_wait(self):
        self.assertIn("A group with the status `waiting` keeps `waiting` in both cases. When its condition is true, "
                      "item 5 sets its status", self.items()["1"])
        for phrase in ("no start can use an answer to a row of that group, also when the row blocks the build",
                       "When the condition is true, set the status in the order that the third bullet below gives"):
            self.assertIn(phrase, self.items()["5"])
        for path in RUN_FILES:
            self.assertIn("verdict, gets `parked`, but a `waiting` group keeps `waiting`", read(path), path.name)
            self.assertIn("sets `plan-go` (a `waiting` group keeps `waiting`)", read(path), path.name)
            self.assertIn("then each question with no answer that blocks the build of a `waiting` group", read(path),
                          path.name)

    def test_a_revised_plan_updates_the_rows(self):
        text = self.items()["2"]
        for phrase in ('no answer or an answer that still fits: set "Blocks the build" and the default in its row',
                       "its row has an answer that does not fit the choice as it is now",
                       "never delete or change <owner name>'s words", "a `skip` was given when the row said `no`",
                       "add a new row with an empty answer", "remove the row when it has no answer",
                       "A replaced row counts for nothing",
                       'about the rows of "Parked" means only the rows that are not replaced'):
            self.assertIn(phrase, text)

    def test_a_group_with_two_verifier_lines_gets_no_builder_for_an_answer(self):
        text = self.items()["5"]
        self.assertIn('that is not "final", that has fewer than two verifier lines, and whose pull request is not '
                      "merged", text)
        self.assertIn("or the group has two verifier lines", text)
        self.assertLess(text.index("or the group has two verifier lines"), text.index("start one builder on the same"))
        for path in RUN_FILES:
            self.assertIn("The run does not change #N again", read(path), path.name)
        self.assertIn("when two verifiers already checked it", read(TEMPLATES / "DECISIONS.md"))

    def test_an_answer_is_read_before_the_run_merges(self):
        text = self.items()["5"]
        self.assertIn("right before you merge a pull request", text)
        self.assertIn('The row of the group says "final", or the group has two verifier lines (count them as step 2 of '
                      '"Verify step" does): start no builder for it', text)
        self.assertIn("the verify step runs on the new head", text)
        self.assertIn("Each other answer needs no new start", text)
        merge = read(RUN_FILES[1])
        self.assertLess(merge.index('Right before the merge, read "Parked" again'),
                        merge.index("Then merge it (`RULES.md`"))
        self.assertIn("the run merges that one itself", merge)

    def test_the_owner_is_told_about_an_open_question_before_the_merge(self):
        for path in RUN_FILES:
            text = read(path)
            self.assertIn("start the run again before you merge #N", text, path.name)
            self.assertIn('a row in "Parked" has no answer or an answer that is not used yet', text, path.name)
        self.assertIn("start the run again before the merge", read(TEMPLATES / "RULES.md"))
        self.assertIn("also not after `default`", read(TEMPLATES / "DECISIONS.md"))
        self.assertIn("`needs owner (<n> answers not used yet: start the run again)`", read(FILES_DOC))
        land = read(SKILLS / "ba-orchestration-land" / "SKILL.md")
        shown = land.index("show each row of that group with an empty answer cell")
        self.assertLess(shown, land.index("After the merge the run does not change this branch for your answer."))
        self.assertLess(shown, land.index('"Merge #<N> at <commit>'))

    def test_the_fixture_group_has_a_pull_request_and_its_question_is_listed(self):
        run = FIXTURE / "myapp" / "2026-03-01-parked"
        path = run / "returns" / "A-planner.json"
        scripts = PLUGIN / "scripts"
        check = subprocess.run([sys.executable, str(scripts / "handback.py"), "check", str(path)],
                               capture_output=True, text=True)
        self.assertEqual(check.returncode, 0, check.stderr)
        record = json.loads(path.read_text(encoding="utf-8"))
        self.assertTrue(record["parked_choices"])
        self.assertEqual(record["parked_not_blocking"], record["parked_choices"])
        shown = subprocess.run([sys.executable, str(scripts / "run_snapshot.py"), "--folder", str(FIXTURE),
                                "--now", "2026-03-01T12:00:00Z"], capture_output=True, text=True)
        self.assertEqual(shown.returncode, 0, shown.stderr)
        runs = json.loads(shown.stdout)["runs"]
        self.assertEqual(len(runs), 1)
        self.assertEqual([(group["step"], group["pr"]) for group in runs[0]["groups"]], [("pr", 7)])
        parked = [(item["group"], item["text"]) for item in runs[0]["needs_you"] if item["kind"] == "parked"]
        self.assertEqual(parked, [("A", "Delete the old export files after the merge?")])
        self.assertTrue(record["parked_choices"][0].startswith(parked[0][1]))


class DecisionCountTest(unittest.TestCase):
    def test_the_decisions_template_counts_outcomes(self):
        taken = section(TEMPLATES / "DECISIONS.md", "## Taken by the run")
        header = next(line for line in taken.splitlines() if line.startswith("| Group |"))
        self.assertTrue(header.endswith("| Outcome |"), header)
        for needle in ("`kept`", "`changed`", "`not read`", "A merge that the run made"):
            self.assertIn(needle, taken)

    def test_the_retro_has_the_count_line(self):
        self.assertIn("Kept: <n>. Changed: <n>. Not read: <n>.", section(TEMPLATES / "RETRO.md", "## Decisions"))

    def test_both_run_files_set_the_outcome(self):
        for path in RUN_FILES:
            text = read(path)
            for phrase in ("Count what <owner name> does with the choices", "A merge that the run made", "stays `not read`"):
                self.assertIn(phrase, text, path.name)
            self.assertIn('sets "Outcome" in `DECISIONS.md`', section(path, "## After the run (the owner)"), path.name)


if __name__ == "__main__":
    unittest.main()
