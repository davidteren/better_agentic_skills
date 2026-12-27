"""Check worktree cleanup (plugins/ba-orchestration/scripts/worktree_cleanup.py)."""

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from script_loader import ROOT, SCRIPTS  # noqa: E402

SCRIPT = SCRIPTS / "worktree_cleanup.py"
PLUGIN = ROOT / "plugins" / "ba-orchestration"


def git(cwd, *args):
    result = subprocess.run(
        ["git", "-c", "init.templateDir=", "-C", str(cwd), *args],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        raise AssertionError("%s\n%s" % (" ".join(args), result.stderr))
    return result


class Repo:
    def __init__(self, root):
        self.root = root
        self.origin = root / "origin"
        self.repo = root / "repo"
        self.origin.mkdir()
        git(self.origin, "init", "-b", "main")
        git(self.origin, "config", "user.email", "test@example.com")
        git(self.origin, "config", "user.name", "Test")
        (self.origin / "readme.txt").write_text("one\n", encoding="utf-8")
        git(self.origin, "add", "readme.txt")
        git(self.origin, "commit", "-m", "init")
        cloned = subprocess.run(
            ["git", "-c", "init.templateDir=", "clone", str(self.origin), str(self.repo)],
            capture_output=True, text=True,
        )
        if cloned.returncode != 0:
            raise AssertionError(cloned.stderr)
        git(self.repo, "config", "user.email", "test@example.com")
        git(self.repo, "config", "user.name", "Test")

    def add_worktree(self, branch):
        git(self.repo, "branch", branch)
        path = self.root / branch
        git(self.repo, "worktree", "add", str(path), branch)
        git(path, "config", "user.email", "test@example.com")
        git(path, "config", "user.name", "Test")
        return path


class WorktreeCleanupTest(unittest.TestCase):
    def repo(self):
        root = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, str(root), True)
        return Repo(root)

    def run_script(self, *args):
        return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True)

    def test_clean_and_merged_is_removed(self):
        repo = self.repo()
        path = repo.add_worktree("feature")
        (path / "readme.txt").write_text("two\n", encoding="utf-8")
        git(path, "add", "readme.txt")
        git(path, "commit", "-m", "feature")
        git(repo.repo, "merge", "feature")
        result = self.run_script("remove", "--repo", str(repo.repo), "--branch", "feature", "--base", "main")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("remove: clean and merged", result.stdout)
        self.assertFalse(path.exists())
        branches = git(repo.repo, "branch", "--list", "feature").stdout
        self.assertEqual(branches.strip(), "")

    def test_dirty_is_kept(self):
        repo = self.repo()
        path = repo.add_worktree("feature")
        (path / "readme.txt").write_text("two\n", encoding="utf-8")
        git(path, "add", "readme.txt")
        git(path, "commit", "-m", "feature")
        git(repo.repo, "merge", "feature")
        (path / "extra.txt").write_text("x\n", encoding="utf-8")
        result = self.run_script("remove", "--repo", str(repo.repo), "--branch", "feature", "--base", "main")
        self.assertEqual(result.returncode, 1)
        self.assertIn("keep: dirty", result.stdout)
        self.assertTrue(path.is_dir())

    def test_unpushed_is_kept(self):
        repo = self.repo()
        path = repo.add_worktree("feature")
        (path / "readme.txt").write_text("two\n", encoding="utf-8")
        git(path, "add", "readme.txt")
        git(path, "commit", "-m", "not pushed")
        result = self.run_script("check", "--repo", str(repo.repo), "--branch", "feature", "--base", "main")
        self.assertEqual(result.returncode, 1)
        self.assertIn("keep: unpushed", result.stdout)
        self.assertTrue(path.is_dir())

    def test_pushed_but_unmerged_is_kept(self):
        repo = self.repo()
        path = repo.add_worktree("feature")
        (path / "readme.txt").write_text("two\n", encoding="utf-8")
        git(path, "add", "readme.txt")
        git(path, "commit", "-m", "pushed")
        git(path, "push", "origin", "feature")
        result = self.run_script("check", "--repo", str(repo.repo), "--branch", "feature", "--base", "origin/main")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("keep: not merged", result.stdout)

    def test_ignored_files_are_kept(self):
        repo = self.repo()
        path = repo.add_worktree("feature")
        (path / ".gitignore").write_text("build/\n", encoding="utf-8")
        git(path, "add", ".gitignore")
        git(path, "commit", "-m", "feature")
        git(repo.repo, "merge", "feature")
        (path / "build").mkdir()
        (path / "build" / "out.bin").write_text("x\n", encoding="utf-8")
        result = self.run_script("remove", "--repo", str(repo.repo), "--branch", "feature", "--base", "main")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("keep: ignored files", result.stdout)
        self.assertTrue((path / "build" / "out.bin").is_file())

    def test_branch_is_deleted_when_the_local_base_is_stale(self):
        repo = self.repo()
        path = repo.add_worktree("feature")
        (path / "readme.txt").write_text("two\n", encoding="utf-8")
        git(path, "add", "readme.txt")
        git(path, "commit", "-m", "feature")
        git(path, "push", "origin", "feature")
        git(repo.origin, "merge", "feature")
        git(repo.repo, "fetch", "origin")
        result = self.run_script("remove", "--repo", str(repo.repo), "--branch", "feature", "--base", "origin/main")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertFalse(path.exists())
        self.assertEqual(git(repo.repo, "branch", "--list", "feature").stdout.strip(), "")

    def test_stale_lists_merged_and_detached_and_removes_nothing(self):
        repo = self.repo()
        merged = repo.add_worktree("feature")
        (merged / "readme.txt").write_text("two\n", encoding="utf-8")
        git(merged, "add", "readme.txt")
        git(merged, "commit", "-m", "feature")
        git(repo.repo, "merge", "feature")
        open_work = repo.add_worktree("other")
        (open_work / "other.txt").write_text("x\n", encoding="utf-8")
        git(open_work, "add", "other.txt")
        git(open_work, "commit", "-m", "other")
        detached = repo.add_worktree("gone")
        git(detached, "checkout", "--detach")
        git(detached, "commit", "--allow-empty", "-m", "not in main")
        result = self.run_script("stale", "--repo", str(repo.repo), "--base", "main")
        self.assertEqual(result.returncode, 0, result.stderr)
        lines = result.stdout.splitlines()
        self.assertEqual(len(lines), 2, result.stdout)
        self.assertRegex(lines[0] + "\n" + lines[1], r"stale: %s \d+ merged" % merged)
        self.assertRegex(lines[0] + "\n" + lines[1], r"stale: %s \d+ branch gone" % detached)
        self.assertNotIn(str(open_work), result.stdout)
        self.assertTrue(merged.is_dir())

    def test_stale_with_a_missing_base_exits_2(self):
        repo = self.repo()
        repo.add_worktree("feature")
        result = self.run_script("stale", "--repo", str(repo.repo), "--base", "origin/nope")
        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertEqual(result.stdout, "")
        self.assertIn("the base does not exist", result.stderr)

    def test_check_and_remove_with_a_missing_base_exit_2(self):
        repo = self.repo()
        path = repo.add_worktree("feature")
        for command in ("check", "remove"):
            result = self.run_script(command, "--repo", str(repo.repo), "--branch", "feature", "--base", "origin/nope")
            self.assertEqual(result.returncode, 2, command + result.stdout)
            self.assertIn("the base does not exist", result.stderr)
        self.assertTrue(path.is_dir())

    def test_missing_branch_exits_2(self):
        repo = self.repo()
        result = self.run_script("check", "--repo", str(repo.repo), "--base", "main")
        self.assertEqual(result.returncode, 2)
        self.assertIn("check and remove need --branch", result.stderr)


