"""Check that every file puts the review gate in one place (the gate pause) and keeps its model strong."""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "ba-orchestration"
TEMPLATES = PLUGIN / "skills" / "ba-orchestration-prepare" / "references" / "templates"
RULES = TEMPLATES / "RULES.md"
BRIEF = TEMPLATES / "BRIEF.md"
MAIN = TEMPLATES / "ORCHESTRATOR.main-branch.md"
INTEGRATION = TEMPLATES / "ORCHESTRATOR.integration-branch.md"
BUILDER = PLUGIN / "agents" / "ba-builder.md"
RUN_SKILL = PLUGIN / "skills" / "ba-orchestration-run" / "SKILL.md"
STATUS_SKILL = PLUGIN / "skills" / "ba-orchestration-status" / "SKILL.md"
DOCS_README = PLUGIN / "docs" / "README.md"

GATE_LINE = "gate-ready: <branch> <head commit>"
GATE_HEADING = "## Gate pause (a subagent builder)"
HANDS_BACK = "## When a helper hands back"
TEMPLATES_BOTH = (MAIN, INTEGRATION)


def normalise(text):
    """Join wrapped lines: some files wrap a sentence over two lines."""
    return " ".join(text.split())


def read(path):
    return normalise(path.read_text())


def section(path, heading):
    """The text from a heading to the next heading of the same level."""
    text = path.read_text()
    start = text.index(heading)
    end = text.find("\n## ", start + len(heading))
    return text[start:] if end == -1 else text[start:end]


class GatePlaceTest(unittest.TestCase):
    def test_every_file_names_the_gate_line(self):
        for path in (RULES, MAIN, INTEGRATION, BRIEF, BUILDER):
            self.assertIn(GATE_LINE, read(path), path.name)
        self.assertIn("gate-ready:", read(RUN_SKILL))

    def test_both_templates_hold_the_same_gate_section(self):
        self.assertEqual(section(MAIN, GATE_HEADING), section(INTEGRATION, GATE_HEADING))

    def test_gate_section_comes_before_the_hand_back(self):
        for path in TEMPLATES_BOTH:
            text = path.read_text()
            self.assertLess(text.index(GATE_HEADING), text.index(HANDS_BACK), path.name)

    def test_the_old_late_review_is_gone(self):
        for path in TEMPLATES_BOTH:
            self.assertNotIn("run that review yourself now, at the top level, on the head commit", read(path))

    def test_one_pause_only(self):
        for path in (RULES, BUILDER):
            self.assertIn("Pause one time only", read(path), path.name)

    def test_a_restart_finds_the_pause(self):
        for path in TEMPLATES_BOTH:
            text = read(path)
            self.assertIn("After a restart of this session", text, path.name)
            self.assertIn("Status: reviewing", text, path.name)
        self.assertIn("Status: reviewing", read(STATUS_SKILL))


class GateModelTest(unittest.TestCase):
    def test_the_gate_session_stays_on_the_strong_tier(self):
        for path in TEMPLATES_BOTH + (RUN_SKILL,):
            text = read(path)
            self.assertIn("strong tier", text, path.name)
            self.assertIn("Never lower", text, path.name)

    def test_readme_warns_against_a_cheap_subagent_model(self):
        self.assertIn("do not set `CLAUDE_CODE_SUBAGENT_MODEL` to a cheaper model", read(DOCS_README))


if __name__ == "__main__":
    unittest.main()
