"""Check the worktree script (plugins/ba-orchestration/scripts/worktrees.py)."""

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from script_loader import ROOT, SCRIPTS, load_script  # noqa: E402

worktrees = load_script("worktrees")

P = ROOT / "plugins" / "ba-orchestration"
T = P / "skills" / "ba-orchestration-prepare" / "references" / "templates"
SCRIPT = SCRIPTS / "worktrees.py"


def git(*args):
    done = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com"] + list(args),
                          check=True, capture_output=True, text=True)
    return done.stdout.strip()


def run_script(*args, cwd=None, env=None):
    return subprocess.run([sys.executable, str(SCRIPT)] + [str(a) for a in args],
                          capture_output=True, text=True, cwd=cwd, env=env)


def section(text, heading):
    lines = text.splitlines()
    start = lines.index(heading)
    out = []
    for line in lines[start + 1:]:
        if line.startswith("## "):
            break
        out.append(line)
    return "\n".join(out)


class RepoMixin:
    def setUp(self):
        self.base = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, str(self.base), True)
        self.repo = self.base / "project"
        self.repo.mkdir()
        git("-C", str(self.repo), "init", "-q")
        git("-C", str(self.repo), "commit", "-q", "--allow-empty", "-m", "init")
        self.run = self.base / "run"
        (self.run / "state").mkdir(parents=True)
        (self.run / "WORKLIST.md").write_text("# Worklist\n")
        (self.run / "ORCHESTRATOR.md").write_text(
            "Paste this into a new Claude Code session in `%s`.\n" % self.repo)

    def write_state(self, group, branch, moment="done", pr=7):
        state = {"group": group, "role": "builder", "moment": moment, "at": "2026-12-02T10:00:00Z", "pr": pr,
                 "branch": branch}
        (self.run / "state" / ("%s-builder.json" % group)).write_text(json.dumps(state))

    def add_builder(self, group, branch, moment="done", pr=7):
        path = self.base / ("wt-" + group)
        git("-C", str(self.repo), "worktree", "add", "-q", str(path), "-b", branch)
        (path / ("%s.txt" % group)).write_text("work\n")
        git("-C", str(path), "add", ".")
        git("-C", str(path), "commit", "-q", "-m", "work")
        self.write_state(group, branch, moment, pr)
        return path

    def merged(self, path):
        answer = {"number": 7, "state": "MERGED", "headRefOid": git("-C", str(path), "rev-parse", "HEAD")}
        return lambda repo, ref: answer

    def call(self, command, lookup, cwd=None):
        args = worktrees.build_parser().parse_args([command, str(self.run)])
        return worktrees.dispatch(args, pr_lookup=lookup, cwd=cwd or str(self.repo))


