"""Check the commit check and the GitHub write log (plugins/ba-orchestration/scripts/github_writes.py)."""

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
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from script_loader import ROOT, SCRIPTS, load_script  # noqa: E402

SCRIPT = SCRIPTS / "github_writes.py"
URL = "https://github.com/example/project/pull/7#issuecomment-1"
KINDS = ("comment", "reply", "label", "review-request", "pull-request", "issue", "edit", "merge")


def git(cwd, *args):
    result = subprocess.run(
        ["git", "-c", "init.templateDir=", "-C", str(cwd), *args],
        capture_output=True, text=True,
    )
    if result.returncode != 0:
        raise AssertionError("%s\n%s" % (" ".join(args), result.stderr))
    return result


def clone(origin, path):
    git(origin.parent, "clone", str(origin), str(path))
    git(path, "config", "user.email", "test@example.com")
    git(path, "config", "user.name", "Test")
    return path


def commit(repo, text):
    (repo / "readme.txt").write_text(text + "\n", encoding="utf-8")
    git(repo, "add", "readme.txt")
    git(repo, "commit", "-m", text)
    return git(repo, "rev-parse", "HEAD").stdout.strip()


class Base(unittest.TestCase):
    def folder(self):
        root = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, str(root), True)
        return root

    def run_folder(self):
        run = self.folder()
        (run / "WORKLIST.md").write_text("", encoding="utf-8")
        return run

    def run_script(self, *args, stdin=None, env=None):
        return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, input=stdin,
                              env={**os.environ, **(env or {})})

    def log(self, run, *extra, kind="reply", target=URL):
        return self.run_script("log", "--run", str(run), "--helper", "A-builder", "--kind", kind,
                               "--target", target, *extra)

    def lines(self, run):
        return [json.loads(line) for line in (run / "github-writes.jsonl").read_text(encoding="utf-8").split("\n") if line]


