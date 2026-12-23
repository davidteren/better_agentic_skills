"""Check the orchestrator's own rules: who writes the close, the builder count, the second plan check."""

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

    def test_every_running_builder_counts(self):
        for path, cap, hold in (
                (MAIN, "Run at most two builders at the same time", "Hold the start if two run."),
                (INTEGRATION, "One builder at a time.", "Hold the start if one runs.")):
            with self.subTest(file=path.name):
                build = section(path, "Phase 2: build")
                self.assertIn(cap, build)
                self.assertIn("Count every running builder before you start or resume one: first builds, "
                              "fix rounds, resumed builders", build)
                self.assertIn(hold, build)

    def test_a_revised_plan_is_checked_again(self):
        for path in (MAIN, INTEGRATION):
            with self.subTest(file=path.name):
                plan = section(path, "Phase 1: plan")
                self.assertIn('After a "Revise first" verdict, run the plan check again on the revised plan. '
                              "Build only on `go`.", plan)
                self.assertIn("after two such resumes, set `plan-no-go`", plan)
                self.assertIn('a plan check that says "Revise first": the group keeps `planning`',
                              section(path, "How helpers run"))
        self.assertIn('the plan check does not say "Revise first"', section(RUN, "Every start, in order"))
        self.assertIn('If its verdict is "Revise first", run it again on the revised plan.',
                      section(TEMPLATES / "RULES.md", "Rules for a planner"))


if __name__ == "__main__":
    unittest.main()
