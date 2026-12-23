"""Check the agent files in plugins/*/agents/."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_manifests import frontmatter  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "ba-orchestration"
TEMPLATES = PLUGIN / "skills" / "ba-orchestration-prepare" / "references" / "templates"

# Model aliases on the Claude Code sub-agents docs page, read 2026-11-30.
MODELS = {"fable", "opus", "sonnet", "haiku"}
EFFORTS = {"low", "medium", "high", "xhigh", "max"}
# Plugin agents ignore these fields. "experimental" is left out by choice (davidteren/better_agentic#127).
IGNORED_IN_PLUGINS = {"hooks", "mcpServers", "permissionMode"}
LEFT_OUT = {"experimental": "davidteren/better_agentic#127"}


def whole_number_problem(fields, key):
    value = fields.get(key)
    if value is None:
        return "%s is missing" % key
    if not value.isdecimal() or int(value) <= 0:
        return "%s must be a whole number above 0, not %r" % (key, value)
    return None


def agent_problems(name, text):
    """Return a list of problems in one agent file. `name` is the file stem."""
    fields = frontmatter(text)
    if fields is None:
        return ["frontmatter is missing"]
    problems = []
    if fields.get("name") != name or not name.startswith("ba-"):
        problems.append("name must equal the file name (%s) and start with ba-, not %r" % (name, fields.get("name")))
    if not fields.get("description"):
        problems.append("description is empty")
    if fields.get("model") not in MODELS:
        problems.append("model must be one of %s, not %r" % (sorted(MODELS), fields.get("model")))
    if fields.get("effort") not in EFFORTS:
        problems.append("effort must be one of %s, not %r" % (sorted(EFFORTS), fields.get("effort")))
    for key in ("maxTurns", "autoCompactWindow"):
        problem = whole_number_problem(fields, key)
        if problem:
            problems.append(problem)
    if fields.get("omitClaudeMd") not in ("true", "false"):
        problems.append("omitClaudeMd must be true or false, not %r" % fields.get("omitClaudeMd"))
    for key in sorted(IGNORED_IN_PLUGINS & set(fields)):
        problems.append("%s is ignored in a plugin agent: remove it" % key)
    for key, issue in LEFT_OUT.items():
        if key in fields:
            problems.append("%s is left out in this repo (%s)" % (key, issue))
    return problems


def agent_files():
    return sorted(ROOT.glob("plugins/*/agents/*.md"))


def sample(**fields):
    lines = ["%s: %s" % (key, value) for key, value in fields.items()]
    return "---\n%s\n---\n\nBody.\n" % "\n".join(lines)


GOOD = {"name": "ba-planner", "description": "A planner.", "model": "opus", "effort": "medium", "maxTurns": "10",
        "omitClaudeMd": "false", "autoCompactWindow": "200000"}


def with_fields(**changes):
    fields = dict(GOOD)
    for key, value in changes.items():
        if value is None:
            fields.pop(key, None)
        else:
            fields[key] = value
    return sample(**fields)


class AgentFileTest(unittest.TestCase):
    def test_there_are_agent_files(self):
        names = {path.name for path in agent_files()}
        self.assertIn("ba-planner.md", names)
        self.assertIn("ba-builder.md", names)

    def test_real_files_are_clean(self):
        for path in agent_files():
            with self.subTest(agent=path.name):
                self.assertEqual(agent_problems(path.stem, path.read_text(encoding="utf-8")), [])

    def test_good_sample_is_clean(self):
        self.assertEqual(agent_problems("ba-planner", with_fields()), [])

    def test_no_max_turns(self):
        problems = agent_problems("ba-planner", with_fields(maxTurns=None))
        self.assertEqual(len(problems), 1)
        self.assertIn("maxTurns", problems[0])

    def test_no_model(self):
        problems = agent_problems("ba-planner", with_fields(model=None))
        self.assertEqual(len(problems), 1)
        self.assertIn("model", problems[0])

    def test_bad_values(self):
        for key, value in [("model", "gpt"), ("effort", "extreme"), ("maxTurns", "many"), ("maxTurns", "0"),
                           ("autoCompactWindow", "big"), ("omitClaudeMd", "maybe")]:
            with self.subTest(key=key, value=value):
                problems = agent_problems("ba-planner", with_fields(**{key: value}))
                self.assertEqual(len(problems), 1)
                self.assertIn(key, problems[0])

    def test_no_auto_compact_window(self):
        problems = agent_problems("ba-planner", with_fields(autoCompactWindow=None))
        self.assertEqual(len(problems), 1)
        self.assertIn("autoCompactWindow", problems[0])

    def test_name_rules(self):
        problems = agent_problems("ba-planner", with_fields(name="planner"))
        self.assertEqual(len(problems), 1)
        self.assertIn("name", problems[0])
        self.assertEqual(len(agent_problems("planner", with_fields(name="planner"))), 1)

    def test_fields_a_plugin_ignores(self):
        for key in ["permissionMode", "hooks", "mcpServers"]:
            with self.subTest(key=key):
                problems = agent_problems("ba-planner", with_fields(**{key: "auto"}))
                self.assertEqual(len(problems), 1)
                self.assertIn(key, problems[0])

    def test_field_this_repo_leaves_out(self):
        problems = agent_problems("ba-planner", with_fields(experimental="true"))
        self.assertEqual(len(problems), 1)
        self.assertIn("davidteren/better_agentic#127", problems[0])

    def test_tools_lists_are_allowed(self):
        self.assertEqual(agent_problems("ba-planner", with_fields(tools="Read, Grep")), [])
        self.assertEqual(agent_problems("ba-planner", with_fields(disallowedTools="Edit")), [])

    def test_planner_has_no_edit_tool(self):
        fields = frontmatter((PLUGIN / "agents" / "ba-planner.md").read_text(encoding="utf-8"))
        tools = [tool.strip() for tool in fields.get("disallowedTools", "").split(",")]
        self.assertIn("Edit", tools)


class TurnLimitTest(unittest.TestCase):
    """The turn limits come from measured runs (issue #47)."""

    LIMITS = {"ba-planner": "90", "ba-builder": "200"}

    def test_limits_and_their_source(self):
        for name, limit in self.LIMITS.items():
            with self.subTest(agent=name):
                text = (PLUGIN / "agents" / (name + ".md")).read_text(encoding="utf-8")
                self.assertEqual(frontmatter(text).get("maxTurns"), limit)
                self.assertNotIn("starting guess", text)
                self.assertIn("value of %s comes from two measured runs on 3 Dec 2026" % limit, text)


class TemplatesNameTheAgentsTest(unittest.TestCase):
    def test_templates_name_the_agents(self):
        files = [TEMPLATES / "ORCHESTRATOR.main-branch.md", TEMPLATES / "ORCHESTRATOR.integration-branch.md",
                 TEMPLATES / "WORKLIST.md", PLUGIN / "skills" / "ba-orchestration-prepare" / "SKILL.md"]
        for path in files:
            with self.subTest(file=path.name):
                text = path.read_text(encoding="utf-8")
                self.assertIn("ba-planner", text)
                self.assertIn("ba-builder", text)

    def test_no_token_cap_in_a_brief(self):
        for name in ["ORCHESTRATOR.main-branch.md", "ORCHESTRATOR.integration-branch.md"]:
            with self.subTest(file=name):
                text = " ".join((TEMPLATES / name).read_text(encoding="utf-8").split())
                self.assertIn("Add no other token cap", text)


if __name__ == "__main__":
    unittest.main()
