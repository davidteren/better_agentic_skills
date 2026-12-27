"""Check that the run and status skills work outside the desktop app (davidteren/better_agentic#121)."""

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
P = ROOT / "plugins" / "ba-orchestration"
T = P / "skills" / "ba-orchestration-prepare" / "references" / "templates"
RUN_SKILL = P / "skills" / "ba-orchestration-run" / "SKILL.md"
STATUS_SKILL = P / "skills" / "ba-orchestration-status" / "SKILL.md"
TERMINAL_LINE = 'claude --model <model alias> --effort <effort> "/ba-orchestration-run <project>/<run folder>"'


def read(path):
    return path.read_text(encoding="utf-8")


def section(text, heading):
    lines = text.splitlines()
    start = lines.index(heading)
    level = heading.split(" ")[0]
    out = []
    for line in lines[start + 1:]:
        if line.startswith("#") and line.split(" ")[0] in ("#", "##", level):
            break
        out.append(line)
    return "\n".join(out)


class TerminalUseTest(unittest.TestCase):
    def test_run_skill_does_not_stop_outside_the_desktop_app(self):
        text = read(RUN_SKILL)
        self.assertIn("## Outside the desktop app", text.splitlines())
        branch = section(text, "## Outside the desktop app")
        self.assertIn("This check does not", text)
        for words in ("orchestrator model unknown", "Ask nothing", TERMINAL_LINE, "Then continue."):
            self.assertIn(words, branch)
        self.assertNotIn("(outside the desktop app, or the tool refuses): stop", text)

    def test_desktop_branch_is_unchanged(self):
        text = read(RUN_SKILL)
        for words in ("mcp__ccd_session_mgmt__set_session_model", "mcp__ccd_session_mgmt__set_session_effort",
                      "because the whole session is the run"):
            self.assertIn(words, text)

    def test_templates_give_the_terminal_line(self):
        line = TERMINAL_LINE.replace("<effort>", "high").replace("<model alias>", "<gate model alias>")
        for name in ("ORCHESTRATOR.main-branch.md", "ORCHESTRATOR.integration-branch.md"):
            self.assertIn(line, section(read(T / name), "## Start command"), name)
        self.assertIn("<gate model alias>", read(P / "skills" / "ba-orchestration-prepare" / "SKILL.md"))

    def test_effort_levels_match_the_schema(self):
        text = section(read(RUN_SKILL), "## Outside the desktop app")
        line = next(l for l in text.splitlines() if "The effort is" in l)
        levels = re.findall(r"`([a-z]+)`", line.split("The effort is", 1)[1])
        schema = json.loads(read(P / "schema" / "builder-return.schema.json"))
        self.assertEqual(levels, schema["properties"]["effort"]["enum"])

    def test_status_skill_works_with_no_session_tool(self):
        text = read(STATUS_SKILL)
        self.assertIn("### With no session tool", text.splitlines())
        for words in ("Sessions are an extra", "skip sources 3 and 4",
                      "Never say that a run has a problem because you cannot see its session"):
            self.assertIn(words, text)
        self.assertNotIn("say that sessions are not visible", text)
        self.assertEqual(text.count("End the answer with one line"), 0)
        self.assertEqual(text.count("The last line is:"), 1)
        self.assertNotIn("Back on <model>", text)
        self.assertIn("This status subagent could not load the session tools", text)
        self.assertIn("Do not skip that", text)


if __name__ == "__main__":
    unittest.main()
