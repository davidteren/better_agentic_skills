"""Check that the stage skills and review lenses of a run stay in the rules, skills and agent files (issue #61)."""

import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "ba-orchestration"
SKILLS = PLUGIN / "skills"
TEMPLATES = SKILLS / "ba-orchestration-prepare" / "references" / "templates"
RULES = TEMPLATES / "RULES.md"
ORCHESTRATORS = [TEMPLATES / "ORCHESTRATOR.main-branch.md", TEMPLATES / "ORCHESTRATOR.integration-branch.md"]
GATE = SKILLS / "ba-orchestration-gate" / "SKILL.md"
README = PLUGIN / "README.md"
AGENTS = [PLUGIN / "agents" / (name + ".md") for name in ("ba-planner", "ba-builder", "ba-run-verifier")]
HEADING = "Stage skills and review lenses"
# Every other file that must name the settings of a run, and the words it must hold.
WIRING = {
    TEMPLATES / "BRIEF.md": ["Stage skill:", "a run with no `fit-review` lens: neither call"],
    TEMPLATES / "BRIEF.verifier.md": ["Stage skill:", "You still change nothing"],
    TEMPLATES / "README.md": ["`run-config.yml`"],
    SKILLS / "ba-orchestration-prepare" / "SKILL.md": [
        'ba_config.py" write-run --cwd <project folder> --run <run folder>', "A missing stage skill cannot be skipped",
        "On any exit but 0, stop the prepare", '"Not applied:" line'],
    SKILLS / "ba-orchestration-run" / "SKILL.md": [
        'check_deps.py" --cwd <repository> --run "<run folder>"', "run settings not valid", "does not waive it",
        "stage skill missing", "if the file has no `review_lenses` line"],
    GATE: ["git symbolic-ref --quiet --short HEAD", "If one differs, the lens changed the branch or the working tree"],
    SKILLS / "ba-orchestration-status" / "SKILL.md": [
        "in place of `ce-code-review`, `fit-review` and `cubic-loop`", "the stage skill of its role"],
    SKILLS / "ba-orchestration-setup" / "SKILL.md": ["`review_lenses`", "`stage_*`"],
}


def flat(path):
    """Return a file as one line, so that a line break inside a sentence does not matter."""
    return " ".join(path.read_text(encoding="utf-8").split())


def section(text, heading):
    """Return the text of the "## " section with this heading."""
    match = re.search(r"^## %s\n(.*?)(?=^## |\Z)" % re.escape(heading), text, re.M | re.S)
    return match.group(1) if match else ""


