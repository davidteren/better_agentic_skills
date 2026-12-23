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
GATE = PLUGIN / "skills" / "ba-orchestration-gate" / "SKILL.md"

WIRING = {
    RULES: ["/fit-plan-assist", "/fit-validate-plan mode:agent", "/ba-orchestration-gate",
            "plan:<the group's plan file>", "mode:new-commits", "/fit-audit", "/fit-from-pr-learnings", "/ce-code-review"],
    PREPARE: ["/fit-plan-assist", "/fit-validate-plan mode:agent", "/ba-orchestration-gate", "builder rule 5"],
    PLANNER: ["/fit-plan-assist", "/fit-validate-plan mode:agent"],
    BUILDER: ["/ba-orchestration-gate", "Rule 5 gives each call in full", "the builder call of rule 5",
              "the later-commit call of rule 5", "/ce-code-review"],
    # Rule 5 of RULES.md holds the arguments of each gate call. The gate skill holds the review calls. tests/test_gate_wiring.py checks their order.
    GATE: ["/ce-code-review", "/fit-review mode:agent", "plan:<path>", "prior:<path to the last report>",
           "/cubic-loop", "mode:new-commits"],
}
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
    GATE: ["Never run `/fit-review` in default interactive mode", "Run `/cubic-loop` in local mode only"],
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


if __name__ == "__main__":
    unittest.main()