class WorktreeSkillTextTest(unittest.TestCase):
    def test_skills_call_the_script(self):
        templates = PLUGIN / "skills" / "ba-orchestration-prepare" / "references" / "templates"
        rules = (templates / "RULES.md").read_text()
        status = (PLUGIN / "skills" / "ba-orchestration-status" / "SKILL.md").read_text()
        run = (PLUGIN / "skills" / "ba-orchestration-run" / "SKILL.md").read_text()
        tool = 'python3 "<orchestration folder>/<project>/<run folder>/tools/scripts/worktree_cleanup.py"'
        fetch = 'git -C "<project folder>" fetch origin'
        args = ' --repo "<project folder>" --branch "<group branch>" --base "%s"'
        self.assertIn(fetch, rules)
        self.assertIn(tool + " remove" + args % "origin/<base branch>", rules)
        self.assertIn(fetch, status)
        self.assertIn('worktree_cleanup.py" stale --repo "<project folder>" --base "origin/<base branch>"', status)
        self.assertIn("once for each project and not for each run", status)
        self.assertIn('python3 "<run folder>/tools/scripts/worktree_cleanup.py" remove' + args % "origin/<base branch>", run)
        for name, base in (("ORCHESTRATOR.main-branch.md", "origin/<base branch>"),
                           ("ORCHESTRATOR.integration-branch.md", "origin/<integration branch>")):
            text = (templates / name).read_text()
            merged = text.split("## When a pull request has merged", 1)[1].split("\n## ", 1)[0]
            self.assertIn(fetch, merged, name)
            self.assertIn(tool + " remove" + args % base, merged, name)
            self.assertIn("branch kept", merged, name)
            self.assertIn("Exit 2: cleanup failed or did not run", merged, name)
            close = text.split("## Phase 3: close", 1)[1].split("\n## ", 1)[0]
            self.assertIn(fetch, close, name)
            self.assertIn(tool + " check" + args % base, close, name)
            self.assertNotIn("<main checkout>", text, name)
        main = (templates / "ORCHESTRATOR.main-branch.md").read_text()
        after = main.split("## After the run (the owner)", 1)[1]
        self.assertIn('"After you merge"', after)


if __name__ == "__main__":
    unittest.main()
