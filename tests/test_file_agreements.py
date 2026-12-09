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

    def test_the_gate_order_is_the_same_everywhere(self):
        for path in (TEMPLATES / "RULES.md", PLUGIN / "agents" / "ba-builder.md", PLUGIN / "docs" / "FILES.md"):
            text = flat(path)
            start = text.index("the project's author self-check if it has one, then `/ce-code-review`")
            fit = text.index("then `/fit-review mode:agent`", start)
            self.assertLess(fit, text.index("then `/cubic-loop`", fit), path.name)

    def test_the_orchestrator_never_runs_cubic_loop(self):
        allowed = ("Do not run `/cubic-loop` yourself", "run `/cubic-loop` there")
        for path in (TEMPLATES / "ORCHESTRATOR.main-branch.md", TEMPLATES / "ORCHESTRATOR.integration-branch.md", RUN):
            text = flat(path)
            hits = []
            start = 0
            needle = "run `/cubic-loop`"
            while True:
                found = text.find(needle, start)
                if found < 0:
                    break
                hits.append(text[max(0, found - 7):found + len(needle) + len(" yourself")])
                start = found + len(needle)
            self.assertTrue(hits, path.name)
            for hit in hits:
                self.assertTrue(any(phrase in hit for phrase in allowed), "%s: %s" % (path.name, hit))
        for path in (TEMPLATES / "BRIEF.md", TEMPLATES / "RULES.md", PLUGIN / "agents" / "ba-builder.md"):
            text = flat(path)
            self.assertIn("builder: runs after the orchestrator's findings", text, path.name)
            self.assertNotIn("`cubic-loop` in `tools_skipped` with the reason \"subagent", text, path.name)

    def test_the_end_of_a_run_releases_the_lock_before_the_session_end_skill(self):
        sentence = "Release the lock (`runstate.py release`). That is the last write in the run folder. Then run the session-end skill"
        for name in ("ORCHESTRATOR.main-branch.md", "ORCHESTRATOR.integration-branch.md"):
            text = flat(TEMPLATES / name)
            self.assertIn(sentence, text)
            self.assertNotIn("run marker", text)
        text = flat(RUN)
        ending = text.index("## Ending the session")
        state = text.index("write the state", ending)
        release = text.index("The release is the last write", ending)
        self.assertLess(state, release)
        self.assertLess(release, text.index("it is the last step", release))

    def test_every_start_sets_the_queue_row(self):
        text = flat(RUN)
        lock = text.index("The lock (\"The lock\")")
        queue = text.index("The queue row: set this run's row")
        self.assertLess(lock, queue)
        self.assertLess(queue, text.index("The tools (\"The run tools\")"))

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
