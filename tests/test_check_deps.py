"""Check the dependency check (plugins/ba-orchestration/scripts/check_deps.py) with fake paths."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from script_loader import ROOT, SCRIPTS  # noqa: E402

SCRIPT = SCRIPTS / "check_deps.py"
P = ROOT / "plugins" / "ba-orchestration"


class FakeComputer:
    """A fake ~/.claude folder, ~/.claude.json, project folder and PATH."""

    def __init__(self, root):
        self.root = root
        self.claude_dir = root / "claude"
        self.claude_json = root / "claude.json"
        self.cwd = root / "project"
        self.bin = root / "bin"
        for folder in (self.claude_dir / "plugins", self.claude_dir / "skills", self.cwd, self.bin):
            folder.mkdir(parents=True)
        self.plugins = {}
        self.write_json(self.claude_json, {})

    @staticmethod
    def write_json(path, value):
        path.write_text(json.dumps(value), encoding="utf-8")

    def add_plugin(self, key, skills=(), scope="user", project=None):
        install = self.root / "cache" / key.replace("@", "_")
        for skill in skills:
            (install / "skills" / skill).mkdir(parents=True, exist_ok=True)
            (install / "skills" / skill / "SKILL.md").write_text("---\nname: %s\n---\n" % skill)
        install.mkdir(parents=True, exist_ok=True)
        entry = {"scope": scope, "installPath": str(install)}
        if project:
            entry["projectPath"] = str(project)
        self.plugins[key] = [entry]
        self.write_json(self.claude_dir / "plugins" / "installed_plugins.json",
                        {"version": 2, "plugins": self.plugins})

    def add_user_skill(self, name):
        (self.claude_dir / "skills" / name).mkdir()
        (self.claude_dir / "skills" / name / "SKILL.md").write_text("---\nname: %s\n---\n" % name)

    def add_command(self, name):
        path = self.bin / name
        path.write_text("#!/bin/sh\n")
        path.chmod(0o755)

    def everything(self):
        self.add_plugin("compound-engineering@compound-engineering-plugin", ["ce-code-review"])
        self.add_plugin("expectation-fit@expectation-fit-marketplace",
                        ["fit-plan-assist", "fit-validate-plan", "fit-review"])
        self.add_user_skill("cubic-loop")
        self.add_command("cubic")
        self.write_json(self.claude_json, {"mcpServers": {"auggie": {"command": "auggie"}}})

    def run(self):
        env = dict(os.environ)
        env.pop("CLAUDE_CONFIG_DIR", None)
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--claude-dir", str(self.claude_dir),
             "--claude-json", str(self.claude_json), "--cwd", str(self.cwd), "--path", str(self.bin)],
            capture_output=True, text=True, env=env)


class CheckDepsTest(unittest.TestCase):
    def fake(self):
        root = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, str(root), True)
        return FakeComputer(root)

    def test_everything_found(self):
        fake = self.fake()
        fake.everything()
        result = fake.run()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertNotIn("missing", result.stdout)
        self.assertIn("Ready:", result.stdout)

    def test_nothing_found_names_every_install_command(self):
        result = self.fake().run()
        self.assertEqual(result.returncode, 1)
        for text in ("missing: compound-engineering", "missing: expectation-fit", "missing: cubic (",
                     "missing: cubic-loop", "warning: missing: Augment",
                     "claude plugin install compound-engineering@compound-engineering-plugin",
                     "claude plugin install expectation-fit@expectation-fit-marketplace",
                     "https://cubic.dev/install", "claude mcp add-json auggie"):
            self.assertIn(text, result.stdout)
        self.assertIn("Not ready: missing compound-engineering, expectation-fit, cubic, cubic-loop.", result.stdout)
        self.assertIn("Skipped review lenses", result.stdout)

    def test_missing_plugin_fails(self):
        fake = self.fake()
        fake.everything()
        fake.plugins.pop("expectation-fit@expectation-fit-marketplace")
        fake.write_json(fake.claude_dir / "plugins" / "installed_plugins.json", {"version": 2, "plugins": fake.plugins})
        result = fake.run()
        self.assertEqual(result.returncode, 1)
        self.assertIn("missing: expectation-fit", result.stdout)
        self.assertIn("found: compound-engineering", result.stdout)

    def test_plugin_turned_off_counts_as_missing(self):
        fake = self.fake()
        fake.everything()
        fake.write_json(fake.claude_dir / "settings.json",
                        {"enabledPlugins": {"compound-engineering@compound-engineering-plugin": False}})
        result = fake.run()
        self.assertEqual(result.returncode, 1)
        self.assertIn("installed but turned off", result.stdout)
        self.assertIn("  enable: claude plugin enable compound-engineering@compound-engineering-plugin", result.stdout)

    def test_project_settings_override_the_user_settings(self):
        fake = self.fake()
        fake.everything()
        key = "compound-engineering@compound-engineering-plugin"
        fake.write_json(fake.claude_dir / "settings.json", {"enabledPlugins": {key: False}})
        (fake.cwd / ".claude").mkdir()
        fake.write_json(fake.cwd / ".claude" / "settings.json", {"enabledPlugins": {key: True}})
        self.assertEqual(fake.run().returncode, 0)
        fake.write_json(fake.claude_dir / "settings.json", {})
        fake.write_json(fake.cwd / ".claude" / "settings.local.json", {"enabledPlugins": {key: False}})
        result = fake.run()
        self.assertEqual(result.returncode, 1)
        self.assertIn("claude plugin enable " + key, result.stdout)

    def test_skill_of_a_turned_off_plugin_does_not_count(self):
        fake = self.fake()
        fake.everything()
        shutil.rmtree(str(fake.claude_dir / "skills" / "cubic-loop"))
        fake.add_plugin("cubic@cubic-marketplace", ["cubic-loop"])
        fake.write_json(fake.claude_dir / "settings.json", {"enabledPlugins": {"cubic@cubic-marketplace": False}})
        self.assertIn("missing: cubic-loop", fake.run().stdout)

    def test_odd_config_shapes_do_not_crash(self):
        fake = self.fake()
        fake.everything()
        fake.write_json(fake.claude_json, {"mcpServers": ["auggie"], "projects": []})
        fake.write_json(fake.claude_dir / "settings.json", {"enabledPlugins": []})
        result = fake.run()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("warning: missing: Augment", result.stdout)

    def test_missing_command_fails(self):
        fake = self.fake()
        fake.everything()
        (fake.bin / "cubic").unlink()
        result = fake.run()
        self.assertEqual(result.returncode, 1)
        self.assertIn("missing: cubic (", result.stdout)

    def test_missing_skill_fails_and_plugin_skill_counts(self):
        fake = self.fake()
        fake.everything()
        shutil.rmtree(str(fake.claude_dir / "skills" / "cubic-loop"))
        self.assertIn("missing: cubic-loop", fake.run().stdout)
        fake.add_plugin("cubic@cubic-marketplace", ["cubic-loop"])
        result = fake.run()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("found: cubic-loop", result.stdout)

    def test_plugin_without_its_skills_or_folder_is_missing(self):
        fake = self.fake()
        fake.everything()
        key = "expectation-fit@expectation-fit-marketplace"
        shutil.rmtree(str(Path(fake.plugins[key][0]["installPath"]) / "skills" / "fit-plan-assist"))
        result = fake.run()
        self.assertEqual(result.returncode, 1)
        self.assertIn("its skills fit-plan-assist are missing", result.stdout)
        shutil.rmtree(fake.plugins[key][0]["installPath"])
        result = fake.run()
        self.assertEqual(result.returncode, 1)
        self.assertIn("its folder", result.stdout)

    def test_a_turned_off_copy_does_not_hide_an_enabled_copy(self):
        fake = self.fake()
        fake.everything()
        fake.add_plugin("compound-engineering@other-market", ["ce-code-review"])
        fake.write_json(fake.claude_dir / "settings.json",
                        {"enabledPlugins": {"compound-engineering@other-market": False}})
        result = fake.run()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("found: compound-engineering", result.stdout)

    def test_turned_off_name_that_is_not_installed_gets_the_install_command(self):
        fake = self.fake()
        fake.everything()
        fake.plugins.pop("expectation-fit@expectation-fit-marketplace")
        fake.write_json(fake.claude_dir / "plugins" / "installed_plugins.json", {"version": 2, "plugins": fake.plugins})
        fake.write_json(fake.claude_dir / "settings.json",
                        {"enabledPlugins": {"expectation-fit@expectation-fit-marketplace": False}})
        result = fake.run()
        self.assertNotIn("claude plugin enable expectation-fit", result.stdout)
        self.assertIn("  install: claude plugin marketplace add davidteren/expectation-fit", result.stdout)

    def test_unreadable_settings_is_not_ready(self):
        fake = self.fake()
        fake.everything()
        (fake.claude_dir / "settings.json").write_text("{not json")
        result = fake.run()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("Not ready: a config file cannot be read", result.stdout)

    def test_augment_name_must_match_whole(self):
        fake = self.fake()
        fake.everything()
        fake.write_json(fake.claude_json, {"mcpServers": {"not-augment": {}}})
        self.assertIn("warning: missing: Augment", fake.run().stdout)

    def test_user_install_with_a_project_path_applies_everywhere(self):
        fake = self.fake()
        fake.everything()
        key = "compound-engineering@compound-engineering-plugin"
        fake.plugins[key][0]["projectPath"] = str(fake.root / "elsewhere")
        fake.write_json(fake.claude_dir / "plugins" / "installed_plugins.json", {"version": 2, "plugins": fake.plugins})
        self.assertEqual(fake.run().returncode, 0)

    def test_missing_augment_only_warns(self):
        fake = self.fake()
        fake.everything()
        fake.write_json(fake.claude_json, {})
        result = fake.run()
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("warning: missing: Augment", result.stdout)
        self.assertIn("grep", result.stdout)

    def test_augment_in_project_scope_or_mcp_json(self):
        fake = self.fake()
        fake.everything()
        fake.write_json(fake.claude_json, {"projects": {str(fake.cwd): {"mcpServers": {"auggie-mcp": {}}}}})
        self.assertIn("found: Augment", fake.run().stdout)
        fake.write_json(fake.claude_json, {})
        fake.write_json(fake.cwd / ".mcp.json", {"mcpServers": {"augment": {}}})
        self.assertIn("found: Augment", fake.run().stdout)

    def test_unreadable_plugin_list_is_named(self):
        fake = self.fake()
        fake.everything()
        (fake.claude_dir / "plugins" / "installed_plugins.json").write_text("{not json")
        result = fake.run()
        self.assertEqual(result.returncode, 1)
        self.assertIn("cannot read", result.stdout)

    def test_project_install_counts_only_in_its_project(self):
        fake = self.fake()
        fake.everything()
        other = fake.root / "other-project"
        other.mkdir()
        fake.add_plugin("expectation-fit@expectation-fit-marketplace", ["fit-review"], "project", other)
        result = fake.run()
        self.assertEqual(result.returncode, 1)
        self.assertIn("missing: expectation-fit", result.stdout)
        self.assertIn("installed only for the project %s" % other, result.stdout)
        fake.add_plugin("expectation-fit@expectation-fit-marketplace", ["fit-review"], "local", fake.cwd)
        self.assertEqual(fake.run().returncode, 0)

    def test_project_skill_folder_counts(self):
        fake = self.fake()
        fake.everything()
        shutil.rmtree(str(fake.claude_dir / "skills" / "cubic-loop"))
        folder = fake.cwd / ".claude" / "skills" / "cubic-loop"
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text("---\nname: cubic-loop\n---\n")
        self.assertIn("found: cubic-loop", fake.run().stdout)

    def test_claude_config_dir_moves_both_defaults(self):
        fake = self.fake()
        fake.everything()
        config = fake.root / "config"
        shutil.copytree(str(fake.claude_dir), str(config))
        shutil.copy(str(fake.claude_json), str(config / ".claude.json"))
        env = dict(os.environ, CLAUDE_CONFIG_DIR=str(config), PATH=str(fake.bin))
        result = subprocess.run([sys.executable, str(SCRIPT), "--cwd", str(fake.cwd)],
                                capture_output=True, text=True, env=env)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("found: Augment", result.stdout)

    def test_wrong_use_exits_2(self):
        result = subprocess.run([sys.executable, str(SCRIPT), "--no-such-flag"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)


class RequiresTextTest(unittest.TestCase):
    """The README and the three skills name every dependency."""

    NAMES = ("compound-engineering", "/ce-code-review", "expectation-fit", "/fit-plan-assist",
             "/fit-validate-plan", "/fit-review", "cubic", "/cubic-loop", "Augment")

    def test_requires_sections(self):
        files = [P / "README.md"] + [P / "skills" / name / "SKILL.md" for name in
                                     ("ba-orchestration-prepare", "ba-orchestration-run",
                                      "ba-orchestration-status")]
        for path in files:
            text = path.read_text(encoding="utf-8")
            self.assertIn("## Requires", text, path)
            section = text.split("## Requires", 1)[1].split("\n## ", 1)[0]
            for name in self.NAMES:
                self.assertIn(name, section, "%s: %s" % (path, name))

    def test_prepare_and_run_call_the_check(self):
        for name in ("ba-orchestration-prepare", "ba-orchestration-run"):
            text = (P / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
            self.assertIn("scripts/check_deps.py", text, name)

    def test_readme_names_install_commands(self):
        text = (P / "README.md").read_text(encoding="utf-8")
        for command in ("claude plugin install compound-engineering@compound-engineering-plugin",
                        "claude plugin install expectation-fit@expectation-fit-marketplace",
                        "https://cubic.dev/install", "claude mcp add-json auggie"):
            self.assertIn(command, text)


if __name__ == "__main__":
    unittest.main()
