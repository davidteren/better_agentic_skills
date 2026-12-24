"""Check the config script (plugins/ba-orchestration/scripts/ba_config.py)."""

import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from script_loader import SCRIPTS  # noqa: E402

sys.path.insert(0, str(SCRIPTS))
import ba_config  # noqa: E402


def git(*args):
    subprocess.run(["git"] + list(args), check=True, capture_output=True)


class ConfigTestCase(unittest.TestCase):
    """Every test gets its own home and config folder, so no real file is read or written."""

    def setUp(self):
        base = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, str(base), True)
        self.base = base
        self.home = base / "home"
        self.home.mkdir()
        self.xdg = base / "xdg"
        patcher = mock.patch.dict(os.environ, {"HOME": str(self.home), "XDG_CONFIG_HOME": str(self.xdg)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.repo = base / "myapp"
        git("init", "-q", "-b", "main", str(self.repo))

    def user_file(self, text):
        path = self.xdg / "ba-orchestration" / "config.yml"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def project_file(self, text):
        path = self.repo / ".ba-orchestration.yml"
        path.write_text(text, encoding="utf-8")
        return path

    def main(self, *argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = ba_config.main(list(argv))
        return code, out.getvalue(), err.getvalue()


class ParseTest(unittest.TestCase):
    keys = ba_config.PROJECT_KEYS

    def parse(self, text):
        return ba_config.parse(text, "f.yml", self.keys)

    def test_valid_file(self):
        text = ("---\n# a comment\n\norchestration_folder: ~/work/orch  # trailing comment\n"
                "allow_push_main: true\nallow_merge_main: false # off\n")
        self.assertEqual(self.parse(text), {"orchestration_folder": "~/work/orch", "allow_push_main": True,
                                            "allow_merge_main": False})

    def test_quoted_strings(self):
        self.assertEqual(self.parse('orchestration_folder: "/a/#c"\n'), {"orchestration_folder": "/a/#c"})
        self.assertEqual(self.parse("orchestration_folder: '~/x' # c\n"), {"orchestration_folder": "~/x"})

    def test_empty_file(self):
        self.assertEqual(self.parse(""), {})
        self.assertEqual(self.parse("# only a comment\n"), {})

    def test_errors_name_the_file_and_the_line(self):
        cases = [
            ("allow_push_main: true\n  allow_merge_main: true\n", 2, "indented"),
            ("allow_push_main:\ttrue\n", 1, "tab"),
            ("- allow_push_main\n", 1, "list"),
            ("allow_push_main true\n", 1, "not a `key: value` line"),
            ("allow_push_main:true\n", 1, "space after the colon"),
            ("allow_push_main:\n", 1, "no value"),
            ("allow_push_main: true\nallow_push_main: false\n", 2, "set twice"),
            ("allow_push_mian: true\n", 1, "unknown key 'allow_push_mian'"),
            ("allow_push_main: yes\n", 1, "true or false"),
            ('allow_push_main: "true"\n', 1, "true or false"),
            ("orchestration_folder: Projects/orch\n", 1, "absolute path"),
            ("orchestration_folder: $HOME/orch\n", 1, "absolute path"),
            ("orchestration_folder: true\n", 1, "folder path"),
            ("orchestration_folder: ~\n", 1, "absolute path"),
            ('orchestration_folder: "/a\n', 1, "does not close"),
            ('orchestration_folder: "/a" b\n', 1, "after the closing quote"),
            ("# c\n---\nallow_tags: true\n---\n", 4, "not a `key: value` line"),
            ("orchestration_folder:\n  - /a\n", 1, "no value"),
        ]
        for text, line, part in cases:
            with self.subTest(text=text):
                with self.assertRaises(ba_config.ConfigError) as caught:
                    self.parse(text)
                self.assertTrue(str(caught.exception).startswith("f.yml:%d: " % line), str(caught.exception))
                self.assertIn(part, str(caught.exception))

    def test_unknown_key_lists_the_known_keys(self):
        with self.assertRaises(ba_config.ConfigError) as caught:
            self.parse("folder: /a\n")
        for key in self.keys:
            self.assertIn(key, str(caught.exception))

    def test_rule_switch_in_the_user_file(self):
        with self.assertRaises(ba_config.ConfigError) as caught:
            ba_config.parse("allow_push_main: true\n", "u.yml", ba_config.USER_KEYS)
        self.assertIn("belongs in the project file", str(caught.exception))

    def test_the_six_run_rule_switches(self):
        self.assertEqual(ba_config.RULE_SWITCHES, {
            "allow_push_main": "no push to the main branch",
            "allow_merge_main": "no merge into the main branch",
            "allow_force_push": "no force-push",
            "allow_tags": "no tags",
            "allow_releases": "no releases",
            "allow_new_labels": "no new labels",
        })

    def test_handoff_takes_true_or_false_in_both_files(self):
        self.assertNotIn("handoff", ba_config.RULE_SWITCHES)
        for keys in (ba_config.USER_KEYS, ba_config.PROJECT_KEYS):
            self.assertEqual(ba_config.parse("handoff: false\n", "f.yml", keys), {"handoff": False})
            self.assertEqual(ba_config.parse("handoff: true\n", "f.yml", keys), {"handoff": True})
            for bad in ("handoff: yes\n", 'handoff: "true"\n', "handoff: ~/x\n"):
                with self.assertRaises(ba_config.ConfigError) as caught:
                    ba_config.parse(bad, "f.yml", keys)
                self.assertIn("takes true or false with no quotes", str(caught.exception))


class FileTest(ConfigTestCase):
    def test_not_utf8(self):
        path = self.project_file("x")
        path.write_bytes(b"allow_tags: \xff\n")
        with self.assertRaises(ba_config.ConfigError) as caught:
            ba_config.load(self.repo)
        self.assertIn(str(path), str(caught.exception))
        self.assertIn("UTF-8", str(caught.exception))

    def test_unreadable_file(self):
        path = self.project_file("allow_tags: true\n")
        path.chmod(0)
        self.addCleanup(path.chmod, 0o644)
        if os.access(str(path), os.R_OK):
            self.skipTest("this user can read any file")
        with self.assertRaises(ba_config.ConfigError) as caught:
            ba_config.load(self.repo)
        self.assertIn("cannot read", str(caught.exception))

    def test_a_folder_in_place_of_the_file(self):
        (self.repo / ".ba-orchestration.yml").mkdir()
        with self.assertRaises(ba_config.ConfigError):
            ba_config.load(self.repo)


class PathTest(ConfigTestCase):
    def test_xdg_config_home(self):
        self.assertEqual(ba_config.user_path(), self.xdg / "ba-orchestration" / "config.yml")

    def test_without_xdg_config_home(self):
        for value in ("", "relative/path"):
            with self.subTest(value=value), mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": value}):
                self.assertEqual(ba_config.user_path(), self.home / ".config" / "ba-orchestration" / "config.yml")

    def test_project_file_from_a_subfolder_and_a_worktree(self):
        git("-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@example.com",
            "commit", "-q", "--allow-empty", "-m", "init")
        sub = self.repo / "src"
        sub.mkdir()
        worktree = self.base / "wt"
        git("-C", str(self.repo), "worktree", "add", "-q", str(worktree), "-b", "feat/a")
        want = self.repo / ".ba-orchestration.yml"
        for folder in (self.repo, sub, worktree):
            with self.subTest(folder=folder):
                self.assertEqual(ba_config.project_path(folder), want)

    def test_no_project_file_outside_a_main_checkout(self):
        plain = self.base / "plain"
        plain.mkdir()
        bare = self.base / "bare.git"
        git("init", "-q", "--bare", str(bare))
        for folder in (plain, bare):
            with self.subTest(folder=folder):
                self.assertIsNone(ba_config.project_path(folder))


class LoadTest(ConfigTestCase):
    def test_defaults_with_no_file(self):
        settings = ba_config.load(self.repo)
        self.assertEqual(settings["orchestration_folder"], ("~/Projects/orchestration", "default"))
        for key in ba_config.RULE_SWITCHES:
            self.assertEqual(settings[key], (False, "default"))
        self.assertEqual(settings["handoff"], (True, "default"))
        self.assertEqual(ba_config.resolve_folder(self.repo), self.home / "Projects" / "orchestration")

    def test_a_default_folder_with_a_space_is_refused(self):
        home = self.base / "my home"
        home.mkdir()
        with mock.patch.dict(os.environ, {"HOME": str(home)}):
            with self.assertRaises(ba_config.ConfigError) as caught:
                ba_config.resolve_folder(self.repo)
        self.assertIn("without quotes", str(caught.exception))

    def test_project_wins_over_user_and_user_over_default(self):
        self.user_file("orchestration_folder: ~/Desktop/orch\n")
        self.assertEqual(ba_config.resolve_folder(self.repo), self.home / "Desktop" / "orch")
        self.assertEqual(ba_config.resolve_folder(self.base), self.home / "Desktop" / "orch")
        self.project_file("orchestration_folder: /srv/orch\nallow_push_main: true\n")
        settings = ba_config.load(self.repo)
        self.assertEqual(settings["orchestration_folder"], ("/srv/orch", "project"))
        self.assertEqual(settings["allow_push_main"], (True, "project"))
        self.assertEqual(settings["allow_merge_main"], (False, "default"))

    def test_handoff_project_wins_over_user_and_user_over_default(self):
        self.user_file("handoff: false\n")
        self.assertEqual(ba_config.load(self.repo)["handoff"], (False, "user"))
        self.project_file("handoff: true\n")
        self.assertEqual(ba_config.load(self.repo)["handoff"], (True, "project"))
        self.user_file("handoff: true\n")
        self.project_file("handoff: false\n")
        self.assertEqual(ba_config.load(self.repo)["handoff"], (False, "project"))

    def test_a_tracked_project_file_is_refused(self):
        self.project_file("allow_push_main: true\n")
        git("-C", str(self.repo), "add", "-f", ".ba-orchestration.yml")
        with self.assertRaises(ba_config.ConfigError) as caught:
            ba_config.load(self.repo)
        self.assertIn("git tracks this file", str(caught.exception))

    def test_a_tracked_file_in_another_case_is_tracked(self):
        other = self.repo / ".BA-Orchestration.yml"
        other.write_text("allow_push_main: true\n", encoding="utf-8")
        git("-C", str(self.repo), "add", "-f", other.name)
        # The check matches without case on every file system.
        self.assertTrue(ba_config.is_tracked(self.repo / ".ba-orchestration.yml"))
        if not (self.repo / ".ba-orchestration.yml").exists():
            return  # this file system tells the two names apart, so the file is not read at all
        with self.assertRaises(ba_config.ConfigError) as caught:
            ba_config.load(self.repo)
        self.assertIn("git tracks this file", str(caught.exception))

    def test_is_tracked_fails_closed_when_git_fails(self):
        path = self.project_file("allow_tags: true\n")
        for effect in (OSError("no git"), subprocess.TimeoutExpired("git", 5),
                       subprocess.CompletedProcess([], 128, "", "fatal: kaputt")):
            with self.subTest(effect=effect):
                kwargs = {"side_effect": effect} if isinstance(effect, Exception) else {"return_value": effect}
                with mock.patch.object(ba_config.subprocess, "run", **kwargs):
                    self.assertTrue(ba_config.is_tracked(path))

    def test_is_tracked_does_not_read_git_messages(self):
        path = self.project_file("allow_tags: true\n")
        untracked = subprocess.CompletedProcess([], 0, "", "Pfadspezifikation stimmt nicht")
        with mock.patch.object(ba_config.subprocess, "run", return_value=untracked):
            self.assertFalse(ba_config.is_tracked(path))
        self.assertFalse(ba_config.is_tracked(path))  # the real git: the file is not tracked

    def test_no_project_root_when_git_fails(self):
        with mock.patch.object(ba_config.subprocess, "run", side_effect=OSError("no git")):
            self.assertIsNone(ba_config.project_root(self.repo))

    def test_a_symbolic_link_is_refused(self):
        target = self.base / "elsewhere.yml"
        target.write_text("allow_push_main: true\n", encoding="utf-8")
        (self.repo / ".ba-orchestration.yml").symlink_to(target)
        with self.assertRaises(ba_config.ConfigError) as caught:
            ba_config.load(self.repo)
        self.assertIn("symbolic link", str(caught.exception))


class CommandTest(ConfigTestCase):
    def test_folder(self):
        code, out, _err = self.main("folder", "--cwd", str(self.repo))
        self.assertEqual((code, out.strip()), (0, str(self.home / "Projects" / "orchestration")))

    def test_folder_with_a_bad_file(self):
        path = self.user_file("orchestration_folder: relative\n")
        code, out, err = self.main("folder", "--cwd", str(self.repo))
        self.assertEqual((code, out), (1, ""))
        self.assertIn("%s:1:" % path, err)

    def test_show(self):
        self.project_file("allow_push_main: true\n")
        code, out, _err = self.main("show", "--cwd", str(self.repo))
        self.assertEqual(code, 0)
        self.assertIn("allow_push_main: true (project)", out)
        self.assertIn("orchestration_folder: ~/Projects/orchestration (default)", out)
        self.assertIn("handoff: true (default)", out)
        self.assertIn("next start of a run", out)
        self.assertIn("(none)", out)  # no user file
        self.assertIn("next run", out)

    def test_write_user(self):
        code, out, _err = self.main("write-user", "--folder", "~/Desktop/orchestration")
        path = self.xdg / "ba-orchestration" / "config.yml"
        self.assertEqual(code, 0)
        self.assertIn(str(path), out)
        self.assertEqual(ba_config.resolve_folder(self.repo), self.home / "Desktop" / "orchestration")
        code, _out, err = self.main("write-user", "--folder", "/other")
        self.assertEqual(code, 1)
        self.assertIn("exists", err)
        self.assertEqual(ba_config.resolve_folder(self.repo), self.home / "Desktop" / "orchestration")

    def test_write_user_refuses_a_folder_with_a_space_or_a_quote(self):
        # Run commands use the folder without quotes, so a space or a quote would split or break them.
        for folder in ("/a b/orch", '/a"b', "/a'b", "~/$X/orch"):
            with self.subTest(folder=folder):
                code, _out, err = self.main("write-user", "--folder", folder)
                self.assertEqual(code, 1)
                self.assertIn("--folder", err)
        self.assertFalse(ba_config.user_path().exists())

    def test_write_user_refuses_a_relative_folder(self):
        code, _out, err = self.main("write-user", "--folder", "orch")
        self.assertEqual(code, 1)
        self.assertIn("ba_config: --folder: 'orch' must be an absolute path or start with ~/", err)
        self.assertFalse(ba_config.user_path().exists())

    def test_write_project(self):
        (self.repo / ".gitignore").write_text("node_modules", encoding="utf-8")
        code, out, _err = self.main("write-project", "--cwd", str(self.repo), "--allow", "allow_push_main")
        self.assertEqual(code, 0, out)
        self.assertIn("Wrote the project file", out)
        settings = ba_config.load(self.repo)
        self.assertEqual(settings["allow_push_main"], (True, "project"))
        self.assertEqual(settings["allow_merge_main"], (False, "project"))
        self.assertEqual(settings["orchestration_folder"][1], "default")  # commented out in the template
        self.assertEqual((self.repo / ".gitignore").read_text(encoding="utf-8"),
                         "node_modules\n/.ba-orchestration.yml\n")
        ignored = subprocess.run(["git", "-C", str(self.repo), "check-ignore", "-q", ".ba-orchestration.yml"])
        self.assertEqual(ignored.returncode, 0)

    def test_write_project_keeps_an_existing_file(self):
        self.project_file("allow_tags: true\n")
        code, out, _err = self.main("write-project", "--cwd", str(self.repo))
        self.assertEqual(code, 0)
        self.assertIn("left as it is", out)
        self.assertIn("Added /.ba-orchestration.yml", out)
        self.assertEqual((self.repo / ".ba-orchestration.yml").read_text(encoding="utf-8"), "allow_tags: true\n")
        code, out, _err = self.main("write-project", "--cwd", str(self.repo))
        self.assertIn("already lists it", out)
        self.assertEqual((self.repo / ".gitignore").read_text(encoding="utf-8").count("ba-orchestration"), 1)

    def test_write_project_adds_the_line_after_a_rule_that_includes_the_file_again(self):
        (self.repo / ".gitignore").write_text("/.ba-orchestration.yml\n!/.ba-orchestration.yml\n", encoding="utf-8")
        code, out, _err = self.main("write-project", "--cwd", str(self.repo))
        self.assertEqual(code, 0)
        self.assertIn("Added /.ba-orchestration.yml", out)
        ignored = subprocess.run(["git", "-C", str(self.repo), "check-ignore", "-q", ".ba-orchestration.yml"])
        self.assertEqual(ignored.returncode, 0)

    def test_write_project_refuses_a_gitignore_that_is_a_link(self):
        outside = self.base / "outside.txt"
        outside.write_text("keep\n", encoding="utf-8")
        (self.repo / ".gitignore").symlink_to(outside)
        code, _out, err = self.main("write-project", "--cwd", str(self.repo))
        self.assertEqual(code, 1)
        self.assertIn("symbolic link", err)
        self.assertEqual(outside.read_text(encoding="utf-8"), "keep\n")
        self.assertFalse((self.repo / ".ba-orchestration.yml").exists())

    def test_write_project_names_switches_it_did_not_apply(self):
        self.project_file("allow_tags: false\n")
        code, out, _err = self.main("write-project", "--cwd", str(self.repo), "--allow", "allow_push_main")
        self.assertEqual(code, 0)
        self.assertIn("Not applied: allow_push_main", out)

    def test_a_failed_write_is_a_message_not_a_traceback(self):
        with mock.patch.object(ba_config, "_write_new", side_effect=PermissionError(13, "Permission denied", "/x")):
            code, _out, err = self.main("write-user", "--folder", "~/orch")
        self.assertEqual(code, 1)
        self.assertIn("ba_config: cannot write /x: Permission denied", err)

    def test_write_project_refuses_an_unknown_switch(self):
        code, _out, err = self.main("write-project", "--cwd", str(self.repo), "--allow", "allow_everything")
        self.assertEqual(code, 1)
        self.assertIn("unknown run rule switch", err)
        self.assertFalse((self.repo / ".ba-orchestration.yml").exists())

    def test_write_project_outside_a_main_checkout(self):
        plain = self.base / "plain"
        plain.mkdir()
        code, _out, err = self.main("write-project", "--cwd", str(plain))
        self.assertEqual(code, 1)
        self.assertIn("not inside a git repository with a main checkout", err)

    def test_templates_parse(self):
        user = (ba_config.SETUP_REFERENCES / "config.user.yml").read_text(encoding="utf-8")
        ba_config.parse(user.replace("<orchestration folder>", "~/x"), "user", ba_config.USER_KEYS)
        project = ba_config.parse((ba_config.SETUP_REFERENCES / "config.project.yml").read_text(encoding="utf-8"),
                                  "project", ba_config.PROJECT_KEYS)
        self.assertEqual(project, {key: False for key in ba_config.RULE_SWITCHES})
        for name, keys in (("config.user.yml", ba_config.USER_KEYS), ("config.project.yml", ba_config.PROJECT_KEYS)):
            text = (ba_config.SETUP_REFERENCES / name).read_text(encoding="utf-8")
            self.assertIn("\n# handoff: false\n", text, name)
            live = text.replace("<orchestration folder>", "~/x").replace("\n# handoff: false\n", "\nhandoff: false\n")
            self.assertIs(ba_config.parse(live, name, keys)["handoff"], False)

    def test_init_folder(self):
        self.user_file("orchestration_folder: %s\n" % (self.base / "orch"))
        code, out, _err = self.main("init-folder", "--cwd", str(self.repo))
        self.assertEqual(code, 0)
        self.assertIn("README.md, QUEUE.md", out)
        queue = self.base / "orch" / "QUEUE.md"
        self.assertIn("Orchestration queue", queue.read_text(encoding="utf-8"))
        queue.write_text("mine", encoding="utf-8")
        code, out, _err = self.main("init-folder", "--cwd", str(self.repo))
        self.assertIn("nothing", out)
        self.assertEqual(queue.read_text(encoding="utf-8"), "mine")

    def test_one_script_holds_the_default_folder(self):
        plugin = SCRIPTS.parent
        files = list((plugin / "scripts").glob("*.py")) \
            + list((plugin / "skills").glob("*/references/templates/*.md")) \
            + [plugin / "skills" / "ba-orchestration-prepare" / "references" / "orchestration-README.md"]
        # Every line that names the folder must say it is the default.
        lines = ["%s: %s" % (path.name, line.strip()) for path in files
                 for line in path.read_text(encoding="utf-8").splitlines()
                 if "Projects/orchestration" in line and "default" not in line.lower()]
        self.assertEqual(lines, [])

    def test_skills_resolve_the_folder_with_the_script(self):
        for skill in ("ba-orchestration-prepare", "ba-orchestration-run", "ba-orchestration-status",
                      "ba-orchestration-setup"):
            with self.subTest(skill=skill):
                text = (SCRIPTS.parent / "skills" / skill / "SKILL.md").read_text(encoding="utf-8")
                self.assertIn('"${CLAUDE_PLUGIN_ROOT}/scripts/ba_config.py"', text)

    def test_script_runs(self):
        env = dict(os.environ)
        result = subprocess.run([sys.executable, str(SCRIPTS / "ba_config.py"), "folder", "--cwd", str(self.repo)],
                                capture_output=True, text=True, env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), str(self.home / "Projects" / "orchestration"))


if __name__ == "__main__":
    unittest.main()
