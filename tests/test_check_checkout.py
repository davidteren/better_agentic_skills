"""Check the checkout preflight (plugins/ba-orchestration/scripts/check_checkout.py)."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from script_loader import ROOT, SCRIPTS, load_script  # noqa: E402

SCRIPT = SCRIPTS / "check_checkout.py"
P = ROOT / "plugins" / "ba-orchestration"


def git(cwd, *args):
    result = subprocess.run(
        ["git", "-c", "init.templateDir=", "-C", str(cwd), *args],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        raise AssertionError("%s\n%s" % (" ".join(args), result.stderr))
    return result


class CheckoutFixture:
    def __init__(self, root):
        self.root = root
        self.origin = root / "origin"
        self.work = root / "work"
        self.origin.mkdir()
        git(self.origin, "init", "-b", "main")
        git(self.origin, "config", "user.email", "test@example.com")
        git(self.origin, "config", "user.name", "Test")
        (self.origin / "readme.txt").write_text("one\n", encoding="utf-8")
        git(self.origin, "add", "readme.txt")
        git(self.origin, "commit", "-m", "init")
        cloned = subprocess.run(
            ["git", "-c", "init.templateDir=", "clone", str(self.origin), str(self.work)],
            capture_output=True, text=True,
        )
        if cloned.returncode != 0:
            raise AssertionError(cloned.stderr)
        git(self.work, "config", "user.email", "test@example.com")
        git(self.work, "config", "user.name", "Test")

    def commit_on_origin(self, text="two"):
        (self.origin / "readme.txt").write_text(text + "\n", encoding="utf-8")
        git(self.origin, "add", "readme.txt")
        git(self.origin, "commit", "-m", "more")


class CheckCheckoutTest(unittest.TestCase):
    def fixture(self):
        root = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, str(root), True)
        return CheckoutFixture(root)

    def run_check(self, cwd, *extra):
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--cwd", str(cwd), *extra],
            capture_output=True, text=True,
        )

    def test_current_clean_checkout_exits_0(self):
        work = self.fixture().work
        before = (work / "readme.txt").read_text(encoding="utf-8")
        head = git(work, "rev-parse", "HEAD").stdout
        result = self.run_check(work)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertEqual((work / "readme.txt").read_text(encoding="utf-8"), before)
        self.assertEqual(git(work, "rev-parse", "HEAD").stdout, head)

    def test_behind_names_the_count_and_fetches(self):
        fix = self.fixture()
        fix.commit_on_origin()
        # The clone still has the old origin/main until the script fetches.
        self.assertEqual(git(fix.work, "rev-list", "--count", "HEAD..origin/main").stdout.strip(), "0")
        result = self.run_check(fix.work)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout.splitlines(), ["behind: 1", "main: origin/main"])
        self.assertEqual(git(fix.work, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip(), "main")

    def test_ls_remote_line_is_split_on_the_tab(self):
        mod = load_script("check_checkout")
        text = "ref: refs/heads/develop\tHEAD\nabc123\tHEAD\n"
        self.assertEqual(mod.branch_from_ls_remote(text, "origin"), ("develop", "origin/develop"))

    def test_stale_origin_head_does_not_hide_the_real_default(self):
        fix = self.fixture()
        git(fix.origin, "branch", "old")
        git(fix.work, "fetch", "origin")
        git(fix.work, "symbolic-ref", "refs/remotes/origin/HEAD", "refs/remotes/origin/old")
        result = self.run_check(fix.work)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(result.stdout, "")

    def test_single_branch_clone_reads_the_new_default(self):
        fix = self.fixture()
        single = fix.root / "single"
        cloned = subprocess.run(
            ["git", "-c", "init.templateDir=", "clone", "--single-branch", "--branch", "main",
             str(fix.origin), str(single)],
            capture_output=True, text=True,
        )
        self.assertEqual(cloned.returncode, 0, cloned.stderr)
        git(fix.origin, "checkout", "-b", "develop")
        fix.commit_on_origin()
        result = self.run_check(single)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertEqual(result.stdout.splitlines(),
                         ["behind: 1", "branch: main", "main: origin/develop"])

    def test_unpushed_commits_on_main_are_ahead(self):
        work = self.fixture().work
        (work / "readme.txt").write_text("local\n", encoding="utf-8")
        git(work, "add", "readme.txt")
        git(work, "commit", "-m", "local only")
        result = self.run_check(work)
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(result.stdout.splitlines(), ["ahead: 1", "main: origin/main"])

    def test_ssh_command_keeps_the_configured_key(self):
        mod = load_script("check_checkout")
        work = self.fixture().work
        git(work, "config", "core.sshCommand", "ssh -i /tmp/id_work")
        env = mod.ssh_env(work, {"PATH": os.environ.get("PATH", "")}, 5)
        self.assertEqual(env["GIT_SSH_COMMAND"], "ssh -i /tmp/id_work -o BatchMode=yes")

    def test_ssh_command_batch_mode_no_is_turned_on(self):
        mod = load_script("check_checkout")
        work = self.fixture().work
        base = {"PATH": os.environ.get("PATH", ""), "GIT_SSH_COMMAND": "ssh -o BatchMode=no -i /tmp/k"}
        env = mod.ssh_env(work, base, 5)
        self.assertEqual(env["GIT_SSH_COMMAND"], "ssh -o BatchMode=yes -i /tmp/k")

    def test_git_ssh_wrapper_is_left_alone(self):
        mod = load_script("check_checkout")
        work = self.fixture().work
        env = mod.ssh_env(work, {"PATH": os.environ.get("PATH", ""), "GIT_SSH": "/tmp/my-ssh"}, 5)
        self.assertNotIn("GIT_SSH_COMMAND", env)
        self.assertEqual(env["GIT_SSH"], "/tmp/my-ssh")

    def test_other_branch(self):
        work = self.fixture().work
        git(work, "checkout", "-b", "feature")
        result = self.run_check(work)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout.splitlines(), ["branch: feature", "main: origin/main"])

    def test_dirty_counts_files(self):
        work = self.fixture().work
        (work / "readme.txt").write_text("changed\n", encoding="utf-8")
        (work / "new.txt").write_text("x\n", encoding="utf-8")
        result = self.run_check(work)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout.splitlines(), ["dirty: 2 files", "main: origin/main"])

    def test_dirty_counts_files_inside_a_new_folder(self):
        work = self.fixture().work
        folder = work / "extra"
        folder.mkdir()
        (folder / "a.txt").write_text("a\n", encoding="utf-8")
        (folder / "b.txt").write_text("b\n", encoding="utf-8")
        result = self.run_check(work)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout.splitlines(), ["dirty: 2 files", "main: origin/main"])

    def test_behind_other_branch_and_dirty_together(self):
        fix = self.fixture()
        fix.commit_on_origin()
        git(fix.work, "checkout", "-b", "feature")
        (fix.work / "new.txt").write_text("x\n", encoding="utf-8")
        result = self.run_check(fix.work)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout.splitlines(), ["behind: 1", "branch: feature", "dirty: 1 files", "main: origin/main"])

    def test_no_remote(self):
        work = self.fixture().work
        git(work, "remote", "remove", "origin")
        result = self.run_check(work)
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("error: no remote", result.stderr)

    def test_not_a_repository(self):
        root = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, str(root), True)
        result = self.run_check(root)
        self.assertEqual(result.returncode, 2)
        self.assertIn("error: not a git repository", result.stderr)

    def test_detached_head(self):
        work = self.fixture().work
        git(work, "checkout", "--detach")
        result = self.run_check(work)
        self.assertEqual(result.returncode, 1)
        self.assertEqual(result.stdout.splitlines(), ["branch: detached", "main: origin/main"])

    def test_wrong_use_exits_2(self):
        result = subprocess.run([sys.executable, str(SCRIPT), "--no-such-flag"],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)

    def test_a_hung_git_times_out(self):
        root = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, str(root), True)
        bindir = root / "bin"
        bindir.mkdir()
        git_bin = bindir / "git"
        git_bin.write_text("#!/bin/sh\n/bin/sleep 30\n", encoding="utf-8")
        git_bin.chmod(0o755)
        env = dict(os.environ)
        env["PATH"] = str(bindir)
        result = subprocess.run(
            [sys.executable, str(SCRIPT), "--cwd", str(root), "--timeout", "1"],
            capture_output=True, text=True, env=env,
        )
        self.assertEqual(result.returncode, 2)
        self.assertEqual(result.stdout, "")
        self.assertIn("error: rev-parse timed out", result.stderr)


class CheckoutSkillTextTest(unittest.TestCase):
    def test_prepare_stops_and_run_warns(self):
        prepare = (P / "skills" / "ba-orchestration-prepare" / "SKILL.md").read_text(encoding="utf-8")
        run = (P / "skills" / "ba-orchestration-run" / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("DECISIONS.md", prepare)
        self.assertIn("stale", prepare.lower())

        # Prepare: the checkout check comes before the dependency check, and exit 1 stops.
        self.assertLess(prepare.index("scripts/check_checkout.py"), prepare.index("scripts/check_deps.py"))
        checkout = prepare[prepare.index("scripts/check_checkout.py"):prepare.index("scripts/check_deps.py")]
        self.assertIn("**Exit 1:** stop.", checkout)
        self.assertIn("`main:`", checkout)

        # Prepare: the helper check comes before the steps that read the project and group.
        self.assertLess(prepare.index("helpers.txt"), prepare.index("## Steps"))
        self.assertLess(prepare.index("each missing id"), prepare.index("**Group.**"))
        self.assertIn("source:", prepare)

        # Run: the checkout check comes before the dependency check, and exit 1 does not stop.
        self.assertLess(run.index("scripts/check_checkout.py"), run.index("scripts/check_deps.py"))
        run_checkout = run[run.index("**The checkout.**"):run.index("scripts/check_deps.py")]
        self.assertIn("Exit 1: do not stop.", run_checkout)
        self.assertIn("integration branch", run_checkout)


if __name__ == "__main__":
    unittest.main()
