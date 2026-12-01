"""Check the brief template and the rules that make a brief a saved file."""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
P = ROOT / "plugins" / "ba-orchestration"
T = P / "skills" / "ba-orchestration-prepare" / "references" / "templates"


class BriefTemplateTest(unittest.TestCase):
    def setUp(self):
        self.brief = (T / "BRIEF.md").read_text()

    def test_brief_has_the_five_sections_in_order(self):
        headings = [line for line in self.brief.splitlines() if line.startswith("## ")]
        self.assertEqual(headings, ["## 1. Objective", "## 2. Output", "## 3. Tools and sources",
                                    "## 4. Limits", "## 5. Stop rule"])

    def test_brief_names_the_record_and_the_fit_calls(self):
        for text in ("returns/<group>-<role>.json", "handback.py check", "/fit-plan-assist",
                     "/fit-validate-plan mode:agent", "/fit-review mode:agent", "plan:", "prior:"):
            self.assertIn(text, self.brief)

    def test_brief_asks_for_key_files(self):
        self.assertIn("5 to 10 files", self.brief)

    def test_orchestrator_templates_save_the_brief_first(self):
        for name in ("ORCHESTRATOR.main-branch.md", "ORCHESTRATOR.integration-branch.md"):
            text = (T / name).read_text()
            # The save is its own step, and the send that follows it sends only the saved file.
            self.assertIn("Save the brief in `briefs/` before you send it.** Then send only this: \"Read "
                          "`~/Projects/orchestration/<project>/<run folder>/briefs/<group>-<role>.md`", text, name)

    def test_prepare_skill_writes_the_briefs(self):
        text = (P / "skills" / "ba-orchestration-prepare" / "SKILL.md").read_text()
        for part in ("BRIEF.md", "briefs/<group>-planner.md", "briefs/<group>-builder.md",
                     "## How much effort a group gets"):
            self.assertIn(part, text)

    def test_retro_asks_for_the_vague_brief(self):
        self.assertIn("Which brief was too vague? Quote it.", (T / "RETRO.md").read_text())


if __name__ == "__main__":
    unittest.main()
