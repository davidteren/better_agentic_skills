"""Check the marketplace, the plugin manifests and the skill files."""

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MARKETPLACE = ROOT / ".claude-plugin" / "marketplace.json"


def load_json(path):
    with path.open(encoding="utf-8") as handle:
        return json.load(handle)


def frontmatter(text):
    match = re.match(r"---\n(.*?)\n---\n", text, re.DOTALL)
    if not match:
        return None
    fields = {}
    for line in match.group(1).splitlines():
        if ":" in line and not line.startswith(" "):
            key, value = line.split(":", 1)
            fields[key.strip()] = value.strip()
    return fields


class MarketplaceTest(unittest.TestCase):
    def setUp(self):
        self.marketplace = load_json(MARKETPLACE)

    def test_has_name_and_plugins(self):
        self.assertTrue(self.marketplace["name"])
        self.assertTrue(self.marketplace["plugins"])

    def test_each_plugin_source_has_a_matching_manifest(self):
        for entry in self.marketplace["plugins"]:
            with self.subTest(plugin=entry["name"]):
                folder = (ROOT / entry["source"]).resolve()
                manifest = load_json(folder / ".claude-plugin" / "plugin.json")
                self.assertEqual(manifest["name"], entry["name"])
                self.assertTrue((folder / "skills").is_dir())


class ReadmeTest(unittest.TestCase):
    def test_layout_names_every_script(self):
        readme = (ROOT / "ORCHESTRATION.md").read_text()
        for script in sorted((ROOT / "plugins" / "ba-orchestration" / "scripts").glob("*.py")):
            self.assertIn("`%s`" % script.name, readme, script.name)

    def test_every_skill_has_a_row_in_its_guide_and_readme(self):
        for entry in load_json(MARKETPLACE)["plugins"]:
            folder = (ROOT / entry["source"]).resolve()
            names = [path.parent.name for path in sorted(folder.glob("skills/*/SKILL.md"))]
            self.assertTrue(names, entry["name"])
            guide = "ORCHESTRATION.md" if entry["name"] == "ba-orchestration" else "UTILITIES.md"
            for readme in (ROOT / guide, folder / "README.md"):
                text = readme.read_text(encoding="utf-8")
                for name in names:
                    with self.subTest(readme=str(readme.relative_to(ROOT)), skill=name):
                        # The first code span of a table row: `name`, `/plugin:name` or `skills/name/`.
                        row = r"(?m)^\|[^`\n]*`(?:/%s:|skills/)?%s/?`" % (re.escape(entry["name"]), re.escape(name))
                        self.assertTrue(re.search(row, text), "no table row for this skill")


class StatusSkillModelTest(unittest.TestCase):
    def test_status_skill_forks_on_the_cheap_model(self):
        path = ROOT / "plugins/ba-orchestration/skills/ba-orchestration-status/SKILL.md"
        fields = frontmatter(path.read_text(encoding="utf-8"))
        self.assertEqual(fields.get("context"), "fork")
        self.assertEqual(fields.get("background"), "false")
        self.assertEqual(fields.get("model"), "haiku")
        self.assertEqual(fields.get("effort"), "low")
        self.assertNotIn("agent", fields)
        text = path.read_text(encoding="utf-8")
        self.assertIn("Using Haiku at `low` in a subagent", text)
        self.assertIn("The skill's Haiku setting did not apply here.", text)
        self.assertIn("$ARGUMENTS", text)
        self.assertIn("find the longest one whose name, followed by a space, starts the argument", text)
        self.assertIn("Never take only the first word as the project", text)
        docs = (ROOT / "plugins/ba-orchestration/docs/README.md").read_text(encoding="utf-8")
        self.assertIn("https://code.claude.com/docs/en/skills", docs)
        self.assertIn("2026-12-03", docs)
        self.assertIn("They set no `model`", docs)
        turns = (ROOT / "plugins/ba-orchestration/docs/TURNS.md").read_text(encoding="utf-8")
        self.assertIn("not the current rules", turns)
        self.assertIn("## Current rules in this version", turns)
        planners = "Run at most two planners at the same time."
        self.assertIn(planners, turns)
        templates = ROOT / "plugins/ba-orchestration/skills/ba-orchestration-prepare/references/templates"
        for name in ("ORCHESTRATOR.main-branch.md", "ORCHESTRATOR.integration-branch.md"):
            self.assertIn(planners, (templates / name).read_text(encoding="utf-8"))
        self.assertIn("A run rule switch alone does not let an agent merge.", turns)


class SkillTest(unittest.TestCase):
    def skill_files(self):
        return sorted(ROOT.glob("plugins/*/skills/*/SKILL.md"))

    def test_there_are_skills(self):
        self.assertTrue(self.skill_files())

    def test_frontmatter_name_matches_folder_and_prefix(self):
        for path in self.skill_files():
            with self.subTest(skill=path.parent.name):
                fields = frontmatter(path.read_text(encoding="utf-8"))
                self.assertIsNotNone(fields, "missing frontmatter")
                self.assertEqual(fields.get("name"), path.parent.name)
                self.assertTrue(path.parent.name.startswith("ba-"))

    def test_no_em_dashes_in_markdown(self):
        for path in sorted(ROOT.glob("**/*.md")):
            if ".git" in path.parts:
                continue
            with self.subTest(file=str(path.relative_to(ROOT))):
                self.assertNotIn("—", path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