class ScriptTest(RepoMixin, unittest.TestCase):
    def test_remove_a_merged_clean_worktree(self):
        path = self.add_builder("C", "feat/c")
        code, out = self.call("remove", self.merged(path))
        self.assertEqual(code, 0)
        self.assertFalse(path.exists())
        # The branch was never merged into the main branch here, so this also pins `branch -D`.
        self.assertEqual(git("-C", str(self.repo), "branch", "--list", "feat/c"), "")
        self.assertIn("C: removed", out)
        self.assertIn("local branch deleted", out)

    def test_list_removes_nothing(self):
        path = self.add_builder("C", "feat/c")
        code, out = self.call("list", self.merged(path))
        self.assertEqual(code, 0)
        self.assertTrue(path.exists())
        self.assertNotEqual(git("-C", str(self.repo), "branch", "--list", "feat/c"), "")
        self.assertIn("C: removable", out)
        self.assertIn(" MB", out)
        self.assertIn(str(path), out)
        self.assertTrue(any(line.startswith("worktrees: found 1, removable 1") for line in out.splitlines()))

    def test_untracked_file_keeps_it(self):
        path = self.add_builder("C", "feat/c")
        lookup = self.merged(path)
        (path / "new.txt").write_text("x\n")
        _code, out = self.call("remove", lookup)
        self.assertTrue(path.exists())
        self.assertIn("C: kept", out)
        self.assertIn("uncommitted or untracked files: 1", out)

    def test_changed_tracked_file_keeps_it(self):
        path = self.add_builder("C", "feat/c")
        lookup = self.merged(path)
        (path / "C.txt").write_text("changed\n")
        _code, out = self.call("remove", lookup)
        self.assertTrue(path.exists())
        self.assertIn("C: kept", out)

    def test_commit_after_the_merge_keeps_it(self):
        path = self.add_builder("C", "feat/c")
        lookup = self.merged(path)
        (path / "later.txt").write_text("x\n")
        git("-C", str(path), "add", ".")
        git("-C", str(path), "commit", "-q", "-m", "later")
        _code, out = self.call("remove", lookup)
        self.assertTrue(path.exists())
        self.assertIn("HEAD is not the head of merged pull request #7", out)

    def test_open_or_closed_pull_request_keeps_it(self):
        path = self.add_builder("C", "feat/c")
        for state, text in (("OPEN", "is open, not merged"), ("CLOSED", "is closed, not merged")):
            with self.subTest(state=state):
                answer = {"number": 7, "state": state, "headRefOid": git("-C", str(path), "rev-parse", "HEAD")}
                _code, out = self.call("remove", lambda repo, ref: answer)
                self.assertTrue(path.exists())
                self.assertIn(text, out)

    def test_unreadable_pull_request_is_not_checked(self):
        path = self.add_builder("C", "feat/c")
        _code, out = self.call("remove", lambda repo, ref: None)
        self.assertTrue(path.exists())
        self.assertIn("C: not checked", out)
        self.assertIn("cannot read a pull request for 7", out)
        self.assertIn("not checked 1 (", out.splitlines()[-1])

    def test_unfinished_builder_keeps_it_without_asking_gh(self):
        path = self.add_builder("C", "feat/c", moment="pr-opened")

        def never(repo, ref):
            self.fail("gh must not be asked")

        _code, out = self.call("remove", never)
        self.assertTrue(path.exists())
        self.assertIn("the builder has not finished", out)

    def test_main_checkout_is_kept(self):
        branch = git("-C", str(self.repo), "branch", "--show-current")
        self.write_state("C", branch)
        _code, out = self.call("remove", lambda repo, ref: self.fail("gh must not be asked"))
        self.assertTrue(self.repo.exists())
        self.assertIn("the main checkout holds this branch", out)

    def test_locked_worktree_is_kept(self):
        path = self.add_builder("C", "feat/c")
        git("-C", str(self.repo), "worktree", "lock", str(path))
        self.addCleanup(subprocess.run, ["git", "-C", str(self.repo), "worktree", "unlock", str(path)],
                        capture_output=True)
        _code, out = self.call("remove", self.merged(path))
        self.assertTrue(path.exists())
        self.assertIn("locked", out)

    def test_current_folder_inside_is_kept(self):
        path = self.add_builder("C", "feat/c")
        (path / "sub").mkdir()
        _code, out = self.call("remove", self.merged(path), cwd=str(path / "sub"))
        self.assertTrue(path.exists())
        self.assertIn("the current folder is inside this worktree", out)

    def test_ignored_file_keeps_it(self):
        # `git worktree remove` deletes ignored files (.env, notes) without --force, so they must block.
        path = self.add_builder("C", "feat/c")
        (path / ".gitignore").write_text(".env\n")
        git("-C", str(path), "add", ".gitignore")
        git("-C", str(path), "commit", "-q", "-m", "ignore")
        lookup = self.merged(path)
        (path / ".env").write_text("SECRET=1\n")
        _code, out = self.call("remove", lookup)
        self.assertTrue((path / ".env").exists())
        self.assertIn("C: kept", out)
        self.assertIn("ignored files: 1 (first: .env)", out)

    def test_skip_worktree_and_assume_unchanged_keep_it(self):
        for flag in ("--skip-worktree", "--assume-unchanged"):
            with self.subTest(flag=flag):
                path = self.add_builder("C" + flag[2], "feat/c" + flag)
                lookup = self.merged(path)
                name = "C%s.txt" % flag[2]
                git("-C", str(path), "update-index", flag, name)
                (path / name).write_text("hidden edit\n")
                self.assertEqual(git("-C", str(path), "status", "--porcelain"), "")
                _code, out = self.call("remove", lookup)
                self.assertEqual((path / name).read_text(), "hidden edit\n")
                self.assertIn("files marked skip-worktree or assume-unchanged: 1 (first: %s)" % name, out)
                (self.run / "state" / ("C%s-builder.json" % flag[2])).unlink()

    def test_second_state_on_the_branch_that_is_not_finished_keeps_it(self):
        path = self.add_builder("C", "feat/c")
        state = {"group": "C", "role": "builder", "moment": "pr-opened", "at": "2026-12-02T11:00:00Z",
                 "branch": "feat/c"}
        (self.run / "state" / "C-builder-2.json").write_text(json.dumps(state))
        _code, out = self.call("remove", self.merged(path))
        self.assertTrue(path.exists())
        self.assertIn("the builder has not finished (state C-builder-2.json: pr-opened)", out)

    def test_planner_state_is_not_a_builder(self):
        path = self.add_builder("C", "feat/c")
        state = {"group": "C", "role": "planner", "moment": "started", "at": "2026-12-02T11:00:00Z",
                 "branch": "feat/c"}
        (self.run / "state" / "C-planner.json").write_text(json.dumps(state))
        _code, out = self.call("remove", self.merged(path))
        self.assertFalse(path.exists())
        self.assertIn("C: removed", out)

    def test_invisible_builders_are_not_checked(self):
        state = {"group": "D", "role": "builder", "moment": "started", "at": "2026-12-02T11:00:00Z"}
        (self.run / "state" / "D-builder.json").write_text(json.dumps(state))
        path = self.add_builder("C", "feat/c")
        git("-C", str(path), "checkout", "-q", "--detach")
        git("-C", str(self.repo), "branch", "-q", "-D", "feat/c")
        _code, out = self.call("list", lambda repo, ref: self.fail("gh must not be asked"))
        lines = out.splitlines()
        self.assertIn("D: not checked: D-builder.json names no branch, so its worktree cannot be matched", lines)
        self.assertIn("C: not checked: no worktree holds feat/c, and 1 detached worktrees exist", lines)
        self.assertIn("not checked 2 (", lines[-1])
        shutil.rmtree(str(self.run / "state"))
        _code, out = self.call("list", lambda repo, ref: None)
        self.assertIn("state: not checked: the run has no state/ folder", out)
        self.assertIn("not checked 1 (", out.splitlines()[-1])

    def test_branch_tip_that_moved_after_the_check_is_kept(self):
        path = self.add_builder("C", "feat/c")
        found, _skipped = worktrees.builder_worktrees(self.run, self.repo, self.merged(path), str(self.repo))
        git("-C", str(path), "commit", "-q", "--allow-empty", "-m", "late")
        worktrees.remove_one(self.repo, found[0])
        self.assertEqual(found[0]["reason"], "local branch kept: its tip moved after the check")
        self.assertNotEqual(git("-C", str(self.repo), "branch", "--list", "feat/c"), "")

    def test_two_builders_in_name_order(self):
        path_a = self.add_builder("A", "feat/a")
        path_c = self.add_builder("C", "feat/c")
        heads = {"feat/c": git("-C", str(path_c), "rev-parse", "HEAD")}

        def lookup(repo, ref):
            if ref == "7" or ref == "feat/c":
                return {"number": 7, "state": "MERGED", "headRefOid": heads["feat/c"]}
            return {"number": 5, "state": "OPEN", "headRefOid": "0" * 40}

        self.write_state("A", "feat/a", pr=5)
        _code, out = self.call("remove", lookup)
        lines = out.splitlines()
        self.assertTrue(path_a.exists())
        self.assertFalse(path_c.exists())
        a_line = next(i for i, line in enumerate(lines) if line.startswith("A: kept"))
        c_line = next(i for i, line in enumerate(lines) if line.startswith("C: removed"))
        self.assertLess(a_line, c_line)
        self.assertIn("worktrees: found 2, removed 1 (", lines[-1])

    def test_branch_without_worktree_gives_no_line(self):
        self.write_state("C", "feat/none")
        code, out = self.call("list", lambda repo, ref: self.fail("gh must not be asked"))
        self.assertEqual(code, 0)
        self.assertTrue(out.splitlines()[-1].startswith("worktrees: found 0"))
        self.assertFalse(any(line.startswith("C") for line in out.splitlines()))

    def test_unreadable_state_file_is_named(self):
        (self.run / "state" / "B-builder.json").write_text("{")
        code, out = self.call("list", lambda repo, ref: None)
        lines = out.splitlines()
        self.assertEqual(code, 0)
        self.assertIn("B-builder.json: cannot read the state file, skipped", lines)
        self.assertLess(lines.index("B-builder.json: cannot read the state file, skipped"), len(lines) - 1)

    def test_no_project_line_needs_repo(self):
        (self.run / "ORCHESTRATOR.md").write_text("# Orchestrator\n")
        done = run_script("list", self.run, cwd=str(self.repo))
        self.assertEqual(done.returncode, 2)
        self.assertTrue(done.stderr.startswith("error: "))
        self.assertIn("pass --repo", done.stderr)
        done = run_script("list", self.run, "--repo", self.repo, cwd=str(self.base))
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_not_a_run_folder(self):
        done = run_script("list", self.base)
        self.assertEqual(done.returncode, 2)
        self.assertIn("not a run folder", done.stderr)

    def test_templates_keep_the_project_line(self):
        for name in ("ORCHESTRATOR.main-branch.md", "ORCHESTRATOR.integration-branch.md"):
            with self.subTest(template=name):
                folder = self.base / name
                folder.mkdir()
                shutil.copy(str(T / name), str(folder / "ORCHESTRATOR.md"))
                self.assertEqual(worktrees.project_folder(folder), "<project folder>")

    def test_end_to_end_with_a_fake_gh(self):
        path = self.add_builder("C", "feat/c")
        head = git("-C", str(path), "rev-parse", "HEAD")
        bin_folder = self.base / "bin"
        bin_folder.mkdir()
        fake = bin_folder / "gh"
        fake.write_text("#!/bin/sh\necho '%s'\n" % json.dumps({"number": 7, "state": "MERGED", "headRefOid": head}))
        fake.chmod(0o755)
        env = dict(os.environ, PATH=str(bin_folder) + os.pathsep + os.environ.get("PATH", ""))
        done = run_script("remove", self.run, cwd=str(self.repo), env=env)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertFalse(path.exists())

    def test_list_changes_no_git_state(self):
        path = self.add_builder("C", "feat/c")
        before = (git("-C", str(self.repo), "worktree", "list", "--porcelain"), git("-C", str(self.repo), "branch"))
        self.call("list", self.merged(path))
        after = (git("-C", str(self.repo), "worktree", "list", "--porcelain"), git("-C", str(self.repo), "branch"))
        self.assertEqual(before, after)

    def test_wrong_repo_is_an_error_not_a_fallback(self):
        path = self.add_builder("C", "feat/c")
        other = self.base / "not-a-repo"
        other.mkdir()
        done = run_script("remove", self.run, "--repo", other, cwd=str(self.base))
        self.assertEqual(done.returncode, 2)
        self.assertIn("not a git repository", done.stderr)
        self.assertTrue(path.exists())

    def test_unexpected_error_is_exit_2(self):
        module = load_script("worktrees")

        def broken(*_args, **_kwargs):
            raise RuntimeError("disk full")

        module.dispatch = broken
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            code = module.main(["list", str(self.run)])
        self.assertEqual(code, 2)
        self.assertIn("unexpected failure", err.getvalue())


