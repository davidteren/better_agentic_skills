"""Check that the documents list the same review names as the hand-back script."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from script_loader import ROOT, load_script  # noqa: E402

handback = load_script("handback")

P = ROOT / "plugins" / "ba-orchestration"
RUN_SKILL = P / "skills" / "ba-orchestration-run" / "SKILL.md"
STATUS_SKILL = P / "skills" / "ba-orchestration-status" / "SKILL.md"
PLANNER = P / "agents" / "ba-planner.md"
README = P / "README.md"
PLAN_CHECKS = "`fit-plan-assist` and `fit-validate-plan` are plan checks, not review names."


def read(path):
    return " ".join(path.read_text().split())


class ReviewNamesTest(unittest.TestCase):
    def test_the_lists(self):
        self.assertEqual(handback.REVIEW_NAMES, ("ce-code-review", "fit-review", "cubic-loop"))
        self.assertEqual(handback.REVIEW_LENSES, handback.REVIEW_NAMES[:2])

    def test_every_document_names_the_same_reviews(self):
        names = ["`%s`" % name for name in handback.REVIEW_NAMES]
        sentence = "The review names are %s and %s." % (", ".join(names[:-1]), names[-1])
        for path in (RUN_SKILL, STATUS_SKILL, PLANNER, README):
            self.assertIn(sentence, read(path), path.name)

    def test_plan_checks_are_not_review_names(self):
        for path in (STATUS_SKILL, PLANNER):
            self.assertIn(PLAN_CHECKS, read(path), path.name)
        self.assertNotIn("`fit-review`, `fit-plan-assist`, `fit-validate-plan` or `cubic-loop`", read(STATUS_SKILL))


if __name__ == "__main__":
    unittest.main()
