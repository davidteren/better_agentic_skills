"""Check the parked status: the rules, the run files, the templates, the schemas and the skills."""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "ba-orchestration"
SKILLS = PLUGIN / "skills"
TEMPLATES = SKILLS / "ba-orchestration-prepare" / "references" / "templates"
RUN_FILES = [TEMPLATES / "ORCHESTRATOR.main-branch.md", TEMPLATES / "ORCHESTRATOR.integration-branch.md"]
FILES_DOC = PLUGIN / "docs" / "FILES.md"
SCHEMAS = [PLUGIN / "schema" / "planner-return.schema.json", PLUGIN / "schema" / "builder-return.schema.json"]


def read(path):
    return " ".join(path.read_text(encoding="utf-8").split())


def section(path, heading):
    return path.read_text(encoding="utf-8").split(heading + "\n", 1)[1].split("\n## ", 1)[0]


class ParkedStatusTest(unittest.TestCase):
    def test_parked_is_a_documented_status(self):
        lines = [line for line in (TEMPLATES / "WORKLIST.md").read_text(encoding="utf-8").splitlines()
                 if line.startswith("Status values:")]
        self.assertEqual(len(lines), 1)
        self.assertIn("`parked`", lines[0])
        self.assertTrue([line for line in FILES_DOC.read_text(encoding="utf-8").splitlines()
                         if line.startswith("| `parked` |")])

    def test_the_rules_list_what_cannot_be_undone(self):
        text = (TEMPLATES / "RULES.md").read_text(encoding="utf-8")
        self.assertLess(text.index("## What cannot be undone"), text.index("## Hard stops"))
        rules = section(TEMPLATES / "RULES.md", "## What cannot be undone")
        for word in ("money", "deletes data", "public contract", "visibility", "release"):
            self.assertIn(word, rules)
        planner = section(TEMPLATES / "RULES.md", "## Rules for a planner")
        self.assertIn("parked_choices", planner)
        self.assertIn("(parked)", planner)

    def test_the_parked_section_is_the_same_in_both_run_files(self):
        main, integration = (section(path, "## Parked groups") for path in RUN_FILES)
        self.assertEqual(main, integration)
        text = " ".join(main.split())
        for phrase in ("set the group to `parked`", "A `no-go` verdict wins", "A builder's row stops nothing",
                       "Continue with the other groups", "Never guess", "answer sent: <group> builder: <the question>", 'Never write "Owner\'s answer"'):
            self.assertIn(phrase, text)

    def test_the_summary_lists_parked_groups_first(self):
        for path in RUN_FILES:
            self.assertIn("first the parked groups, each with its question and its default", read(path), path.name)

    def test_the_decisions_template_has_the_parked_table(self):
        text = (TEMPLATES / "DECISIONS.md").read_text(encoding="utf-8")
        heading = "## Parked (the run waits for the owner)"
        self.assertLess(text.index("## Open (owner)"), text.index(heading))
        self.assertLess(text.index(heading), text.index("## Made"))
        parked = section(TEMPLATES / "DECISIONS.md", heading)
        for needle in ("Owner's answer", "`default`", "`skip`"):
            self.assertIn(needle, parked)

    def test_the_exception_is_named_where_the_rule_is(self):
        for path in RUN_FILES:
            self.assertIn("The one exception is a parked choice", read(path), path.name)
        for path in (TEMPLATES / "RULES.md", TEMPLATES / "BRIEF.md", PLUGIN / "agents" / "ba-builder.md"):
            self.assertIn('The one exception is a choice from "What cannot be undone"', read(path), path.name)

    def test_parked_choices_has_one_meaning(self):
        for path in SCHEMAS + [FILES_DOC]:
            self.assertNotIn("touch money", read(path), path.name)
        for path in SCHEMAS:
            self.assertIn("What cannot be undone", read(path), path.name)

    def test_the_skills_know_parked(self):
        self.assertIn("A `parked` row", read(SKILLS / "ba-orchestration-run" / "SKILL.md"))
        status = read(SKILLS / "ba-orchestration-status" / "SKILL.md")
        for phrase in ("A `parked` group is not a problem", "`YOU` wins over `QUIET`", "Parked questions first"):
            self.assertIn(phrase, status)


class DecisionCountTest(unittest.TestCase):
    def test_the_decisions_template_counts_outcomes(self):
        taken = section(TEMPLATES / "DECISIONS.md", "## Taken by the run")
        header = next(line for line in taken.splitlines() if line.startswith("| Group |"))
        self.assertTrue(header.endswith("| Outcome |"), header)
        for needle in ("`kept`", "`changed`", "`not read`", "A merge that the run made"):
            self.assertIn(needle, taken)

    def test_the_retro_has_the_count_line(self):
        self.assertIn("Kept: <n>. Changed: <n>. Not read: <n>.", section(TEMPLATES / "RETRO.md", "## Decisions"))

    def test_both_run_files_set_the_outcome(self):
        for path in RUN_FILES:
            text = read(path)
            for phrase in ("Count what <owner name> does with the choices", "A merge that the run made", "stays `not read`"):
                self.assertIn(phrase, text, path.name)
            self.assertIn('sets "Outcome" in `DECISIONS.md`', section(path, "## After the run (the owner)"), path.name)


if __name__ == "__main__":
    unittest.main()
