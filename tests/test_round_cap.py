"""Check that the round cap and its status are in the templates and the docs."""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "ba-orchestration"
TEMPLATES = PLUGIN / "skills" / "ba-orchestration-prepare" / "references" / "templates"
STATUS = "`blocked: review-loop`"


def read(path):
    return " ".join(path.read_text(encoding="utf-8").split())


class RoundCapTest(unittest.TestCase):
    def test_rule_is_in_the_template(self):
        text = read(TEMPLATES / "RULES.md")
        for needle in ["Round cap", "At most 3 fix rounds", STATUS]:
            self.assertIn(needle, text)

    def test_status_is_listed(self):
        lines = [line for line in (TEMPLATES / "WORKLIST.md").read_text(encoding="utf-8").splitlines()
                 if line.startswith("Status values:")]
        self.assertEqual(len(lines), 1)
        self.assertIn(STATUS, lines[0])

    def test_orchestrator_knows_the_status(self):
        for name in ["ORCHESTRATOR.main-branch.md", "ORCHESTRATOR.integration-branch.md"]:
            with self.subTest(file=name):
                self.assertIn(STATUS, read(TEMPLATES / name))

    def test_docs_describe_it(self):
        text = read(PLUGIN / "docs" / "FILES.md")
        self.assertIn(STATUS, text)
        self.assertIn("at most 3 fix rounds", text)


if __name__ == "__main__":
    unittest.main()
