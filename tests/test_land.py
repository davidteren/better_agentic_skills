"""Check the landing script (plugins/ba-orchestration/scripts/land.py). No test calls GitHub."""

import contextlib
import io
import itertools
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from script_loader import SCRIPTS, load_script  # noqa: E402

land = load_script("land")
REAL_SCRIPT = land.run_script
REPO = "example/project"
PASS = (0, "pass: the gate record is complete")
BROKEN = (1, "refused: the record names no cubic-loop lens")
THREAD_IDS = itertools.count(1)
URL = "https://github.com/example/project/pull/1#issuecomment-1"


def git(cwd, *args):
    result = subprocess.run(["git", "-c", "init.templateDir=", "-C", str(cwd), *args], capture_output=True, text=True)
    if result.returncode != 0:
        raise AssertionError("%s\n%s" % (" ".join(args), result.stderr))
    return result.stdout.strip()


def git_version():
    found = re.search(r"(\d+)\.(\d+)", subprocess.run(["git", "--version"], capture_output=True, text=True).stdout)
    return (int(found.group(1)), int(found.group(2))) if found else (0, 0)


class Project:
    """A bare origin, one clone of it, a run folder, and the answers of gh and of the gate for its pull requests."""

    def __init__(self, root):
        self.origin, self.work, self.run = root / "origin.git", root / "work", root / "run"
        self.run.mkdir()
        (self.run / "WORKLIST.md").write_text("", encoding="utf-8")
        self.origin.mkdir()
        git(self.origin, "init", "--bare", "--quiet")
        git(self.origin, "symbolic-ref", "HEAD", "refs/heads/main")
        git(root, "clone", "--quiet", str(self.origin), str(self.work))
        for key, value in (("user.email", "test@example.com"), ("user.name", "Test"), ("commit.gpgsign", "false")):
            git(self.work, "config", key, value)
        git(self.work, "checkout", "--quiet", "-b", "main")
        self.commit("base.txt", "base")
        git(self.work, "push", "--quiet", "origin", "main")
        self.prs, self.threads, self.thread_pages, self.gates = {}, [], None, {}
        self.bodies, self.body_batches, self.comment_pages = {}, [], {}
        self.comments, self.code_comments, self.reviews = [], [], []
        self.github_main = None
        self.bot_reviews = {}
        self.login, self.gh_fails, self.lost_threads = "owner", False, 0
        self.queue, self.merge_commit, self.deletes_branch = False, True, False

    def commit(self, name, text):
        (self.work / name).write_text(text + "\n", encoding="utf-8")
        git(self.work, "add", name)
        git(self.work, "commit", "--quiet", "-m", text)
        return git(self.work, "rev-parse", "HEAD")

    def push(self, branch):
        git(self.work, "push", "--quiet", "origin", branch)
        return git(self.work, "rev-parse", branch)

    def branch(self, name, start, file):
        git(self.work, "checkout", "--quiet", "-b", name, start)
        self.commit(file, name)
        return self.push(name)

    def pr(self, number, branch, base="main", **more):
        self.prs[number] = {
            "number": number, "title": "Change %d" % number, "url": "https://github.com/%s/pull/%d" % (REPO, number),
            "state": "OPEN", "isDraft": False, "isCrossRepository": False, "baseRefName": base, "headRefName": branch,
            "headRefOid": git(self.work, "rev-parse", branch), "files": [{"path": branch.replace("/", "-") + ".txt"}],
            "changedFiles": 1, "reviewDecision": "",
            "mergeable": "MERGEABLE", "mergeCommit": None,
            "statusCheckRollup": [{"__typename": "CheckRun", "name": "test", "status": "COMPLETED",
                                   "conclusion": "SUCCESS"}],
            **more}

    def merge(self, number, squash=False):
        """Merge the branch of a pull request into main and push, as GitHub does."""
        branch = self.prs[number]["headRefName"]
        git(self.work, "checkout", "--quiet", "main")
        if squash:
            git(self.work, "merge", "--quiet", "--squash", branch)
            git(self.work, "commit", "--quiet", "-m", "Squash #%d" % number)
        else:
            git(self.work, "merge", "--quiet", "--no-ff", "-m", "Merge #%d" % number, branch)
        self.prs[number].update(state="MERGED", mergeCommit={"oid": self.push("main")})

    def split_comments(self, discussion, after):
        comments = discussion["comments"]
        nodes = comments["nodes"]
        comments.update(nodes=nodes[:after], pageInfo={"hasNextPage": True, "endCursor": "next"})
        self.comment_pages[discussion["id"], "next"] = {
            "totalCount": len(nodes), "pageInfo": {"hasNextPage": False}, "nodes": nodes[after:]}

    def gh(self, args):
        if self.gh_fails:
            return 1, "", "HTTP 502"
        if args[:2] == ["pr", "view"]:
            pr = self.prs.get(int(args[2]))
            return (0, json.dumps(pr), "") if pr else (1, "", "no pull request found")
        if args[:2] == ["api", "graphql"]:
            fields = dict(arg.split("=", 1) for arg in args if "=" in arg)
            if "ids[]" in fields:
                ids = [arg.split("=", 1)[1] for arg in args if arg.startswith("ids[]=")]
                self.body_batches.append(ids)
                # Make a caller match bodies by ID, even with missing nodes.
                nodes = [{"id": key, "body": self.bodies[key]} if self.bodies[key] is not None else None
                         for key in reversed(ids)]
                return 0, json.dumps({"data": {"nodes": nodes}}), ""
            if "id" in fields:
                page = self.comment_pages[fields["id"], fields["after"]]
                return 0, json.dumps({"data": {"node": {"comments": page}}}), ""
            pages = self.thread_pages or [self.threads]
            index = int(fields.get("after", 0))
            info = {"hasNextPage": index + 1 < len(pages), "endCursor": str(index + 1)}
            data = {"viewer": {"login": self.login},
                    "repository": {"mergeCommitAllowed": self.merge_commit, "deleteBranchOnMerge": self.deletes_branch,
                                   "pullRequest": {"isMergeQueueEnabled": self.queue, "reviewThreads": {
                        "totalCount": sum(map(len, pages)) + self.lost_threads, "pageInfo": info,
                        "nodes": pages[index]}}}}
            return 0, json.dumps({"data": data}), ""
        if args[:2] == ["api", "user"]:
            return 0, self.login + "\n", ""
        if args[0] == "api" and args[1].startswith("repos/%s/git/ref/heads/" % REPO):
            branch = args[1].split("/heads/", 1)[1]
            commit = self.github_main or git(self.origin, "rev-parse", "refs/heads/" + branch)
            return 0, json.dumps({"ref": "refs/heads/" + branch, "object": {"type": "commit", "sha": commit}}), ""
        if args[:2] == ["api", "--paginate"] and "commit_id" in args[-1]:
            rows = self.bot_reviews.get(int(args[2].split("/")[-2]), [])
            return 0, "".join(json.dumps(row) + "\n" for row in rows), ""
        if args[:2] == ["api", "--paginate"]:
            path = args[2].split("?")[0]
            rows = {"issues/1/comments": self.comments, "pulls/1/comments": self.code_comments,
                    "pulls/1/reviews": self.reviews}[path[len("repos/%s/" % REPO):]]
            return 0, "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), ""
        return 1, "", "a gh call that no test expects"

    def script(self, name, args):
        """The gate answers from self.gates. With self.gates None, and for every other script, the real script runs."""
        if name != "gate_record.py" or self.gates is None:
            return REAL_SCRIPT(name, args)
        commit = args[args.index("--commit") + 1]
        code, line = self.gates.get(commit, (1, "refused: no gate record names the commit %s in gates" % commit))
        return code, "folder: gates\n%s\n" % line, "error: the gate broke\n" if code == 2 else ""


def thread(*authors, resolved=False, resolver=None, bot=None, state="SUBMITTED"):
    def actor(name):
        if not name:
            return None
        kind = "Bot" if name == bot else "User"
        return {"id": kind + "-" + name, "login": name, "__typename": kind}

    thread_id = "thread%d" % next(THREAD_IDS)
    nodes = [{"id": "%s-c%d" % (thread_id, index), "url": URL, "state": "SUBMITTED", "author": actor(author)}
             for index, author in enumerate(authors)]
    nodes[-1]["state"] = state
    closed_by = {"id": "User-" + resolver, "login": resolver} if resolver else None
    return {"id": thread_id, "isResolved": resolved, "resolvedBy": closed_by,
            "comments": {"totalCount": len(nodes), "nodes": nodes, "pageInfo": {"hasNextPage": False}}}