class CheckCommitTest(Base):
    def setUp(self):
        root = self.folder()
        self.origin = root / "origin.git"
        self.origin.mkdir()
        git(self.origin, "init", "--bare", "-b", "main")
        self.repo = clone(self.origin, root / "repo")
        git(self.repo, "checkout", "-b", "main")
        commit(self.repo, "one")
        git(self.repo, "push", "origin", "main")
        git(self.repo, "checkout", "-b", "feature")
        self.pushed = commit(self.repo, "two")
        git(self.repo, "push", "origin", "feature")

    def check(self, sha, branch, repo=None):
        return self.run_script("check-commit", "--repo", str(repo or self.repo), "--commit", sha, "--branch", branch)

    def test_a_pushed_commit_passes(self):
        for sha in (self.pushed, self.pushed[:7]):
            result = self.check(sha, "feature")
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertEqual(result.stdout.strip(), "on remote: %s origin/feature" % self.pushed)

    def test_a_commit_that_is_not_pushed_is_refused(self):
        local = commit(self.repo, "three")
        result = self.check(local, "feature")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("refused: %s is not on origin/feature (it is not pushed there, or --branch is wrong)" % local, result.stdout)

    def test_a_commit_on_another_branch_is_refused_until_it_is_merged(self):
        self.assertEqual(self.check(self.pushed, "main").returncode, 1)
        git(self.repo, "checkout", "main")
        git(self.repo, "merge", "--no-ff", "feature", "-m", "merge")
        git(self.repo, "push", "origin", "main")
        self.assertEqual(self.check(self.pushed, "main").returncode, 0)

    def test_a_commit_that_only_the_remote_has_is_fetched(self):
        other = clone(self.origin, self.repo.parent / "other")
        git(other, "checkout", "feature")
        remote_only = commit(other, "four")
        git(other, "push", "origin", "feature")
        result = self.check(remote_only, "feature")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_git_variables_of_another_repository_are_ignored(self):
        elsewhere = self.repo.parent / "elsewhere"
        git(self.repo.parent, "init", str(elsewhere))
        result = self.run_script("check-commit", "--repo", str(self.repo), "--commit", self.pushed, "--branch", "feature",
                                 env={"GIT_DIR": str(elsewhere / ".git"), "GIT_COMMON_DIR": str(elsewhere / ".git")})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_a_shallow_clone_is_an_error_and_not_a_refusal(self):
        commit(self.repo, "three")
        git(self.repo, "push", "origin", "feature")
        shallow = self.repo.parent / "shallow"
        git(self.repo.parent, "clone", "--depth", "1", "--branch", "feature", self.origin.as_uri(), str(shallow))
        result = self.check(self.pushed, "feature", repo=shallow)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("the clone is shallow", result.stderr)
        # A branch name can hold shell characters, so the command to copy does not hold it.
        self.assertTrue(result.stderr.endswith("deepen it with: git fetch --unshallow origin\n"), result.stderr)
        git(shallow, "fetch", "--unshallow", "origin")
        self.assertEqual(self.check(self.pushed, "feature", repo=shallow).returncode, 0)

    def test_the_check_creates_no_local_tag(self):
        other = clone(self.origin, self.repo.parent / "other")
        git(other, "checkout", "feature")
        tagged = commit(other, "five")
        git(other, "tag", "v1")
        git(other, "push", "origin", "feature", "v1")
        self.assertEqual(self.check(tagged, "feature").returncode, 0)
        self.assertEqual(git(self.repo, "tag").stdout, "")

    def test_an_unknown_commit_and_a_name_are_refused(self):
        unknown = self.check("0123456789abcdef0123", "feature")
        self.assertEqual(unknown.returncode, 1, unknown.stdout + unknown.stderr)
        self.assertIn("is not one commit of this repository. Give the full commit id.", unknown.stdout)
        name = self.check("HEAD", "feature")
        self.assertEqual(name.returncode, 1)
        self.assertIn("refused: HEAD is not a commit id", name.stdout)

    def test_a_branch_named_like_a_commit_id_does_not_stand_in_for_it(self):
        git(self.repo, "branch", "abcdef1", self.pushed)
        result = self.check("abcdef1", "feature")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("refused: abcdef1 is not one commit of this repository", result.stdout)

    def test_a_branch_that_the_remote_does_not_have_is_refused(self):
        result = self.check(self.pushed, "gone")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("refused: origin has no branch gone", result.stdout)
        hinted = self.check(self.pushed, "origin/feature")
        self.assertEqual(hinted.returncode, 1)
        self.assertIn("(give the name without origin/)", hinted.stdout)

    def test_a_check_that_cannot_run_exits_2(self):
        pattern = self.check(self.pushed, "*")
        self.assertEqual(pattern.returncode, 2)
        self.assertIn("not a branch name", pattern.stderr)
        git(self.repo, "remote", "remove", "origin")
        self.assertEqual(self.check(self.pushed, "feature").returncode, 2)
        self.assertEqual(self.check(self.pushed, "feature", repo=self.repo / "missing").returncode, 2)
        self.assertEqual(self.check(self.pushed, "feature", repo="~unknownuser/x").returncode, 2)
        self.assertEqual(self.run_script("check-commit", "--repo", str(self.repo)).returncode, 2)

    def test_a_git_that_breaks_exits_2_and_never_passes(self):
        real = subprocess.run
        script = load_script("github_writes")

        def broken(command, failure):
            def run(args, **options):
                if command not in args:
                    return real(args, **options)
                if isinstance(failure, Exception):
                    raise failure
                return subprocess.CompletedProcess(args, failure, "", "fatal: broken")
            return run

        errors = (FileNotFoundError("git"), subprocess.TimeoutExpired("git", 1), RuntimeError("broken"), 128)
        for command in ("ls-remote", "fetch", "merge-base"):
            for failure in errors:
                with self.subTest(command=command, failure=failure):
                    out, err = io.StringIO(), io.StringIO()
                    with mock.patch.object(script.subprocess, "run", broken(command, failure)), \
                            contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                        code = script.main(["check-commit", "--repo", str(self.repo), "--commit", self.pushed,
                                            "--branch", "feature"])
                    self.assertEqual((code, out.getvalue()), (2, ""))
                    self.assertTrue(err.getvalue().startswith("error: "), err.getvalue())


