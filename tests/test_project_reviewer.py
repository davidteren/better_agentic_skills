"""Check that a run loads the review rules of the project and its own reviewer (issue #53)."""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "ba-orchestration"
PREPARE = PLUGIN / "skills" / "ba-orchestration-prepare" / "SKILL.md"
TEMPLATES = PREPARE.parent / "references" / "templates"
RUN_FILES = (TEMPLATES / "ORCHESTRATOR.main-branch.md", TEMPLATES / "ORCHESTRATOR.integration-branch.md")


def flat(text):
    return " ".join(text.split())


def section(path, heading):
    text = path.read_text(encoding="utf-8")
    return flat(text.split("\n## " + heading, 1)[1].split("\n## ", 1)[0])


class ProjectReviewerTest(unittest.TestCase):
    def test_rules_template_has_the_section(self):
        rules = section(TEMPLATES / "RULES.md", "Project review rules and reviewer")
        for text in ("Review rule files: <the review rule files of the project",
                     "Hosted reviewer: <one line for each hosted reviewer of the project's own",
                     "Read each review rule file before you build and before a local review.",
                     "It holds for the orchestrator too",
                     "after the pull request is open, the builder starts it one time",
                     "Do not start it a second time.",
                     'Never start a hosted reviewer that is marked "do not start".',
                     "Never start a paid bot in its place.",
                     'A hosted reviewer with no mark counts as "do not start".',
                     'Do not add a label that starts a reviewer marked "do not start", or one with no mark, '
                     'also when "Labels for this run" names it',
                     "Never make a label to start a reviewer:",
                     '"Project reviewer findings: <name>: <n>"',
                     '"Project reviewer: <name>: not started, <why>"',
                     '"Project reviewer: <name>: no answer"',
                     'each review step of builder rule 5 that carries the words "(the project\'s own reviewer)"',
                     'Write "Project reviewer: none" only when the "Hosted reviewer" line says "none"'):
            self.assertIn(text, rules, text)

    def test_the_section_is_above_the_project_rules(self):
        rules = (TEMPLATES / "RULES.md").read_text(encoding="utf-8")
        self.assertLess(rules.index("## Local services"), rules.index("## Project review rules and reviewer"))
        self.assertLess(rules.index("## Project review rules and reviewer"), rules.index("<project rules:"))

    def test_prepare_finds_the_rule_files_and_the_reviewer(self):
        steps = section(PREPARE, "Steps")
        for text in ("**Review rules and reviewer.** Find the review rule files of the project",
                     'Mark a hosted reviewer "free" only when',
                     'With no yes, mark it "do not start".',
                     "only when that label is also one of the labels of the run",
                     'Fill "Project review rules and reviewer" in `RULES.md` from step 1',
                     "with the review steps of builder rule 5",
                     'write "(the project\'s own reviewer)" after that step',
                     '`AGENTS.md` or `CLAUDE.md` names for reviews',
                     'Until then, leave that label out of both.',
                     'also adds that existing label to "Labels for this run" in `RULES.md` and to each builder brief',
                     "The run never starts a paid bot."):
            self.assertIn(text, steps, text)

    def test_builder_brief_names_the_rule_files_as_required_reading(self):
        sources = section(TEMPLATES / "BRIEF.md", "3. Tools and sources")
        self.assertIn("<Builder: required reading before you build and before a local review:", sources)
        self.assertIn('"Project review rules and reviewer" in `RULES.md`', sources)

    def test_the_orchestrator_reads_the_rule_files_before_its_reviews(self):
        for path in RUN_FILES:
            with self.subTest(file=path.name):
                hands_back = section(path, "When a helper hands back")
                new_line = "Before you run `/ce-code-review` and `/fit-review` for a builder (the next bullet)"
                self.assertIn(new_line + ', read each file under "Review rule files" in '
                              '"Project review rules and reviewer" of `RULES.md`.', hands_back)
                self.assertIn("Do this after the switch to the strongest model that the next bullet describes, "
                              "and only when at least one of the two reviews runs.", hands_back)
                self.assertLess(hands_back.index("1. Read the helper's record"), hands_back.index(new_line))
                self.assertLess(hands_back.index(new_line), hands_back.index("A finished builder record"))

    def test_summary_names_a_reviewer_that_did_not_run(self):
        for path in RUN_FILES:
            with self.subTest(file=path.name):
                close = section(path, "Phase 3: close")
                self.assertIn('Copy each "Project reviewer" line that says "not started" or "no answer" from '
                              "each `reports/<group>.md`, with its group", close)
                self.assertIn('"<group>: project reviewer not reported"', close)

    def test_retro_counts_the_findings_for_each_pull_request(self):
        retro = section(TEMPLATES / "RETRO.md", "Project reviewer")
        self.assertIn("Findings of the project's own reviewer for each pull request:", retro)
        self.assertIn('"no answer"', retro)
        self.assertIn('"not reported"', retro)
        self.assertIn('the "Project reviewer" lines in `reports/<group>.md`', retro)


if __name__ == "__main__":
    unittest.main()
