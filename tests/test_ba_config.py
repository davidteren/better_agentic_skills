"""Check the config script (plugins/ba-orchestration/scripts/ba_config.py)."""

import contextlib
import io
import os
import re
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
from test_agent_files import MODELS  # noqa: E402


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

    def test_model_keys_take_an_alias_in_both_files(self):
        for keys in (ba_config.USER_KEYS, ba_config.PROJECT_KEYS):
            for key in ba_config.MODEL_KEYS:
                for alias in ba_config.MODEL_ALIASES:
                    with self.subTest(key=key, alias=alias):
                        self.assertEqual(ba_config.parse("%s: %s\n" % (key, alias), "f", keys), {key: alias})
        self.assertEqual(self.parse('model_planner: "opus"\n'), {"model_planner": "opus"})

    def test_model_key_refuses_other_values(self):
        for value in ("Opus", '"Opus 5.5"', "inherit", "true", "gpt", "claude-opus-5-5"):
            with self.subTest(value=value), self.assertRaises(ba_config.ConfigError) as caught:
                self.parse("model_planner: %s\n" % value)
            self.assertIn("'model_planner' takes one of fable, opus, sonnet, haiku", str(caught.exception))
        with self.assertRaises(ba_config.ConfigError):
            self.parse("model_planner:\n")

    def test_model_aliases_match_the_agent_files(self):
        self.assertEqual(set(ba_config.MODEL_ALIASES), MODELS)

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

    def test_owner_name_keeps_spaces_and_an_apostrophe(self):
        for keys in (ba_config.USER_KEYS, ba_config.PROJECT_KEYS):
            for text in ("owner_name: Mary-Ann O'Neil\n", 'owner_name: "Mary-Ann O\'Neil"\n'):
                self.assertEqual(ba_config.parse(text, "f.yml", keys), {"owner_name": "Mary-Ann O'Neil"})

    def test_owner_name_accepts_names_of_other_scripts(self):
        for value in ("O\u2019Neil", "\u0928\u0940\u0932", "J\u00fcrgen Jr.", "\u738b\u82b3", "x" * 40):
            self.assertEqual(self.parse("owner_name: %s\n" % value), {"owner_name": value})
        self.assertEqual(self.parse('owner_name: "true"\n'), {"owner_name": "true"})

    def test_owner_name_refuses_bad_values(self):
        length = "'owner_name' must have 1 to 40 characters."
        cases = [("", length), ('""', length), ('"  "', length), ("x" * 41, length),
                 ("a|b", "'owner_name' cannot hold '|'. Use 1 to 40 characters"),
                 ("<x>", "cannot hold '<'"), ("a_b", "cannot hold '_'"), ("a`b", "cannot hold '`'"),
                 ("Sam (x)", "cannot hold '('"),
                 ("Sam\u00a0Lee", "cannot hold the character U+00A0. Use 1 to 40 characters"),
                 ("-Sam", "must start with a letter or a digit, not '-'"),
                 ("true", "'owner_name' takes a name, not true"), ("false", "'owner_name' takes a name, not false")]
        for value, part in cases:
            with self.subTest(value=value):
                with self.assertRaises(ba_config.ConfigError) as caught:
                    self.parse("owner_name: %s\n" % value)
                self.assertTrue(str(caught.exception).startswith("f.yml:1: "), str(caught.exception))
                self.assertIn(part, str(caught.exception))

    def test_review_lenses(self):
        cases = [("review_lenses: gr-verify\n", ("gr-verify",)),
                 ("review_lenses:  ce-code-review ,gr-verify,  cubic-loop  # a comment\n",
                  ("ce-code-review", "gr-verify", "cubic-loop")),
                 ('review_lenses: "gr-verify, cubic-loop"\n', ("gr-verify", "cubic-loop"))]
        for text, want in cases:
            with self.subTest(text=text):
                self.assertEqual(self.parse(text), {"review_lenses": want})

    def test_stage_keys(self):
        for key in ba_config.STAGE_KEYS:
            self.assertEqual(self.parse("%s: gr-spec\n" % key), {key: "gr-spec"})
            self.assertEqual(self.parse("%s: 'gr-spec'\n" % key), {key: "gr-spec"})

    def test_run_key_errors(self):
        not_a_name = "is not a skill name. Write the bare name in lower case"
        cases = [
            ("review_lenses: [gr-verify]\n", "no brackets"),
            ("review_lenses: ce-code-review gr-verify\n", "takes names with commas between them"),
            ("review_lenses: a,, b\n", "empty name"),
            ("review_lenses: a, b,\n", "empty name"),
            ("review_lenses: a, b, a\n", "names 'a' twice"),
            ("review_lenses: Gr-Verify\n", not_a_name),
            ("review_lenses: a, /gr-verify\n", not_a_name),
            ("review_lenses: green:gr-verify\n", not_a_name),
            ("review_lenses: false\n", "takes skill names, not true or false"),
            ('review_lenses: "true"\n', "takes skill names, not true or false"),
            ("review_lenses:\n  - gr-verify\n", "for example: review_lenses: ce-code-review, gr-verify"),
            ("review_lenses:\n- gr-verify\n", "for example: review_lenses: ce-code-review, gr-verify"),
            ("stage_plan: false\n", "takes skill names, not true or false"),
            ("stage_plan: gr-spec gr-plan\n", not_a_name),
            ("stage_plan: gr-spec, gr-plan\n", not_a_name),
            ("stage_plan: built-in\n", "'built-in' is the word for no stage skill"),
            ("stage_plan:\n", "the key 'stage_plan' has no value"),
        ]
        for text, part in cases:
            with self.subTest(text=text):
                with self.assertRaises(ba_config.ConfigError) as caught:
                    self.parse(text)
                self.assertTrue(str(caught.exception).startswith("f.yml:1: "), str(caught.exception))
                self.assertIn(part, str(caught.exception))

    def test_a_run_key_in_the_user_file(self):
        for key in sorted(ba_config.RUN_KEYS):
            with self.assertRaises(ba_config.ConfigError) as caught:
                ba_config.parse("%s: gr-verify\n" % key, "u.yml", ba_config.USER_KEYS)
            self.assertIn("the key '%s' belongs in the project file (.ba-orchestration.yml), not in this file" % key,
                          str(caught.exception))

    def test_plan_dir_takes_a_folder_inside_the_repository(self):
        for value, want in (("docs/plans", "docs/plans"), ('"docs/plans"', "docs/plans"),
                            ("docs/plans/", "docs/plans"), ("plans", "plans")):
            with self.subTest(value=value):
                self.assertEqual(self.parse("plan_dir: %s\n" % value), {"plan_dir": want})

    def test_plan_dir_refuses_a_path_outside_the_repository(self):
        for value in ("/abs/plans", "~/plans", "../plans", "docs/../plans", "./plans", "docs//plans", ".",
                      ".git/plans", ".GIT", "-plans", "none", "None", "none/", '"docs/my plans"', "true", "/", "",
                      ":/plans", ":plans", "docs/*", "docs/pl?ns", "docs/[ab]",
                      "docs/a&b", "docs/a;b", "docs/plans(old)", "docs/{a,b}", "docs/a|b", "docs/a>b", "docs/a!",
                      "docs/$plans", "docs/`plans`", "docs/a\\b", "#plans", '"#plans"',
                      "docs/.git", "a/.GIT/b"):
            with self.subTest(value=value), self.assertRaises(ba_config.ConfigError) as caught:
                self.parse("plan_dir: %s\n" % value)
            self.assertIn("plan_dir", str(caught.exception))

    def test_plan_dir_in_the_user_file(self):
        with self.assertRaises(ba_config.ConfigError) as caught:
            ba_config.parse("plan_dir: docs/plans", "f", ba_config.USER_KEYS)
        self.assertIn("the key 'plan_dir' belongs in the project file", str(caught.exception))