class Base(unittest.TestCase):
    def setUp(self):
        root = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, str(root), True)
        self.p = Project(root)
        # Each head commit of these tests is new. The tests of the wait set the real limit back.
        for name, fake in (("run_gh", self.p.gh), ("run_script", self.p.script), ("SETTLE_SECONDS", 0)):
            patcher = mock.patch.object(land, name, fake)
            patcher.start()
            self.addCleanup(patcher.stop)

    def land(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = land.main([str(arg) for arg in args])
        return code, out.getvalue(), err.getvalue()

    def plan(self, *numbers, repo=REPO):
        args = ["plan", "--run", self.p.run, "--repo", repo]
        for number in numbers:
            args += ["--pr", number]
        return self.land(*args)

    def status(self, number, *more):
        return self.land("status", "--run", self.p.run, "--repo", REPO, "--checkout", self.p.work, "--pr", number,
                         *more)

    def verify(self, number, *more):
        return self.land("verify", "--run", self.p.run, "--repo", REPO, "--checkout", self.p.work, "--pr", number,
                         *more)

    def stack(self):
        """#1 on main, #2 on the branch of #1."""
        first = self.p.branch("feat/a", "main", "a.txt")
        self.p.pr(1, "feat/a")
        second = self.p.branch("feat/b", "feat/a", "b.txt")
        self.p.pr(2, "feat/b", base="feat/a")
        return first, second

    def one(self):
        """One pull request on main, planned, with a gate record that passes."""
        head = self.p.branch("feat/a", "main", "a.txt")
        self.p.pr(1, "feat/a")
        self.assertEqual(self.plan(1)[0], 0)
        self.p.gates[head] = PASS
        return head

    def main_moves(self, name="other.txt"):
        git(self.p.work, "checkout", "--quiet", "main")
        self.p.commit(name, "a change on main")
        return self.p.push("main")


class PlanTests(Base):
    def test_a_stack_in_order_writes_the_plan(self):
        first, second = self.stack()
        code, out, _ = self.plan(1, 2)
        self.assertEqual(code, 0, out)
        self.assertIn("order: #1 #2", out)
        plan = json.loads((self.p.run / "land" / "plan.json").read_text(encoding="utf-8"))
        self.assertEqual((plan["repo"], plan["main"]), (REPO, "main"))
        self.assertEqual([(entry["number"], entry["head"], entry["below"]) for entry in plan["order"]],
                         [(1, first, None), (2, second, 1)])

    def test_a_stack_in_the_wrong_order_is_refused_with_a_suggestion(self):
        self.stack()
        code, out, _ = self.plan(2, 1)
        self.assertEqual(code, 1)
        self.assertIn("refused: #2 must come after #1", out)
        self.assertIn("suggested: 1 2", out)
        self.assertFalse((self.p.run / "land" / "plan.json").exists())

    def test_a_base_outside_the_list_is_refused(self):
        self.stack()
        code, out, _ = self.plan(2)
        self.assertEqual(code, 1)
        self.assertIn("refused: #2 has the base feat/a", out)

    def test_a_closed_pull_request_and_a_fork_are_refused(self):
        self.stack()
        self.p.prs[1]["state"] = "CLOSED"
        self.p.prs[2].update(baseRefName="main", isCrossRepository=True)
        code, out, _ = self.plan(1, 2)
        self.assertEqual(code, 1)
        self.assertIn("refused: #1 is closed", out)
        self.assertIn("refused: #2 comes from a fork", out)

    def test_a_merged_pull_request_stays_in_the_plan(self):
        self.stack()
        self.p.merge(1)
        self.p.prs[2]["baseRefName"] = "main"
        code, out, _ = self.plan(1, 2)
        self.assertEqual(code, 0, out)
        self.assertIn("#1 MERGED", out)

    def test_shared_files_outside_a_stack_give_a_note(self):
        self.stack()
        self.p.branch("feat/c", "main", "c.txt")
        self.p.pr(3, "feat/c", files=[{"path": "feat-a.txt"}, {"path": "c.txt"}], changedFiles=2)
        code, out, _ = self.plan(1, 2, 3)
        self.assertEqual(code, 0, out)
        self.assertIn("note: #1 and #3 are not in one stack and both change: feat-a.txt.", out)
        self.assertNotIn("#1 and #2 are not", out)
        self.assertNotIn("only a part", out)

    def test_only_open_pull_requests_of_two_stacks_give_a_note(self):
        self.stack()
        for number in (1, 2):
            self.p.prs[number]["files"] = [{"path": "same.txt"}]
        self.assertNotIn("note:", self.plan(1, 2)[1])
        self.p.pr(3, "feat/a", state="MERGED", files=[{"path": "same.txt"}])
        self.assertNotIn("note:", self.plan(3, 1, 2)[1])

    def test_a_circle_is_refused_with_no_suggested_order(self):
        self.stack()
        self.p.prs[1]["baseRefName"] = "feat/b"
        code, out, _ = self.plan(1, 2)
        self.assertEqual(code, 1, out)
        self.assertNotIn("suggested:", out)

    def test_a_refused_plan_writes_no_file(self):
        self.stack()
        self.assertEqual(self.plan(2, 1)[0], 1)
        self.assertFalse((self.p.run / "land").exists())

    def test_a_plan_that_does_not_pass_leaves_no_older_plan(self):
        self.stack()
        path = self.p.run / "land" / "plan.json"
        for numbers, code in (((2, 1), 1), ((1, 9), 2)):
            with self.subTest(code=code):
                self.assertEqual(self.plan(1, 2)[0], 0)
                self.assertTrue(path.exists())
                self.assertEqual(self.plan(*numbers)[0], code)
                self.assertFalse(path.exists())

    def test_a_branch_name_that_is_not_safe_in_a_command_is_refused(self):
        self.p.branch("feat/a", "main", "a.txt")
        for name in ("a$(id)", "a`id`", "a'b", "a;b", "a\n", "-a"):
            for field in ("headRefName", "baseRefName"):
                with self.subTest(name=name, field=field):
                    self.p.pr(1, "feat/a")
                    self.p.prs[1][field] = name
                    code, out, _ = self.plan(1)
                    self.assertEqual(code, 1, out)
                    self.assertIn("refused: #1 has the branch %r. The name has a character" % name, out)
                    self.assertFalse((self.p.run / "land" / "plan.json").exists())
            code, _, err = self.land("plan", "--run", self.p.run, "--repo", REPO, "--main=" + name, "--pr", 1)
            self.assertEqual(code, 2)
            self.assertIn("the main branch %r has a character" % name, err)

    def test_a_plan_with_only_merged_pull_requests_is_written(self):
        self.p.branch("feat/a", "main", "a.txt")
        self.p.pr(1, "feat/a", state="MERGED")
        code, out, err = self.plan(1)
        self.assertEqual(code, 0, out + err)
        plan = json.loads((self.p.run / "land" / "plan.json").read_text(encoding="utf-8"))
        self.assertEqual(plan["order"][0]["state"], "MERGED")

    def test_a_cut_list_of_files_gives_a_note(self):
        self.stack()
        self.p.prs[1]["changedFiles"] = 101
        code, out, _ = self.plan(1, 2)
        self.assertEqual(code, 0, out)
        self.assertIn("note: GitHub gave only a part of the files of #1.", out)

    def test_a_pull_request_that_merged_into_another_branch_is_refused(self):
        self.stack()
        self.p.prs[2]["state"] = "MERGED"
        code, out, _ = self.plan(1, 2)
        self.assertEqual(code, 1)
        self.assertIn("refused: #2 merged into feat/a, not into main.", out)

    def test_two_open_pull_requests_with_one_head_branch_are_refused(self):
        self.stack()
        self.p.pr(3, "feat/a")
        code, out, _ = self.plan(1, 3, 2)
        self.assertEqual(code, 1)
        self.assertIn("refused: #1 and #3 have the same head branch feat/a.", out)

    def test_an_open_pull_request_wins_over_a_merged_one_with_the_same_branch(self):
        self.stack()
        self.p.pr(3, "feat/a", state="MERGED")
        code, out, _ = self.plan(1, 2, 3)
        self.assertEqual(code, 0, out)
        self.assertIn("feat/b into feat/a, on #1", out)

    def test_an_answer_with_a_part_missing_exits_2(self):
        self.stack()
        whole = self.p.prs[1]
        for field in ("isCrossRepository", "files", "changedFiles", "state", "headRefOid"):
            with self.subTest(field=field):
                self.p.prs[1] = {key: value for key, value in whole.items() if key != field}
                self.assertEqual(self.plan(1, 2)[0], 2)
                self.assertFalse((self.p.run / "land" / "plan.json").exists())

    def test_bad_input_and_a_gh_failure_exit_2(self):
        self.stack()
        code, _, err = self.plan(1, 2, repo=str(self.p.work))
        self.assertEqual(code, 2)
        self.assertIn("--checkout", err)
        self.assertEqual(self.plan(1, 1)[0], 2)
        self.assertEqual(self.plan(9)[0], 2)
        self.p.gh_fails = True
        code, _, err = self.plan(1, 2)
        self.assertEqual(code, 2)
        self.assertIn("HTTP 502", err)
        (self.p.run / "WORKLIST.md").unlink()
        self.assertEqual(self.plan(1, 2)[0], 2)

    def test_a_wrong_repo_leaves_no_old_plan(self):
        self.stack()
        self.assertEqual(self.plan(1, 2)[0], 0)
        self.assertEqual(self.plan(1, 2, repo="/a/folder")[0], 2)
        self.assertFalse((self.p.run / "land" / "plan.json").exists())


class StatusTests(Base):
    def test_ready(self):
        head = self.one()
        code, out, _ = self.status(1)
        self.assertEqual(code, 0, out)
        self.assertEqual(out.strip().splitlines()[-1], "ready: #1 at %s" % head)
        self.assertIn("gate: pass %s" % head, out)

    def test_no_plan_exits_2(self):
        self.stack()
        code, _, err = self.status(1)
        self.assertEqual(code, 2)
        self.assertIn("land.py plan", err)

    def test_the_next_one_waits_for_the_one_below(self):
        self.stack()
        self.plan(1, 2)
        code, out, _ = self.status(2)
        self.assertEqual(code, 1)
        self.assertIn("refused: #2 is not next: #1 comes first", out)

    def test_a_base_that_is_not_main_is_refused(self):
        self.stack()
        self.plan(1, 2)
        self.p.merge(1)
        code, out, _ = self.status(2)
        self.assertEqual(code, 1)
        self.assertIn("refused: #2 has the base feat/a. Set its base to main", out)

    def test_a_stack_needs_no_update_after_a_merge_commit(self):
        _, second = self.stack()
        self.plan(1, 2)
        self.p.merge(1)
        self.p.prs[2]["baseRefName"] = "main"
        self.p.gates[second] = PASS
        code, out, _ = self.status(2)
        self.assertEqual(code, 0, out)
        self.assertIn("ready: #2 at %s" % second, out)

    def test_a_change_on_main_asks_for_an_update(self):
        self.one()
        self.main_moves()
        code, out, _ = self.status(1)
        self.assertEqual(code, 1)
        self.assertIn("refused: #1 does not hold the last changes of main", out)

    @unittest.skipIf(git_version() < (2, 38), "git merge-tree --write-tree needs git 2.38")
    def test_a_clean_update_merge_keeps_the_gate_record(self):
        head = self.one()
        self.main_moves()
        git(self.p.work, "checkout", "--quiet", "feat/a")
        git(self.p.work, "merge", "--quiet", "--no-ff", "-m", "Merge main", "main")
        updated = self.p.push("feat/a")
        self.p.prs[1]["headRefOid"] = updated
        code, out, _ = self.status(1)
        self.assertEqual(code, 0, out)
        self.assertIn("gate: pass %s (the head adds only a clean merge of origin/main)" % head, out)
        self.assertIn("note: the head of #1 changed since the plan", out)
        self.assertEqual(out.strip().splitlines()[-1], "ready: #1 at %s" % updated)

    def test_a_merge_of_main_that_holds_another_change_needs_a_gate_record_of_its_own(self):
        self.one()
        self.main_moves()
        git(self.p.work, "checkout", "--quiet", "feat/a")
        git(self.p.work, "merge", "--quiet", "--no-ff", "--no-commit", "main")
        updated = self.p.commit("hidden.txt", "a change inside the merge")
        self.p.push("feat/a")
        self.p.prs[1]["headRefOid"] = updated
        code, out, _ = self.status(1)
        self.assertEqual(code, 1, out)
        self.assertIn("refused: #1 has no gate record for %s" % updated, out)

    def test_a_merge_of_a_branch_that_is_not_main_needs_a_gate_record_of_its_own(self):
        self.one()
        self.p.branch("feat/x", "feat/a", "x.txt")
        git(self.p.work, "checkout", "--quiet", "feat/a")
        git(self.p.work, "merge", "--quiet", "--no-ff", "-m", "Merge feat/x", "feat/x")
        updated = self.p.push("feat/a")
        self.p.prs[1]["headRefOid"] = updated
        code, out, _ = self.status(1)
        self.assertEqual(code, 1, out)
        self.assertIn("refused: #1 has no gate record for %s" % updated, out)

    def test_two_merge_bases_ask_for_an_update(self):
        first = self.one()
        # Each side adds the same file, so main has the same files as each merge base: a compare with one base is empty.
        git(self.p.work, "checkout", "--quiet", "main")
        self.p.commit("a.txt", "feat/a")
        git(self.p.work, "commit", "--quiet", "--amend", "-m", "The same file on main")
        on_main = git(self.p.work, "rev-parse", "HEAD")
        git(self.p.work, "merge", "--quiet", "--no-ff", "-m", "Merge the branch", first)
        self.p.push("main")
        git(self.p.work, "checkout", "--quiet", "feat/a")
        git(self.p.work, "merge", "--quiet", "--no-ff", "-m", "Merge main", on_main)
        head = self.p.push("feat/a")
        self.p.prs[1]["headRefOid"] = head
        self.p.gates[head] = PASS
        code, out, _ = self.status(1)
        self.assertEqual(code, 1, out)
        self.assertIn("refused: #1 does not hold the last changes of main", out)

    def test_a_merge_queue_and_no_merge_commits_are_refused(self):
        self.one()
        self.p.queue = True
        code, out, _ = self.status(1)
        self.assertEqual(code, 1, out)
        self.assertIn("refused: main has a merge queue.", out)
        self.p.queue, self.p.merge_commit = False, False
        code, out, _ = self.status(1)
        self.assertEqual(code, 1, out)
        self.assertIn("refused: the repository does not allow a merge commit", out)

    def test_a_merge_setting_that_is_not_known_exits_2(self):
        self.one()
        for name in ("queue", "merge_commit", "deletes_branch"):
            with self.subTest(name=name), mock.patch.object(self.p, name, None):
                code, _, err = self.status(1)
                self.assertEqual(code, 2)
                self.assertIn("did not give each merge setting", err)

    def test_a_repository_that_deletes_the_branch_gives_a_note(self):
        self.one()
        self.assertNotIn("deletes a head branch", self.status(1)[1])
        self.p.deletes_branch = True
        code, out, _ = self.status(1)
        self.assertEqual(code, 0, out)
        self.assertIn("note: the repository deletes a head branch after its merge, so GitHub deletes the branch "
                      "feat/a.", out)

    def test_a_merge_check_that_does_not_run_exits_2_and_a_conflict_does_not(self):
        """A record that fails can stand below the merge, so "not known" must not end in `ready`."""
        head = self.one()
        self.p.gates[head] = BROKEN
        self.main_moves()
        git(self.p.work, "checkout", "--quiet", "feat/a")
        git(self.p.work, "merge", "--quiet", "--no-ff", "-m", "Merge main", "main")
        self.p.prs[1]["headRefOid"] = self.p.push("feat/a")
        real = land.git
        for command, exit_code, expected in (
                ("--is-ancestor", 128, 2), ("--write-tree", 129, 2), ("--write-tree", 1, 0)):
            answer = subprocess.CompletedProcess([], exit_code, "", "fatal: broken")
            with self.subTest(command=command, exit_code=exit_code), mock.patch.object(
                    land, "git", lambda path, *args: answer if command in args else real(path, *args)):
                code, out, err = self.status(1, "--allow-missing-gate-record")
                self.assertEqual(code, expected, out + err)
                if expected == 2:
                    self.assertIn("fatal: broken", err)

    def test_a_pull_request_that_is_not_in_the_plan_exits_2(self):
        self.one()
        code, _, err = self.status(9)
        self.assertEqual(code, 2)
        self.assertIn("#9 is not in the plan. Run `land.py plan` again with it.", err)

    def test_a_git_command_that_fails_exits_2(self):
        self.one()
        real = land.git
        failed = subprocess.CompletedProcess([], 128, "", "fatal: broken")
        with mock.patch.object(land, "git", lambda path, *args: failed if "--all" in args else real(path, *args)):
            code, _, err = self.status(1)
        self.assertEqual(code, 2)
        self.assertIn("git merge-base failed: fatal: broken", err)

    def test_the_real_gate_record_of_a_stack_holds_after_the_merge_below_it(self):
        _, second = self.stack()
        self.plan(1, 2)
        args = ["write", "--repo", str(self.p.work), "--run", str(self.p.run), "--head", second, "--base", "feat/a",
                "--mode", "full", "--open", "0,0,0,0", "--model", "Model A", "--effort", "high", "--report", "gate.md"]
        for lens in ("ce-code-review", "fit-review", "cubic-loop"):
            args += ["--ran", lens + "=0,0,0,0"]
        code, out, err = REAL_SCRIPT("gate_record.py", args)
        self.assertEqual(code, 0, out + err)
        self.p.gates = None
        self.p.merge(1)
        self.p.prs[2]["baseRefName"] = "main"
        code, out, err = self.status(2)
        self.assertEqual(code, 0, out + err)
        self.assertIn("gate: pass %s" % second, out)

    def test_the_real_gate_script_refuses_a_head_that_no_lens_looked_at(self):
        # Issue #85: the judging lenses ran on the first commit, a fix followed, and cubic-loop is waived.
        first = self.p.branch("feat/a", "main", "a.txt")
        fix = self.p.commit("a.txt", "a fix that no lens looked at")
        self.p.push("feat/a")
        self.p.pr(1, "feat/a")
        self.assertEqual(self.plan(1)[0], 0)
        shared = ["--repo", str(self.p.work), "--run", str(self.p.run), "--base", "main", "--open", "0,0,0,0",
                  "--model", "Model A", "--effort", "high", "--report", "gate.md"]
        for more in (["--head", first, "--mode", "full", "--ran", "ce-code-review=0,0,0,0", "--ran", "fit-review=0,0,0,0"],
                     ["--head", fix, "--since", first, "--mode", "new-commits", "--skipped", "cubic-loop=waived"]):
            code, out, err = REAL_SCRIPT("gate_record.py", ["write"] + shared + more)
            self.assertEqual(code, 0, out + err)
        self.p.gates = None
        code, out, _ = self.status(1)
        self.assertEqual(code, 1)
        self.assertIn("no lens looked at this commit", out)

    def test_an_update_with_a_conflict_needs_a_gate_record_of_its_own(self):
        self.one()
        self.main_moves("a.txt")
        git(self.p.work, "checkout", "--quiet", "feat/a")
        subprocess.run(["git", "-C", str(self.p.work), "merge", "--no-ff", "main"], capture_output=True)
        updated = self.p.commit("a.txt", "the conflict, solved by hand")
        self.p.push("feat/a")
        self.p.prs[1]["headRefOid"] = updated
        code, out, _ = self.status(1)
        self.assertEqual(code, 1)
        self.assertIn("refused: #1 has no gate record for %s" % updated, out)

    def test_no_gate_record(self):
        head = self.one()
        del self.p.gates[head]
        code, out, _ = self.status(1)
        self.assertEqual(code, 1)
        self.assertIn("refused: #1 has no gate record for %s" % head, out)
        code, out, _ = self.status(1, "--allow-missing-gate-record")
        self.assertEqual(code, 0, out)
        self.assertIn("note: #1 merges with no gate record", out)

    def test_a_gate_record_that_fails_is_never_passed(self):
        head = self.one()
        self.p.gates[head] = BROKEN
        for more in ((), ("--allow-missing-gate-record",)):
            code, out, _ = self.status(1, *more)
            self.assertEqual(code, 1)
            self.assertIn("refused: the gate record of %s does not pass: the record names no cubic-loop lens" % head, out)
        self.p.gates[head] = (2, "")
        code, _, err = self.status(1)
        self.assertEqual(code, 2)
        self.assertIn("the gate broke", err)

    def test_a_record_that_fails_on_an_update_merge_is_not_passed_by_the_record_below_it(self):
        self.one()
        self.main_moves()
        git(self.p.work, "checkout", "--quiet", "feat/a")
        git(self.p.work, "merge", "--quiet", "--no-ff", "-m", "Merge main", "main")
        updated = self.p.push("feat/a")
        self.p.prs[1]["headRefOid"] = updated
        self.p.gates[updated] = BROKEN
        for more in ((), ("--allow-missing-gate-record",)):
            code, out, _ = self.status(1, *more)
            self.assertEqual(code, 1, out)
            self.assertIn("refused: the gate record of %s does not pass" % updated, out)
            self.assertNotIn("ready:", out)

    def test_a_skipped_lens_of_a_record_that_passes_is_a_note(self):
        head = self.one()
        self.p.gates[head] = (0, "skipped: cubic-loop: the tool is not installed")
        code, out, _ = self.status(1)
        self.assertEqual(code, 0, out)
        self.assertIn("note: gate: skipped: cubic-loop: the tool is not installed", out)
        self.assertEqual(out.strip().splitlines()[-1], "ready: #1 at %s" % head)

    def test_the_real_gate_script_says_no_record_in_the_words_this_script_looks_for(self):
        head = self.one()
        self.p.gates = None
        code, out, err = self.status(1)
        self.assertEqual(code, 1, out + err)
        self.assertIn("refused: #1 has no gate record for %s" % head, out)
        self.assertEqual(self.status(1, "--allow-missing-gate-record")[0], 0)

    def test_checks(self):
        self.one()
        self.p.prs[1]["statusCheckRollup"] = [
            {"__typename": "CheckRun", "name": "test", "status": "IN_PROGRESS", "conclusion": None},
            {"__typename": "CheckRun", "name": "lint", "status": "COMPLETED", "conclusion": "FAILURE"},
            {"__typename": "StatusContext", "context": "bot", "state": "PENDING"},
            {"__typename": "CheckRun", "name": "skipped", "status": "COMPLETED", "conclusion": "SKIPPED"}]
        code, out, _ = self.status(1)
        self.assertEqual(code, 1)
        self.assertIn("refused: #1 has failed checks: lint.", out)
        self.assertIn("refused: #1 waits for checks: test, bot.", out)
        self.assertIn("checks: 0 passed, 1 skipped, 2 wait, 1 failed\n", out)
        skipped = [{"__typename": "CheckRun", "name": "test", "status": "COMPLETED", "conclusion": conclusion}
                   for conclusion in ("SKIPPED", "NEUTRAL")]
        for rollup in ([], skipped):
            with self.subTest(rollup=rollup):
                self.p.prs[1]["statusCheckRollup"] = rollup
                code, out, _ = self.status(1)
                self.assertEqual(code, 0, out)
                self.assertIn("checks: 0 passed, %d skipped, 0 wait, 0 failed\n" % len(rollup), out)
                self.assertIn("note: #1 has no check that ran and passed on ", out)

    def test_threads(self):
        self.one()
        self.p.thread_pages = [[thread("reviewer", "owner"), thread("a-bot", resolved=True)], [thread("a-bot")]]
        code, out, _ = self.status(1)
        self.assertEqual(code, 1)
        self.assertIn("refused: #1 has review threads with no answer: 1. %s A thread that the same agent" % URL, out)
        self.assertIn("threads: 1 with no answer, of 3", out)
        self.p.thread_pages = [[thread("a-bot") for _ in range(7)]]
        self.assertIn("no answer: 7. %s and 2 more. A thread" % " ".join([URL] * 5), self.status(1)[1])
        self.p.thread_pages = [[thread("reviewer", "owner"), thread("a-bot", resolved=True)]]
        self.assertEqual(self.status(1)[0], 0)

    def test_a_reply_that_is_not_submitted_is_no_answer(self):
        self.one()
        self.p.threads = [thread("reviewer", "owner", state="PENDING")]
        code, out, _ = self.status(1)
        self.assertEqual(code, 1)
        self.assertIn("refused: #1 has review threads with no answer: 1.", out)

    def test_a_thread_with_one_comment_of_this_account_is_open(self):
        self.one()
        self.p.threads = [thread("owner")]
        code, out, _ = self.status(1)
        self.assertEqual(code, 1)
        self.assertIn("refused: #1 has review threads with no answer: 1. %s A thread that the same agent" % URL, out)
        self.assertNotIn("ready:", out)
        self.p.threads = [thread("reviewer", "owner")]
        self.assertEqual(self.status(1)[0], 0)

    def test_two_comments_from_the_opener_need_a_different_agent(self):
        self.one()
        self.p.threads = [thread("owner", "owner")]
        opening, answer = self.p.threads[0]["comments"]["nodes"]
        for first, reply, expected in (
                ("A test is missing.", "Also here.", 1),
                ("A test is missing.", "**Note:** Also here.", 1),
                ("A test is missing.", "**Claude**'s test also fails.", 1),
                ("A test is missing.", "**Claude** might know.", 1),
                ("A test is missing.", "See **Claude:** above.", 1),
                ("A test is missing.", "**Claude:**", 1),
                ("**Claude**: A test is missing.", "**Claude:** Also here.", 1),
                ("**Claude:** A test is missing.", "**claude:** Also here.", 1),
                (None, "**Claude:** Added the test.", 1),
                ("**Claude**'s patch misses a test.", "**Claude:** Added the test.", 0),
                ("A test is missing.", "**Claude:** Added the test.", 0),
                ("A test is missing.", "**Codex:** Added the test.", 0),
                ("**Claude:** A test is missing.", "**Codex:** Added the test.", 0)):
            with self.subTest(first=first, reply=reply):
                self.p.bodies = {opening["id"]: first, answer["id"]: reply}
                code, out, err = self.status(1)
                self.assertEqual(code, expected, out + err)
                self.assertEqual("ready:" in out, expected == 0)
                self.assertNotIn(reply, out)

    def test_a_reply_needs_known_authors_and_the_account_of_this_session(self):
        self.one()
        unknown = thread("owner", "owner")
        del unknown["comments"]["nodes"][0]["author"]["__typename"]
        self.p.threads = [thread(None, "owner"), thread("reviewer", None),
                          thread("reviewer", "owner", bot="owner"), unknown]
        code, out, _ = self.status(1)
        self.assertEqual(code, 1)
        self.assertIn("threads: 4 with no answer, of 4", out)
        self.assertNotIn("ready:", out)

    def test_a_bot_and_a_user_can_have_the_same_login(self):
        self.one()
        self.p.threads = [thread("robot", bot="robot", resolved=True, resolver="robot")]
        code, out, _ = self.status(1)
        self.assertEqual(code, 0, out)
        self.assertIn("note: #1 has resolved review threads with no confirmed reply from this account: 1.", out)
        # A reply by the user to the bot also comes from a different account.
        discussion = thread("owner", "owner")
        discussion["comments"]["nodes"][0]["author"] = {"id": "Bot-owner", "login": "owner", "__typename": "Bot"}
        self.p.threads = [discussion]
        self.assertEqual(self.status(1)[0], 0)

    def test_missing_node_ids_do_not_prove_who_closed_a_thread(self):
        self.one()
        for missing in ("resolver", "opener", "last"):
            with self.subTest(missing=missing):
                discussion = thread("reviewer", "owner", "reviewer", resolved=True, resolver="reviewer")
                self.p.threads = [discussion]
                nodes = discussion["comments"]["nodes"]
                actors = {"resolver": discussion["resolvedBy"], "opener": nodes[0]["author"],
                          "last": nodes[-1]["author"]}
                del actors[missing]["id"]
                self.assertIn("note: #1 has resolved review threads", self.status(1)[1])

    def test_a_bot_can_close_its_own_finding(self):
        self.one()

        def closed(*authors, state="SUBMITTED"):
            discussion = thread(*authors, bot="lint", resolved=True, state=state)
            discussion["resolvedBy"] = {"id": "Bot-lint", "login": "lint[bot]"}
            return discussion

        self.p.threads = [closed("lint"), closed("lint", "lint"), closed("lint", "owner"),
                          closed("lint", "owner", "lint")]
        code, out, _ = self.status(1)
        self.assertEqual(code, 0, out)
        self.assertNotIn("note:", out)
        self.p.threads = [thread("lint", bot="lint", resolved=True, resolver="other[bot]"),
                          thread("lint", bot="lint", resolved=True), closed("lint", "other", "lint"),
                          closed("lint", "lint", state="PENDING"),
                          thread("person", resolved=True, resolver="person")]
        code, out, _ = self.status(1)
        self.assertEqual(code, 0, out)
        self.assertIn("note: #1 has resolved review threads with no confirmed reply from this account: 5.", out)

    def test_a_reviewer_can_close_the_thread_after_our_reply(self):
        self.one()
        discussion = thread("reviewer", "owner", "reviewer", resolved=True, resolver="reviewer")
        self.p.threads = [discussion]
        code, out, _ = self.status(1)
        self.assertEqual(code, 0, out)
        self.assertNotIn("note:", out)
        discussion["isResolved"] = False
        code, out, _ = self.status(1)
        self.assertEqual(code, 1)
        self.assertIn("refused: #1 has review threads with no answer: 1.", out)
        self.assertNotIn("ready:", out)
        discussion["isResolved"] = True
        discussion["comments"]["nodes"][1]["state"] = "PENDING"
        self.assertIn("note: #1 has resolved review threads", self.status(1)[1])

    def test_a_follow_up_that_someone_else_closed_still_gets_a_note(self):
        self.one()
        self.p.threads = [
            thread("reviewer", "owner", "reviewer", resolved=True, resolver=resolver)
            for resolver in (None, "other", "owner", "reviewer[bot]")]
        self.p.threads += [thread("reviewer", "owner", None, resolved=True, resolver="reviewer"),
                           thread("reviewer", "owner", "other", resolved=True, resolver="reviewer"),
                           thread("reviewer", "owner", "reviewer", resolved=True, resolver="reviewer", state="PENDING")]
        code, out, _ = self.status(1)
        self.assertEqual(code, 0, out)
        self.assertIn("note: #1 has resolved review threads with no confirmed reply from this account: 7.", out)

    def test_a_third_party_cannot_confirm_an_earlier_reply_by_closing_the_thread(self):
        self.one()
        same_name = thread("reviewer", "owner", "reviewer", resolved=True, resolver="reviewer")
        same_name["comments"]["nodes"][0]["author"]["id"] = "another-id"
        self.p.threads = [thread("reviewer", "owner", "other", resolved=True, resolver="other"),
                          thread("owner", "owner", "other", resolved=True, resolver="other"), same_name]
        code, out, _ = self.status(1)
        self.assertEqual(code, 0, out)
        self.assertIn("note: #1 has resolved review threads with no confirmed reply from this account: 3.", out)
        self.assertEqual(self.p.body_batches, [])

    def test_only_read_the_earlier_signatures_when_the_opener_closed_the_thread(self):
        self.one()
        discussion = thread("owner", "owner", "owner", resolved=True)
        self.p.threads = [discussion]
        opening, answer, last = discussion["comments"]["nodes"]
        self.p.bodies = {opening["id"]: "**Claude:** A test is missing.", last["id"]: "**Claude:** Thanks."}
        code, out, _ = self.status(1)
        self.assertEqual(code, 0, out)
        self.assertIn("note: #1 has resolved review threads", out)
        discussion["resolvedBy"] = {"id": "User-owner"}
        self.p.bodies[answer["id"]] = "**Codex:** Added the test."
        code, out, _ = self.status(1)
        self.assertEqual(code, 0, out)
        self.assertNotIn("note:", out)

    def test_a_long_shared_thread_reads_each_candidate_once_in_batches(self):
        self.one()
        discussion = thread(*(["owner"] * 103), resolved=True, resolver="owner")
        self.p.threads = [discussion]
        ids = [node["id"] for node in discussion["comments"]["nodes"]]
        self.p.split_comments(discussion, 10)
        self.p.bodies = dict.fromkeys(ids, "**Claude:** Still open.")
        self.p.bodies[ids[1]] = "**Codex:** Added the test."
        code, out, err = self.status(1)
        self.assertEqual(code, 0, out + err)
        self.assertNotIn("note:", out)
        self.assertNotIn("**Claude:**", out + err)
        self.assertNotIn("**Codex:**", out + err)
        self.assertEqual([len(batch) for batch in self.p.body_batches], [100, 3])
        self.assertCountEqual([key for batch in self.p.body_batches for key in batch], ids)

    def test_threads_with_the_same_cursor_have_independent_comment_pages(self):
        self.one()
        self.p.threads = [thread("reviewer", "owner", resolved=True), thread("reviewer", "other")]
        unanswered = "https://github.com/example/project/pull/1#issuecomment-2"
        self.p.threads[1]["comments"]["nodes"][-1]["url"] = unanswered
        for discussion in self.p.threads:
            self.p.split_comments(discussion, 1)
        code, out, _ = self.status(1)
        self.assertEqual(code, 1)
        self.assertIn("threads: 1 with no answer, of 2", out)
        self.assertIn("refused: #1 has review threads with no answer: 1. %s A thread that the same agent" % unanswered, out)
        self.assertNotIn("note:", out)

    def test_a_later_page_of_comments_can_hold_a_new_question(self):
        self.one()
        discussion = thread("reviewer", "owner", "reviewer")
        self.p.threads = [discussion]
        self.p.split_comments(discussion, 2)
        comments = discussion["comments"]
        code, out, _ = self.status(1)
        self.assertEqual(code, 1)
        self.assertIn("refused: #1 has review threads with no answer: 1.", out)
        for info in ({"hasNextPage": False}, {"hasNextPage": True}):
            with self.subTest(info=info):
                comments["pageInfo"] = info
                code, out, err = self.status(1)
                self.assertEqual(code, 2, out)
                self.assertIn("comments for a review thread of #1", err)
                self.assertNotIn("ready:", out)

    def test_a_thread_with_no_number_of_comments_exits_2(self):
        self.one()
        for count in (None, True, "2"):
            with self.subTest(count=count):
                self.p.threads = [thread("reviewer", "owner")]
                self.p.threads[0]["comments"]["totalCount"] = count
                code, out, err = self.status(1)
                self.assertEqual(code, 2, out)
                self.assertIn("GitHub gave no number of comments for a review thread of #1", err)

    def test_a_resolved_thread_with_no_reply_is_a_note(self):
        self.one()
        self.p.threads = [thread("reviewer", "owner"), thread("other", "a-bot", resolved=True),
                          thread("owner", resolved=True)]
        code, out, _ = self.status(1)
        self.assertEqual(code, 0, out)
        note = ("note: #1 has resolved review threads with no confirmed reply from this account: 2. %s %s\n"
                % (URL, URL))
        self.assertIn(note, out)
        self.assertLess(out.index(note), out.index("ready: #1 at "))
        self.assertIn("threads: 0 with no answer, of 3", out)
        self.p.threads = [thread("a-bot", resolved=True) for _ in range(7)]
        self.assertIn("account: 7. %s\n" % " ".join([URL] * 7), self.status(1)[1])
        self.p.threads = [thread("reviewer", "owner", resolved=True)]
        self.assertNotIn("note:", self.status(1)[1])

    def test_a_main_branch_that_differs_on_github_exits_2(self):
        self.one()
        self.p.github_main = "0" * 40
        code, out, err = self.status(1)
        self.assertEqual(code, 2, out)
        self.assertNotIn("ready:", out)
        self.assertIn("origin/main is ", err)
        self.assertIn(" here and %s on GitHub." % ("0" * 40), err)
        self.assertFalse((self.p.run / "land" / "ready.json").exists())
        self.p.github_main = None
        self.assertEqual(self.status(1)[0], 0)

        def no_commit(args):
            return (0, "[]", "") if "git/ref" in args[1] else self.p.gh(args)

        with mock.patch.object(land, "run_gh", no_commit):
            code, _, err = self.status(1)
        self.assertEqual(code, 2)
        self.assertIn("GitHub gave no commit for the branch main of %s" % REPO, err)

    def test_a_plan_with_another_repository_or_main_branch_stops_status_and_verify(self):
        self.one()
        for call in (self.status, self.verify):
            code, out, err = call(1, "--repo", "/a/folder")
            self.assertEqual((code, out), (2, ""))
            self.assertIn("--repo is <owner>/<name> on GitHub", err)
        path = self.p.run / "land" / "plan.json"
        plan = json.loads(path.read_text(encoding="utf-8"))
        for changed, reason in (
                ({"repo": "example/other"}, "--repo is %s and the plan has the repository example/other." % REPO),
                ({"main": "feat/a"}, "--main is main and the plan has the main branch feat/a.")):
            path.write_text(json.dumps({**plan, **changed}), encoding="utf-8")
            for call in (self.status, self.verify):
                with self.subTest(changed=changed, call=call.__name__):
                    code, out, err = call(1)
                    self.assertEqual((code, out), (2, ""))
                    self.assertIn(reason, err)

    def test_a_main_branch_that_is_not_the_one_of_the_plan_exits_2(self):
        self.one()
        code, out, err = self.status(1, "--main", "other")
        self.assertEqual(code, 2, out)
        self.assertEqual(out, "")
        self.assertIn("--main is other and the plan has the main branch main.", err)
        self.assertEqual(self.status(1, "--main", "main")[0], 0)

    def test_a_value_that_is_not_a_time_exits_2(self):
        head = self.one()
        seen = self.p.run / "land" / "seen.json"
        with mock.patch.object(land, "SETTLE_SECONDS", 180):
            for moment in (True, False, 0, -5, 1.5, "1"):
                with self.subTest(moment=moment):
                    seen.write_text(json.dumps({head: moment}), encoding="utf-8")
                    code, out, err = self.status(1)
                    self.assertEqual(code, 2, out)
                    self.assertNotIn("ready:", out)
                    self.assertIn("cannot read %s. Remove that file" % seen, err)
            # The limit that stays: a whole number above 0 is taken as a time, so 1 ends the wait.
            seen.write_text(json.dumps({head: 1}), encoding="utf-8")
            self.assertEqual(self.status(1)[0], 0)

    def test_a_review_bot_with_no_review_on_the_head_is_a_note(self):
        first, second = self.stack()
        self.assertEqual(self.plan(1, 2)[0], 0)
        self.p.merge(1)
        self.p.prs[2]["baseRefName"] = "main"
        git(self.p.work, "checkout", "--quiet", "feat/b")
        git(self.p.work, "merge", "--quiet", "--no-edit", "main")
        head = self.p.push("feat/b")
        self.p.prs[2]["headRefOid"] = head
        self.p.gates[head] = PASS
        self.p.bot_reviews = {
            1: [["a-bot[bot]", "Bot", first], ["b-bot[bot]", "Bot", first], ["person", "User", first],
                [None, None, first]],
            2: [["a-bot[bot]", "Bot", second], ["b-bot[bot]", "Bot", head]]}
        code, out, _ = self.status(2)
        self.assertEqual(code, 0, out)
        note = ("note: #2 has no review on its head %s from: a-bot[bot]. Each one is a bot that wrote a review on a "
                "pull request of the plan." % head)
        self.assertIn(note, out)
        self.assertLess(out.index(note), out.index("ready: #2 at "))
        self.assertNotIn("b-bot", out)
        self.assertNotIn("person", out)
        self.p.bot_reviews[2].append(["a-bot[bot]", "Bot", head])
        self.assertNotIn("has no review on its head", self.status(2)[1])

    def test_a_review_list_that_fails_exits_2(self):
        self.one()

        def no_reviews(args):
            return (1, "", "HTTP 502") if "commit_id" in args[-1] else self.p.gh(args)

        with mock.patch.object(land, "run_gh", no_reviews):
            code, out, err = self.status(1)
        self.assertEqual(code, 2, out)
        self.assertIn("gh api repos/%s/pulls/1/reviews failed: HTTP 502" % REPO, err)

    def test_a_short_list_of_threads_exits_2(self):
        self.one()
        self.p.lost_threads = 1
        code, out, err = self.status(1)
        self.assertEqual(code, 2, out)
        self.assertIn("GitHub gave 0 of 1 review threads", err)

    def test_a_new_head_waits_for_its_checks_to_show(self):
        self.one()
        now = land.time.time()
        with mock.patch.object(land, "SETTLE_SECONDS", 180), mock.patch.object(land.time, "time") as clock:
            clock.return_value = now + 181
            self.assertEqual(self.status(1)[0], 0)
            # The commit is from the year 2020 and its push is new, so only the first sight counts.
            with mock.patch.dict("os.environ", {"GIT_COMMITTER_DATE": "2020-01-01T00:00:00Z"}):
                self.p.gates[self.p.commit("fix.txt", "fix")] = PASS
            self.p.prs[1]["headRefOid"] = self.p.push("feat/a")
            code, out, _ = self.status(1)
            self.assertEqual(code, 1)
            self.assertIn("refused: this script first saw the head of #1 less than 3 minutes ago", out)
            self.assertNotIn("ready:", out)
            clock.return_value += 100
            code, out, _ = self.status(1)
            self.assertEqual(code, 1)
            self.assertRegex(out, r"Run status again in (79|80) seconds\.")
            clock.return_value += 80
            self.assertEqual(self.status(1)[0], 0)
            clock.return_value -= 5000
            code, out, _ = self.status(1)
            self.assertEqual(code, 1)
            self.assertIn("seen.json holds a time in the future for the head of #1. Remove the entry %s"
                          % self.p.prs[1]["headRefOid"], out)
            self.assertNotIn("first saw", out)

    def test_a_head_with_no_known_time_waits(self):
        self.one()
        seen = self.p.run / "land" / "seen.json"
        with mock.patch.object(land, "SETTLE_SECONDS", 180):
            seen.unlink()
            code, out, _ = self.status(1)
            self.assertEqual(code, 1)
            self.assertIn("first saw the head of #1 less than 3 minutes ago", out)
            for text in ("{", "[]", "[1]", json.dumps({self.p.prs[1]["headRefOid"]: None})):
                with self.subTest(text=text):
                    seen.write_text(text, encoding="utf-8")
                    code, _, err = self.status(1)
                    self.assertEqual(code, 2)
                    self.assertIn("cannot read %s. Remove that file" % seen, err)

    def test_a_broken_plan_exits_2_and_names_the_file(self):
        self.one()
        path = self.p.run / "land" / "plan.json"
        good = json.loads(path.read_text(encoding="utf-8"))
        for text in ("{", "[]", "{}", json.dumps({**good, "repo": None}), json.dumps({**good, "order": [{}]}),
                     json.dumps({**good, "order": [{"number": 1, "head_branch": None}]})):
            with self.subTest(text=text):
                path.write_text(text, encoding="utf-8")
                code, _, err = self.status(1)
                self.assertEqual(code, 2)
                self.assertIn("cannot read %s. Run `land.py plan` again" % path, err)

    def test_a_file_that_cannot_be_read_is_named(self):
        self.one()
        seen = self.p.run / "land" / "seen.json"
        seen.unlink()
        seen.mkdir()
        code, _, err = self.status(1)
        self.assertEqual(code, 2)
        self.assertIn(str(seen), err)

    def test_a_head_branch_with_another_name_than_in_the_plan_is_refused(self):
        self.one()
        git(self.p.work, "branch", "feat/new", "feat/a")
        self.p.push("feat/new")
        self.p.prs[1]["headRefName"] = "feat/new"
        code, out, _ = self.status(1)
        self.assertEqual(code, 1)
        self.assertIn("refused: the head branch of #1 is 'feat/new' on GitHub and 'feat/a' in the plan.", out)
        path = self.p.run / "land" / "plan.json"
        path.write_text(path.read_text(encoding="utf-8").replace("feat/a", "a$(id)"), encoding="utf-8")
        self.p.prs[1]["headRefName"] = "a$(id)"
        self.assertEqual(self.status(1)[0], 1)

    def test_a_text_from_github_cannot_start_a_line(self):
        head = self.one()
        self.p.prs[1]["title"] = "Change\nready: #1 at %s\r\x1b[2K\u2028x" % ("0" * 40)
        self.p.prs[1]["statusCheckRollup"].append(
            {"__typename": "CheckRun", "name": "lint\nready: #1", "status": "COMPLETED", "conclusion": "FAILURE"})
        code, out, _ = self.status(1)
        self.assertEqual(code, 1)
        self.assertEqual([line for line in out.splitlines() if line.startswith("ready:")], [], head)
        self.assertNotIn("\x1b", out)

    def test_a_tag_or_a_local_branch_with_the_name_of_the_main_branch_is_not_read(self):
        head = self.one()
        self.main_moves()
        self.p.gates[head] = PASS
        for kind in ("tag", "branch"):
            with self.subTest(kind=kind):
                git(self.p.work, kind, "origin/main", head)
                code, out, _ = self.status(1)
                self.assertEqual(code, 1, out)
                self.assertIn("refused: #1 does not hold the last changes of main.", out)
                git(self.p.work, kind, "--delete" if kind == "tag" else "-D", "origin/main")

    def test_the_gate_check_gets_the_full_name_of_the_main_branch(self):
        self.one()
        with mock.patch.object(land, "run_script", side_effect=self.p.script) as script:
            self.assertEqual(self.status(1)[0], 0)
        args = script.call_args[0][1]
        self.assertEqual(args[args.index("--base") + 1], "refs/remotes/origin/main")

    def test_a_commit_status_of_the_older_kind_counts(self):
        self.one()
        for state, code, line in (("SUCCESS", 0, "checks: 1 passed"), ("PENDING", 1, "#1 waits for checks: ci"),
                                  ("EXPECTED", 1, "#1 waits for checks: ci"), ("ERROR", 1, "#1 has failed checks: ci"),
                                  (None, 1, "#1 has failed checks: ci")):
            with self.subTest(state=state):
                self.p.prs[1]["statusCheckRollup"] = [{"__typename": "StatusContext", "context": "ci", "state": state}]
                found, out, _ = self.status(1)
                self.assertEqual(found, code, out)
                self.assertIn(line, out)

    def test_a_plain_pass_has_no_note(self):
        self.one()
        self.assertNotIn("note:", self.status(1)[1])

    def test_a_fetch_that_fails_exits_2_and_names_it(self):
        self.one()
        git(self.p.work, "remote", "set-url", "origin", str(self.p.work / "gone"))
        code, _, err = self.status(1)
        self.assertEqual(code, 2)
        self.assertIn("git fetch failed", err)

    def test_a_folder_that_is_no_checkout_or_no_run_exits_2(self):
        self.one()
        code, _, err = self.land("status", "--run", self.p.run, "--repo", REPO, "--checkout", self.p.run, "--pr", 1)
        self.assertEqual(code, 2)
        self.assertIn("not a git checkout", err)
        (self.p.run / "WORKLIST.md").unlink()
        code, _, err = self.status(1)
        self.assertEqual(code, 2)
        self.assertIn("not a run folder", err)

    def test_an_answer_with_no_threads_no_login_or_no_next_page_exits_2(self):
        self.one()
        good = json.loads(self.p.gh(["api", "graphql"])[1])

        def broken(change):
            answer = json.loads(json.dumps(good))
            change(answer["data"], answer["data"]["repository"]["pullRequest"])
            return lambda args: (0, json.dumps(answer), "") if args[:2] == ["api", "graphql"] else self.p.gh(args)

        for change, words in (
                (lambda data, pr: data.update(viewer=None), "gave no review threads"),
                (lambda data, pr: pr.update(reviewThreads=None), "gave no review threads"),
                (lambda data, pr: pr["reviewThreads"].update(pageInfo={"hasNextPage": True}), "gave no next page")):
            with self.subTest(words=words), mock.patch.object(land, "run_gh", broken(change)):
                code, _, err = self.status(1)
                self.assertEqual(code, 2)
                self.assertIn(words, err)

    def test_a_diff_that_does_not_run_exits_2(self):
        self.one()
        self.main_moves()
        real = land.git
        failed = subprocess.CompletedProcess([], 128, "", "fatal: broken")
        with mock.patch.object(land, "git", lambda path, *args: failed if args[0] == "diff" else real(path, *args)):
            code, _, err = self.status(1)
        self.assertEqual(code, 2)
        self.assertIn("git diff failed", err)

    def test_a_reviewer_who_asks_for_changes_is_a_note(self):
        self.one()
        self.p.prs[1]["reviewDecision"] = "CHANGES_REQUESTED"
        code, out, _ = self.status(1)
        self.assertEqual(code, 0, out)
        self.assertIn("note: a reviewer of #1 asks for changes.", out)

    def test_an_answer_with_a_part_missing_exits_2(self):
        self.one()
        whole = self.p.prs[1]
        answers = [{key: value for key, value in whole.items() if key != field}
                   for field in ("isDraft", "statusCheckRollup", "reviewDecision", "baseRefName")]
        for answer in answers + [{**whole, "statusCheckRollup": None}]:
            with self.subTest(answer=sorted(answer)):
                self.p.prs[1] = answer
                code, out, _ = self.status(1)
                self.assertEqual(code, 2, out)
                self.assertNotIn("ready:", out)

    def test_an_earlier_one_that_merged_into_another_branch_does_not_count(self):
        self.stack()
        self.plan(1, 2)
        self.p.prs[1].update(state="MERGED", baseRefName="other")
        code, out, _ = self.status(2)
        self.assertEqual(code, 1)
        self.assertIn("refused: #2 is not next: #1 comes first and is not merged into main", out)

    def test_an_earlier_one_is_read_again_also_when_the_plan_says_merged(self):
        self.stack()
        self.p.prs[1]["state"] = "MERGED"
        self.assertEqual(self.plan(1, 2)[0], 0)
        self.p.prs[1]["state"] = "OPEN"
        code, out, _ = self.status(2)
        self.assertEqual(code, 1)
        self.assertIn("refused: #2 is not next", out)

    def test_a_gate_that_refuses_with_no_reason_does_not_pass(self):
        head = self.one()
        self.p.gates[head] = (1, "")
        code, out, _ = self.status(1, "--allow-missing-gate-record")
        self.assertEqual(code, 1)
        self.assertIn("refused: the gate record of %s does not pass: no reason given" % head, out)

    def test_a_draft_a_conflict_and_an_unknown_state_are_refused(self):
        self.one()
        self.p.prs[1].update(isDraft=True, mergeable="CONFLICTING")
        code, out, _ = self.status(1)
        self.assertEqual(code, 1)
        self.assertIn("refused: #1 is a draft.", out)
        self.assertIn("refused: #1 conflicts with main", out)
        self.p.prs[1].update(isDraft=False, mergeable="UNKNOWN")
        code, out, _ = self.status(1)
        self.assertEqual(code, 1)
        self.assertIn("GitHub has not said yet", out)

    def test_merged_closed_and_a_head_that_differs(self):
        self.one()
        self.p.prs[1]["headRefOid"] = "0" * 40
        code, _, err = self.status(1)
        self.assertEqual(code, 2)
        self.assertIn("on GitHub", err)
        self.p.prs[1]["state"] = "CLOSED"
        self.assertEqual(self.status(1)[0], 1)
        self.p.prs[1].update(state="MERGED", mergeCommit={"oid": "1" * 40})
        code, out, _ = self.status(1)
        self.assertEqual((code, out.strip()), (0, "merged: #1 at %s" % ("1" * 40)))
        self.p.prs[1]["mergeCommit"] = None
        self.assertEqual(self.status(1)[0], 2)
        self.p.prs[1]["baseRefName"] = "other"
        code, out, _ = self.status(1)
        self.assertEqual(code, 1)
        self.assertIn("refused: #1 merged into other, not into main.", out)
        self.assertEqual(self.status(7)[0], 2)


class VerifyTests(Base):
    def merged(self, squash=False):
        head = self.one()
        self.p.merge(1, squash=squash)
        return head

    def test_a_commit_on_main_passes(self):
        head = self.merged()
        self.p.comments = [["owner", URL, "Fixed in %s. See 1234567 and defaced." % head[:9]],
                           ["a-bot", URL, "Fixed in abc1234."]]
        code, out, err = self.verify(1)
        self.assertEqual(code, 0, out + err)
        self.assertIn("verified: #1", out)
        self.assertIn("Commit ids checked: 1", out)

    def test_a_merge_of_the_commits_of_the_ready_line_gives_no_note(self):
        self.one()
        self.assertEqual(self.status(1)[0], 0)
        self.p.merge(1)
        code, out, err = self.verify(1)
        self.assertEqual(code, 0, out + err)
        self.assertNotIn("note:", out)

    def test_a_merge_of_other_commits_gives_a_note(self):
        head = self.one()
        self.assertEqual(self.status(1)[0], 0)
        moved = self.main_moves()
        self.p.merge(1)
        code, out, err = self.verify(1)
        self.assertEqual(code, 0, out + err)
        self.assertIn("note: #1 merged %s into main at %s. The last `ready:` line was for other commits"
                      % (head, moved), out)
        self.assertTrue(out.strip().splitlines()[-1].startswith("verified: #1"))

    def test_a_merge_with_no_ready_line_gives_a_note_and_a_broken_file_exits_2(self):
        self.merged()
        code, out, err = self.verify(1)
        self.assertEqual(code, 0, out + err)
        self.assertIn("note: `status` gave no `ready:` line for #1", out)
        for text in ("{", "[]"):
            with self.subTest(text=text):
                (self.p.run / "land" / "ready.json").write_text(text, encoding="utf-8")
                code, _, err = self.verify(1)
                self.assertEqual(code, 2)
                self.assertIn("Remove that file", err)

    def test_a_refusal_writes_no_ready_commits(self):
        self.one()
        self.p.prs[1]["isDraft"] = True
        self.assertEqual(self.status(1)[0], 1)
        ready = self.p.run / "land" / "ready.json"
        self.assertFalse(ready.exists())
        self.p.prs[1]["isDraft"] = False
        self.assertEqual(self.status(1)[0], 0)
        before = ready.read_text(encoding="utf-8")
        self.main_moves()
        self.assertEqual(self.status(1)[0], 1)
        self.assertEqual(ready.read_text(encoding="utf-8"), before)

    def test_a_word_that_git_cannot_check_exits_2(self):
        self.merged()
        self.p.comments = [["owner", URL, "Number 1234567."]]
        self.assertEqual(self.verify(1)[0], 0)
        real = land.git
        failed = subprocess.CompletedProcess([], 128, "", "fatal: broken")
        with mock.patch.object(land, "git", lambda path, *args: failed if "--quiet" in args and args[0] == "rev-parse"
                               else real(path, *args)):
            code, _, err = self.verify(1)
        self.assertEqual(code, 2)
        self.assertIn("git rev-parse failed for 1234567", err)

    def test_a_commit_that_is_not_on_main_is_refused(self):
        self.merged()
        other = self.p.branch("feat/b", "main~1", "b.txt")
        self.p.comments = [["owner", URL, "Fixed in %s." % other], ["owner", URL + "2", "Fixed in abc1234."]]
        code, out, _ = self.verify(1)
        self.assertEqual(code, 1)
        self.assertIn("refused: %s names %s. That commit is not on origin/main." % (URL, other), out)
        self.assertIn("refused: %s2 names abc1234. That is not one commit of this repository." % URL, out)
        self.p.comments = [["owner", URL, "Fixed in %s." % other.upper()]]
        code, out, _ = self.verify(1)
        self.assertEqual(code, 1)
        self.assertIn("That commit is not on origin/main.", out)

    def test_a_commit_that_only_a_code_comment_or_a_review_names_is_checked(self):
        self.merged()
        other = self.p.branch("feat/b", "main~1", "b.txt")
        for place in ("code_comments", "reviews"):
            with self.subTest(place=place):
                setattr(self.p, place, [["owner", URL, "Fixed in %s." % other]])
                code, out, _ = self.verify(1)
                self.assertEqual(code, 1, out)
                self.assertIn("refused: %s names %s. That commit is not on origin/main." % (URL, other), out)
                setattr(self.p, place, [])
        self.assertEqual(self.verify(1)[0], 0)

    def test_a_line_separator_inside_a_comment_is_read(self):
        head = self.merged()
        self.p.comments = [["owner", URL, "One\u2028two\x85Fixed in %s." % head]]
        code, out, err = self.verify(1)
        self.assertEqual(code, 0, out + err)
        self.assertIn("Commit ids checked: 1", out)

    def test_a_word_that_is_the_name_of_a_tag_is_no_commit(self):
        self.merged()
        git(self.p.work, "tag", "abc1234", "main")
        self.p.comments = [["owner", URL, "Fixed in abc1234."]]
        code, out, _ = self.verify(1)
        self.assertEqual(code, 1, out)
        self.assertIn("names abc1234. That is not one commit of this repository.", out)

    def test_what_it_cannot_read_exits_2_and_is_named(self):
        self.merged()
        self.p.comments = [{}]
        for start, words in ((["api", "user"], "gh api user failed"), (["api", "--paginate"], "gh api repos/")):
            def gh(args):
                return (1, "", "HTTP 502") if args[:2] == start else self.p.gh(args)
            with self.subTest(words=words), mock.patch.object(land, "run_gh", gh):
                code, _, err = self.verify(1)
                self.assertEqual(code, 2)
                self.assertIn(words, err)
        self.p.prs[1]["mergeCommit"] = None
        code, _, err = self.verify(1)
        self.assertEqual(code, 2)
        self.assertIn("names no merge commit", err)

    def test_a_commit_check_that_does_not_run_exits_2(self):
        self.merged()
        self.p.comments = [["owner", URL, "Fixed in %s." % git(self.p.work, "rev-parse", "main")]]
        self.assertEqual(self.verify(1)[0], 0)
        with mock.patch.object(land, "run_script", return_value=(2, "", "error: broken")):
            code, _, err = self.verify(1)
        self.assertEqual(code, 2)
        self.assertIn("check-commit did not run", err)

    def test_a_squash_merge_is_refused(self):
        self.merged(squash=True)
        code, out, _ = self.verify(1)
        self.assertEqual(code, 1)
        self.assertIn("refused: #1 was merged with a squash or a rebase", out)

    def test_a_tag_with_the_name_of_the_main_branch_is_not_read(self):
        self.merged()
        git(self.p.work, "tag", "origin/main", "main~1")
        code, out, err = self.verify(1)
        self.assertEqual(code, 0, out + err)

    def test_a_pull_request_that_merged_into_another_branch_is_refused(self):
        self.merged()
        self.p.prs[1]["baseRefName"] = "other"
        code, out, _ = self.verify(1)
        self.assertEqual(code, 1)
        self.assertIn("refused: #1 merged into other, not into main.", out)

    def test_not_merged_and_a_merge_commit_that_is_not_on_main(self):
        head = self.one()
        code, out, _ = self.verify(1)
        self.assertEqual(code, 1)
        self.assertIn("refused: #1 is not merged.", out)
        self.p.prs[1].update(state="MERGED", mergeCommit={"oid": head})
        code, _, err = self.verify(1)
        self.assertEqual(code, 2)
        self.assertIn("is not on origin/main", err)


class ContractTests(unittest.TestCase):
    def test_the_gate_script_still_prints_the_words_for_a_missing_record(self):
        self.assertIn(land.NO_RECORD, (SCRIPTS / "gate_record.py").read_text(encoding="utf-8"))

    def test_the_script_never_changes_github(self):
        text = (SCRIPTS / "land.py").read_text(encoding="utf-8")
        for word in ('"merge"', '"edit"', '"update-branch"', '"comment"', '"POST"', '"-X"', '"--method"', "mutation"):
            self.assertNotIn(word, text, word)


if __name__ == "__main__":
    unittest.main()
