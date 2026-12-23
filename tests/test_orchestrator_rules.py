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
                self.assertIn("add no `runs.jsonl` line", close)
                self.assertIn("If the run cap is passed, start no helper", close)
                self.assertIn('add one line to `STATE.md` that starts with "summary:"', close)
        run = section(RUN, "The run\n")
        self.assertIn("a helper may draft the text", run)
        self.assertIn("The orchestrator writes the two files itself, one write each.", run)

    def test_every_running_builder_counts(self):
        for path, cap, hold in (
                (MAIN, "Run at most two builders at the same time", "Hold the start or the resume if two run."),
                (INTEGRATION, "One builder at a time.", "Hold the start or the resume if one runs.")):
            with self.subTest(file=path.name):
                build = section(path, "Phase 2: build")
                self.assertIn(cap, build)
                self.assertIn("Count every running builder before you start or resume one: first builds, "
                              "fix rounds, resumed builders", build)
                self.assertIn(hold, build)
        self.assertIn("its group keeps the turn: start no builder for another group until this group is `merged`, "
                      "`blocked`, `blocked: review-loop` or final.",
                      section(INTEGRATION, "Phase 2: build"))

    def test_a_revised_plan_is_checked_again(self):
        for path in (MAIN, INTEGRATION):
            with self.subTest(file=path.name):
                plan = section(path, "Phase 1: plan")
                self.assertIn('After a "Revise first" verdict, run the plan check again on the revised plan. '
                              "Build a group only when its status is `plan-go` and its last plan check does not "
                              'say "Revise first".', plan)
                self.assertIn('"plan re-check <n>: <group>"', plan)
                self.assertIn('still says "Revise first" or is still missing after two re-checks that you sent, '
                              'set `plan-no-go`', plan)
                self.assertIn("Count those lines for each group. The planner's own second check (planner rule 9) "
                              "is not in this count.", plan)
                build = section(path, "Phase 2: build")
                self.assertIn('If it says "Revise first", or if it is missing, set the group back to `planning`', build)
                self.assertIn('remove the "waits for" note and set its status from its plan and its planner rows in '
                              '"Parked", in the order that "Parked groups", item 5, gives.', build)
                self.assertIn('a plan check that says "Revise first": the group keeps `planning`',
                              section(path, "How helpers run"))
        self.assertIn('the verdict is `no-go` or the plan check does not say "Revise first"', section(RUN, "Every start, in order"))
        self.assertIn('If its verdict is "Revise first", run it once more on the revised plan.',
                      section(TEMPLATES / "RULES.md", "Rules for a planner"))


if __name__ == "__main__":
    unittest.main()
