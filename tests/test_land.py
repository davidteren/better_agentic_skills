"""Check the landing script (plugins/ba-orchestration/scripts/land.py). No test calls GitHub."""

import contextlib
import io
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
        self.prs, self.threads, self.thread_pages, self.comments, self.gates = {}, [], None, [], {}
        self.login, self.gh_fails, self.lost_threads = "owner", False, 0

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

    def gh(self, args, text=None):
        if self.gh_fails:
            return 1, "", "HTTP 502"
        if args[:2] == ["pr", "view"]:
            pr = self.prs.get(int(args[2]))
            return (0, json.dumps(pr), "") if pr else (1, "", "no pull request found")
        if args[:2] == ["api", "graphql"]:
            pages = self.thread_pages or [self.threads]
            after = [arg for arg in args if arg.startswith("after=")]
            index = int(after[0][len("after="):]) if after else 0
            info = {"hasNextPage": index + 1 < len(pages), "endCursor": str(index + 1)}
            data = {"viewer": {"login": self.login},
                    "repository": {"pullRequest": {"reviewThreads": {
                        "totalCount": sum(map(len, pages)) + self.lost_threads, "pageInfo": info,
                        "nodes": pages[index]}}}}
            return 0, json.dumps({"data": data}), ""
        if args[:2] == ["api", "user"]:
            return 0, self.login + "\n", ""
        if args[:2] == ["api", "--paginate"]:
            rows = self.comments if "/issues/" in args[2] else []
            return 0, "".join(json.dumps(row) + "\n" for row in rows), ""
        return 1, "", "a gh call that no test expects"

    def script(self, name, args):
        """The gate answers from self.gates. With self.gates None, and for every other script, the real script runs."""
        if name != "gate_record.py" or self.gates is None:
            return REAL_SCRIPT(name, args)
        commit = args[args.index("--commit") + 1]
        code, line = self.gates.get(commit, (1, "refused: no gate record names the commit %s in gates" % commit))
        return code, "folder: gates\n%s\n" % line, "error: the gate broke\n" if code == 2 else ""


def thread(author, resolved=False, state="SUBMITTED"):
    return {"isResolved": resolved, "comments": {"nodes": [{"url": URL, "state": state, "author": {"login": author}}]}}


class Base(unittest.TestCase):
    def setUp(self):
        root = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, str(root), True)
        self.p = Project(root)
        # Each commit of these tests is new. One test sets the real age limit back.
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
        return self.land("status", "--run", self.p.run, "--checkout", self.p.work, "--pr", number, *more)

    def verify(self, number):
        return self.land("verify", "--run", self.p.run, "--checkout", self.p.work, "--pr", number)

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
        self.p.prs[1]["statusCheckRollup"] = []
        code, out, _ = self.status(1)
        self.assertEqual(code, 0, out)
        self.assertIn("note: #1 has no checks", out)

    def test_threads(self):
        self.one()
        self.p.thread_pages = [[thread("owner"), thread("a-bot", resolved=True)], [thread("a-bot")]]
        code, out, _ = self.status(1)
        self.assertEqual(code, 1)
        self.assertIn("refused: #1 has 1 review threads with no answer: %s" % URL, out)
        self.assertIn("threads: 1 with no answer, of 3", out)
        self.p.thread_pages = [[thread("owner"), thread("a-bot", resolved=True)]]
        self.assertEqual(self.status(1)[0], 0)

    def test_a_reply_that_is_not_submitted_is_no_answer(self):
        self.one()
        self.p.threads = [thread("owner", state="PENDING")]
        code, out, _ = self.status(1)
        self.assertEqual(code, 1)
        self.assertIn("refused: #1 has 1 review threads with no answer", out)

    def test_a_short_list_of_threads_exits_2(self):
        self.one()
        self.p.lost_threads = 1
        code, out, err = self.status(1)
        self.assertEqual(code, 2, out)
        self.assertIn("GitHub gave 0 of 1 review threads", err)

    def test_a_new_head_waits_for_its_checks_to_show(self):
        self.one()
        with mock.patch.object(land, "SETTLE_SECONDS", 180):
            code, out, _ = self.status(1)
            self.assertEqual(code, 1)
            self.assertIn("refused: the head of #1 is less than 3 minutes old", out)
            with mock.patch.object(land.time, "time", return_value=land.time.time() + 181):
                self.assertEqual(self.status(1)[0], 0)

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

    def test_a_squash_merge_is_refused(self):
        self.merged(squash=True)
        code, out, _ = self.verify(1)
        self.assertEqual(code, 1)
        self.assertIn("refused: #1 was merged with a squash or a rebase", out)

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
