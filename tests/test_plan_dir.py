"""Check the plan copy (`plan_dir`): the rules, the briefs and the skills that name it, and that they agree."""

import contextlib
import io
import json
import shutil
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from script_loader import ROOT, SCRIPTS, load_script  # noqa: E402

sys.path.insert(0, str(SCRIPTS))
import ba_config  # noqa: E402

plan_coverage = load_script("plan_coverage")

PLUGIN = ROOT / "plugins" / "ba-orchestration"
SKILLS = PLUGIN / "skills"
TEMPLATES = SKILLS / "ba-orchestration-prepare" / "references" / "templates"
RULES = TEMPLATES / "RULES.md"
VERIFIER_BRIEF = TEMPLATES / "BRIEF.verifier.md"
PREPARE_SKILL = SKILLS / "ba-orchestration-prepare" / "SKILL.md"
SETUP_SKILL = SKILLS / "ba-orchestration-setup" / "SKILL.md"
PROJECT_CONFIG = SKILLS / "ba-orchestration-setup" / "references" / "config.project.yml"
SCHEMA = PLUGIN / "schema" / "verifier-return.schema.json"


def flat(path):
    return " ".join(path.read_text(encoding="utf-8").split())


def section(name):
    return RULES.read_text(encoding="utf-8").split("\n## %s\n" % name)[1].split("\n## ")[0]


def rule(name, number):
    """The one line of a numbered rule, with no sub-items."""
    return next(line for line in section(name).splitlines() if line.startswith("%d. " % number))


