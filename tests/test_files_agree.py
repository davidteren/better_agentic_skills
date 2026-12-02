"""Check that the plugin's files agree with each other (issue #12, items 3 to 8)."""

import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_handback import json_blocks, section_text  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
P = ROOT / "plugins" / "ba-orchestration"
T = P / "skills" / "ba-orchestration-prepare" / "references" / "templates"
RUN_FILES = ("ORCHESTRATOR.main-branch.md", "ORCHESTRATOR.integration-branch.md")
SKILL = P / "skills" / "ba-orchestration-run" / "SKILL.md"
FILES = P / "docs" / "FILES.md"
# The end of a run, in order. The run files, the run skill and FILES.md each give this order.
# " lock" has a space in front, so that "block" does not match.
END_ORDER = ("`WORKLIST.md`", "the stop block", "`QUEUE.md` row", "sync step", " lock", "last message",
             "session-end skill")


def flat(text):
    """Join wrapped lines, so that a sentence matches where the file wraps it."""
    return " ".join(text.split())


def assert_in_order(case, text, parts, name):
    at = 0
    for part in parts:
        found = text.find(part, at)
        case.assertNotEqual(found, -1, "%s: %r is missing, or it is not after the part before it" % (name, part))
        at = found + len(part)


class EndOfRunOrderTest(unittest.TestCase):
    def test_the_run_files_the_skill_and_the_docs_give_one_order(self):
        for name in RUN_FILES:
            close = flat(section_text((T / name).read_text(), "## Phase 3: close"))
            start = close.find("7. End the run in this order.")
            self.assertNotEqual(start, -1, name)
            # The last part is the bullet itself, so that the "last message" bullet cannot stand in for it.
            assert_in_order(self, close[start:], END_ORDER[:-1] + ("Run the session-end skill",), name)
        assert_in_order(self, flat(section_text(SKILL.read_text(), "## Ending the session")), END_ORDER,
                        "the run skill")
        lines = [line for line in FILES.read_text().splitlines() if line.startswith("- End of a run:")]
        self.assertEqual(len(lines), 1, "FILES.md")
        assert_in_order(self, lines[0], END_ORDER, "FILES.md")

    def test_the_release_is_the_last_write_to_the_run_folder(self):
        for path in [T / name for name in RUN_FILES] + [SKILL, FILES]:
            self.assertIn("last write to the run folder", flat(path.read_text()), path.name)

    def test_the_skill_says_how_a_session_ends_before_the_run(self):
        text = flat(section_text(SKILL.read_text(), "## Ending the session"))
        for part in ("at a hand-over", "lost the lock", "Leave the `QUEUE.md` row as it is"):
            self.assertIn(part, text)


class HandOverTest(unittest.TestCase):
    def test_each_hand_over_names_the_stop_block(self):
        part = "`WORKLIST.md` and the stop block, release the lock, and only then start"
        for name in RUN_FILES:
            text = flat((T / name).read_text())
            self.assertGreaterEqual(text.count(part), 2, name)
            self.assertNotIn("write the state to `WORKLIST.md`, release the lock", text, name)
        self.assertIn(part, flat(SKILL.read_text()))


class HelperStatePointerTest(unittest.TestCase):
    def test_each_brief_and_agent_file_names_the_sections(self):
        paths = [T / "BRIEF.md", T / "BRIEF.verifier.md"] + sorted((P / "agents").glob("ba-*.md"))
        self.assertGreaterEqual(len(paths), 5)
        for path in paths:
            for section in ('"Helper state"', '"Hand-back record"', '"Hard stops"'):
                self.assertIn(section, path.read_text(), path.name)

    def test_the_sections_exist_in_the_rules(self):
        rules = (T / "RULES.md").read_text()
        for heading in ("## Helper state (every helper)", "## Hand-back record (every helper)", "## Hard stops"):
            self.assertIn(heading, rules)


class QueueRowTest(unittest.TestCase):
    def test_the_start_order_sets_the_queue_row_after_the_lock(self):
        order = flat(section_text(SKILL.read_text(), "## Every start, in order"))
        assert_in_order(self, order, ('2. The lock ("The lock").', "`QUEUE.md` row to `running`", "3. The tools"),
                        "the run skill")


class BuilderFirstStepsTest(unittest.TestCase):
    def test_the_worktree_comes_before_the_project_files(self):
        assert_in_order(self, (T / "RULES.md").read_text(), ("1. **Worktree.**", "2. **Read first.**"), "RULES.md")
        agent = (P / "agents" / "ba-builder.md").read_text()
        # The description at the top of the file also holds the word "worktree": read only the numbered items.
        body = agent[agent.index("1. Your brief names"):]
        self.assertLess(body.index("worktree"), body.index("`AGENTS.md`"))


class PlannerExampleTest(unittest.TestCase):
    def test_the_planner_and_builder_examples_list_the_tools(self):
        rules = section_text((T / "RULES.md").read_text(), "## Hand-back record (every helper)")
        records = {record["role"]: record for record in map(json.loads, json_blocks(rules))}
        for role in ("planner", "builder"):
            self.assertIn("tools_used", records[role], role)
            self.assertIn("tools_skipped", records[role], role)


if __name__ == "__main__":
    unittest.main()
