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

    def test_stale_lists_a_merged_worktree_and_removes_nothing(self):
        repo = self.repo()
        path = repo.add_worktree("feature")
        (path / "readme.txt").write_text("two\n", encoding="utf-8")
        git(path, "add", "readme.txt")
        git(path, "commit", "-m", "feature")
        git(repo.repo, "merge", "feature")
        result = self.run_script("stale", "--repo", str(repo.repo), "--base", "main")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("stale:", result.stdout)
        self.assertIn("merged", result.stdout)
        self.assertTrue(path.is_dir())

    def test_wrong_use_exits_2(self):
        result = subprocess.run([sys.executable, str(SCRIPT), "check"], capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)


class WorktreeSkillTextTest(unittest.TestCase):
    def test_skills_call_the_script(self):
        rules = (PLUGIN / "skills" / "ba-orchestration-prepare" / "references" / "templates" / "RULES.md").read_text()
        status = (PLUGIN / "skills" / "ba-orchestration-status" / "SKILL.md").read_text()
        run = (PLUGIN / "skills" / "ba-orchestration-run" / "SKILL.md").read_text()
        self.assertIn("worktree_cleanup.py", rules)
        self.assertIn("worktree_cleanup.py", status)
        self.assertIn("worktree_cleanup.py", run)


if __name__ == "__main__":
    unittest.main()
