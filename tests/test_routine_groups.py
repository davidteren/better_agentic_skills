"""Check that a routine group runs one judging review, and that the rule for it is in every file that needs it."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from script_loader import SCRIPTS  # noqa: E402

sys.path.insert(0, str(SCRIPTS))
import ba_config  # noqa: E402

PLUGIN = Path(__file__).resolve().parent.parent / "plugins" / "ba-orchestration"
SKILLS = PLUGIN / "skills"
TEMPLATES = SKILLS / "ba-orchestration-prepare" / "references" / "templates"
ORCHESTRATORS = [TEMPLATES / "ORCHESTRATOR.main-branch.md", TEMPLATES / "ORCHESTRATOR.integration-branch.md"]


def flat(path):
    return " ".join(path.read_text(encoding="utf-8").split())


class RoutineGroupTest(unittest.TestCase):
    def assert_holds(self, path, *words):
        text = flat(path)
        for word in words:
            with self.subTest(file=path.name, word=word):
                self.assertIn(word, text)

    def test_the_rule_is_written_down(self):
        self.assert_holds(TEMPLATES / "RULES.md", "## Routine and full groups", "more than 400 lines",
                          "more than 10 files", "security, sign-in or permissions, payments or billing",
                          "You are not sure.", "A group with no such line is `full`.",
                          "A P0 or P1 finding makes the group `full`.", "A routine group gets no verifier")

    def test_the_default_is_one_judging_review(self):
        self.assertEqual(ba_config.judging_lenses(ba_config.DEFAULT_ROUTINE_LENSES), ("ce-code-review",))
        self.assertIn("(by default `ce-code-review`)", flat(TEMPLATES / "RULES.md"))

    def test_the_orchestrators_check_the_mark_before_the_reviews(self):
        for path in ORCHESTRATORS:
            text = flat(path)
            self.assertLess(text.index("**Routine or full.**"), text.index("Before you run `/ce-code-review` and"))
            self.assert_holds(path, "`pr-open #N (not verified: routine)`", "change the line to `full` with the reason",
                              "the reason \"routine group\"")

    def test_a_group_that_becomes_full_runs_the_lenses_that_it_left_out(self):
        self.assert_holds(TEMPLATES / "RULES.md", "also before the first judging call",
                          'the reason "routine group" holds for no lens, also when the builder\'s record gives it',
                          "A lens that `DECISIONS.md` waives stays waived")
        for path in ORCHESTRATORS:
            self.assert_holds(path, "change the line to `full` with the reason before the judging call",
                              'handle each "routine group" skip of the builder\'s record as a review that waits')

    def test_the_record_keeps_a_routine_skip_only_while_the_group_is_routine(self):
        for path in ORCHESTRATORS:
            self.assert_holds(path, "or that the group leaves out because it is still routine",
                              'while this group is routine, each lens with the reason "routine group"."',
                              'in a group that is still routine, each skip with the reason "routine group"')
        self.assert_holds(SKILLS / "ba-orchestration-run" / "SKILL.md", "but only while the group is routine")

    def test_a_group_that_becomes_full_later_runs_only_what_was_left_out(self):
        for path in ORCHESTRATORS:
            self.assert_holds(path, "make the judging call again with `lenses:<lens>` for each judging lens that was left out",
                              'A group that became `full` after the first run gets no "routine group" skip here.',
                              'This group is full now: `cubic-loop` has no "routine group" skip any more.')
        gate = SKILLS / "ba-orchestration-gate" / "SKILL.md"
        self.assert_holds(gate, "`lenses:fit-review`, runs that lens only", "so their entries in the record stay")
        for path in (gate, SKILLS / "ba-orchestration-run" / "SKILL.md"):  # A run of 0.11.0 has routine groups too.
            self.assert_holds(path, 'One exception: when its `RULES.md` has the section "Routine and full groups"')

    def test_a_waived_routine_lens_makes_the_group_full(self):
        self.assert_holds(TEMPLATES / "RULES.md",
                          "The `routine lens:` lines name at least one judging lens, and `DECISIONS.md` "
                          "waives each judging lens on them")

    def test_an_integration_run_can_merge_a_routine_group(self):
        words = "whose row says `not verified: routine`"
        self.assert_holds(ORCHESTRATORS[1], words)
        self.assert_holds(TEMPLATES / "RULES.integration-branch-additions.md", words)

    def test_each_caller_knows_the_two_kinds(self):
        self.assert_holds(SKILLS / "ba-orchestration-prepare" / "SKILL.md", "mark each group `routine` or `full`",
                          "When you are not sure, write `full`")
        self.assert_holds(TEMPLATES / "WORKLIST.md", "- Review: <`routine`, or `full` with the reason;")
        self.assert_holds(TEMPLATES / "BRIEF.md", '"Review: routine" or "Review: full"')
        for path in (PLUGIN / "agents" / "ba-builder.md", SKILLS / "ba-orchestration-gate" / "SKILL.md",
                     SKILLS / "ba-orchestration-run" / "SKILL.md", SKILLS / "ba-orchestration-status" / "SKILL.md"):
            self.assert_holds(path, "routine group")


if __name__ == "__main__":
    unittest.main()
