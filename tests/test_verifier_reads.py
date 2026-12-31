"""Check what a verifier reads, and the budget text (issue #48)."""

import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_manifests import frontmatter  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "ba-orchestration"
TEMPLATES = PLUGIN / "skills" / "ba-orchestration-prepare" / "references" / "templates"
PRINTED = ("Rules for a verifier", "Helper state", "Hand-back record", "Hard stops")


def read(path):
    return path.read_text(encoding="utf-8")


def section(text, heading):
    """Return the text of the "## " section whose heading starts with `heading`."""
    match = re.search(r"^## %s[^\n]*\n(.*?)(?=^## |\Z)" % re.escape(heading), text, re.M | re.S)
    return match.group(1) if match else ""


def rule(text, number):
    """Return one numbered rule of a section, with its sub-bullets."""
    match = re.search(r"^%d\. (.*?)(?=^\d+\. |\Z)" % number, text, re.M | re.S)
    return match.group(1) if match else ""


def awk(program, text):
    """Run one awk program on `text` and return the lines it prints."""
    result = subprocess.run(["awk", program], input=text.encode("utf-8"), stdout=subprocess.PIPE, check=True)
    return result.stdout.decode("utf-8").splitlines()


class VerifierReadsTest(unittest.TestCase):
    def setUp(self):
        self.rules = read(TEMPLATES / "RULES.md")
        self.verifier = section(self.rules, "Rules for a verifier")
        self.brief = read(TEMPLATES / "BRIEF.verifier.md")
        self.agent = read(PLUGIN / "agents" / "ba-run-verifier.md")

    def test_rule_1_names_the_short_list(self):
        rule_1 = rule(self.verifier, 1)
        for words in ['"Units and files" table', "the section of each unit", "the output of the file check",
                      "read the whole plan, and say so in your report", "Do not read the rest of this file",
                      "A line inside a code block is not a heading"]:
            with self.subTest(words=words):
                self.assertIn(words, rule_1)
        self.assertNotIn("and the builder's report `reports/<group>.md`", rule_1)

    def test_rule_1_lists_only_real_headings(self):
        command = re.search(r"``awk '([^']+)' \"<the plan>\"``", rule(self.verifier, 1))
        self.assertIsNotNone(command)
        plan = "\n".join([
            "# Plan", "## Unit U1",
            "```markdown", "## In a fence", "```",
            "   ```sh", "# in an indented fence", "   ```",
            "~~~~markdown", "## In a tilde fence", "```", "# nested", "```", "~~~~",
            "````markdown", "```", "## In a long fence", "```", "````",
            "## Unit U2", ""])
        self.assertEqual(awk(command.group(1), plan), ["1: # Plan", "2: ## Unit U1", "20: ## Unit U2"])

    def test_the_commands_accept_a_path_with_a_space(self):
        rule_1 = rule(self.verifier, 1)
        commands = [
            re.search(r"``(awk '[^']+' \S*<the plan>\S*?)``", rule_1).group(1),
            re.search(r"`(sed -n .*?<the plan>\S*?)`", rule_1).group(1)
            .replace("<first line>", "1").replace("<last line>", "1"),
            re.search(r"`(awk '[^']+' .*?RULES\.md\S*?)`", self.brief).group(1),
            re.search(r"`(grep -n -F .*?<group>\.md\S*?)`", rule(self.verifier, 5)).group(1)
            .replace("<file path>", "a.py"),
        ]
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "a run" / "file.md"
            path.parent.mkdir()
            path.write_text("## Hard stops a.py\n", encoding="utf-8")
            for command in commands:
                with self.subTest(command=command):
                    filled = re.sub(r"<the plan>|<orchestration folder>.*?\.md", lambda _: str(path), command)
                    result = subprocess.run(["sh", "-c", filled], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn(b"## Hard stops a.py", result.stdout)

    def test_the_first_line_of_the_rules_agrees_with_rule_1(self):
        self.assertIn("Every planner and builder reads this file first. A verifier reads only the part that the "
                      "command in its brief prints.", self.rules)

    def test_the_sample_record_follows_rule_7(self):
        sample = re.search(r'^\{.*"role": "verifier".*$', self.rules, re.M).group(0)
        self.assertIn('"out_of_scope": []', sample)
        self.assertIn('"unchecked_claims": []', sample)

    def test_rule_5_searches_the_report(self):
        rule_5 = rule(self.verifier, 5)
        self.assertIn("grep -n -F -A2 -e '<file path>'", rule_5)
        self.assertIn("do not read the whole report", rule_5)
        self.assertIn("`noted` is `false`", rule_5)

    def test_rule_7_reads_only_the_lines_of_rule_5(self):
        rule_7 = rule(self.verifier, 7)
        self.assertIn("A claim on a report line that you read for rule 5", rule_7)
        self.assertIn("Do not run the tests", rule_7)

    def test_the_brief_prints_four_sections(self):
        command = re.search(r"awk '([^']+)' ", self.brief)
        self.assertIsNotNone(command)
        for heading in PRINTED:
            with self.subTest(heading=heading):
                self.assertIn(heading, command.group(1))
                self.assertTrue(section(self.rules, heading).strip())
        self.assertIn("Labels for this run:", command.group(1))
        self.assertEqual(self.rules.count("Labels for this run:"), 1)
        self.assertEqual(len(re.findall(r"^## (?:%s)" % "|".join(PRINTED), self.rules, re.M)), 4)

    def test_the_command_of_the_brief_prints_the_part_of_the_verifier(self):
        lines = awk(re.search(r"awk '([^']+)' ", self.brief).group(1), self.rules)
        self.assertTrue(lines[0].startswith("Base branch:"))
        self.assertIn("Labels for this run:", lines[0])
        headings = [line[3:] for line in lines if line.startswith("## ")]
        self.assertEqual(len(headings), len(PRINTED))
        for heading, start in zip(headings, PRINTED):
            with self.subTest(heading=start):
                self.assertTrue(heading.startswith(start))
                self.assertIn(section(self.rules, start).strip(), "\n".join(lines))

    def test_the_brief_and_the_agent_file_agree_with_the_rules(self):
        self.assertIn('Read only its "Units and files" table and the section of each unit (verifier rule 1;',
                      self.brief)
        self.assertIn("Do not read it as a whole", self.brief)
        self.assertIn("Search it only for a file outside the plan (verifier rule 5) and, if a plan copy is named below, "
                      "for the path of that copy (verifier rule 3).", self.brief)
        self.assertIn("read only what verifier rule 1 lists", self.brief)
        self.assertIn("If the command fails or prints no heading", self.brief)
        self.assertNotIn("read only the plan, the diff and the report", self.brief)
        self.assertIn("gives one command that prints your part", self.agent)
        self.assertIn("If the brief gives no command", self.agent)
        self.assertIn("the diff files and the text of the plan copy (rule 3) in the temp folder", rule(self.verifier, 2))
        self.assertIn("a copy of the diff and of the plan copy in the temp folder", self.agent)
        self.assertIn("(`gh pr diff`, `gh pr view`, `gh api`, the scripts", self.agent)
        for heading in PRINTED:
            with self.subTest(heading=heading):
                self.assertIn(heading, self.agent)
        self.assertEqual(frontmatter(self.agent).get("omitClaudeMd"), "true")
        self.assertNotIn("first guess", self.agent)

    def test_the_other_roles_write_for_the_verifier(self):
        planner_5 = rule(section(self.rules, "Rules for a planner"), 5)
        self.assertIn("Give each unit its own heading", planner_5)
        self.assertIn("name that section in the unit's section", planner_5)
        self.assertIn("Write the full path of the file and the reason on one line",
                      rule(section(self.rules, "Rules for a builder"), 11))

    def test_the_rules_name_the_digit_placeholder(self):
        rules = read(TEMPLATES / "RULES.md")
        self.assertIn("stands for that many digits", rule(section(rules, "Rules for a planner"), 5))
        self.assertIn("names the changed file that has digits in that place",
                      rule(section(rules, "Rules for a verifier"), 5))
        self.assertIn("a digit placeholder such as `NNNN` or `YYYYMMDDHHMMSS`", read(PLUGIN / "docs" / "FILES.md"))


class FolderNamesTest(unittest.TestCase):
    def test_folder_names_need_no_quotes(self):
        prepare = PLUGIN / "skills" / "ba-orchestration-prepare"
        skill = " ".join(read(prepare / "SKILL.md").split())
        self.assertIn("The folder names `<project>` and `<YYYY-MM-DD>-<run-name>` hold only letters, digits, `.`, `_` "
                      "and `-`, so the commands work without quotes. In both names, replace each other character with `-`", skill)
        readme = read(prepare / "references" / "orchestration-README.md")
        self.assertIn("hold only letters, digits, `.`, `_` and `-`", readme)
        for text in (skill, readme):
            self.assertNotIn("run name is free text", text)


class BudgetTextTest(unittest.TestCase):
    def test_review_row_in_the_worklist(self):
        budget = section(read(TEMPLATES / "WORKLIST.md"), "Budget")
        self.assertIn("| The reviews of one group | <250,000 context tokens, or the project's value> |", budget)
        self.assertIn("a measure, not a stop", budget)
        self.assertIn('under "Notes for each group"', budget)
        self.assertIn("`reviews: N context tokens`, where N is the sum", budget)
        self.assertIn("| One verifier | <95,000 context tokens, or the project's value> |", budget)

    def test_retro_measures_and_sets_no_share(self):
        retro = read(TEMPLATES / "RETRO.md")
        self.assertNotIn("25%", retro)
        self.assertIn("changed lines", retro)
        self.assertIn("at the `head` of that line", retro)
        self.assertIn('"not recorded" if `context_tokens` is null', retro)
        self.assertIn('"not recorded", without the command, if `head` is null', retro)
        self.assertIn('The "One verifier" cap in the Budget table still holds', retro)
        self.assertIn("Top-level reviews:", retro)

    def test_prepare_skill_fills_the_review_row(self):
        skill = read(PLUGIN / "skills" / "ba-orchestration-prepare" / "SKILL.md")
        self.assertIn('"The reviews of one group"', skill)


class MoreThanOnePullRequestTest(unittest.TestCase):
    def test_the_numbered_rules_name_the_case(self):
        rules = section(read(TEMPLATES / "RULES.md"), "Rules for a verifier")
        for number, words in (
                (1, "With more than one pull request, this holds for each of them: one command that fails makes "
                    "the whole result `unknown`."),
                (4, "give one status per unit, not one per pull request"),
                (6, "check the labels of each, and start the `hard_stops` text for a label with the number of its "
                    "pull request"),
                (5, "If the file check lists more than one file for a placeholder that stands for one file, each file that "
                    "no unit of the plan names or describes is an `out of scope change`"),
                (8, "`verified` also needs `prs` to name each pull request of your brief"),
                (9, 'one line "Pull request #<number>, head <commit>" for each pull request'),
                (9, '"Diff: whole stack" or "Diff: joined"'),
                (9, '"Diff: not made" when you stopped before that, or "Diff: from the brief"')):
            self.assertIn(words, rule(rules, number), number)
        self.assertIn("You check one pull request against its plan.", rules)

    def test_the_budget_row_and_the_retro_name_the_case(self):
        budget = section(read(TEMPLATES / "WORKLIST.md"), "Budget")
        row = [line for line in budget.splitlines() if line.startswith("| One verifier |")]
        self.assertEqual(len(row), 1)
        self.assertIn("A group with more than one pull request has this same cap until a run measures such a group",
                      row[0])
        self.assertIn('"m changed lines in k pull requests"', read(TEMPLATES / "RETRO.md"))

    def test_the_docs_name_the_case(self):
        files = read(PLUGIN / "docs" / "FILES.md")
        for words in ("The cap of one verifier is the same for a group with more than one pull request",
                      "each unit gets one status for the whole group",
                      "one line for each pull request with its head commit"):
            self.assertIn(words, files)


if __name__ == "__main__":
    unittest.main()
