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
                     "/fit-validate-plan mode:agent", "/ba-orchestration-gate", "Builder rule 5", "later-commit call"):
            self.assertIn(text, self.brief)

    def test_brief_asks_for_key_files(self):
        self.assertIn("5 to 10 files", self.brief)

    def test_brief_says_when_to_hand_back_and_names_the_labels_and_the_scratch_folder(self):
        for text in ("Hand back only after the local gate has ended and the push is on the remote.",
                     "After the pull request is open, wait until CI on the head commit has ended.",
                     "An early stop (section 5) is the one exception:",
                     'copied from "Labels for this run" in `RULES.md`',
                     "Add no other label.",
                     '"${TMPDIR:-/tmp}/<project>-<run folder>-<group>-<role>/"',
                     "Delete only your own scratch folder."):
            self.assertIn(text, self.brief, text)

    def test_orchestrator_templates_save_the_brief_first(self):
        for name in ("ORCHESTRATOR.main-branch.md", "ORCHESTRATOR.integration-branch.md"):
            text = (T / name).read_text()
            # The save is its own step, and the send that follows it sends only the saved file.
            self.assertIn("Save the brief in `briefs/` before you send it.** Then send only this: \"Read "
                          "`<orchestration folder>/<project>/<run folder>/briefs/<group>-<role>.md`", text, name)

    def test_prepare_skill_writes_the_briefs(self):
        text = (P / "skills" / "ba-orchestration-prepare" / "SKILL.md").read_text()
        for part in ("BRIEF.md", "briefs/<group>-planner.md", "briefs/<group>-builder.md",
                     "## How much effort a group gets"):
            self.assertIn(part, text)

    def test_brief_asks_the_builder_for_the_tests_before_the_hand_back(self):
        output = self.brief.split("## 2. Output")[1].split("## 3. ")[0]
        line = [text for text in output.splitlines() if text.startswith("- <Builder: Tests before you hand back:")]
        self.assertEqual(len(line), 1)
        for part in ("for each rule of the code that you add or change (a check, a condition, a calculation), "
                     "write a test that fails when that rule breaks",
                     "Cover the error path and the empty case too.",
                     "say so in the report with the reason",
                     "At an early stop (section 5), do not write the missing tests first"):
            self.assertIn(part, line[0], part)

    def test_retro_counts_the_findings_that_asked_for_a_test(self):
        section = (T / "RETRO.md").read_text().split("\n## Missing tests\n")[1].split("\n## ")[0]
        for part in ("Review findings that asked for a missing test: <n> of <total> findings.", "For each group:",
                     '"not counted, <why>"', "from `reports/<group>-gate.md` (the open findings and the fixed ones)",
                     "Count a finding one time", 'With no review findings, write "0 of 0".'):
            self.assertIn(part, section, part)

    def test_prepare_skill_keeps_an_existing_run_folder(self):
        text = " ".join((P / "skills" / "ba-orchestration-prepare" / "SKILL.md").read_text().split())
        step = text.split("7. **Write the run folder**")[1].split("8. **Add the row**")[0]
        rule = step.split("**Check the folder name before you write any file of the run.**")[1].split(" - ")[0]
        for part in ("If a file or a folder with that name exists, keep it as it is",
                     "write nothing in it, and do not move or delete it",
                     "Add `-2` to the new name. If that name exists too, use `-3`, and so on, until `mkdir` makes "
                     "the folder.",
                     "make the run folder with `mkdir`, without `-p`: it fails when the name exists",
                     "\"The run folder `<name>` exists, so this run is `<new name>`.\"",
                     "Do not ask. Say it in one line:",
                     "Use the new name in every file of the run, in the `QUEUE.md` row and in the start command.",
                     "If `QUEUE.md` has a row for the old folder, leave that row as it is.",
                     "Add this text to \"Start after\" of the new row, and to the one line: \"`<name>` is an earlier run "
                     "folder: close its row, or start only one\".",
                     "If `mkdir` fails for another reason (for example no permission), stop and say why."):
            self.assertIn(part, rule, part)
        # The check comes before the first file is filled.
        self.assertLess(step.index("Check the folder name"), step.index("Fill the templates in"))

    def test_retro_asks_for_the_vague_brief(self):
        self.assertIn("Which brief was too vague? Quote it.", (T / "RETRO.md").read_text())


if __name__ == "__main__":
    unittest.main()
