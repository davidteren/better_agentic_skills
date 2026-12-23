"""Check the orchestrator's own rules: who writes the close."""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "ba-orchestration"
TEMPLATES = PLUGIN / "skills" / "ba-orchestration-prepare" / "references" / "templates"
RUN = PLUGIN / "skills" / "ba-orchestration-run" / "SKILL.md"
MAIN = TEMPLATES / "ORCHESTRATOR.main-branch.md"
INTEGRATION = TEMPLATES / "ORCHESTRATOR.integration-branch.md"


def section(path, heading):
    text = path.read_text(encoding="utf-8")
    return " ".join(text.split("\n## " + heading, 1)[1].split("\n## ", 1)[0].split())


class OrchestratorRulesTest(unittest.TestCase):
    def test_the_orchestrator_writes_the_close(self):
        for path in (MAIN, INTEGRATION):
            with self.subTest(file=path.name):
                close = section(path, "Phase 3: close")
                self.assertIn("You write `reports/SUMMARY.md` and `reports/RETRO.md` yourself, one write each.", close)
                self.assertIn("A helper may draft the text", close)
                self.assertIn("It writes neither file", close)
        run = section(RUN, "The run\n")
        self.assertIn("a helper may draft the text", run)
        self.assertIn("The orchestrator writes the two files itself, one write each.", run)


if __name__ == "__main__":
    unittest.main()