class RuleTextTest(unittest.TestCase):
    RUN_SKILL = P / "skills" / "ba-orchestration-run" / "SKILL.md"
    RUN_FILES = (T / "ORCHESTRATOR.main-branch.md", T / "ORCHESTRATOR.integration-branch.md")
    NEVER = "Never remove a worktree with uncommitted or unpushed work"

    def test_rules_template_has_the_section(self):
        rules = (T / "RULES.md").read_text()
        heading = "## Worktrees of the run (orchestrator)"
        self.assertIn(heading, rules.splitlines())
        self.assertLess(rules.index(heading), rules.index("## Hard stops"))
        body = section(rules, heading)
        for text in ("worktrees.py remove", self.NEVER, "--force", "The run's worktrees"):
            self.assertIn(text, body)
        self.assertIn("Never force-push, and never delete a branch or worktree you did not create.", rules)

    def test_run_skill_has_the_full_rule(self):
        skill = self.RUN_SKILL.read_text()
        body = section(skill, "## The run's worktrees")
        for text in ("tools/scripts/worktrees.py remove", self.NEVER, "Worktrees left", "not checked"):
            self.assertIn(text, body)
        self.assertIn("The run's worktrees", section(skill, "## Every start, in order"))

    def test_run_files_call_it(self):
        for path in self.RUN_FILES:
            with self.subTest(file=path.name):
                text = path.read_text()
                self.assertIn("Worktrees of the run", section(text, "## Phase 3: close"))
                self.assertIn("worktrees.py remove", text[text.index("## After the run (David)"):])
        text = self.RUN_FILES[1].read_text()
        self.assertIn("Worktrees of the run", text[:text.index("## Phase 3: close")])

    def test_no_forced_removal_or_bad_placeholder(self):
        for path in (T / "RULES.md", self.RUN_SKILL) + self.RUN_FILES:
            text = path.read_text()
            for bad in ("worktrees.py remove --force", "worktree remove --force", "<run folder path>"):
                with self.subTest(file=path.name, text=bad):
                    self.assertNotIn(bad, text)


class StatusTextTest(unittest.TestCase):
    def test_status_skill_only_lists(self):
        text = (P / "skills" / "ba-orchestration-status" / "SKILL.md").read_text()
        self.assertIn('worktrees.py" list', text)
        self.assertIn("Never run `worktrees.py remove` from this skill", text)
        self.assertIn("not checked", text)
        self.assertIn("worktrees: found", text)
        self.assertIn("worktree check skipped: <reason>", text)
        self.assertIn("`QUEUE.md` row is not `done`", text)
        for line in text.splitlines():
            self.assertFalse(line.strip().startswith('python3 "${CLAUDE_PLUGIN_ROOT}/scripts/worktrees.py" remove'))


if __name__ == "__main__":
    unittest.main()