class PlanDirTest(unittest.TestCase):
    def copy_rule(self):
        lines = [line for line in section("Rules for a builder").splitlines()
                 if line.startswith("   - **Plan copy.** ")]
        self.assertEqual(len(lines), 1)
        return lines[0]

    def states(self):
        schema = json.loads(SCHEMA.read_text(encoding="utf-8"))
        return schema["properties"]["plan_copy"]["properties"]["state"]["enum"]

    def test_the_builder_rule_names_the_copy_and_the_pointer(self):
        text = self.copy_rule()
        for phrase in ("**Plan copy.** Plan folder in the repository: `none`. If no folder is named there, this rule "
                       "asks for no copy.",
                       '[ ! -L "<worktree>/$part" ] || exit 1',
                       'cp "<orchestration folder>/<project>/<run folder>/plans/<group>-plan.md" '
                       '"<worktree>/<plan folder>/<run folder>-<group>-plan.md"',
                       "add -f --", "Do not edit the copy", "do not pass `--no-verify`",
                       "With no copy, write no pointer", "plans/<group>-plan-pointer.md"):
            self.assertIn(phrase, text)
        self.assertEqual(text.count("`none`"), 1)
        rules = section("Rules for a builder")
        self.assertLess(rules.index("\n3. **One commit per item.**"), rules.index(text))
        self.assertLess(rules.index(text), rules.index("\n4. **Local gate"))

    def test_the_planner_runs_the_same_check(self):
        check = next(part for part in self.copy_rule().split("`") if "mkdir -p " in part).split(" && ")[0]
        self.assertIn('learn.py" check --run ', check)
        self.assertIn(" --plan ", check)
        self.assertIn("In that case also run `%s`" % check, rule("Rules for a planner", 5))

    def test_the_copy_command_stops_at_a_link_and_at_private_data(self):
        command = next(part for part in self.copy_rule().split("`") if "mkdir -p " in part)
        for name in ("plain", "linked folder", "linked parent", "linked file", "home path"):
            with self.subTest(name), tempfile.TemporaryDirectory() as folder:
                base = Path(folder)
                tree, outside = base / "tree", base / "outside"
                plan = base / "orch" / "app" / "run" / "plans" / "A-plan.md"
                for path in (tree, outside, plan.parent):
                    path.mkdir(parents=True)
                plan.write_text("# Plan\n" + ("Read /Users/sam/app.\n" if name == "home path" else ""), encoding="utf-8")
                (plan.parents[1] / "WORKLIST.md").write_text("", encoding="utf-8")
                shutil.copytree(PLUGIN / "scripts", plan.parents[1] / "tools" / "scripts",
                                ignore=shutil.ignore_patterns("__pycache__"))
                subprocess.run(["git", "init", "-q", str(tree)], check=True)
                if name == "linked parent":
                    (tree / "docs").symlink_to(outside)
                else:
                    (tree / "docs").mkdir()
                if name == "linked folder":
                    (tree / "docs" / "plans").symlink_to(outside)
                if name == "linked file":
                    (tree / "docs" / "plans").mkdir()
                    (tree / "docs" / "plans" / "run-A-plan.md").symlink_to(outside / "x.md")
                text = command
                for slot, value in (("<orchestration folder>", base / "orch"), ("<project>", "app"),
                                    ("<run folder>", "run"), ("<group>", "A"), ("<worktree>", tree),
                                    ("<plan folder>", "docs/plans")):
                    text = text.replace(slot, str(value))
                result = subprocess.run(["sh", "-c", text], capture_output=True, text=True)
                self.assertEqual(result.returncode == 0, name == "plain", result.stderr)
                self.assertEqual(list(outside.iterdir()), [])
                if name == "home path":
                    self.assertIn("refused: line 2: a home path", result.stdout + result.stderr)
                    self.assertEqual(list((tree / "docs").iterdir()), [])
                if name == "plain":
                    self.assertEqual((tree / "docs/plans/run-A-plan.md").read_text(encoding="utf-8"), "# Plan\n")

    def test_the_templates_hold_the_safe_value(self):
        self.assertEqual(flat(RULES).count("Plan folder in the repository: `none`."), 1)
        brief = VERIFIER_BRIEF.read_text(encoding="utf-8")
        self.assertEqual(brief.count("Plan copy in the repository: `none`."), 1)
        lines = brief.splitlines()
        check = next(index for index, line in enumerate(lines) if "The file check:" in line)
        self.assertIn("Plan copy in the repository: `none`.", lines[check + 1])
        self.assertIn("--plan-copy-text", lines[check + 1])

    def test_the_hard_stop_names_the_one_exception(self):
        self.assertIn("- Never commit the run folder or any file from it. The one exception is the plan copy of "
                      "builder rule 3, when that rule names a plan folder.", section("Hard stops"))

    def test_the_planner_rule_warns_about_the_copy(self):
        for phrase in ('Read the "Plan copy" part of builder rule 3 (Rules for a builder). If it names a plan folder',
                       "write no secret, no personal data and no home folder path in it"):
            self.assertIn(phrase, rule("Rules for a planner", 5))

    def test_the_verifier_adds_the_option_and_the_record_field(self):
        text = rule("Rules for a verifier", 3)
        for phrase in ("--plan-copy", "`plan_copy`", "`same`", "`differs`", "`missing`", "`not compared`",
                       'If the check prints no "plan copy:" line', "A line that only names the file is no reason",
                       'add "the plan copy <path> was not compared with the plan" to `open_questions`',
                       "a line of the plan is no evidence for a unit",
                       "--plan-copy-text", '-H "Accept: application/vnd.github.raw"', "the head commit of the highest",
                       "If the text file is there after the command",
                       "If the text file is not there, the read failed",
                       'add "the text of the plan copy was not read: <the message of `gh`>" to `open_questions`',
                       'does not hold "Not Found", the check then prints `missing` and the diff does not name the copy as '
                       "a changed file, write the state `not compared`",
                       "A copy that the diff deletes or renames stays `missing`"):
            self.assertIn(phrase, text)
        self.assertIn("no plan copy is `differs` or `missing` with no reason", rule("Rules for a verifier", 8))
        self.assertIn("the state of the plan copy", rule("Rules for a verifier", 9))

    def test_the_read_command_keeps_the_text_and_deletes_it_when_the_read_fails(self):
        command = next(part for part in rule("Rules for a verifier", 3).split("`") if "gh api " in part)
        for slot, value in (("<repository>", "o/r"), ("<that path>", "docs/plans/run-A-plan.md"),
                            ("<head commit>", "abc123"), ("<project>", "app"), ("<run folder>", "run"),
                            ("<group>", "A")):
            command = command.replace(slot, value)
        self.assertIn('"repos/o/r/contents/docs/plans/run-A-plan.md?ref=abc123"', command)
        for name, body in (("the read works", "echo '# Plan'"),
                           ("the read fails", "echo '{\"message\":\"Not Found\"}'\n"
                                              "echo 'gh: Not Found (HTTP 404)' >&2\nexit 1")):
            with self.subTest(name), tempfile.TemporaryDirectory() as tools, tempfile.TemporaryDirectory() as texts:
                gh = Path(tools) / "gh"
                gh.write_text("#!/bin/sh\n%s\n" % body, encoding="utf-8")
                gh.chmod(0o755)
                env = dict(os.environ, PATH=tools + os.pathsep + os.environ["PATH"], TMPDIR=texts)
                saved = Path(texts) / "app-run-A-plan-copy.md"
                saved.write_text("an older text", encoding="utf-8")
                saved.chmod(0o644)
                result = subprocess.run(["sh", "-c", "umask 022; " + command], env=env, capture_output=True, text=True)
                if saved.exists():  # other users of the computer cannot read a private plan
                    self.assertEqual(saved.stat().st_mode & 0o777, 0o600)
                found = {path.name: path.read_text(encoding="utf-8") for path in Path(texts).iterdir()}
                if name == "the read works":
                    self.assertEqual(found, {"app-run-A-plan-copy.md": "# Plan\n"}, result.stderr)
                else:
                    self.assertEqual(found, {})
                    self.assertIn("Not Found", result.stderr)

    def test_only_the_user_can_read_the_files_that_the_verifier_saves(self):
        text = section("Rules for a verifier")
        writes = [part for part in text.split("`") if re.search(r"(?:gh|cat) .* > ", part)]
        self.assertEqual(len(writes), 4, writes)
        for command in writes:
            self.assertIn("(umask 077; ", command)

    def test_the_texts_of_the_script_and_the_rule_agree(self):
        self.assertEqual(len(self.states()), 4)
        for state in self.states():
            result = {"units": [], "placeholders": [], "out_of_scope": [], "run_files": [], "plan_copy": (state, "docs/plans/x.md")}
            _code, lines = plan_coverage.render(result, 1)
            self.assertTrue(any(line.startswith("plan copy: " + state) for line in lines), lines)
            self.assertIn("`%s`" % state, rule("Rules for a verifier", 3))

    def test_one_path_form_everywhere(self):
        self.assertIn("<plan folder>/<run folder>-<group>-plan.md", flat(RULES))
        self.assertIn("<folder>/<run folder>-<group>-plan.md", flat(PREPARE_SKILL))
        self.assertIn("<plan_dir>/<run folder>-<group>-plan.md", flat(PROJECT_CONFIG))

    def test_the_prepare_skill_fills_only_a_set_folder(self):
        text = flat(PREPARE_SKILL)
        for phrase in ("Plan folder: read the `plan_dir:` line", "If it says `not set`, change nothing",
                       "Plan folder in the repository: `<folder>`.",
                       'check-ignore -v -- "<folder>/<run folder>-<group>-plan.md"`',
                       "a line whose pattern does not start with `!`"):
            self.assertIn(phrase, text)

    def test_the_setup_skill_names_the_key(self):
        self.assertIn("Setup does not ask about `plan_dir`", flat(SETUP_SKILL))

    def test_the_show_line_matches_the_prepare_skill(self):
        with tempfile.TemporaryDirectory() as folder:
            out = io.StringIO()
            with mock.patch.dict(os.environ, {"HOME": folder, "XDG_CONFIG_HOME": folder}), \
                    contextlib.redirect_stdout(out):
                self.assertEqual(ba_config.main(["show", "--cwd", folder]), 0)
        self.assertTrue(any(line.startswith("plan_dir: not set") for line in out.getvalue().splitlines()),
                        out.getvalue())

    def test_both_orchestrator_templates_name_the_plan_copy(self):
        for name in ("main", "integration"):
            self.assertIn("(units not done, files outside the plan, the plan copy, hard stops)",
                          flat(TEMPLATES / ("ORCHESTRATOR.%s-branch.md" % name)))

    def test_the_documents_name_the_setting(self):
        readme = flat(PLUGIN / "README.md")
        self.assertIn("The one exception is the copy of a group's plan, when the project sets `plan_dir`.", readme)
        self.assertIn("It can also hold `plan_dir`", readme)
        files = flat(PLUGIN / "docs" / "FILES.md")
        for phrase in ("`plans/<group>-plan-pointer.md`", "--plan-copy", "| `plan_copy` | object |",
                       "With no `plan_dir`, the run's rules do not ask for a copy.", "the state of the plan copy"):
            self.assertIn(phrase, files)
        changelog = flat(ROOT / "CHANGELOG.md")
        for phrase in ("`plan_dir`", "`--plan-copy PATH`", "`plan_copy`"):
            self.assertIn(phrase, changelog)


if __name__ == "__main__":
    unittest.main()
