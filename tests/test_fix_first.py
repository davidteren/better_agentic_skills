"""Check that the templates say fix first, and merge with a merge commit."""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "ba-orchestration"
TEMPLATES = PLUGIN / "skills" / "ba-orchestration-prepare" / "references" / "templates"


def read(path):
    return " ".join(path.read_text(encoding="utf-8").split())


class FixFirstTest(unittest.TestCase):
    def test_builder_rule_names_the_only_reasons_to_defer(self):
        text = read(TEMPLATES / "RULES.md")
        for needle in ["Fix it now, or defer it.", "`older defect`", "`large`", "`plan limit`", "`parked`",
                       "The item names this pull request"]:
            self.assertIn(needle, text)

    def test_summary_counts_the_deferred_findings(self):
        for name in ["ORCHESTRATOR.main-branch.md", "ORCHESTRATOR.integration-branch.md"]:
            with self.subTest(file=name):
                self.assertIn("the count of deferred findings", read(TEMPLATES / name))

    def test_agent_merge_is_a_merge_commit(self):
        self.assertIn("`gh pr merge <N> --merge`", read(TEMPLATES / "RULES.integration-branch-additions.md"))
        for path in TEMPLATES.iterdir():
            if path.is_file():
                with self.subTest(file=path.name):
                    text = path.read_text(encoding="utf-8").lower()
                    self.assertNotIn("--squash", text)
                    self.assertNotIn("squash-merge", text)


if __name__ == "__main__":
    unittest.main()