class OrderTest(unittest.TestCase):
    def test_the_builder_lens_is_last(self):
        self.assertEqual(ba_config.gate_order(("cubic-loop", "gr-verify")), ("gr-verify", "cubic-loop"))
        self.assertEqual(ba_config.gate_order(("b", "a")), ("b", "a"))

    def test_judging_lenses(self):
        self.assertEqual(ba_config.judging_lenses(ba_config.DEFAULT_REVIEW_LENSES), ("ce-code-review", "fit-review"))
        self.assertEqual(ba_config.judging_lenses(("cubic-loop",)), ())

    def test_required_tools(self):
        self.assertEqual(ba_config.required_tools(("gr-verify",)), ("gr-verify",))
        self.assertEqual(ba_config.required_tools(("fit-review", "cubic-loop")),
                         ("fit-review", "cubic-loop", "fit-plan-assist", "fit-validate-plan"))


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
        self.assertEqual(settings["plan_dir"], ("", "default"))
        self.assertEqual(settings["review_lenses"], (("ce-code-review", "fit-review", "cubic-loop"), "default"))
        for key in ba_config.STAGE_KEYS:
            self.assertEqual(settings[key], (None, "default"))
        self.assertEqual(ba_config.resolve_folder(self.repo), self.home / "Projects" / "orchestration")

    def test_the_project_file_sets_the_lenses_and_a_stage(self):
        self.project_file("review_lenses: gr-verify\nstage_plan: gr-spec\n")
        settings = ba_config.load(self.repo)
        self.assertEqual(settings["review_lenses"], (("gr-verify",), "project"))
        self.assertEqual(settings["stage_plan"], ("gr-spec", "project"))
        self.assertEqual(settings["stage_build"], (None, "default"))
        self.assertEqual(ba_config.settings_of_project(self.repo),
                         {"review_lenses": ("gr-verify",), "routine_lenses": ("gr-verify",), "routine_verify": False,
                          "stage_plan": "gr-spec", "stage_build": None, "stage_verify": None, "stage_open_pr": None})

    def routine(self, text=None):
        if text is not None:
            self.project_file(text)
        settings = ba_config.settings_of_project(self.repo)
        return settings["routine_lenses"], settings["routine_verify"]

    def test_a_routine_group_runs_one_judging_review_by_default(self):
        self.assertEqual(self.routine(), (("ce-code-review",), False))
        self.assertEqual(len(ba_config.judging_lenses(self.routine()[0])), 1)

    def test_a_project_can_ask_for_more_on_a_routine_group(self):
        self.assertEqual(self.routine("routine_lenses: cubic-loop, fit-review, ce-code-review\nroutine_verify: true\n"),
                         (("ce-code-review", "fit-review", "cubic-loop"), True))
        self.assertEqual(self.routine("routine_lenses: fit-review\n"), (("fit-review",), False))

    def test_a_list_of_the_project_holds_for_a_routine_group_too(self):
        self.assertEqual(self.routine("review_lenses: gr-verify, cubic-loop\n"), (("gr-verify", "cubic-loop"), False))
        self.assertEqual(self.routine("review_lenses: gr-verify, cubic-loop\nroutine_lenses: gr-verify\n"),
                         (("gr-verify",), False))

    def test_a_routine_lens_that_is_no_review_lens_is_refused(self):
        self.project_file("review_lenses: gr-verify\nroutine_lenses: ce-code-review\n")
        with self.assertRaises(ba_config.ConfigError) as caught:
            ba_config.settings_of_project(self.repo)
        self.assertIn("'routine_lenses' names 'ce-code-review', and that is not one of the review lenses (gr-verify)",
                      str(caught.exception))
        for command in ("show", "run-settings"):
            self.assertEqual(self.main(command, "--cwd", str(self.repo))[0], 1, command)

    def test_a_routine_group_needs_a_judging_lens_when_the_run_has_one(self):
        self.project_file("routine_lenses: cubic-loop\n")
        with self.assertRaises(ba_config.ConfigError) as caught:
            ba_config.settings_of_project(self.repo)
        self.assertIn("'routine_lenses' needs a judging lens: add one of ce-code-review, fit-review", str(caught.exception))
        self.assertEqual(self.routine("review_lenses: cubic-loop\nroutine_lenses: cubic-loop\n"), (("cubic-loop",), False))

    def test_show_names_the_file_that_a_routine_list_comes_from(self):
        self.assertIn("routine_lenses: ce-code-review (default).", self.main("show", "--cwd", str(self.repo))[1])
        self.project_file("review_lenses: gr-verify, cubic-loop\n")
        self.assertIn("routine_lenses: gr-verify, cubic-loop (project).", self.main("show", "--cwd", str(self.repo))[1])

    def test_the_routine_keys_belong_in_the_project_file(self):
        for line in ("routine_lenses: ce-code-review\n", "routine_verify: true\n"):
            self.user_file(line)
            with self.subTest(line=line), self.assertRaises(ba_config.ConfigError) as caught:
                ba_config.load(self.repo)
            self.assertIn("belongs in the project file", str(caught.exception))
        self.user_file("handoff: true\n")
        self.project_file("routine_verify: sometimes\n")
        with self.assertRaises(ba_config.ConfigError):
            ba_config.load(self.repo)

    def test_the_model_keys_come_from_both_files(self):
        for key in ba_config.MODEL_KEYS:
            want = "opus" if key == "model_gate" else None
            self.assertEqual(ba_config.load(self.repo)[key], (want, "default"))
        self.user_file("model_planner: sonnet\n")
        self.assertEqual(ba_config.load(self.repo)["model_planner"], ("sonnet", "user"))
        self.project_file("model_planner: opus\n")
        settings = ba_config.load(self.repo)
        self.assertEqual(settings["model_planner"], ("opus", "project"))
        self.assertEqual(settings["model_builder"], (None, "default"))

    def test_the_gate_model_has_a_default_and_both_files_can_set_it(self):
        self.assertEqual(ba_config.load(self.repo)["model_gate"], ("opus", "default"))
        self.user_file("model_gate: fable\n")  # the strongest model stays a choice
        self.assertEqual(ba_config.load(self.repo)["model_gate"], ("fable", "user"))
        self.project_file("model_gate: sonnet\n")
        self.assertEqual(ba_config.load(self.repo)["model_gate"], ("sonnet", "project"))

    def test_the_project_file_sets_the_plan_folder(self):
        self.project_file("plan_dir: docs/plans\n")
        self.assertEqual(ba_config.load(self.repo)["plan_dir"], ("docs/plans", "project"))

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

    def test_owner_name_defaults_to_the_owner(self):
        self.assertEqual(ba_config.load(self.repo)["owner_name"], ("the owner", "default"))

    def test_owner_name_from_the_user_file(self):
        self.user_file("owner_name: Sam\n")
        self.assertEqual(ba_config.load(self.repo)["owner_name"], ("Sam", "user"))

    def test_owner_name_project_file_wins(self):
        self.user_file("owner_name: Sam\n")
        self.project_file("owner_name: Kim\n")
        self.assertEqual(ba_config.load(self.repo)["owner_name"], ("Kim", "project"))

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
        for key in ba_config.MODEL_KEYS:
            shown = "opus" if key == "model_gate" else "not set"
            self.assertIn("\n%s: %s (default).\n" % (key, shown), out)
        use = ("When set, the builder commits a copy of each group's plan to this folder of the repository. "
               "A change applies to the next run you prepare.\n")
        self.assertIn("\nplan_dir: not set (default). " + use, out)
        self.project_file("plan_dir: docs/plans\n")
        _code, out, _err = self.main("show", "--cwd", str(self.repo))
        self.assertIn("\nplan_dir: docs/plans (project). " + use, out)

    def test_show_prints_the_owner_name(self):
        _code, out, _err = self.main("show", "--cwd", str(self.repo))
        line = next(line for line in out.splitlines() if line.startswith("owner_name:"))
        self.assertTrue(line.startswith("owner_name: the owner (default). The prepare skill writes this name"), line)
        self.assertIn("add the line owner_name:", line)
        self.assertEqual(line.count(" ("), 1)
        self.project_file("owner_name: Sam\n")
        _code, out, _err = self.main("show", "--cwd", str(self.repo))
        line = next(line for line in out.splitlines() if line.startswith("owner_name:"))
        self.assertTrue(line.startswith("owner_name: Sam (project). The prepare skill writes this name"), line)
        self.assertNotIn("add the line owner_name:", line)
        self.assertEqual(line.count(" ("), 1)

    def test_show_the_models(self):
        self.user_file("model_verifier: haiku\n")
        self.project_file("model_planner: opus\n")
        _code, out, _err = self.main("show", "--cwd", str(self.repo))
        self.assertIn("\nmodel_planner: opus (project).\n", out)
        self.assertIn("\nmodel_verifier: haiku (user).\n", out)
        switches = list(ba_config.RULE_SWITCHES)
        self.assertLess(out.index("\nstage_open_pr:"), out.index("\nmodel_planner:"))
        self.assertLess(out.index("\nmodel_orchestrator:"), out.index("\n%s:" % switches[0]))
        self.assertLess(out.index("\n%s:" % switches[-1]), out.index("\nThe prepare skill writes the model_ keys"))

    def test_show_the_default_lenses_and_stages(self):
        _code, out, _err = self.main("show", "--cwd", str(self.repo))
        self.assertIn("\nreview_lenses: ce-code-review, fit-review, cubic-loop (default). The prepare skill writes it "
                      "into run-config.yml of the next run you prepare. cubic-loop is the builder's lens. "
                      "Each other lens is a judging lens: the orchestrator runs it, and it only reports.\n", out)
        for key in ba_config.STAGE_KEYS:
            self.assertIn("\n%s: built-in (default).\n" % key, out)
        self.assertNotIn("Expectation Fit", out)
        self.assertNotIn("calls this skill", out)
        self.assertLess(out.index("\nhandoff:"), out.index("\nreview_lenses:"))
        self.assertLess(out.index("\nstage_open_pr:"), out.index("\nallow_push_main:"))

    def test_show_a_project_with_its_own_lens_and_stage(self):
        self.project_file("review_lenses: gr-verify\nstage_open_pr: gr-docs\n")
        _code, out, _err = self.main("show", "--cwd", str(self.repo))
        self.assertIn("review_lenses: gr-verify (project).", out)
        self.assertIn("a planner makes no Expectation Fit call", out)
        self.assertIn("Each lens is a judging lens", out)
        self.assertNotIn("cubic-loop", out)
        self.assertIn("stage_open_pr: gr-docs (project). The orchestrator calls this skill to open the pull request.",
                      out)
        self.assertIn("\nstage_build: built-in (default).\n", out)

    def test_show_with_the_builder_lens_alone_names_no_judging_lens(self):
        self.project_file("review_lenses: cubic-loop\n")
        _code, out, _err = self.main("show", "--cwd", str(self.repo))
        self.assertIn("cubic-loop is the builder's lens.", out)
        self.assertNotIn("judging lens", out)

    def run_folder(self):
        run = self.base / "run"
        run.mkdir()
        (run / "WORKLIST.md").write_text("", encoding="utf-8")
        return run

    def test_write_run(self):
        run = self.run_folder()
        path = run / "run-config.yml"
        stages = ["stage_plan: gr-spec", "stage_build: gr-build", "stage_verify: gr-check", "stage_open_pr: gr-docs"]
        self.project_file("\n".join(["review_lenses: gr-verify, cubic-loop"] + stages) + "\n")
        code, out, _err = self.main("write-run", "--cwd", str(self.repo), "--run", str(run))
        self.assertEqual((code, out), (0, "written: %s\n" % path))
        lines = [line for line in path.read_text(encoding="utf-8").splitlines() if not line.startswith("#")]
        self.assertEqual(lines, ["review_lenses: gr-verify, cubic-loop", "routine_lenses: gr-verify, cubic-loop",
                                 "routine_verify: false"] + stages)
        self.assertEqual(ba_config.settings_of_run(run), ba_config.settings_of_project(self.repo))
        code, out, _err = self.main("write-run", "--cwd", str(self.repo), "--run", str(run))
        self.assertEqual((code, out), (0, "kept: %s exists\n" % path))

    def test_a_build_skill_cannot_be_a_review_lens(self):
        run = self.run_folder()
        for text, line, name in (
                ("stage_build: gr-check\nreview_lenses: gr-verify, gr-check\nroutine_lenses: gr-verify\n", 1, "gr-check"),
                ("review_lenses: cubic-loop\nstage_build: cubic-loop\n", 2, "cubic-loop"),
                ("stage_build: fit-review\n", 1, "fit-review")):
            path = self.project_file(text)
            for args in (("show",), ("run-settings",), ("write-run", "--run", str(run))):
                with self.subTest(text=text, command=args[0]):
                    code, out, err = self.main(*args, "--cwd", str(self.repo))
                    self.assertEqual((code, out), (1, ""))
                    self.assertIn("%s:%d: 'stage_build' names '%s', one of the review lenses" % (path, line, name), err)
            self.assertFalse((run / "run-config.yml").exists())

    def test_a_kept_run_config_cannot_use_the_build_skill_as_a_lens(self):
        run = self.run_folder()
        path = run / "run-config.yml"
        text = "review_lenses: gr-verify\nstage_build: gr-verify\n"
        path.write_text(text, encoding="utf-8")
        for command in (("write-run", "--cwd", str(self.repo)), ("run-settings",)):
            with self.subTest(command=command[0]):
                code, out, err = self.main(*command, "--run", str(run))
                self.assertEqual((code, out), (1, ""))
                self.assertIn("%s:2: 'stage_build' names 'gr-verify'" % path, err)
        self.assertEqual(path.read_text(encoding="utf-8"), text)

    def test_a_run_with_only_the_builder_lens(self):
        run = self.run_folder()
        self.project_file("review_lenses: cubic-loop\n")
        code, _out, err = self.main("write-run", "--cwd", str(self.repo), "--run", str(run))
        self.assertEqual(code, 0, err)
        code, out, err = self.main("run-settings", "--run", str(run))
        self.assertEqual(code, 0, err)
        self.assertIn("lens: cubic-loop (builder)", out)
        self.assertNotIn("(judging)", out)

    def test_write_run_says_which_project_settings_a_kept_file_does_not_hold(self):
        run = self.run_folder()
        path = run / "run-config.yml"
        text = "review_lenses: gr-verify, cubic-loop\nstage_plan: gr-spec\nstage_verify: gr-check\n"
        path.write_text(text, encoding="utf-8")
        self.project_file("review_lenses: other, cubic-loop\nstage_build: gr-build\nstage_verify: gr-check\n")
        code, out, _err = self.main("write-run", "--cwd", str(self.repo), "--run", str(run))
        self.assertEqual((code, out), (0, (
            "kept: %s exists\n"
            "Not applied: the project file now gives review_lenses: other, cubic-loop and stage_plan: built-in and "
            "stage_build: gr-build. This run keeps %s. To use the new values, edit that file, or remove it and run "
            "write-run again.\n") % (path, path)))
        self.assertEqual(path.read_text(encoding="utf-8"), text)

    def test_a_run_config_with_no_lenses_line_is_not_valid(self):
        run = self.run_folder()
        path = run / "run-config.yml"
        for text in ("", "# only a comment\n", "stage_plan: gr-spec\n"):
            path.write_text(text, encoding="utf-8")
            for command in (("write-run", "--cwd", str(self.repo)), ("run-settings",)):
                with self.subTest(text=text, command=command[0]):
                    code, out, err = self.main(*command, "--run", str(run))
                    self.assertEqual((code, out), (1, ""))
                    self.assertIn("%s: the file has no review_lenses line" % path, err)
            self.assertEqual(path.read_text(encoding="utf-8"), text)

    def test_a_cut_short_run_config_does_not_suggest_the_build_skill_as_a_lens(self):
        run = self.run_folder()
        path = run / "run-config.yml"
        text = "stage_build: cubic-loop\n"
        path.write_text(text, encoding="utf-8")
        code, out, err = self.main("run-settings", "--run", str(run))
        self.assertEqual((code, out), (1, ""))
        self.assertIn("Restore the run-config.yml", err)
        self.assertNotIn("review_lenses:", err)
        self.assertEqual(path.read_text(encoding="utf-8"), text)

    def test_a_run_config_that_is_a_broken_link_is_not_valid(self):
        run = self.run_folder()
        (run / "run-config.yml").symlink_to(run / "gone.yml")
        with self.assertRaises(ba_config.ConfigError):
            ba_config.settings_of_run(run)

    def test_write_run_writes_the_default_list(self):
        run = self.run_folder()
        self.main("write-run", "--cwd", str(self.repo), "--run", str(run))
        text = (run / "run-config.yml").read_text(encoding="utf-8")
        self.assertTrue(text.endswith("\nreview_lenses: ce-code-review, fit-review, cubic-loop\n"
                                      "routine_lenses: ce-code-review\nroutine_verify: false\n"), text)

    def test_an_older_run_config_runs_every_lens_for_each_group(self):
        run = self.run_folder()
        (run / "run-config.yml").write_text("review_lenses: ce-code-review, fit-review, cubic-loop\n", encoding="utf-8")
        self.assertEqual(ba_config.settings_of_run(run)["routine_lenses"], ba_config.DEFAULT_REVIEW_LENSES)
        _code, out, _err = self.main("write-run", "--cwd", str(self.repo), "--run", str(run))
        self.assertIn("the project file now gives routine_lenses: ce-code-review. This run keeps", out)

    def test_the_run_commands_refuse_a_folder_that_is_not_a_run_folder(self):
        plain = self.base / "plain"
        plain.mkdir()
        for command in (("write-run", "--cwd", str(self.repo)), ("run-settings",)):
            for folder in (plain, self.base / "missing"):
                with self.subTest(command=command[0], folder=folder.name):
                    code, out, err = self.main(*command, "--run", str(folder))
                    self.assertEqual((code, out), (1, ""))
                    self.assertIn("not a run folder: %s (no WORKLIST.md)" % folder, err)
        self.assertEqual(list(plain.iterdir()), [])
        self.assertFalse((self.base / "missing").exists())

    def test_run_settings_of_a_run_with_no_file(self):
        run = self.run_folder()
        code, out, _err = self.main("run-settings", "--run", str(run))
        self.assertEqual((code, out), (0, "source: default (no run-config.yml in %s)\n"
                                          "lens: ce-code-review (judging)\n"
                                          "lens: fit-review (judging)\n"
                                          "lens: cubic-loop (builder)\n"
                                          "plan check: fit-plan-assist and fit-validate-plan\n"
                                          "stage_plan: built-in\nstage_build: built-in\n"
                                          "stage_verify: built-in\nstage_open_pr: built-in\n"
                                          "routine lens: ce-code-review\nroutine lens: fit-review\n"
                                          "routine lens: cubic-loop\nroutine verify: false\n" % run))

    def test_an_older_run_without_run_config_keeps_the_defaults(self):
        run = self.run_folder()
        self.project_file("review_lenses: gr-verify\n")
        (run / "RULES.md").write_text("## Notes\nSee ## Stage skills and review lenses in the new rules.\n",
                                      encoding="utf-8")
        settings = ba_config.settings_of_run(run)
        self.assertEqual(settings["review_lenses"], ba_config.DEFAULT_REVIEW_LENSES)
        self.assertIsNone(settings["stage_build"])

    def test_a_missing_run_config_with_the_stage_section_or_unreadable_rules(self):
        run = self.run_folder()
        for rules, reason in ((b"\xef\xbb\xbf## Stage skills and review lenses  \r\n", "Restore"),
                              (b"\xff", "RULES.md cannot be read")):
            with self.subTest(rules=rules):
                (run / "RULES.md").write_bytes(rules)
                code, out, err = self.main("run-settings", "--run", str(run))
                self.assertEqual((code, out), (1, ""))
                self.assertIn("%s: the file is missing" % (run / "run-config.yml"), err)
                self.assertIn(reason, err)

    def test_missing_settings_with_indented_headings_and_code(self):
        run = self.run_folder()
        rules = run / "RULES.md"
        for heading in (" ## Stage skills and review lenses", "  ## Stage skills and review lenses",
                        "   ## Stage skills and review lenses", "##\tStage skills and review lenses ##"):
            with self.subTest(heading=heading):
                rules.write_text(heading + "\n", encoding="utf-8")
                with self.assertRaisesRegex(ba_config.ConfigError, "Restore the run-config.yml"):
                    ba_config.settings_of_run(run)
        rules.write_text("    ## Stage skills and review lenses\n", encoding="utf-8")
        self.assertEqual(ba_config.settings_of_run(run)["review_lenses"], ba_config.DEFAULT_REVIEW_LENSES)

    def test_run_settings_print_the_routine_lens_of_a_new_run(self):
        run = self.run_folder()
        self.main("write-run", "--cwd", str(self.repo), "--run", str(run))
        _code, out, _err = self.main("run-settings", "--run", str(run))
        self.assertTrue(out.endswith("\nroutine lens: ce-code-review\nroutine verify: false\n"), out)
        self.assertIn("\nlens: fit-review (judging)\n", out)  # a full group still runs it

    def test_run_settings_of_a_run_with_its_own_lens(self):
        run = self.run_folder()
        path = run / "run-config.yml"
        path.write_text("review_lenses: gr-verify\nstage_verify: gr-verify\n", encoding="utf-8")
        code, out, _err = self.main("run-settings", "--run", str(run))
        self.assertEqual(code, 0)
        self.assertIn("source: %s\nlens: gr-verify (judging)\n"
                      "plan check: second opinion (fit-review is not a lens)\n" % path, out)
        self.assertIn("stage_verify: gr-verify\n", out)

    def test_run_settings_of_a_project(self):
        _code, out, _err = self.main("run-settings", "--cwd", str(self.repo))
        self.assertTrue(out.startswith("source: default\n"), out)
        path = self.project_file("allow_tags: false\n")
        _code, out, _err = self.main("run-settings", "--cwd", str(self.repo))
        self.assertTrue(out.startswith("source: default\n"), out)
        path.write_text("review_lenses: cubic-loop, gr-verify\n", encoding="utf-8")
        _code, out, _err = self.main("run-settings", "--cwd", str(self.repo))
        self.assertTrue(out.startswith("source: %s\nlens: gr-verify (judging)\nlens: cubic-loop (builder)\n" % path),
                        out)

    def test_run_settings_takes_exactly_one_flag(self):
        run = self.run_folder()
        for flags in ((), ("--run", str(run), "--cwd", str(self.repo))):
            with self.subTest(flags=flags), self.assertRaises(SystemExit) as caught:
                self.main("run-settings", *flags)
            self.assertEqual(caught.exception.code, 2)

    def test_run_settings_with_a_bad_file(self):
        run = self.run_folder()
        path = run / "run-config.yml"
        path.write_text("review_lenses: [a]\n", encoding="utf-8")
        code, out, err = self.main("run-settings", "--run", str(run))
        self.assertEqual((code, out), (1, ""))
        self.assertIn("%s:1:" % path, err)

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
            for key in ba_config.MODEL_KEYS:
                live, count = re.subn(r"(?m)^# (?=%s: )" % key, "", text.replace("<orchestration folder>", "~/x"))
                self.assertEqual(count, 1, (name, key))
                self.assertIn(ba_config.parse(live, name, keys)[key], ba_config.MODEL_ALIASES)
        self.assertNotIn("plan_dir", user)
        text = (ba_config.SETUP_REFERENCES / "config.project.yml").read_text(encoding="utf-8")
        live = text.replace("\n# plan_dir: docs/plans\n", "\nplan_dir: docs/plans\n")
        self.assertNotEqual(live, text)
        self.assertEqual(ba_config.parse(live, "project", ba_config.PROJECT_KEYS)["plan_dir"], "docs/plans")
        # Each commented-out run key of the template is a valid line when the "#" goes away.
        text = (ba_config.SETUP_REFERENCES / "config.project.yml").read_text(encoding="utf-8")
        for key in (ba_config.LENSES_KEY,) + ba_config.STAGE_KEYS:
            self.assertIn("\n# %s: " % key, text)
            text = text.replace("\n# %s: " % key, "\n%s: " % key)
        live = ba_config.parse(text.replace("<skill>", "gr-x"), "project", ba_config.PROJECT_KEYS)
        self.assertEqual(live["review_lenses"], ba_config.DEFAULT_REVIEW_LENSES)
        self.assertEqual([live[key] for key in ba_config.STAGE_KEYS], ["gr-x"] * 4)

    def test_templates_hold_the_owner_name_example(self):
        for name, keys in (("config.user.yml", ba_config.USER_KEYS), ("config.project.yml", ba_config.PROJECT_KEYS)):
            text = (ba_config.SETUP_REFERENCES / name).read_text(encoding="utf-8")
            self.assertIn("\n# owner_name: Sam\n", text, name)
            live = text.replace("<orchestration folder>", "~/x").replace("\n# owner_name: ", "\nowner_name: ")
            self.assertEqual(ba_config.parse(live, name, keys)["owner_name"], "Sam")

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
