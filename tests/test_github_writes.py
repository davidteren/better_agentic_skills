"""Check the commit check and the GitHub write log (plugins/ba-orchestration/scripts/github_writes.py)."""

import contextlib
import io
import json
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

    def test_with_posts_the_line_of_an_edit_does_not_stand_in_for_the_post(self):
        for kind in KINDS:
            with self.subTest(kind=kind):
                run = self.run_folder()
                self.log(run, kind=kind)
                self.assertEqual(self.unlogged(run, URL + "\n").returncode, 0)
                posts = self.run_script("unlogged", "--run", str(run), "--posts", stdin=URL + "\n")
                self.assertEqual(posts.returncode, 0 if kind in ("comment", "reply", "review-request") else 1)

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


class CompareTest(Base):
    """compare, with the answers of gh in place of GitHub."""

    ITEM = "https://github.com/example/project/issues/3"
    PULL = "https://github.com/example/project/pull/7"
    SINCE, BEFORE, AFTER = "2026-01-02T00:00:00Z", "2026-01-01T00:00:00Z", "2026-01-03T00:00:00Z"
    ME, OTHER = {"login": "me"}, {"login": "other"}

    def setUp(self):
        self.script = load_script("github_writes")
        self.run_path = self.run_folder()

    @staticmethod
    def part(*nodes, total=None):
        return {"totalCount": len(nodes) if total is None else total, "nodes": list(nodes)}

    def item(self, **values):
        return {"__typename": "Issue", "url": self.ITEM, "createdAt": self.BEFORE, "author": self.ME,
                "userContentEdits": self.part(), "timelineItems": self.part(), "comments": self.part(), **values}

    def pull(self, **values):
        return self.item(**{"__typename": "PullRequest", "url": self.PULL, "mergedAt": None, "mergedBy": None,
                            "reviews": self.part(), "reviewThreads": self.part(), **values})

    def text(self, url, **values):
        return {"url": url, "createdAt": self.BEFORE, "submittedAt": self.BEFORE, "state": "COMMENTED", "body": "",
                "author": self.ME, "lastEditedAt": None, "editor": None, **values}

    def event(self, kind, **values):
        return {"__typename": kind, "createdAt": self.AFTER, "actor": self.ME, **values}

    @staticmethod
    def page(*items, count=None, after=None):
        return json.dumps({"data": {"search": {
            "issueCount": len(items) if count is None else count, "nodes": list(items),
            "pageInfo": {"hasNextPage": bool(after), "endCursor": after}}}})

    def compare(self, *pages, since=SINCE, repo="Example/project"):
        answers = [(0, "me\n", ""), (0, "example/project\n", ""),
                   *(page if isinstance(page, tuple) else (0, page, "") for page in pages)]
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(self.script, "run_gh", side_effect=answers) as self.gh, \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = self.script.main(["compare", "--run", str(self.run_path), "--repo", repo,
                                     "--since", since])
        return code, out.getvalue().splitlines(), err.getvalue().splitlines()

    def test_each_kind_of_write_is_named_until_the_log_holds_it(self):
        issue = self.item(
            createdAt=self.AFTER,
            timelineItems=self.part(self.event("LabeledEvent", label={"name": "bug"}),
                                    self.event("LabeledEvent", label={"name": "documentation"})),
            comments=self.part(self.text(self.ITEM + "#issuecomment-1", createdAt=self.AFTER)))
        pull = self.pull(
            createdAt=self.AFTER, mergedAt=self.AFTER, mergedBy=self.ME,
            reviews=self.part(
                self.text(self.PULL + "#pullrequestreview-1", submittedAt=self.AFTER, body="Looks good"),
                self.text(self.PULL + "#pullrequestreview-2", submittedAt=self.AFTER, state="APPROVED")))
        writes = [("issue", self.ITEM, None), ("label", self.ITEM, "bug"), ("label", self.ITEM, "documentation"),
                  ("comment", self.ITEM + "#issuecomment-1", None), ("pull-request", self.PULL, None),
                  ("merge", self.PULL, None), ("comment", self.PULL + "#pullrequestreview-1", None),
                  ("comment", self.PULL + "#pullrequestreview-2", None)]
        lines = ["unlogged: %s %s%s" % (kind, url, " (%s)" % note if note else "") for kind, url, note in writes]
        self.assertEqual(self.compare(self.page(issue, pull)), (1, lines, []))
        for number, (kind, url, note) in enumerate(writes, 1):
            self.assertEqual(self.log(self.run_path, *(["--note", note] if note else []), kind=kind,
                                      target=url).returncode, 0)
            code, out, err = self.compare(self.page(issue, pull))
            with self.subTest(logged=number):
                self.assertEqual((code, out, err), (1, lines[number:], []) if lines[number:]
                                 else (0, ["all logged: 8"], []))

    def test_an_edit_is_named_once_with_the_address_of_the_text(self):
        edited = {"lastEditedAt": self.AFTER, "editor": self.ME}
        body = self.part({"editedAt": self.AFTER, "editor": self.ME}, {"editedAt": self.AFTER, "editor": self.ME})
        items = [
            (self.item(userContentEdits=body, timelineItems=self.part(self.event("RenamedTitleEvent"))), self.ITEM),
            (self.item(timelineItems=self.part(self.event("RenamedTitleEvent"))), self.ITEM),
            (self.item(comments=self.part(self.text(self.ITEM + "#issuecomment-1", **edited))),
             self.ITEM + "#issuecomment-1"),
            (self.pull(comments=self.part(self.text(self.PULL + "#issuecomment-2", **edited))),
             self.PULL + "#issuecomment-2"),
            (self.pull(reviews=self.part(self.text(self.PULL + "#pullrequestreview-1", **edited))),
             self.PULL + "#pullrequestreview-1"),
            (self.pull(reviewThreads=self.part({"comments": self.part(
                self.text(self.PULL + "#discussion_r1", **edited))})), self.PULL + "#discussion_r1"),
        ]
        for item, url in items:
            with self.subTest(url=url):
                self.assertEqual(self.compare(self.page(item)), (1, ["unlogged: edit " + url], []))

    def test_what_is_no_write_of_the_account_in_the_run_is_left_out(self):
        first_text = self.part({"editedAt": self.AFTER, "editor": self.ME})
        items = {
            "before the start": self.pull(
                mergedAt=self.BEFORE, mergedBy=self.ME,
                userContentEdits=self.part({"editedAt": "2026-01-01T12:00:00Z", "editor": self.ME}),
                timelineItems=self.part(self.event("RenamedTitleEvent", createdAt=self.BEFORE)),
                reviews=self.part(self.text(self.PULL + "#pullrequestreview-1", body="Text"))),
            "on an issue, before the start": self.item(
                timelineItems=self.part(self.event("LabeledEvent", createdAt=self.BEFORE, label={"name": "bug"})),
                comments=self.part(self.text(self.ITEM + "#issuecomment-1", lastEditedAt=self.BEFORE,
                                             editor=self.ME))),
            "another account": self.pull(
                createdAt=self.AFTER, author=self.OTHER, mergedAt=self.AFTER, mergedBy=self.OTHER,
                userContentEdits=self.part({"editedAt": self.AFTER, "editor": self.OTHER}),
                timelineItems=self.part(self.event("RenamedTitleEvent", actor=self.OTHER)),
                comments=self.part(self.text(self.PULL + "#issuecomment-1", lastEditedAt=self.AFTER,
                                             editor=self.OTHER))),
            "an account that is gone": self.pull(createdAt=self.AFTER, author=None),
            "the review of a reply": self.pull(
                reviews=self.part(self.text(self.PULL + "#pullrequestreview-2", submittedAt=self.AFTER))),
            "a review that is not sent": self.pull(
                reviews=self.part(self.text(self.PULL + "#pullrequestreview-3", submittedAt=None, body="Text",
                                            state="PENDING"))),
        }
        for name, item in items.items():
            with self.subTest(name):
                self.assertEqual(self.compare(self.page(item)), (0, ["all logged: 0"], []))
        created = self.item(createdAt=self.AFTER, author=self.OTHER, userContentEdits=first_text)
        self.assertEqual(self.compare(self.page(created)), (0, ["all logged: 0"], []),
                         "the entry for the text at the creation is no edit")

    def test_a_write_at_the_start_time_counts(self):
        self.assertEqual(self.compare(self.page(self.item(createdAt=self.SINCE))),
                         (1, ["unlogged: issue " + self.ITEM], []))

    def test_a_line_of_another_kind_or_label_does_not_hide_a_write(self):
        merged = self.pull(mergedAt=self.AFTER, mergedBy=self.ME)
        self.log(self.run_path, "--note", "bug", kind="label", target=self.PULL)
        self.assertEqual(self.compare(self.page(merged)), (1, ["unlogged: merge " + self.PULL], []))
        self.log(self.run_path, "--note", "bug", kind="label", target=self.ITEM)
        labelled = self.item(timelineItems=self.part(self.event("LabeledEvent", label={"name": "documentation"})))
        self.assertEqual(self.compare(self.page(labelled)),
                         (1, ["unlogged: label %s (documentation)" % self.ITEM], []))

    def test_a_label_that_was_set_two_times_needs_two_lines(self):
        labelled = self.event("LabeledEvent", label={"name": "bug"})
        page = self.page(self.item(timelineItems=self.part(labelled, labelled)))
        line = "unlogged: label %s (bug)" % self.ITEM
        for lines, answer in ((0, (1, [line, line], [])), (1, (1, [line], [])), (2, (0, ["all logged: 2"], []))):
            with self.subTest(lines=lines):
                if lines:
                    self.log(self.run_path, "--note", "bug", kind="label", target=self.ITEM)
                self.assertEqual(self.compare(page), answer)

    def test_an_item_on_two_pages_of_the_search_is_read_once(self):
        item = self.item(timelineItems=self.part(self.event("LabeledEvent", label={"name": "bug"})))
        self.log(self.run_path, "--note", "bug", kind="label", target=self.ITEM)
        self.assertEqual(self.compare(self.page(item, count=1, after="next"), self.page(item, count=1)),
                         (0, ["all logged: 1"], []))
        # The second copy must not hide that another item is missing.
        code, out, err = self.compare(self.page(item, count=2, after="next"), self.page(item, count=2))
        self.assertEqual((code, len(err)), (0, 1))
        self.assertIn("logged, in the part that was read: 1", out)
        self.assertIn("the search gave 1 of 2 issues and pull requests", err[0])

    def test_a_comment_can_stand_in_the_log_as_a_reply_or_a_review_request(self):
        url = self.ITEM + "#issuecomment-1"
        page = self.page(self.item(comments=self.part(self.text(url, createdAt=self.AFTER))))
        for kind in ("reply", "review-request"):
            with self.subTest(kind=kind):
                self.run_path = self.run_folder()
                self.log(self.run_path, "--note", "a reviewer", kind=kind, target=url)
                self.assertEqual(self.compare(page), (0, ["all logged: 1"], []))

    def test_every_page_of_the_search_is_read(self):
        first = self.page(self.item(createdAt=self.AFTER), count=2, after="next")
        second = self.page(self.pull(createdAt=self.AFTER), count=2)
        self.assertEqual(self.compare(first, second),
                         (1, ["unlogged: issue " + self.ITEM, "unlogged: pull-request " + self.PULL], []))
        self.assertIn("search=repo:example/project updated:>=" + self.SINCE, self.gh.call_args_list[2].args[0])
        self.assertNotIn("after=next", self.gh.call_args_list[2].args[0])
        self.assertIn("after=next", self.gh.call_args_list[3].args[0])

    def test_a_list_that_is_not_complete_is_named(self):
        thread = {"comments": self.part(self.text(self.PULL + "#discussion_r1"), total=101)}
        pull = self.pull(reviewThreads=self.part(thread, total=150), comments=self.part(total=102))
        code, out, err = self.compare(self.page(pull, count=1200))
        self.assertEqual((code, out), (0, ["logged, in the part that was read: 0"]))
        self.assertEqual(sorted(err), ["cut: %s: read 0 of 102 comments" % self.PULL,
                                       "cut: %s: read 1 of 101 comments" % self.PULL,
                                       "cut: %s: read 1 of 150 reviewThreads" % self.PULL,
                                       "cut: the search gave 1 of 1200 issues and pull requests"])

    def test_the_query_asks_for_each_field_that_the_comparison_reads(self):
        def inside(text, name):
            """Return the text in the braces after the field name, which has no alias."""
            found = re.search(r"(?<!: )\b%s\b(?!:)[^{}]*\{" % name, text)
            self.assertIsNotNone(found, "the query does not ask for " + name)
            depth, end = 1, found.end()
            while depth:
                depth += {"{": 1, "}": -1}.get(text[end], 0)
                end += 1
            return text[found.end():end - 1]

        edit = "url lastEditedAt editor"
        lists = {"userContentEdits": "editedAt editor", "timelineItems": "event"}
        query = self.script.CHANGED
        for kind, fields, extra in (
                ("Issue", "url createdAt author", {"comments": edit + " createdAt author"}),
                ("PullRequest", "url createdAt author mergedAt mergedBy",
                 {"comments": edit, "reviews": edit + " state body submittedAt author",
                  "reviewThreads": "comments"})):
            item = inside(query, "on " + kind)
            for name, words in {"": fields, **lists, **extra}.items():
                part = inside(item, name) if name else item
                for word in words.split() + (["totalCount", "nodes"] if name else []):
                    with self.subTest(kind=kind, part=name, field=word):
                        self.assertRegex(part, r"\b%s\b" % word)
            self.assertIn("RENAMED_TITLE_EVENT", item)
            self.assertEqual("LABELED_EVENT" in item, kind == "Issue")
        replies = inside(inside(inside(query, "on PullRequest"), "reviewThreads"), "comments")
        for word in edit.split():
            self.assertRegex(replies, r"\b%s\b" % word)

    def test_the_count_of_events_is_the_filtered_count(self):
        self.assertEqual(self.script.CHANGED.count("totalCount: filteredCount"), 2)

    def test_no_change_since_the_start(self):
        self.assertEqual(self.compare(self.page()), (0, ["all logged: 0"], []))

    def test_a_broken_line_of_the_log_is_named(self):
        (self.run_path / "github-writes.jsonl").write_text('{"kind": "issue"}\n', encoding="utf-8")
        self.log(self.run_path, kind="issue", target=self.ITEM)
        self.assertEqual(self.compare(self.page(self.item(createdAt=self.AFTER))),
                         (0, ["all logged: 1"], ["skipped: line 1 of github-writes.jsonl is broken"]))

    def test_a_comparison_that_did_not_run_exits_2(self):
        no_access = (1, "", "gh: Not Found (HTTP 404)")
        for name, pages, message in (
                ("gh failed", [no_access], "error: gh api graphql failed: gh: Not Found (HTTP 404)"),
                ("no answer", [(0, "", "")], "error: gh api graphql gave no answer"),
                ("not JSON", ["<html>"], "error: GitHub gave an answer in another form: "),
                ("another form", ['{"data": null}'], "error: GitHub gave an answer in another form: "),
                ("no cursor", [json.dumps({"data": {"search": {
                    "issueCount": 2, "nodes": [], "pageInfo": {"hasNextPage": True, "endCursor": None}}}})],
                 "error: GitHub gave no cursor for the next page of the search"),
                ("the second page", [self.page(self.item(createdAt=self.AFTER), count=2, after="next"), no_access],
                 "error: gh api graphql failed: ")):
            with self.subTest(name):
                code, out, err = self.compare(*pages)
                self.assertEqual((code, out, len(err)), (2, [], 1))
                self.assertTrue(err[0].startswith(message), err[0])

    def test_a_repository_that_does_not_exist_exits_2(self):
        with mock.patch.object(self.script, "run_gh", side_effect=[(0, "me\n", ""), (1, "", "gh: Not Found")]), \
                contextlib.redirect_stderr(io.StringIO()) as err:
            code = self.script.main(["compare", "--run", str(self.run_path), "--repo", "example/none",
                                     "--since", self.SINCE])
        self.assertEqual((code, err.getvalue()), (2, "error: gh api repos/example/none failed: gh: Not Found\n"))

    def test_a_time_with_no_zero_in_front_is_read_as_a_time(self):
        page = self.page(self.item(createdAt="2026-01-02T08:00:00Z"))
        self.assertEqual(self.compare(page, since="2026-01-02T7:00:00Z"), (1, ["unlogged: issue " + self.ITEM], []))
        self.assertIn("search=repo:example/project updated:>=2026-01-02T07:00:00Z", self.gh.call_args.args[0])

    def test_a_folder_as_the_repository_asks_nothing(self):
        for repo in ("project", "~/Projects/example/project", ""):
            with self.subTest(repo=repo):
                code, out, err = self.compare(repo=repo)
                self.assertEqual((code, out, self.gh.call_count), (2, [], 0))
                self.assertIn("--repo is <owner>/<name> on GitHub, not a folder", err[0])

    def test_a_time_in_another_form_asks_nothing(self):
        for since in ("2026-01-02", "2026-01-02T00:00:00+02:00", ""):
            with self.subTest(since=since):
                code, out, err = self.compare(since=since)
                self.assertEqual((code, out, self.gh.call_count), (2, [], 0))
                self.assertIn("--since is not a UTC time", err[0])

    def test_a_folder_that_is_no_run_and_a_log_that_cannot_be_read_ask_nothing(self):
        (self.run_path / "github-writes.jsonl").mkdir()
        code, out, err = self.compare()
        self.assertEqual((code, out, self.gh.call_count), (2, [], 0))
        self.assertIn("cannot read github-writes.jsonl", err[0])
        self.run_path = self.folder()
        self.assertEqual((self.compare()[0], self.gh.call_count), (2, 0))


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
        self.assertIn(self.TOOL + "unlogged --posts " + self.RUN, main)
        for words in ("issues/<number>/comments", "pulls/<number>/comments", "issues/<number>/events"):
            self.assertIn(words, main)
        self.assertIn("Match each line of the list to at most one line of `github-writes.jsonl`", main)
        self.assertIn("When a name repeats, match by time", main)
        self.assertIn("the kind `label` for a `labeled` event, or the kind `review-request` for a `review_requested` event", main)
        self.assertIn("Each line of the list that is left is a write that the log does not hold.", main)

    def test_the_other_writes_of_the_account_are_compared(self):
        for name in ("ORCHESTRATOR.main-branch.md", "ORCHESTRATOR.integration-branch.md"):
            with self.subTest(file=name):
                text = section(TEMPLATES / name, "GitHub writes")
                self.assertIn(self.TOOL + "compare " + self.RUN + ' --repo "<owner>/<repo>" --since "<start>"', text)
                self.assertIn("once for each repository that the run wrote to", text)
                self.assertIn("`<start>` is the earliest time in `STATE.md`, in UTC", text)
                self.assertIn('write "not compared, no start time" in the retro and do not run the command.', text)
                self.assertIn("that `WORKLIST.md`, the log or a file in `reports/` names", text)
                self.assertIn("Exit 0: the log holds each write that was read.", text)
                self.assertIn('"on an item of this run"', text)
                self.assertIn('or "on another item"', text)
                self.assertIn("A `cut:` line names a list that GitHub did not give in full", text)
                self.assertIn('the comparison did not run. Write "not compared" and the error in the retro.', text)
        rules = section(TEMPLATES / "RULES.md", "GitHub writes (every helper and the orchestrator)")
        self.assertIn("For an edit, give the URL of the thing that changed: the pull request, the issue, the comment, the "
                      "reply or the review.", rules)
        self.assertIn("The text of a review has the kind `comment`, with the URL of the review.", rules)
        retro = section(TEMPLATES / "RETRO.md", "GitHub writes")
        for words in ("on an item of this run", "On another item, where the owner or another session can be the writer",
                      "each `cut:` line", "prepared before version 0.11.6",
                      'When `compare` did not run, neither of these two is "none".',
                      "Never compared: a close, a reopen"):
            self.assertIn(words, retro)

    def test_the_retro_form_names_the_log(self):
        self.assertIn("`github-writes.jsonl`", section(TEMPLATES / "RETRO.md", "GitHub writes"))
        self.assertIn("each `skipped:` line", section(TEMPLATES / "RETRO.md", "GitHub writes"))


if __name__ == "__main__":
    unittest.main()
