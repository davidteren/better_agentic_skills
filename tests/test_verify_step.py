"""Check the rule text of the verify step (davidteren/better_agentic#117)."""

import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_manifests import frontmatter  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
P = ROOT / "plugins" / "ba-orchestration"
T = P / "skills" / "ba-orchestration-prepare" / "references" / "templates"
D = P / "docs"
ORCHESTRATORS = ("ORCHESTRATOR.main-branch.md", "ORCHESTRATOR.integration-branch.md")


def read(path):
    return path.read_text(encoding="utf-8")


def headings(text):
    return [line for line in text.splitlines() if line.startswith("## ")]


class VerifyStepTest(unittest.TestCase):
    def test_agent_file(self):
        text = read(P / "agents" / "ba-run-verifier.md")
        fields = frontmatter(text)
        self.assertEqual(fields["name"], "ba-run-verifier")
        self.assertEqual(fields["model"], "sonnet")
        self.assertEqual(fields["effort"], "medium")
        self.assertTrue(fields["maxTurns"].isdigit())
        self.assertEqual(fields["tools"], "Read, Grep, Glob, Bash, Write, Skill")
        for words in ("Rules for a verifier", "Change nothing", "fresh context"):
            self.assertIn(words, text)
        self.assertFalse((P / "agents" / "ba-verifier.md").exists())

    def test_verifier_is_named_where_the_layout_is(self):
        self.assertNotIn("Read-only", frontmatter(read(P / "agents" / "ba-run-verifier.md"))["description"])
        for path in (P / ".claude-plugin" / "plugin.json", ROOT / "ORCHESTRATION.md", ROOT / "AGENTS.md"):
            text = read(path)
            for name in ("ba-run-verifier", "plan_coverage.py"):
                self.assertIn(name, text, "%s: %s" % (path.name, name))

    def test_rules_template(self):
        text = read(T / "RULES.md")
        self.assertIn("## Rules for a verifier", headings(text))
        for words in ("plan_coverage.py", "not done", "out of scope change", "hard_stops", "unchecked_claims",
                      "Do not run the tests", "Units and files"):
            self.assertIn(words, text)

    def test_orchestrator_templates(self):
        for name in ORCHESTRATORS:
            text = read(T / name)
            self.assertIn("## Verify step", headings(text), name)
            for words in ("ba-run-verifier", "verified #N", "needs-fix #N", "Count the verifier lines",
                          "final: the owner reads", "final, not verified", "not verified: no plan"):
                self.assertIn(words, text, "%s: %s" % (name, words))

    def test_statuses(self):
        status_line = next(l for l in read(T / "WORKLIST.md").splitlines() if l.startswith("Status values:"))
        files = read(D / "FILES.md")
        for status in ("verified #N", "needs-fix #N", "parked"):
            self.assertIn("`%s`" % status, status_line)
            self.assertIn("| `%s` |" % status, files)

    def test_verifier_brief(self):
        brief = read(T / "BRIEF.verifier.md")
        self.assertEqual(headings(brief), headings(read(T / "BRIEF.md")))
        self.assertIn("returns/<group>-verifier.json", brief)
        self.assertIn("handback.py check", brief)
        self.assertIn("BRIEF.verifier.md", read(P / "skills" / "ba-orchestration-prepare" / "SKILL.md"))

    def test_skills_know_the_statuses(self):
        for skill in ("ba-orchestration-run", "ba-orchestration-status"):
            text = read(P / "skills" / skill / "SKILL.md")
            for status in ("verified #N", "needs-fix #N"):
                self.assertIn(status, text, "%s: %s" % (skill, status))

    def test_a_verified_last_line_is_counted_first(self):
        for name in ORCHESTRATORS:
            section = read(T / name).split("## Verify step", 1)[1]
            verified = section.index("The last line has the result `verified`, and the same head")
            self.assertLess(verified, section.index("- No line:"), name)
            self.assertLess(verified, section.index("- Two lines:"), name)

    def test_verifier_record_is_checked_against_the_plan(self):
        for name in ORCHESTRATORS:
            text = read(T / name)
            self.assertIn("For a verifier, add `--plan <orchestration folder>/<project>/<run folder>/plans/"
                          "<group>-plan.md`", text, name)
            self.assertIn("For a verifier, add `--pr <number>`, and no `--complete`.", text, name)

    def test_hand_back_section_is_the_same_in_both_templates(self):
        sections = []
        for name in ORCHESTRATORS:
            text = read(T / name)
            start = text.index("## When a helper hands back\n")
            sections.append(text[start:text.index("\n## ", start + 1)])
        self.assertEqual(sections[0], sections[1])

    def test_verify_step_is_the_same_in_both_templates(self):
        sections = []
        for name in ORCHESTRATORS:
            text = read(T / name)
            start = text.index("## Verify step\n")
            sections.append(text[start:text.index("\n## ", start + 1)])
        self.assertEqual(sections[0], sections[1])

    def test_no_text_names_dropped_items(self):
        # The parked groups have their own section ("Parked groups"). The verify step must not lean on them.
        for name in ORCHESTRATORS:
            section = read(T / name).split("## Verify step\n", 1)[1].split("\n## ", 1)[0]
            self.assertIsNone(re.search(r"\bparked groups\b", section), name)


if __name__ == "__main__":
    unittest.main()
