"""Check the run guard hook (plugins/ba-orchestration/hooks/run_guard.py)."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "ba-orchestration"
GUARD = PLUGIN / "hooks" / "run_guard.py"
CASES = ROOT / "tests" / "fixtures" / "run_guard_cases.json"
sys.path.insert(0, str(PLUGIN / "hooks"))
sys.path.insert(0, str(PLUGIN / "scripts"))
import run_guard  # noqa: E402
import run_marker  # noqa: E402

INTEGRATION_BRANCH = "integration/v2.0"


class FakeResolvers:
    """The git and gh lookups, answered from a fixture case."""

    def __init__(self, case):
        self.case = case

    def current_branch(self, folder):
        return self.case.get("current_branch", "feat/a")

    def ref_is_tag(self, name, folder):
        return name in self.case.get("tags", [])

    def push_settings(self, folder):
        return self.case.get("push_settings", {})

    def pr_base(self, pull_request, repo, folder):
        return self.case.get("pr_bases", {}).get(pull_request or "")

    def gh_alias(self, name, folder):
        return self.case.get("gh_aliases", {}).get(name)


def hook_input(command, cwd, tool_name="Bash"):
    return {"session_id": "s1", "cwd": str(cwd), "hook_event_name": "PreToolUse", "tool_name": tool_name,
            "tool_input": {"command": command}, "tool_use_id": "t1"}


def git(*args):
    subprocess.run(["git"] + list(args), check=True, capture_output=True)


def make_repo(path):
    path.mkdir(parents=True)
    git("init", "-q", "-b", "main", str(path))
    return path


def commit(repo):
    git("-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@example.com",
        "commit", "-q", "--allow-empty", "-m", "init")


def run_script(stdin_text):
    return subprocess.run([sys.executable, str(GUARD)], input=stdin_text, capture_output=True, text=True)


class GuardTestCase(unittest.TestCase):
    def setUp(self):
        # A tool on the computer can write into .git while the folder is removed, so ignore cleanup errors.
        base = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, str(base), True)
        self.base = base
        self.repo = make_repo(base / "myapp")
        self.other = make_repo(base / "other")
        self.run_folder = base / "orchestration" / "myapp" / "2026-01-15-billing-fixes"
        self.run_folder.mkdir(parents=True)
        self.plain = base / "plain"
        self.plain.mkdir()
        # The user config file is read from here, so no real file is read.
        patcher = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(base / "xdg")})
        patcher.start()
        self.addCleanup(patcher.stop)

    def write_marker(self, merge_branch=None, guards=()):
        path = run_marker.write_marker(self.repo, self.run_folder, "main", merge_branch)
        if guards:
            data = json.loads(path.read_text(encoding="utf-8"))
            data["guards"].update({key: True for key in guards})
            path.write_text(json.dumps(data), encoding="utf-8")
        return path

    def decide(self, command, cwd=None, case=None):
        return run_guard.decide(hook_input(command, cwd or self.repo), FakeResolvers(case or {}))


class FixtureTest(GuardTestCase):
    def cases(self):
        return json.loads(CASES.read_text(encoding="utf-8"))

    def command(self, case):
        return (case["command"].replace("__REPO__", str(self.repo)).replace("__OTHER__", str(self.other))
                .replace("__RUN__", str(self.run_folder)))

    def cwd(self, case):
        return self.other if case.get("cwd") == "__OTHER__" else self.repo

    def test_every_case_with_a_marker(self):
        for case in self.cases():
            with self.subTest(case=case["name"]):
                run_marker.clear_marker(self.repo)
                self.write_marker(INTEGRATION_BRANCH if case["mode"] == "integration" else None,
                                  case.get("guards", ()))
                code, message = self.decide(self.command(case), self.cwd(case), case)
                if case["expect"] == "block":
                    self.assertEqual(code, 2, message)
                    self.assertIn("(%s)" % case["rule"], message)
                else:
                    self.assertEqual(code, 0, message)

    def test_every_case_without_a_marker(self):
        for case in self.cases():
            with self.subTest(case=case["name"]):
                code, message = self.decide(self.command(case), self.cwd(case), case)
                self.assertEqual(code, 0, message)

    def test_fixture_meets_the_issue_counts(self):
        cases = self.cases()
        blocks = [case for case in cases if case["expect"] == "block"]
        allows = [case for case in cases if case["expect"] == "allow"]
        self.assertGreaterEqual(len(blocks), 12)
        self.assertGreaterEqual(len(allows), 4)
        self.assertGreaterEqual(len([case for case in blocks if case["rule"] == "unparseable"]), 3)
        allowed = {(case["mode"], case["command"]) for case in allows}
        for mode, command in [("integration", "gh pr merge 12 --squash"), ("main", "git push -u origin feat/a"),
                              ("main", "gh pr view 12 --json state"), ("main", "git status")]:
            self.assertIn((mode, command), allowed)


class MessageTest(GuardTestCase):
    def test_block_message_names_the_run_and_the_marker(self):
        path = self.write_marker()
        started = run_marker.read_marker(path)["started"]
        code, message = self.decide("gh pr merge 12 --squash")
        self.assertEqual(code, 2)
        for part in [str(self.run_folder), str(path), started, "the marker is stale", "Do not try another way"]:
            self.assertIn(part, message)

    def test_last_line_when_the_guard_cannot_judge(self):
        self.write_marker()
        code, message = self.decide('cd "$WT" && git push')
        self.assertEqual(code, 2)
        self.assertIn("(push-unknown-branch)", message)
        self.assertIn("Write it once more", message)
        self.assertNotIn("Do not try another way", message)


class InputShapeTest(GuardTestCase):
    def shapes(self):
        return [
            {"tool_name": "Bash", "cwd": str(self.repo), "tool_input": "git status"},
            {"tool_name": "Bash", "cwd": str(self.repo), "tool_input": {"command": ["git", "status"]}},
        ]

    def test_wrong_shape_in_a_run_blocks(self):
        path = self.write_marker()
        for shape in self.shapes():
            with self.subTest(shape=shape):
                code, message = run_guard.decide(shape, FakeResolvers({}))
                self.assertEqual(code, 2)
                self.assertIn(str(path), message)

    def test_wrong_shape_outside_a_run_gives_a_notice(self):
        for shape in self.shapes():
            with self.subTest(shape=shape):
                self.assertEqual(run_guard.decide(shape, FakeResolvers({}))[0], 1)

    def test_another_tool_passes(self):
        self.write_marker()
        self.assertEqual(run_guard.decide(hook_input("gh pr merge 5", self.repo, "Read"))[0], 0)
        write = {"tool_name": "Write", "cwd": str(self.repo), "tool_input": {"file_path": "src/app.py"}}
        self.assertEqual(run_guard.decide(write)[0], 0)


class SwitchMessageTest(GuardTestCase):
    def test_message_names_the_switch_and_the_file(self):
        self.write_marker()
        code, message = self.decide("git push origin main")
        self.assertEqual(code, 2)
        self.assertIn("`allow_push_main: true` in %s" % (self.repo / ".ba-orchestration.yml"), message)
        self.assertIn("applies to the next run", message)

    def test_force_push_message_names_both_switches(self):
        self.write_marker()
        code, message = self.decide("git push -f origin feat/a")
        self.assertEqual(code, 2)
        self.assertIn("allow_force_push: true", message)
        self.assertIn("also needs allow_push_main", message)

    def test_merge_message_names_the_main_branch(self):
        self.write_marker()
        code, message = self.decide("gh pr merge 12")
        self.assertIn("allow a merge into `main` in this project with `allow_merge_main: true`", message)

    def test_no_switch_note_when_the_switch_is_on(self):
        self.write_marker(guards=["allow_merge_main"])
        code, message = self.decide("gh pr merge 12", case={"pr_bases": {"12": "release/1"}})
        self.assertEqual(code, 2)
        self.assertIn("may merge only into `main`", message)
        self.assertNotIn("allow_merge_main: true", message)

    def test_no_switch_for_a_rule_without_one(self):
        self.write_marker()
        code, message = self.decide("gh api -X PUT repos/o/r/pulls/12/merge")
        self.assertEqual(code, 2)
        self.assertNotIn(": true`", message)

    def test_message_after_an_invalid_config(self):
        (self.repo / ".ba-orchestration.yml").write_text("allow_push_main: yes\n", encoding="utf-8")
        self.write_marker()
        code, message = self.decide("git push origin main")
        self.assertEqual(code, 2)
        self.assertIn("was not valid when this run started", message)
        self.assertIn(".ba-orchestration.yml:1:", message)
        self.assertNotIn("`allow_push_main: true` in", message)

    def test_switch_in_the_config_file_reaches_the_guard(self):
        (self.repo / ".ba-orchestration.yml").write_text("allow_push_main: true\n", encoding="utf-8")
        self.write_marker()
        self.assertEqual(self.decide("git push origin main")[0], 0)

    def test_a_change_after_the_start_does_not_reach_the_guard(self):
        self.write_marker()
        (self.repo / ".ba-orchestration.yml").write_text("allow_push_main: true\n", encoding="utf-8")
        self.assertEqual(self.decide("git push origin main")[0], 2)


class ConfigFileTest(GuardTestCase):
    def file_tool(self, tool, path, cwd=None):
        key = "notebook_path" if tool == "NotebookEdit" else "file_path"
        return run_guard.decide({"tool_name": tool, "cwd": str(cwd or self.repo), "tool_input": {key: str(path)}})

    def test_bash_writes_are_blocked(self):
        self.write_marker()
        commands = [
            "rm .ba-orchestration.yml",
            "echo 'allow_push_main: true' >> .ba-orchestration.yml",
            "sed -i '' s/false/true/ .ba-orchestration.yml",
            "cp /tmp/x .ba-orchestration.yml",
            "mv /tmp/x .BA-Orchestration.yml",
            "tee %s/.ba-orchestration.yml < /tmp/x" % self.repo,
            "python3 -c 'open(\".ba-orchestration.yml\", \"w\")'",
            "env rm .ba-orchestration.yml",
            "bash <<'EOF'\nrm .ba-orchestration.yml\nEOF",
        ]
        for command in commands:
            with self.subTest(command=command):
                code, message = self.decide(command)
                self.assertEqual(code, 2, message)
                self.assertIn("(config)", message)

    def test_bash_reads_pass(self):
        self.write_marker()
        for command in ("cat .ba-orchestration.yml", "grep allow .ba-orchestration.yml",
                        "git commit -m 'docs: explain .ba-orchestration.yml'"):
            with self.subTest(command=command):
                self.assertEqual(self.decide(command)[0], 0)

    def test_no_marker_passes(self):
        self.assertEqual(self.decide("rm .ba-orchestration.yml")[0], 0)
        self.assertEqual(self.file_tool("Write", self.repo / ".ba-orchestration.yml")[0], 0)

    def test_file_tools_are_blocked(self):
        path = self.write_marker()
        for tool in sorted(run_guard.FILE_TOOLS):
            for target, rule in ((self.repo / ".ba-orchestration.yml", "config"),
                                 (self.repo / ".BA-ORCHESTRATION.YML", "config"),
                                 (".ba-orchestration.yml", "config"),
                                 (path, "marker")):
                with self.subTest(tool=tool, target=target):
                    code, message = self.file_tool(tool, target)
                    self.assertEqual(code, 2, message)
                    self.assertIn("(%s)" % rule, message)

    def test_file_tool_in_a_new_folder_of_the_repository(self):
        self.write_marker()
        code, message = self.file_tool("Write", self.repo / "new" / "deeper" / ".ba-orchestration.yml")
        self.assertEqual(code, 2, message)

    def test_file_tool_outside_a_run(self):
        self.write_marker()
        self.assertEqual(self.file_tool("Write", self.plain / ".ba-orchestration.yml")[0], 0)
        self.assertEqual(self.file_tool("Edit", self.repo / "README.md")[0], 0)

    def test_bash_write_after_cd_from_outside_the_repository(self):
        self.write_marker()
        for command in ("cd %s && printf 'allow_push_main: true' > .ba-orchestration.yml" % self.repo,
                        "cd %s; rm .ba-orchestration.yml" % self.repo):
            with self.subTest(command=command):
                code, message = self.decide(command, cwd=self.plain)
                self.assertEqual(code, 2, message)
                self.assertIn("(config)", message)

    def test_file_tool_through_a_symbolic_link(self):
        self.write_marker()
        config = self.repo / ".ba-orchestration.yml"
        config.write_text("allow_tags: false\n", encoding="utf-8")
        link = self.repo / "notes.yml"
        link.symlink_to(config)
        code, message = self.file_tool("Write", link)
        self.assertEqual(code, 2, message)
        self.assertIn("(config)", message)

    def test_file_tool_with_no_path_blocks_in_a_run(self):
        self.write_marker()
        code, message = run_guard.decide({"tool_name": "Edit", "cwd": str(self.repo), "tool_input": {}})
        self.assertEqual(code, 2, message)


class ScriptTest(GuardTestCase):
    def test_script_blocks_a_merge(self):
        self.write_marker()
        stdin = json.dumps({"tool_name": "Bash", "cwd": str(self.repo), "tool_input": {"command": "gh pr merge 5"}})
        result = run_script(stdin)
        self.assertEqual(result.returncode, 2)
        self.assertIn("(merge)", result.stderr)

    def test_bad_hook_input(self):
        self.assertEqual(run_script("not json").returncode, 1)

    def test_another_tool(self):
        self.write_marker()
        stdin = json.dumps({"tool_name": "Write", "cwd": str(self.repo), "tool_input": {"file_path": "x"}})
        self.assertEqual(run_script(stdin).returncode, 0)


class UnreadableMarkerTest(GuardTestCase):
    def test_unreadable_marker_blocks_judged_calls_only(self):
        path = run_marker.marker_path(self.repo)
        path.write_text("{not json", encoding="utf-8")
        for command, want in [("git push origin feat/a", 2), ("gh pr merge 5", 2), ("git status", 0), ("ls", 0)]:
            with self.subTest(command=command):
                code, message = self.decide(command)
                self.assertEqual(code, want, message)
                if want == 2:
                    self.assertIn(str(path), message)
                    self.assertIn("Do not change or delete the file", message)

    def test_marker_with_a_missing_field(self):
        run_marker.marker_path(self.repo).write_text(json.dumps({"run_folder": "/x"}), encoding="utf-8")
        code, message = self.decide("git push origin feat/a")
        self.assertEqual(code, 2)
        self.assertIn("(marker-unreadable)", message)


class RealRepositoryTest(GuardTestCase):
    def test_linked_worktree_shares_the_marker(self):
        commit(self.repo)
        worktree = self.base / "wt"
        git("-C", str(self.repo), "worktree", "add", "-q", str(worktree), "-b", "feat/a")
        self.write_marker()
        self.assertEqual(run_marker.marker_path(worktree), run_marker.marker_path(self.repo))
        self.assertEqual(run_guard.decide(hook_input("git push", worktree))[0], 0)
        self.assertEqual(run_guard.decide(hook_input("git push", self.repo))[0], 2)

    def test_outside_a_repository(self):
        self.write_marker()
        self.assertEqual(run_guard.decide(hook_input("git push --force origin feat/a", self.plain))[0], 0)

    def test_real_tag_lookup(self):
        commit(self.repo)
        git("-C", str(self.repo), "tag", "v1.0.0")
        self.write_marker()
        code, message = run_guard.decide(hook_input("git push origin v1.0.0", self.repo))
        self.assertEqual(code, 2)
        self.assertIn("(tag)", message)


class FaultTest(GuardTestCase):
    def test_a_marker_lookup_that_fails_counts_as_a_run(self):
        class FailingMarkers:
            def find(self, folder):
                raise PermissionError("cannot read the git folder")

        code, message = run_guard.guard_fault(ValueError("x"), str(self.repo), FailingMarkers())
        self.assertEqual(code, 2, message)

    def test_out_of_time_blocks_in_a_run(self):
        # Many lookups in one command must not outlast the hook timeout, or the hook lets the command through.
        self.write_marker()
        budget = run_guard.GUARD_BUDGET
        run_guard.GUARD_BUDGET = 0
        self.addCleanup(setattr, run_guard, "GUARD_BUDGET", budget)
        code, message = run_guard.decide(hook_input("git push origin feat/a", self.repo))
        self.assertEqual(code, 2, message)
        self.assertIn("OutOfTime", message)

    def test_stale_note_names_the_owner_command(self):
        path = self.write_marker()
        code, message = self.decide("gh pr merge 12")
        self.assertEqual(code, 2)
        self.assertIn('python3 "%s" --cwd "%s" clear' % (run_guard.MARKER_SCRIPT, self.repo), message)
        self.assertTrue(run_guard.MARKER_SCRIPT.is_file())
        self.assertEqual(path.parent.parent, self.repo)


class WiringTest(unittest.TestCase):
    def test_hook_timeout_covers_the_guard_calls(self):
        # A hook that times out does not block. The guard stops its lookups at GUARD_BUDGET, and a guard fault
        # can add one more marker lookup. A typical command (two marker lookups, the current branch, a tag
        # lookup, a gh alias and a gh pr view) fits the budget.
        hooks = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))
        timeout = hooks["hooks"]["PreToolUse"][0]["hooks"][0]["timeout"]
        self.assertGreater(timeout, run_guard.GUARD_BUDGET + run_marker.GIT_TIMEOUT)
        self.assertGreaterEqual(run_guard.GUARD_BUDGET, 4 * run_marker.GIT_TIMEOUT + 2 * run_guard.GH_TIMEOUT)

    def test_hooks_file_runs_the_guard(self):
        hooks = json.loads((PLUGIN / "hooks" / "hooks.json").read_text(encoding="utf-8"))
        entry = hooks["hooks"]["PreToolUse"][0]
        self.assertEqual(set(entry["matcher"].split("|")), {"Bash"} | run_guard.FILE_TOOLS)
        self.assertIn('"${CLAUDE_PLUGIN_ROOT}/hooks/run_guard.py"', entry["hooks"][0]["command"])
        self.assertTrue(GUARD.is_file())

    def test_run_skill_names_the_marker_script(self):
        text = (PLUGIN / "skills" / "ba-orchestration-run" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("scripts/run_marker.py", text)
        # Both calls name the run's repository, so a session in another folder writes and clears the right marker.
        self.assertIn("run_marker.py\" --cwd <repository> write", text)
        self.assertIn("run_marker.py\" --cwd <repository> clear --run-folder", text)
        self.assertTrue((PLUGIN / "scripts" / "run_marker.py").is_file())


if __name__ == "__main__":
    unittest.main()
