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
        self.xdg = root / "xdg"  # empty, so no test reads the real user config file of ba_config.py
        for folder in (self.claude_dir / "plugins", self.claude_dir / "skills", self.cwd, self.bin, self.xdg):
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

    def run(self, *extra):
        env = dict(os.environ, XDG_CONFIG_HOME=str(self.xdg))
        env.pop("CLAUDE_CONFIG_DIR", None)
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--claude-dir", str(self.claude_dir),
             "--claude-json", str(self.claude_json), "--cwd", str(self.cwd), "--path", str(self.bin), *extra],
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
        self.assertIn('To go on without one, the owner lists it under "Skipped review lenses"', result.stdout)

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
        env = dict(os.environ, CLAUDE_CONFIG_DIR=str(config), PATH=str(fake.bin), XDG_CONFIG_HOME=str(fake.xdg))
        result = subprocess.run([sys.executable, str(SCRIPT), "--cwd", str(fake.cwd)],
                                capture_output=True, text=True, env=env)
        self.assertEqual(result.returncode, 0, result.stdout)
        self.assertIn("found: Augment", result.stdout)

    def run_folder(self, fake, config):
        folder = fake.root / "run"
        folder.mkdir()
        (folder / "WORKLIST.md").write_text("", encoding="utf-8")
        (folder / "run-config.yml").write_text(config, encoding="utf-8")
        return folder

    def test_a_run_with_one_other_lens_needs_only_that_skill(self):
        fake = self.fake()
        folder = self.run_folder(fake, "review_lenses: gr-verify\n")
        result = fake.run("--run", str(folder))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("missing: gr-verify (required, gives the review lens `/gr-verify`)", result.stdout)
        self.assertIn("  install: the plugin or the skill that gives /gr-verify, or put the default lenses in the "
                      "review_lenses line of %s (ce-code-review, fit-review, cubic-loop)\n"
                      % (folder / "run-config.yml"), result.stdout)
        self.assertNotIn(".ba-orchestration.yml", result.stdout)
        self.assertNotIn("A stage skill cannot be skipped", result.stdout)
        fake.add_user_skill("gr-verify")
        result = fake.run("--run", str(folder))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("found: gr-verify (", result.stdout)
        self.assertEqual([line for line in result.stdout.splitlines() if line.startswith("not needed:")],
                         ["not needed: compound-engineering (its lens ce-code-review is not in review_lenses)",
                          "not needed: expectation-fit (its lens fit-review is not in review_lenses)",
                          "not needed: cubic (its lens cubic-loop is not in review_lenses)",
                          "not needed: cubic-loop (its lens cubic-loop is not in review_lenses)"])

    def test_replacing_the_only_lens_keeps_the_build_skill_out_of_the_list(self):
        for saved, build in ((False, "cubic-loop"), (True, "cubic-loop"), (True, "ce-code-review")):
            with self.subTest(saved=saved, build=build):
                fake = self.fake()
                fake.everything()
                text = "review_lenses: gr-verify\nstage_build: %s\n" % build
                if saved:
                    text += "routine_lenses: gr-verify\n"
                    folder = self.run_folder(fake, text)
                    path = folder / "run-config.yml"
                    args = ("--run", str(folder))
                else:
                    subprocess.run(["git", "init", "-q", str(fake.cwd)], check=True, capture_output=True)
                    path = fake.cwd / ".ba-orchestration.yml"
                    path.write_text(text, encoding="utf-8")
                    args = ()
                result = fake.run(*args)
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn("replace gr-verify with an installed judging lens other than %s in %s "
                              "(in review_lenses and, if set, routine_lenses)" % (build, path), result.stdout)
                self.assertNotIn("default lenses", result.stdout)
                fake.add_user_skill("gr-check")
                path.write_text(text.replace("gr-verify", "gr-check"), encoding="utf-8")
                result = fake.run(*args)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_a_default_lens_in_the_list_keeps_its_dependency(self):
        fake = self.fake()
        fake.add_user_skill("gr-verify")
        result = fake.run("--run", str(self.run_folder(fake, "review_lenses: ce-code-review, gr-verify\n")))
        self.assertEqual(result.returncode, 1)
        self.assertIn("Not ready: missing compound-engineering. ", result.stdout)
        for name in ("expectation-fit", "cubic", "cubic-loop"):
            self.assertIn("not needed: %s (" % name, result.stdout)

    def test_one_of_two_lenses_can_be_taken_out(self):
        fake = self.fake()
        folder = self.run_folder(fake, "review_lenses: gr-verify, cubic-loop\n")
        self.assertIn("or take gr-verify out of %s\n" % (folder / "run-config.yml"),
                      fake.run("--run", str(folder)).stdout)
        folder = self.run_folder(self.fake(), "review_lenses: gr-verify, cubic-loop\nstage_verify: gr-verify\n")
        self.assertIn("or take gr-verify out of %s (the lines review_lenses and stage_verify)\n"
                      % (folder / "run-config.yml"), fake.run("--run", str(folder)).stdout)

    def test_the_waiver_names_only_the_items_that_can_be_waived(self):
        fake = self.fake()
        fake.everything()
        folder = self.run_folder(fake, "review_lenses: gr-verify, gr-check\nstage_build: gr-build\n")
        result = fake.run("--run", str(folder))
        self.assertIn('To go on without gr-verify or gr-check, the owner lists it under "Skipped review lenses"',
                      result.stdout)
        self.assertIn("A stage skill cannot be skipped: install gr-build, ", result.stdout)

    def test_a_missing_stage_skill_cannot_be_skipped(self):
        fake = self.fake()
        fake.everything()
        folder = self.run_folder(fake, "review_lenses: ce-code-review, fit-review, cubic-loop\n"
                                       "stage_build: gr-build\n")
        result = fake.run("--run", str(folder))
        self.assertEqual(result.returncode, 1)
        self.assertIn("missing: gr-build (required, gives the stage skill of stage_build)", result.stdout)
        self.assertIn("A stage skill cannot be skipped: install gr-build, "
                      "or take the stage line that needs it out of %s."
                      % (folder / "run-config.yml"), result.stdout)
        self.assertNotIn("not needed:", result.stdout)
        self.assertNotIn("To go on without", result.stdout)

    def test_a_stage_skill_needs_its_command(self):
        fake = self.fake()
        fake.add_user_skill("gr-verify")
        fake.add_user_skill("cubic-loop")
        folder = self.run_folder(fake, "review_lenses: gr-verify\nstage_build: cubic-loop\n")
        result = fake.run("--run", str(folder))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("missing: cubic (required, gives the cubic command for `cubic review`, for the stage skill "
                      "/cubic-loop)", result.stdout)
        self.assertIn("install cubic, or take the stage line that needs it out of ", result.stdout)
        self.assertNotIn("To go on without", result.stdout)
        self.assertNotIn("not needed: cubic", result.stdout)
        fake.add_command("cubic")
        self.assertEqual(fake.run("--run", str(folder)).returncode, 0)

    def test_a_command_of_a_lens_that_is_also_a_stage_skill_cannot_be_waived(self):
        fake = self.fake()
        fake.add_user_skill("cubic-loop")
        folder = self.run_folder(fake, "review_lenses: cubic-loop\nstage_verify: cubic-loop\n")
        result = fake.run("--run", str(folder))
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("missing: cubic (required, gives the cubic command for `cubic review`)", result.stdout)
        self.assertNotIn("To go on without", result.stdout)

    def test_a_subfolder_of_the_checkout_finds_the_project_files(self):
        fake = self.fake()
        fake.everything()
        shutil.rmtree(str(fake.claude_dir / "skills" / "cubic-loop"))
        fake.write_json(fake.claude_json, {})
        skill = fake.cwd / ".claude" / "skills" / "cubic-loop"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("---\nname: cubic-loop\n---\n")
        fake.write_json(fake.cwd / ".mcp.json", {"mcpServers": {"auggie": {}}})
        fake.cwd = fake.cwd / "app" / "models"
        fake.cwd.mkdir(parents=True)
        self.assertIn("missing: cubic-loop", fake.run().stdout)  # outside git, only the folder itself counts
        top = fake.cwd.parent.parent
        subprocess.run(["git", "init", "-q", str(top)], check=True, capture_output=True)
        result = fake.run()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("found: Augment", result.stdout)
        fake.write_json(top / ".claude" / "settings.json",
                        {"enabledPlugins": {"expectation-fit@expectation-fit-marketplace": False}})
        self.assertIn("missing: expectation-fit", fake.run().stdout)

    def test_a_skill_with_two_uses_gives_one_line(self):
        fake = self.fake()
        result = fake.run("--run", str(self.run_folder(fake, "review_lenses: gr-verify\nstage_verify: gr-verify\n")))
        lines = [line for line in result.stdout.splitlines() if line.startswith("missing:")]
        self.assertEqual(lines, ["missing: gr-verify (required, gives the review lens `/gr-verify` and the stage "
                                 "skill of stage_verify)"])
        self.assertIn("(ce-code-review, fit-review, cubic-loop), and remove its stage_verify line\n", result.stdout)
        self.assertNotIn("To go on without", result.stdout)

    def test_the_project_file_sets_the_lenses_outside_a_run(self):
        fake = self.fake()
        subprocess.run(["git", "init", "-q", str(fake.cwd)], check=True, capture_output=True)
        path = fake.cwd / ".ba-orchestration.yml"
        path.write_text("review_lenses: gr-verify\n", encoding="utf-8")
        result = fake.run()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("or remove the review_lenses line from %s to use the default lenses\n" % path, result.stdout)
        self.assertIn("not needed: expectation-fit", result.stdout)

    def assert_config_error(self, result, text):
        self.assertEqual((result.returncode, result.stdout), (2, ""))
        self.assertTrue(result.stderr.startswith("error: "), result.stderr)
        self.assertIn(text, result.stderr)
        self.assertNotIn("unexpected failure", result.stderr)

    def test_a_bad_run_config_exits_2(self):
        fake = self.fake()
        folder = self.run_folder(fake, "review_lenses: [gr-verify]\n")
        self.assert_config_error(fake.run("--run", str(folder)), "%s:1:" % (folder / "run-config.yml"))

    def test_a_run_that_lost_its_settings_stops_at_the_dependency_check(self):
        fake = self.fake()
        fake.everything()
        folder = self.run_folder(fake, "review_lenses: cubic-loop\n")
        rules = P / "skills" / "ba-orchestration-prepare" / "references" / "templates" / "RULES.md"
        shutil.copyfile(rules, folder / "RULES.md")
        self.assertEqual(fake.run("--run", str(folder)).returncode, 0)
        path = folder / "run-config.yml"
        path.unlink()
        self.assert_config_error(fake.run("--run", str(folder)), "%s: the file is missing" % path)

    def test_a_review_lens_as_the_build_skill_is_a_config_error(self):
        fake = self.fake()
        folder = self.run_folder(fake, "review_lenses: cubic-loop\nstage_build: cubic-loop\n")
        self.assert_config_error(fake.run("--run", str(folder)), "%s:2: 'stage_build'" % (folder / "run-config.yml"))

    def test_a_folder_that_is_not_a_run_folder_exits_2(self):
        fake = self.fake()
        for folder in (fake.root / "none", fake.bin):
            self.assert_config_error(fake.run("--run", str(folder)), "not a run folder: %s" % folder)

    def test_a_bad_user_config_file_exits_2(self):
        fake = self.fake()
        fake.everything()
        path = fake.xdg / "ba-orchestration" / "config.yml"
        path.parent.mkdir()
        path.write_text("handoff: maybe\n", encoding="utf-8")
        self.assert_config_error(fake.run(), "%s:1:" % path)
        folder = self.run_folder(fake, "review_lenses: ce-code-review, fit-review, cubic-loop\n")
        self.assertEqual(fake.run("--run", str(folder)).returncode, 0)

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