class LogTest(Base):
    def test_log_appends_one_line_for_each_write(self):
        run = self.run_folder()
        first = self.log(run, "--commit", "abc1234", "--note", "fixed")
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        self.assertEqual(first.stdout.strip(), "logged: reply %s" % URL)
        self.assertEqual(self.log(run, kind="label", target="https://github.com/example/project/pull/7").returncode, 0)
        one, two = self.lines(run)
        self.assertEqual(list(one), ["at", "helper", "kind", "target", "commit", "note"])
        self.assertRegex(one["at"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
        self.assertEqual((one["helper"], one["kind"], one["target"], one["commit"]), ("A-builder", "reply", URL, "abc1234"))
        self.assertEqual(list(two), ["at", "helper", "kind", "target"])

    def test_every_kind_is_accepted(self):
        run = self.run_folder()
        for kind in KINDS:
            self.assertEqual(self.log(run, kind=kind).returncode, 0, kind)
        self.assertEqual([line["kind"] for line in self.lines(run)], list(KINDS))

    def test_a_bad_line_is_not_written(self):
        run = self.run_folder()
        self.assertEqual(self.log(run, kind="push").returncode, 2)
        self.assertEqual(self.log(run, target="pull request 7").returncode, 2)
        self.assertEqual(self.log(run, "--commit", "HEAD").returncode, 2)
        self.assertEqual(self.log(run / "missing").returncode, 2)
        bare = self.folder()
        self.assertEqual(self.log(bare).returncode, 2)
        self.assertFalse((bare / "github-writes.jsonl").exists())
        self.assertFalse((run / "github-writes.jsonl").exists())

    def test_a_log_that_cannot_be_written_exits_2(self):
        run = self.run_folder()
        (run / "github-writes.jsonl").mkdir()
        result = self.log(run)
        self.assertEqual((result.returncode, result.stdout), (2, ""))
        self.assertIn("cannot write github-writes.jsonl", result.stderr)

    def test_a_short_write_exits_2_and_the_next_entry_stays_whole(self):
        run = self.run_folder()
        script = load_script("github_writes")
        real = script.os.write
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(script.os, "write", lambda handle, data: real(handle, data[:30])), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = script.main(["log", "--run", str(run), "--helper", "A-builder", "--kind", "reply", "--target", URL])
        self.assertEqual((code, out.getvalue()), (2, ""))
        self.assertIn("only 30 of", err.getvalue())
        self.assertEqual(self.log(run).returncode, 0)
        lines = (run / "github-writes.jsonl").read_text(encoding="utf-8").splitlines()
        self.assertEqual((len(lines), json.loads(lines[1])["target"]), (2, URL))


class UnloggedTest(Base):
    def unlogged(self, run, text):
        return self.run_script("unlogged", "--run", str(run), stdin=text)

    def test_unlogged_names_each_url_that_the_log_does_not_hold(self):
        run = self.run_folder()
        other = "https://github.com/example/project/pull/7#discussion_r2"
        missing = self.unlogged(run, URL + "\n")
        self.assertEqual((missing.returncode, missing.stdout.strip()), (1, "unlogged: %s" % URL))
        self.log(run)
        result = self.unlogged(run, "%s\n\n%s\n%s\n" % (URL, other, other))
        self.assertEqual((result.returncode, result.stdout.strip()), (1, "unlogged: %s" % other))
        clean = self.unlogged(run, URL + "\n")
        self.assertEqual((clean.returncode, clean.stdout.strip()), (0, "all logged: 1"))

    def test_a_note_with_a_unicode_line_separator_keeps_the_log_readable(self):
        run = self.run_folder()
        self.assertEqual(self.log(run, "--note", "one\u2028two").returncode, 0)
        self.assertEqual([line["note"] for line in self.lines(run)], ["one\u2028two"])
        result = self.unlogged(run, URL + "\n")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_a_broken_line_is_named_and_the_rest_is_compared(self):
        run = self.run_folder()
        broken = "https://github.com/example/project/pull/7#discussion_r3"
        self.log(run)
        with open(run / "github-writes.jsonl", "ab") as log:
            log.write(b'{"kind": "reply"}\n{"target": "%s", "note": "\xc3"}\n' % broken.encode())
            log.write(b'{"target": "%s", "note": "\xc3' % broken.encode())
        after = "https://github.com/example/project/pull/7#discussion_r4"
        self.assertEqual(self.log(run, target=after).returncode, 0)
        result = self.unlogged(run, "%s\n%s\n%s\n" % (URL, broken, after))
        self.assertEqual((result.returncode, result.stdout.strip()), (1, "unlogged: %s" % broken))
        self.assertEqual(result.stderr.splitlines(), ["skipped: line 2 of github-writes.jsonl is broken",
                                                      "skipped: line 3 of github-writes.jsonl is broken",
                                                      "skipped: line 4 of github-writes.jsonl is broken"])

    def test_a_log_that_cannot_be_read_exits_2(self):
        run = self.run_folder()
        (run / "github-writes.jsonl").mkdir()
        result = self.unlogged(run, URL + "\n")
        self.assertEqual((result.returncode, result.stdout), (2, ""))
        self.assertIn("cannot read github-writes.jsonl", result.stderr)


TEMPLATES = ROOT / "plugins" / "ba-orchestration" / "skills" / "ba-orchestration-prepare" / "references" / "templates"


def section(path, heading):
    text = path.read_text(encoding="utf-8")
    return text.split("\n## %s\n" % heading, 1)[1].split("\n## ", 1)[0]


class RuleTextTest(unittest.TestCase):
    TOOL = 'python3 "<orchestration folder>/<project>/<run folder>/tools/scripts/github_writes.py" '
    RUN = '--run "<orchestration folder>/<project>/<run folder>"'

    def test_the_rules_hold_the_check_and_the_log(self):
        rules = TEMPLATES / "RULES.md"
        writes = section(rules, "GitHub writes (every helper and the orchestrator)")
        self.assertIn(self.TOOL + 'check-commit --repo "<your worktree>" --commit "<commit>" --branch "<branch>"', writes)
        self.assertIn(self.TOOL + "log " + self.RUN + ' --helper "<group>-<role>" --kind "<kind>" --target "<URL>"', writes)
        for kind in KINDS:
            self.assertIn("`%s`" % kind, writes)
        self.assertIn('run the commit check of "GitHub writes" below. The reply names the commit only when the check exits 0',
                      section(rules, "Rules for a builder"))

    def test_the_rules_act_on_the_words_that_the_script_prints(self):
        writes = section(TEMPLATES / "RULES.md", "GitHub writes (every helper and the orchestrator)")
        script = SCRIPT.read_text(encoding="utf-8")
        for words in ("is not on origin/", "is not a commit id", "is not one commit of this repository",
                      "origin has no branch"):
            self.assertIn("`%s`" % words, writes)
            self.assertIn(words, script)

    def test_both_orchestrator_forms_hold_the_same_section(self):
        main = section(TEMPLATES / "ORCHESTRATOR.main-branch.md", "GitHub writes")
        self.assertEqual(main, section(TEMPLATES / "ORCHESTRATOR.integration-branch.md", "GitHub writes"))
        self.assertIn(self.TOOL + "unlogged " + self.RUN, main)
        for words in ("issues/<number>/comments", "pulls/<number>/comments", "issues/<number>/events"):
            self.assertIn(words, main)
        self.assertIn("Match each line of the list to at most one line of `github-writes.jsonl`", main)
        self.assertIn("When a name repeats, match by time", main)
        self.assertIn("the kind `label` for a `labeled` event, or the kind `review-request` for a `review_requested` event", main)
        self.assertIn("Each line of the list that is left is a write that the log does not hold.", main)

    def test_the_retro_form_names_the_log(self):
        self.assertIn("`github-writes.jsonl`", section(TEMPLATES / "RETRO.md", "GitHub writes"))
        self.assertIn("each `skipped:` line", section(TEMPLATES / "RETRO.md", "GitHub writes"))


if __name__ == "__main__":
    unittest.main()