class StageWiringTest(unittest.TestCase):
    def assert_holds(self, name, text, words):
        for word in words:
            with self.subTest(file=name, word=word):
                self.assertIn(word, text)

    def test_the_rules_explain_the_lenses_and_the_stage_skill(self):
        text = RULES.read_text(encoding="utf-8")
        self.assertLess(text.index("\n## %s\n" % HEADING), text.index("\n## Rules for a planner\n"))
        self.assert_holds("RULES.md", section(text, HEADING), [
            "run-config.yml", "run-settings", "Stage skill:", "this file wins", "each later-commit call",
            "missing or has no `review_lenses` line", "restore the copy from when this run was prepared",
            "The gate record has no `cubic-loop` entry", "If `stage_build` names `cubic-loop`, the builder records it "
            "only as a stage skill in its hand-back", "Put the skill in `tools_used`", "put it in `tools_skipped`"])

    def test_both_orchestrators_hold_the_same_added_text(self):
        added = []
        for path in ORCHESTRATORS:
            text = path.read_text(encoding="utf-8")
            words = [
                "run-settings", "Stage skill:", "stage_open_pr", "stage_verify", "run with its own lenses",
                "If no pull request exists for the branch", "Do not call the skill a second time",
                "The three bullets above hold for the judging lenses of the run in place of `ce-code-review` and "
                "`fit-review`: read the review rule files when at least one judging lens runs, and a \"subagent:\" skip "
                "of any judging lens starts the judging call.",
                "The same holds for each group when `run-settings` prints `plan check: second opinion`",
                "to `tools_used` in your record when it is a lens of this run",
                "Put each lens of this run (by default `ce-code-review`, `fit-review` and `cubic-loop`) in `tools_used`",
                "Add a missing part to the body yourself", "that its body has every part that builder rule 6",
                "names that skill in `tools_skipped` or in neither list", "each judging lens of the run ran on",
                "the builder's call before its first return writes it",
                "replace the old line, or remove it when `run-settings` prints `built-in`",
                "You may add commits to the group branch", "**The branch did not move.**", "**The branch moved.**"]
            self.assert_holds(path.name, text, words)
            # One line differs in the two files for another reason: its number, and the rebase of an integration branch.
            added.append([re.sub(r"^\d+\. ", "", line).replace("the code or the rebase,", "the code,")
                          for line in text.splitlines() if any(word in line for word in words)])
        self.assertEqual(added[0], added[1])

    def test_each_caller_file_names_the_settings(self):
        for path, words in WIRING.items():
            self.assert_holds(path.name, flat(path), words)

    def test_the_gate_skill_covers_a_run_with_no_builder_lens(self):
        text = GATE.read_text(encoding="utf-8")
        step_3 = re.search(r"^3\. .*?(?=^4\. )", section(text, "Steps"), re.M | re.S).group(0)
        self.assertIn("A second exception", step_3)
        self.assertIn("each later-commit call does the same",
                      " ".join(section(text, "In an orchestrated run").split()))

    def test_each_agent_file_names_the_stage_skill(self):
        for path in AGENTS:
            self.assert_holds(path.name, flat(path), ["If your brief names a stage skill",
                                                      "Put the skill in `tools_used` of your record"])

    def test_each_opener_of_a_pull_request_uses_the_skill_of_the_run(self):
        text = RULES.read_text(encoding="utf-8")
        self.assert_holds("RULES.md", section(text, HEADING), [
            "The stage skill of a helper never opens", "a builder that runs as its own session",
            "Do not call the skill a second time", "Add a missing part to the body yourself",
            "makes the builder call of rule 5 before its first return"])
        rule_6 = re.search(r"^6\. \*\*Open the pull request\*\*.*$", text, re.M).group(0)
        self.assertIn("\"Skill for the pull request\"", rule_6)

    def test_a_pull_request_skill_may_commit_and_its_commits_get_a_review(self):
        # Issue #104: the skill of stage_open_pr may commit, and the run reviews its commits.
        said_to_the_skill = [
            "You may add commits to the group branch", "Work only in that worktree and only on that branch",
            "Push nothing and tag nothing", "Rewrite no commit and merge nothing",
            "If you add a commit, open no pull request"]
        after_the_call = ["The branch moved when", "status --porcelain", "merge --ff-only", "run the tests in full",
                          "the later-commit call", "written by the skill", "before the review of its commits",
                          "This is the normal end", "Do not merge it", "not pushed",
                          "stage_open_pr skill called for <group branch> on <the checked commit>"]
        rules = section(RULES.read_text(encoding="utf-8"), HEADING)
        self.assert_holds("RULES.md", rules, said_to_the_skill + after_the_call + [
            "The run reviews the commits of the skill before it opens the pull request",
            "the one case in which another one than the builder commits to the branch",
            "This push is no fix round of rule 8"])
        self.assertNotIn("Tell it to change no file of the branch", rules)
        for path in ORCHESTRATORS:
            text = path.read_text(encoding="utf-8")
            self.assert_holds(path.name, text, said_to_the_skill + after_the_call + [
                "worktree list", "an earlier session called the skill", "After its return",
                "changed the project folder", "Do not create a new worktree",
                "This is no fix round of builder rule 8",
                "also when `STATE.md` holds a line \"<group>: second judging run\"",
                "added commits, reviewed", "their review did not pass"])
            self.assertNotIn("Tell it to change no file of the branch", text)
        # An agent that adds the mark before it looks for it finds its own mark and never calls the skill.
        for name in ("RULES.md", "ORCHESTRATOR.main-branch.md", "ORCHESTRATOR.integration-branch.md"):
            text = flat(TEMPLATES / name)
            look, found, add = (text.find(words) for words in (
                "for this line: \"", "When it is there for this branch", "When it is not there, add it now, before the call"))
            self.assertTrue(-1 < look < found < add, name)
        # The file list comes before the gate call, which can add commits, and before the push, where a run can stop.
        for path in ORCHESTRATORS:
            text = flat(path)
            self.assertTrue(-1 < text.find("If that command refuses, push nothing") < text.find("name each file that the skill changed")
                            < text.find("run the later-commit call of `/ba-orchestration-gate`"), path.name)
            # A new session skips the builder only when that list is in the report: the verifier needs it.
            self.assert_holds(path.name, text, [
                "Exit 0, and `reports/<group>.md` holds the lines \"written by the skill <skill> of stage_open_pr\": "
                "do not resume the builder", "In each other case, resume the builder"])
        self.assert_holds("RULES.md", flat(TEMPLATES / "RULES.md"), [
            "before the tests and the gate call, so that the list holds no commit of the review",
            "Then name the files of the skill in your report, as above. Then run the tests in full, run the later-commit"])
        # A resumed builder must not make the list again: the branch can hold commits of the review by then.
        for name in ("RULES.md", "ORCHESTRATOR.main-branch.md", "ORCHESTRATOR.integration-branch.md"):
            self.assert_holds(name, flat(TEMPLATES / name), ["already holds those lines, keep them and add none"])
        readme = flat(README)
        self.assertNotIn("It must not commit", readme)
        self.assert_holds("README.md", readme, [
            "It may also add commits to the branch first", "push nothing", "opens the pull request itself",
            "one more run of the judging lenses"])

    def test_the_verifier_does_not_read_the_new_section(self):
        brief = (TEMPLATES / "BRIEF.verifier.md").read_text(encoding="utf-8")
        program = re.search(r"awk '([^']+)'", brief).group(1)
        printed = subprocess.run(["awk", program, str(RULES)], stdout=subprocess.PIPE, check=True).stdout.decode("utf-8")
        self.assertIn("## Rules for a verifier", printed)
        self.assertNotIn("## " + HEADING, printed)


if __name__ == "__main__":
    unittest.main()
