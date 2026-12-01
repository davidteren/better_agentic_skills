"""Check that the Expectation Fit calls survive in the rules, the prepare skill and the agent files."""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "ba-orchestration"
TEMPLATES = PLUGIN / "skills" / "ba-orchestration-prepare" / "references" / "templates"
RULES = TEMPLATES / "RULES.md"
PREPARE = PLUGIN / "skills" / "ba-orchestration-prepare" / "SKILL.md"
PLANNER = PLUGIN / "agents" / "ba-planner.md"
BUILDER = PLUGIN / "agents" / "ba-builder.md"

WIRING = {
    RULES: ["/fit-plan-assist", "/fit-validate-plan mode:agent", "/fit-review mode:agent", "plan:<path>",
            "prior:<path to the last report>", "/fit-audit", "/fit-from-pr-learnings", "/ce-code-review",
            "/cubic-loop"],
    PREPARE: ["/fit-plan-assist", "/fit-validate-plan mode:agent", "/fit-review mode:agent", "plan:<path>",
              "prior:<last report>"],
    PLANNER: ["/fit-plan-assist", "/fit-validate-plan mode:agent"],
    BUILDER: ["/fit-review mode:agent", "plan:<path>", "prior:<path to the last report>", "/ce-code-review",
              "/cubic-loop"],
}
ORDER = ["/ce-code-review", "/fit-review mode:agent", "/cubic-loop"]
# The calls a file names only to forbid them: the forbidding sentence must survive, not only the name.
FORBIDDEN = {
    RULES: ["Never run this skill in default interactive mode in a run",
            "never run `/fit-review` in default interactive mode", "Do not run `/fit-review` mid-build",
            "Do not run `/fit-audit` for the group", "Do not run `/fit-from-pr-learnings` in the run"],
    PREPARE: ["never default interactive mode for those skills", "no mid-build `/fit-review`, no per-group "
              "`/fit-audit`, and no `/fit-from-pr-learnings` in the run"],
    PLANNER: ["Never use default interactive mode", "Do not run `/fit-audit` or `/fit-from-pr-learnings`"],
    BUILDER: ["Never use default interactive mode", "No `/fit-review` mid-build, no `/fit-audit`, no "
              "`/fit-from-pr-learnings`"],
}


def normalise(text):
    """Join wrapped lines: the prepare skill wraps a call over two lines."""
    return " ".join(text.split())


def missing(text, needles):
    """Return the needles that are not in the text."""
    text = normalise(text)
    return [needle for needle in needles if needle not in text]


class FitWiringTest(unittest.TestCase):
    def test_missing_helper(self):
        self.assertEqual(missing("run /fit-review with plan:<path>", ["/fit-review mode:agent", "plan:<path>"]),
                         ["/fit-review mode:agent"])

    def test_each_file_holds_its_calls(self):
        for path, needles in WIRING.items():
            with self.subTest(file=str(path.relative_to(ROOT))):
                self.assertEqual(missing(path.read_text(encoding="utf-8"), needles), [])

    def test_forbidden_calls_stay_forbidden(self):
        for path, sentences in FORBIDDEN.items():
            with self.subTest(file=path.name):
                self.assertEqual(missing(path.read_text(encoding="utf-8"), sentences), [])

    def test_review_order(self):
        for path in [RULES, BUILDER]:
            with self.subTest(file=path.name):
                text = normalise(path.read_text(encoding="utf-8"))
                positions = [text.find(needle) for needle in ORDER]
                self.assertNotIn(-1, positions)
                self.assertEqual(positions, sorted(positions))


if __name__ == "__main__":
    unittest.main()
