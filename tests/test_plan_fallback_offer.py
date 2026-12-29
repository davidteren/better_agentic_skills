"""Check the offer to plan on the fallback model, and the reminder to check those plans later."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from script_loader import ROOT  # noqa: E402

PLUGIN = ROOT / "plugins" / "ba-orchestration"
SKILLS = PLUGIN / "skills"
TEMPLATES = SKILLS / "ba-orchestration-prepare" / "references" / "templates"
NAME = "When the planning model is low or out"


def flat(path):
    return " ".join(path.read_text(encoding="utf-8").split())


class PlanFallbackOfferTest(unittest.TestCase):
    def setUp(self):
        self.run_skill = flat(SKILLS / "ba-orchestration-run" / "SKILL.md")
        self.section = self.run_skill.split("## %s " % NAME)[1].split(" ## The lock ")[0]

    def test_it_asks_once_before_the_lock_and_never_in_the_middle(self):
        for phrase in ("after the checks and before the lock", "It is low from 80%", "Ask one question",
                       "at extra high", "Wait for the reset", "Do not ask and do not stop"):
            self.assertIn(phrase, self.section)
        self.assertEqual(self.run_skill.count("AskUserQuestion"), 1)
        start = self.run_skill.split("## Every start, in order ")[1]
        self.assertLess(start.index(NAME), start.index('2. The lock'))

    def test_no_answer_continues_and_only_the_owner_can_choose_to_wait(self):
        self.assertIn("remove an old `wait` row, write no row and continue", self.section)
        self.assertIn('"Plan fallback" cell that says `wait`', self.section)
        self.assertIn("Unless the row says `wait`", self.section)
        self.assertIn("`now, high`, `now, xhigh`, `when out, high` or `wait`", self.section)

    def test_it_covers_the_merge_order_and_the_limits_of_other_runs(self):
        self.assertIn("the merge order of an integration run", self.section)
        self.assertIn("on another run folder that `QUEUE.md` names", self.section)

    def test_the_limit_rules_point_to_the_offer(self):
        for name in ("ORCHESTRATOR.main-branch.md", "ORCHESTRATOR.integration-branch.md"):
            self.assertIn('unless "%s" in the run skill' % NAME, flat(TEMPLATES / name), name)

    def test_each_fallback_plan_is_noted_and_the_reminder_ends(self):
        for phrase in ("PLAN-CHECKS.md", "`open`, `checked` or `dismissed`", "first message of every start",
                       "last message of the run", "Change no code and no plan"):
            self.assertIn(phrase, self.section)
        status = flat(SKILLS / "ba-orchestration-status" / "SKILL.md")
        self.assertIn("PLAN-CHECKS.md", status)
        self.assertIn(NAME, status)
        self.assertIn("Say nothing about `checked` and `dismissed` rows", status)
        self.assertIn("PLAN-CHECKS.md", flat(PLUGIN / "docs" / "FILES.md"))


if __name__ == "__main__":
    unittest.main()
