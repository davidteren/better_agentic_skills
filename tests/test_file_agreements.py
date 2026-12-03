"""Pin the wording the plugin's own files now share (issues #12, #18, #25)."""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "ba-orchestration"
TEMPLATES = PLUGIN / "skills" / "ba-orchestration-prepare" / "references" / "templates"
RUN = PLUGIN / "skills" / "ba-orchestration-run" / "SKILL.md"


def flat(path):
    return " ".join(path.read_text(encoding="utf-8").split())


class FileAgreementsTest(unittest.TestCase):
    def test_the_gate_place_is_the_same_everywhere(self):
        needles = (
            "strongest model at `high`",
            "subagent: the orchestrator runs it",
        )
        paths = (
            TEMPLATES / "RULES.md",
            TEMPLATES / "ORCHESTRATOR.main-branch.md",
            TEMPLATES / "ORCHESTRATOR.integration-branch.md",
            RUN,
            PLUGIN / "agents" / "ba-builder.md",
        )
        for path in paths:
            text = flat(path)
            for needle in needles:
                self.assertIn(needle, text, "%s missing %s" % (path.name, needle))
            self.assertTrue("open the pull request" in text or "opens the pull request" in text, path.name)

    def test_the_end_of_a_run_releases_the_lock_before_the_session_end_skill(self):
        sentence = "Release the lock (`runstate.py release`). That is the last write in the run folder. Then run the session-end skill"
        for name in ("ORCHESTRATOR.main-branch.md", "ORCHESTRATOR.integration-branch.md"):
            text = flat(TEMPLATES / name)
            self.assertIn(sentence, text)
            self.assertNotIn("run marker", text)
        self.assertIn("The release is the last write", flat(RUN))
        self.assertIn("it is the last step", flat(RUN))

    def test_every_start_sets_the_queue_row(self):
        text = flat(RUN)
        self.assertIn("The queue row: set this run's row", text)
        self.assertLess(text.find("The lock (\"The lock\")"), text.find("The queue row:"))
        self.assertLess(text.find("The queue row:"), text.find("The tools (\"The run tools\")"))

    def test_briefs_name_helper_state(self):
        self.assertIn("Helper state", (TEMPLATES / "BRIEF.md").read_text(encoding="utf-8"))
        self.assertIn("Helper state", (PLUGIN / "agents" / "ba-planner.md").read_text(encoding="utf-8"))
        self.assertIn("Helper state", (PLUGIN / "agents" / "ba-builder.md").read_text(encoding="utf-8"))

    def test_the_planner_example_names_the_tool_lists(self):
        rules = (TEMPLATES / "RULES.md").read_text(encoding="utf-8")
        self.assertIn('"tools_used": ["fit-plan-assist", "fit-validate-plan"]', rules)
        self.assertIn('"tools_skipped": []', rules)

    def test_the_readme_warns_against_a_cheap_subagent_model(self):
        for path in (PLUGIN / "README.md", PLUGIN / "docs" / "README.md"):
            self.assertIn("Do not set `CLAUDE_CODE_SUBAGENT_MODEL`", path.read_text(encoding="utf-8"))

    def test_the_pane_hook_blocks_nothing(self):
        text = (PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8")
        self.assertNotIn("merge", text.lower())
        self.assertIn("register.tsx", text)

    def test_turns_is_a_case_study(self):
        text = (PLUGIN / "docs" / "TURNS.md").read_text(encoding="utf-8")
        self.assertIn("not the current rules", text)
        self.assertIn("the orchestrator makes the `runs.jsonl` line", text)


if __name__ == "__main__":
    unittest.main()
