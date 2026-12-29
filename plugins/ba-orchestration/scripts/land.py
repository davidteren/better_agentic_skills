#!/usr/bin/env python3
"""Land the pull requests of a run in order: the order check, the check before a merge, the check after it.

This script changes nothing on GitHub. The land skill (ba-orchestration-land) makes each change with a command
of its own, and it merges only on the owner's yes in that session.

  land.py plan   --run DIR --repo OWNER/NAME --pr N [--pr N ...] [--main BRANCH]
  land.py status --run DIR --repo OWNER/NAME --checkout DIR --pr N [--main BRANCH] [--allow-missing-gate-record]
  land.py verify --run DIR --repo OWNER/NAME --checkout DIR --pr N [--main BRANCH]

--repo is the repository on GitHub. --checkout is a local checkout of it (a worktree is fine). --main is the branch
that the pull requests land on (default: main). Give `status` and `verify` the --repo and the --main of `plan`: they
stop when the plan names another one, because each helper of a run can write land/plan.json.

plan    Read each pull request and check the order of the --pr values, which is the merge order. A pull request
        whose base is the branch of another one in the list must come after that one. A base that is not the main
        branch and not such a branch is refused. A branch name with a character other than a letter, a digit, ".",
        "_", "/" or "-", or with "-" as its first character, is refused: the land skill puts the name into commands.
        It writes land/plan.json in the run folder: the repository, the main branch, and for each pull request the
        number, the branches, the head commit and `below` (the pull request under it in a stack). It prints two
        lines for each one: the state, the head commit and the branches, then the title and the URL. A `note:` line
        names two pull requests that change the same files and that are not in one stack, or a pull request whose
        list of files is cut. A wrong order also prints `suggested: N N ...`. It removes the plan of an earlier call
        first, so a call that does not pass leaves no plan. It also notes the time at which it first saw each head
        commit in land/seen.json.
status  The check before one merge. It fetches the main branch and the head branch, and it can add the head commit
        to land/seen.json (no other local change). It stops (exit 2) when the main branch or the head branch of
        origin is not at the commit that GitHub names, and when land/seen.json holds a value that is not a time (a
        whole number above 0). A whole number above 0 is taken as a time, also when it is not a real one.
        It refuses when an earlier pull request of the plan is not merged, when the base is not the main branch,
        when the head branch has another name than in the plan, when the pull request is a draft or has a conflict,
        when the main branch holds changes that the head does not hold (update it), when a check waits or failed,
        when an open review thread does not end with a submitted reply from the account of this session (if this
        account opened it, the reply needs a Claude or Codex signature different from any opening signature),
        when `plan` or `status` first saw the head commit less than 3 minutes ago (its checks and review bots do not
        all show yet and the commit time proves nothing because the computer that makes the commit sets it),
        when land/seen.json holds a time in the future for it, when no gate record passes, when the main branch
        has a merge queue (the queue chooses the merge method and the moment), or when the repository does not
        allow a merge commit.
        A pull request with no check that ran and passed (a skipped or neutral check did not), a reviewer who asks
        for changes, a repository that deletes a head branch after its merge, and a resolved review thread with no
        confirmed reply give a `note:` line. An earlier reply counts when the account that opened the thread
        submitted the last comment and resolved it. A bot that submitted all the comments and closed its own
        thread needs no reply.
        A note also names each bot that wrote a review on this pull request or on an earlier one of the plan,
        and none on the head commit. It can still be at work.
        A bot that wrote no review on these pull requests is not known, so no line names it.
        The gate record of the head must pass (gate_record.py check with --base). When the head has no record and
        is a merge of the main branch that git makes with no conflict, the record of the commit below that merge
        counts. A record that is there and fails always refuses. A `skipped:` or `note:` line of a record that
        passes is printed as `note: gate: ...`.
        --allow-missing-gate-record: pass when no gate record names the commit at all.
        The last line of a pass is `ready: #N at COMMIT`. It also writes that commit and the commit of the main branch
        in land/ready.json. A pull request that is merged prints `merged: #N at COMMIT`.
verify  The check after one merge. The pull request must be merged into the main branch with a merge commit (two
        parents). Each commit id in a comment, a reply or a review of the account of this session must be a commit
        on the main branch (github_writes.py check-commit). A word of digits only, or of letters only, that is no
        commit here is taken as a number or a word. GitHub can pin only the head commit of a merge, not the main
        branch. So a merge of other commits than the last `ready:` line had gives a `note:`: nobody checked that tree.
        The last line of a pass starts with `verified:`.

Lines: `note:` is a fact the owner must see before a yes. `refused:` is a reason, one on each line. A line break or a
control character in a text from GitHub (a title, a file, a check) is printed as a space, so it cannot start a line.
Exit 0: pass. Exit 1: refused. Exit 2: the script did not do its work (gh or git failed, no plan, a bad argument):
then nothing is known, so do not merge.

Python 3.9 or later, standard library only.
"""
import argparse
import json
import math
import re
import subprocess
import sys
import time
from pathlib import Path

import github_writes
from github_writes import REPO, first_line, run_gh, run_git

# The land skill puts a branch name into shell commands, and git allows "$", ";", a quote and a backtick in one.
BRANCH = re.compile(r"(?!-)[A-Za-z0-9._/-]+")
# A word of 7 to 40 hex characters. A letter, a digit, "_" or "-" next to it makes it part of another word.
COMMIT = re.compile(r"(?<![0-9A-Za-z_-])[0-9a-f]{7,40}(?![0-9A-Za-z_-])")
SKIPPED = ("NEUTRAL", "SKIPPED")
NO_RECORD = "no gate record names the commit"
PLAN_FIELDS = "number,title,url,state,isCrossRepository,baseRefName,headRefName,headRefOid,files,changedFiles"
STATUS_FIELDS = ("state,isDraft,title,baseRefName,headRefName,headRefOid,mergeable,mergeCommit,statusCheckRollup,"
                 "reviewDecision")
# The checks and the review bots of a new commit do not all show at once. A list that is read too early looks complete.
SETTLE_SECONDS = 180
THREADS = """query($owner: String!, $name: String!, $number: Int!, $after: String) {
  viewer { login }
  repository(owner: $owner, name: $name) { mergeCommitAllowed deleteBranchOnMerge pullRequest(number: $number) {
    isMergeQueueEnabled reviewThreads(first: 100, after: $after) { totalCount pageInfo { hasNextPage endCursor }
      nodes { id isResolved resolvedBy { id }
        comments(first: 10) { totalCount pageInfo { hasNextPage endCursor }
          nodes { id url state author { __typename login ... on Node { id } } } } } } } } }"""
THREAD_COMMENTS = """query($id: ID!, $after: String!) {
  node(id: $id) { ... on PullRequestReviewThread {
    comments(first: 100, after: $after) { totalCount pageInfo { hasNextPage endCursor }
      nodes { id url state author { __typename login ... on Node { id } } } } } } }"""
SIGNATURES = """query($ids: [ID!]!) {
  nodes(ids: $ids) { ... on PullRequestReviewComment { id body } } }"""
AGENT = re.compile(r"\*\*(Claude|Codex)(?::\*\*|\*\*:)(?=\s|$)", re.I | re.ASCII)
COMMENTS = ("issues/%d/comments", "pulls/%d/comments", "pulls/%d/reviews")


class Stop(Exception):
    """The script cannot do its work: exit 2."""


def one_line(text):
    """The skill reads a line by its first word, so a text from GitHub must not start a line of its own."""
    return "".join(char if char.isprintable() else " " for char in text)


def say(line):
    print(one_line(line))


def refuse(reason):
    say("refused: %s" % reason)
    return 1


def fail(reason):
    return github_writes.fail(one_line(reason))


def run_script(name, args):
    """Run a script of this folder. Return (exit code, standard output, standard error)."""
    path = Path(__file__).resolve().with_name(name)
    result = subprocess.run([sys.executable, str(path), *args], capture_output=True, text=True, timeout=300)
    return result.returncode, result.stdout, result.stderr


def last_line(text):
    return (text.strip().splitlines() or ["no message"])[-1]


def git(checkout, *args):
    return run_git(checkout, list(args))


def git_out(checkout, *args):
    result = git(checkout, *args)
    if result.returncode != 0:
        raise Stop("git %s failed: %s" % (args[0], first_line(result)))
    return result.stdout.strip()


def fetch(checkout, branches):
    specs = ["+refs/heads/%s:refs/remotes/origin/%s" % (branch, branch) for branch in branches]
    result = git(checkout, "fetch", "--quiet", "--no-tags", "origin", *specs)
    if result.returncode != 0:
        raise Stop("git fetch failed: %s" % first_line(result))


def gh_json(args):
    code, out, error = run_gh(args)
    if code != 0:
        raise Stop("gh %s failed: %s" % (" ".join(args[:3]), error))
    try:
        return json.loads(out)
    except ValueError:
        raise Stop("gh %s gave no JSON" % " ".join(args[:3]))


def short(ref):
    """The name for a message. Git itself gets the full ref: a tag or a local branch can be named origin/main too."""
    return ref[len("refs/remotes/"):]


def note_first_seen(run, heads):
    """Write the time now in land/seen.json for each head commit that has none there. Return all the times."""
    path = run / "land" / "seen.json"
    try:
        seen = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        # True is an int in Python, and a time of 0 or less ends the wait.
        if not all(type(moment) is int and moment > 0 for moment in seen.values()):
            raise ValueError
    except (ValueError, AttributeError):
        raise Stop("cannot read %s. Remove that file, then run the command again. `status` then waits %d minutes again."
                   % (path, SETTLE_SECONDS // 60))
    new = {head: int(time.time()) for head in heads if head not in seen}
    if new:
        seen.update(new)
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(seen, indent=2) + "\n", encoding="utf-8")
    return seen


def read_ready(run):
    """The head commit and the commit of the main branch of the last `ready:` line of each pull request."""
    path = run / "land" / "ready.json"
    try:
        ready = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        if not isinstance(ready, dict):
            raise ValueError
    except ValueError:
        raise Stop("cannot read %s. Remove that file, then run the command again." % path)
    return ready


def view(repo, number, fields):
    return gh_json(["pr", "view", str(number), "--repo", repo, "--json", fields])


def stack_order(entries):
    """The given order, changed only so that each pull request comes after the one below it. None for a circle."""
    placed, left = [], list(entries)
    while left:
        ready = [entry for entry in left if entry["below"] is None or entry["below"] in placed]
        if not ready:
            return None
        placed.append(ready[0]["number"])
        left.remove(ready[0])
    return placed


def below_chain(by_number, entry):
    chain = set()
    while entry["below"] is not None and entry["below"] not in chain:
        chain.add(entry["below"])
        entry = by_number[entry["below"]]
    return chain


def check_repo(repo):
    if not REPO.fullmatch(repo):
        raise Stop("--repo is <owner>/<name> on GitHub, not a folder: %s. The local folder is --checkout." % repo)


def plan(run, repo, numbers, main):
    path = run / "land" / "plan.json"
    path.unlink(missing_ok=True)
    check_repo(repo)
    if not BRANCH.fullmatch(main):
        raise Stop("the main branch %r has a character that is not safe in a command" % main)
    if len(set(numbers)) != len(numbers):
        raise Stop("a pull request is in --pr two times")
    entries, files, cut, forks = [], {}, [], set()
    for number in numbers:
        pr = view(repo, number, PLAN_FIELDS)
        files[number] = {item["path"] for item in pr["files"]}
        if len(files[number]) != pr["changedFiles"]:
            cut.append(number)
        entries.append({"number": number, "title": pr["title"], "url": pr["url"], "state": pr["state"],
                        "head_branch": pr["headRefName"], "base_branch": pr["baseRefName"],
                        "head": pr["headRefOid"], "below": None})
        if pr["isCrossRepository"]:
            forks.add(number)
    problems, notes = [], []
    # An open pull request wins over a merged one that had the same branch name.
    by_branch = {entry["head_branch"]: entry for entry in sorted(entries, key=lambda entry: entry["state"] == "OPEN")}
    by_number = {entry["number"]: entry for entry in entries}
    for entry in entries:
        number = entry["number"]
        for branch in (entry["head_branch"], entry["base_branch"]):
            if not BRANCH.fullmatch(branch):
                problems.append("#%d has the branch %r. The name has a character that is not safe in a command. The "
                                "owner renames the branch, or lands this pull request by hand and leaves it out of "
                                "the list." % (number, branch))
        if entry["state"] == "MERGED":
            if entry["base_branch"] != main:
                problems.append("#%d merged into %s, not into %s. Take it out of the list."
                                % (number, entry["base_branch"], main))
            continue
        if entry["state"] != "OPEN":
            problems.append("#%d is closed and not merged. Take it out of the list." % number)
            continue
        if number in forks:
            problems.append("#%d comes from a fork. This script lands only a branch of the repository itself." % number)
        if by_branch[entry["head_branch"]] is not entry:
            problems.append("#%d and #%d have the same head branch %s. Keep one of them in the list."
                            % (number, by_branch[entry["head_branch"]]["number"], entry["head_branch"]))
        if entry["base_branch"] != main:
            below = by_branch.get(entry["base_branch"])
            if below is None or below is entry:
                problems.append("#%d has the base %s. That is not %s and not the branch of a pull request in the list. "
                                "Add that pull request, or give --main." % (number, entry["base_branch"], main))
            else:
                entry["below"] = below["number"]
    place = {number: index for index, number in enumerate(numbers)}
    wrong = [entry for entry in entries if entry["below"] is not None and place[entry["below"]] > place[entry["number"]]]
    for entry in wrong:
        problems.append("#%d must come after #%d: its base is the branch of #%d."
                        % (entry["number"], entry["below"], entry["below"]))
    if wrong:
        suggested = stack_order(entries)
        if suggested:
            say("suggested: %s" % " ".join(str(number) for number in suggested))
    for index, first in enumerate(entries):
        for second in entries[index + 1:]:
            if "MERGED" in (first["state"], second["state"]):
                continue
            if first["number"] in below_chain(by_number, second) or second["number"] in below_chain(by_number, first):
                continue
            shared = sorted(files[first["number"]] & files[second["number"]])
            if shared:
                more = " and %d more." % (len(shared) - 3) if len(shared) > 3 else ""
                notes.append("#%d and #%d are not in one stack and both change: %s%s. #%d needs the changes of #%d "
                             "before its merge: status says when to update it."
                             % (first["number"], second["number"], ", ".join(shared[:3]), more,
                                second["number"], first["number"]))
    for number in cut:
        notes.append("GitHub gave only a part of the files of #%d. The files that it shares with another pull request "
                     "are not all known." % number)
    for problem in problems:
        refuse(problem)
    if problems:
        return 1
    note_first_seen(run, [entry["head"] for entry in entries if entry["state"] == "OPEN"])
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps({"repo": repo, "main": main, "order": entries}, indent=2) + "\n", encoding="utf-8")
    say("order: %s" % " ".join("#%d" % number for number in numbers))
    for entry in entries:
        on = ", on #%d" % entry["below"] if entry["below"] is not None else ""
        say("#%d %s %s %s into %s%s" % (entry["number"], entry["state"], entry["head"], entry["head_branch"],
                                        entry["base_branch"], on))
        say("    %s %s" % (entry["title"], entry["url"]))
    for note in notes:
        say("note: %s" % note)
    say("plan: %s" % path)
    return 0


def read_plan(run, checkout, number, repo, main):
    check_repo(repo)
    path = run / "land" / "plan.json"
    if not path.is_file():
        raise Stop("no plan: run `land.py plan` first (%s)" % path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        numbers = [entry["number"] for entry in data["order"]]
        if not all(isinstance(text, str) for text in [data["repo"], data["main"]]
                   + [entry["head_branch"] for entry in data["order"]]):
            raise ValueError
    except (ValueError, KeyError, TypeError):
        raise Stop("cannot read %s. Run `land.py plan` again: it writes a new one." % path)
    for flag, name, given in ("--repo", "repository", repo), ("--main", "main branch", main):
        planned = data[flag[2:]]
        if planned != given:
            raise Stop("%s is %s and the plan has the %s %s. Give the %s that `plan` got. If that is %s, "
                       "land/plan.json was changed after `plan`: run `land.py plan` again."
                       % (flag, given, name, planned, flag, given))
    if number not in numbers:
        raise Stop("#%d is not in the plan. Run `land.py plan` again with it." % number)
    index = numbers.index(number)
    if git(checkout, "rev-parse", "--git-dir").returncode != 0:
        raise Stop("not a git checkout: %s" % checkout)
    return data, index, data["order"][index]


def brings_changes(checkout, main_ref, head):
    """True when the main branch holds changes that the head does not hold, so a merge gives a tree that no check saw."""
    bases = git_out(checkout, "merge-base", "--all", main_ref, head).split()
    if len(bases) != 1:
        return True
    result = git(checkout, "diff", "--quiet", bases[0], main_ref)
    if result.returncode not in (0, 1):
        raise Stop("git diff failed: %s" % first_line(result))
    return result.returncode == 1


def clean_update(checkout, main_ref, commit):
    """The first parent, when the commit is a merge of the main branch that git makes with no conflict. Else None."""
    parents = git_out(checkout, "rev-list", "--parents", "-n", "1", commit).split()[1:]
    if len(parents) != 2:
        return None
    # Exit 1 is the answer "no". Each other code is no answer, and a record that fails can stand below this commit.
    on_main = git(checkout, "merge-base", "--is-ancestor", parents[1], main_ref)
    if on_main.returncode not in (0, 1):
        raise Stop("git merge-base failed: %s" % first_line(on_main))
    if on_main.returncode == 1:
        return None
    merged = git(checkout, "merge-tree", "--write-tree", parents[0], parents[1])
    if merged.returncode not in (0, 1):
        raise Stop("git merge-tree failed, so it is not known if %s is a clean merge of %s. It needs git 2.38 or "
                   "later. A gate record for %s itself needs no such check. Git says: %s"
                   % (commit, short(main_ref), commit, first_line(merged)))
    if merged.returncode == 1:
        return None
    return parents[0] if merged.stdout.split()[0] == git_out(checkout, "rev-parse", commit + "^{tree}") else None


def gate(run, checkout, main_ref, number, head, allow_missing_gate_record):
    """Return (problems, notes, the line for the report)."""
    commit = head
    while commit:
        code, out, error = run_script("gate_record.py", ["check", "--repo", str(checkout), "--run", str(run),
                                                         "--commit", commit, "--base", main_ref])
        if code == 0:
            more = "" if commit == head else " (the head adds only a clean merge of %s)" % short(main_ref)
            notes = ["gate: %s" % line for line in out.splitlines() if line.startswith(("skipped:", "note:"))]
            return [], notes, "gate: pass %s%s" % (commit, more)
        if code != 1:
            raise Stop("gate_record.py check did not run: %s" % last_line(error or out))
        lines = [line[len("refused: "):] for line in out.splitlines() if line.startswith("refused: ")]
        if not lines or not all(NO_RECORD in line for line in lines):
            # A record that is there and fails is never set aside, also when the commit below it has one that passes.
            return ["the gate record of %s does not pass: %s" % (commit, "; ".join(lines) or "no reason given")], \
                [], "gate: refused"
        commit = clean_update(checkout, main_ref, commit)
    if allow_missing_gate_record:
        return [], ["#%d merges with no gate record for %s. The owner chose that." % (number, head)], "gate: none"
    return ["#%d has no gate record for %s. Run the gate on it, or the owner types `merge %d without a gate record`."
            % (number, head, number)], [], "gate: none"


def checks(rollup):
    """Return (the names that wait, the names that failed, the number that was skipped, the number that passed)."""
    waiting, failed, skipped, passed = [], [], 0, 0
    for item in rollup:
        name = item.get("name") or item.get("context") or "?"
        if item.get("__typename") == "StatusContext":
            result, waits = item.get("state"), item.get("state") in ("PENDING", "EXPECTED")
        else:
            result, waits = item.get("conclusion"), item.get("status") != "COMPLETED"
        if waits:
            waiting.append(name)
        elif result == "SUCCESS":
            passed += 1
        elif result in SKIPPED:
            skipped += 1
        else:
            failed.append(name)
    return waiting, failed, skipped, passed


def thread_comments(thread, number):
    """Read the comments in order. A short list can hide a new question after a reply."""
    page = thread.get("comments") or {}
    count = page.get("totalCount")
    if type(count) is not int or count < 0:
        raise Stop("GitHub gave no number of comments for a review thread of #%d" % number)
    comments, ids = [], set()
    while True:
        nodes = page.get("nodes") or []
        comments.extend(nodes)
        ids.update(node["id"] for node in nodes)
        info = page.get("pageInfo") or {}
        if page.get("totalCount") != count or len(ids) != len(comments):
            break
        if info.get("hasNextPage") is False:
            if len(comments) == count:
                return comments
            break
        after = info.get("endCursor")
        if info.get("hasNextPage") is not True or not after or not nodes or len(comments) >= count:
            raise Stop("GitHub gave no next page of comments for a review thread of #%d" % number)
        args = ["api", "graphql", "-f", "query=" + THREAD_COMMENTS, "-f", "id=" + thread["id"], "-f", "after=" + after]
        page = gh_json(args)["data"]["node"]["comments"]
    raise Stop("GitHub gave an incomplete list of comments for a review thread of #%d" % number)


def comment_bodies(comments):
    """Read just the shared account's candidates, in batches. A missing node must not shift the replies."""
    for start in range(0, len(comments), 100):
        ids = [comment["id"] for comment in comments[start:start + 100]]
        args = ["api", "graphql", "-f", "query=" + SIGNATURES]
        for comment_id in ids:
            args += ["-f", "ids[]=" + comment_id]
        data = gh_json(args).get("data") or {}
        bodies = {node.get("id"): node.get("body") for node in data.get("nodes") or [] if node}
        for comment_id in ids:
            yield (bodies.get(comment_id) or "").strip()


def different_agent(first, replies):
    """Use the signature format in docs/TURNS.md. An unsigned opener can be answered by either agent."""
    bodies = comment_bodies([first] + replies)
    opening = next(bodies)
    if not opening:
        return False
    before = AGENT.match(opening)
    for answer in bodies:
        signed = AGENT.match(answer)
        if signed and signed.end() < len(answer) and (not before or signed[1].lower() != before[1].lower()):
            return True
    return False


def closed_by_opener(thread, first, last):
    """The opener must also have the last word and resolve the thread. A login can name both a bot and a user."""
    if thread.get("isResolved") is not True or last.get("state") != "SUBMITTED":
        return False
    author_id = (last.get("author") or {}).get("id")
    resolver_id = (thread.get("resolvedBy") or {}).get("id")
    opener_id = (first.get("author") or {}).get("id")
    return isinstance(author_id, str) and bool(author_id.strip()) and author_id == resolver_id == opener_id


def thread_answered(thread, comments, login):
    """An earlier reply covers a closing remark only when the opener made it and resolved the thread."""
    if not comments or comments[0].get("state") != "SUBMITTED":
        return False
    first = comments[0]
    author = first.get("author") or {}
    opener = author.get("login")
    if not isinstance(opener, str) or not opener.strip() or not author.get("__typename"):
        return False
    closed = closed_by_opener(thread, first, comments[-1])
    if closed and author.get("__typename") == "Bot" and all(
            c.get("author") == author and c.get("state") == "SUBMITTED" for c in comments):
        return True
    shared = author.get("__typename") == "User" and opener.lower() == login.lower()
    replies = comments[1:]
    candidates = []
    for reply in reversed(replies if closed else replies[-1:]):
        writer = reply.get("author") or {}
        if reply.get("state") == "SUBMITTED" and writer.get("__typename") == "User" and writer.get("login") == login:
            if not shared:
                return True
            candidates.append(reply)
    return bool(candidates) and different_agent(first, candidates)


def threads(repo, number):
    """Return (open threads with no answer, resolved threads to check, number of threads, merge settings)."""
    owner, name = repo.split("/")
    open_urls, resolved_urls, total, after = [], [], 0, None
    while True:
        args = ["api", "graphql", "-f", "query=" + THREADS, "-f", "owner=" + owner, "-f", "name=" + name,
                "-F", "number=%d" % number]
        if after:
            args += ["-f", "after=" + after]
        data = gh_json(args).get("data") or {}
        login = (data.get("viewer") or {}).get("login")
        repository = data.get("repository") or {}
        pull = repository.get("pullRequest") or {}
        node = pull.get("reviewThreads")
        if not isinstance(login, str) or not login.strip() or node is None:
            raise Stop("GitHub gave no review threads for #%d" % number)
        settings = {"queue": pull.get("isMergeQueueEnabled"), "merge_commit": repository.get("mergeCommitAllowed"),
                    "deletes_branch": repository.get("deleteBranchOnMerge")}
        if not all(isinstance(value, bool) for value in settings.values()):
            raise Stop("GitHub did not give each merge setting of the repository for #%d: %s" % (number, settings))
        for thread in node["nodes"]:
            total += 1
            comments = thread_comments(thread, number)
            if not thread_answered(thread, comments, login):
                last = comments[-1] if comments else {}
                urls = resolved_urls if thread.get("isResolved") is True else open_urls
                urls.append(last.get("url") or "a thread with no URL")
        page = node.get("pageInfo") or {}
        if page.get("hasNextPage") is False:
            if total != node["totalCount"]:
                raise Stop("GitHub gave %d of %s review threads for #%d" % (total, node["totalCount"], number))
            return open_urls, resolved_urls, total, settings
        after = page.get("endCursor")
        if not after:
            raise Stop("GitHub gave no next page of the review threads for #%d" % number)


def status(run, checkout, number, repo, main, allow_missing_gate_record):
    data, index, entry = read_plan(run, checkout, number, repo, main)
    main_ref = "refs/remotes/origin/%s" % main
    for earlier in data["order"][:index]:
        now = view(repo, earlier["number"], "state,baseRefName")
        if now["state"] != "MERGED" or now["baseRefName"] != main:
            return refuse("#%d is not next: #%d comes first and is not merged into %s."
                          % (number, earlier["number"], main))
    pr = view(repo, number, STATUS_FIELDS)
    head = pr["headRefOid"]
    if pr["state"] == "MERGED":
        if pr["baseRefName"] != main:
            return refuse("#%d merged into %s, not into %s." % (number, pr["baseRefName"], main))
        merged_at = (pr.get("mergeCommit") or {}).get("oid")
        if not merged_at:
            raise Stop("GitHub says that #%d is merged and names no merge commit" % number)
        say("merged: #%d at %s" % (number, merged_at))
        return 0
    if pr["state"] != "OPEN":
        return refuse("#%d is closed and not merged. The owner opens it again, or takes it out of the order." % number)
    if pr["baseRefName"] != main:
        return refuse("#%d has the base %s. Set its base to %s, then run status again."
                      % (number, pr["baseRefName"], main))
    if pr["headRefName"] != entry["head_branch"] or not BRANCH.fullmatch(pr["headRefName"]):
        return refuse("the head branch of #%d is %r on GitHub and %r in the plan. Run `land.py plan` again."
                      % (number, pr["headRefName"], entry["head_branch"]))
    fetch(checkout, [main, pr["headRefName"]])
    main_commit = git_out(checkout, "rev-parse", "--verify", main_ref + "^{commit}")
    local = git_out(checkout, "rev-parse", "--verify", "refs/remotes/origin/%s^{commit}" % pr["headRefName"])
    if local != head:
        raise Stop("origin/%s is %s here and %s on GitHub. The branch moved a moment ago, or origin of --checkout "
                   "is not %s." % (pr["headRefName"], local, head, repo))
    answer = gh_json(["api", "repos/%s/git/ref/heads/%s" % (repo, main)])
    on_github = (answer.get("object") or {}).get("sha") if isinstance(answer, dict) else None
    if not on_github:
        raise Stop("GitHub gave no commit for the branch %s of %s" % (main, repo))
    if on_github != main_commit:
        raise Stop("origin/%s is %s here and %s on GitHub. The branch moved a moment ago, or origin of --checkout "
                   "is not %s. Run status again. If it stops again, give a --checkout whose origin is that "
                   "repository." % (main, main_commit, on_github, repo))
    problems, notes = [], []
    if head != entry["head"]:
        notes.append("the head of #%d changed since the plan: %s then, %s now." % (number, entry["head"], head))
    if pr["isDraft"]:
        problems.append("#%d is a draft. The owner marks it as ready for review." % number)
    if pr.get("mergeable") == "CONFLICTING":
        problems.append("#%d conflicts with %s. Someone must merge %s into the branch and solve the conflict."
                        % (number, main, main))
    elif pr.get("mergeable") != "MERGEABLE":
        problems.append("GitHub has not said yet if #%d can merge. Run status again in a minute." % number)
    elif brings_changes(checkout, main_ref, head):
        problems.append("#%d does not hold the last changes of %s. Update it, wait for the checks, then run status "
                        "again." % (number, main))
    seen = note_first_seen(run, [head])[head]
    now = time.time()
    if seen > now:
        problems.append("%s holds a time in the future for the head of #%d. Remove the entry %s, then run status again."
                        % (run / "land" / "seen.json", number, head))
    elif now - seen < SETTLE_SECONDS:
        problems.append("this script first saw the head of #%d less than %d minutes ago, so not each check and review "
                        "bot shows. Run status again in %d seconds."
                        % (number, SETTLE_SECONDS // 60, math.ceil(SETTLE_SECONDS - (now - seen))))
    if pr["reviewDecision"] == "CHANGES_REQUESTED":
        notes.append("a reviewer of #%d asks for changes." % number)
    waiting, failed, skipped, passed = checks(pr["statusCheckRollup"])
    if failed:
        problems.append("#%d has failed checks: %s." % (number, ", ".join(failed)))
    if waiting:
        problems.append("#%d waits for checks: %s." % (number, ", ".join(waiting)))
    if not passed:
        notes.append("#%d has no check that ran and passed on %s." % (number, head))
    open_urls, resolved_urls, total, settings = threads(repo, number)
    if settings["queue"]:
        problems.append("%s has a merge queue. The queue chooses the merge method and the moment, so this skill cannot "
                        "land #%d." % (main, number))
    if not settings["merge_commit"]:
        problems.append("the repository does not allow a merge commit, so this skill cannot land #%d." % number)
    if settings["deletes_branch"]:
        notes.append("the repository deletes a head branch after its merge, so GitHub deletes the branch %s. GitHub "
                     "then sets the base of a pull request above it to %s." % (pr["headRefName"], main))
    if open_urls:
        more = " and %d more." % (len(open_urls) - 5) if len(open_urls) > 5 else ""
        problems.append("#%d has review threads with no answer: %d. %s%s A thread that the same agent opened and "
                        "answered counts too: resolve it when it is settled, or have the other agent reply."
                        % (number, len(open_urls), " ".join(open_urls[:5]), more))
    if resolved_urls:
        notes.append("#%d has resolved review threads with no confirmed reply from this account: %d. %s"
                     % (number, len(resolved_urls), " ".join(resolved_urls)))
    bots = {}
    for one in data["order"][:index + 1]:
        for login, commit in bot_reviews(repo, one["number"]):
            bots[login] = bots.get(login, False) or (one["number"] == number and commit == head)
    silent = sorted(login for login, reviewed in bots.items() if not reviewed)
    if silent:
        notes.append("#%d has no review on its head %s from: %s. Each one is a bot that wrote a review on a pull "
                     "request of the plan. It can still be at work, or it has nothing to say on this commit."
                     % (number, head, ", ".join(silent)))
    gate_problems, gate_notes, gate_line = gate(run, checkout, main_ref, number, head, allow_missing_gate_record)
    say("#%d %s" % (number, pr["title"]))
    say("checks: %d passed, %d skipped, %d wait, %d failed" % (passed, skipped, len(waiting), len(failed)))
    say("threads: %d with no answer, of %d" % (len(open_urls), total))
    say(gate_line)
    for note in notes + gate_notes:
        say("note: %s" % note)
    for problem in problems + gate_problems:
        refuse(problem)
    if problems or gate_problems:
        return 1
    ready = read_ready(run)
    ready[str(number)] = {"main": main_commit, "head": head}
    (run / "land" / "ready.json").write_text(json.dumps(ready, indent=2) + "\n", encoding="utf-8")
    say("ready: #%d at %s" % (number, head))
    return 0


def bot_reviews(repo, number):
    """Return (login, commit) for each review of a pull request that an account of the type Bot wrote."""
    path = "repos/%s/pulls/%d/reviews" % (repo, number)
    code, out, error = run_gh(["api", "--paginate", path, "--jq",
                               ".[] | [.user.login, .user.type, .commit_id] | @json"])
    if code != 0:
        raise Stop("gh api %s failed: %s" % (path, error))
    rows = [json.loads(line) for line in out.split("\n") if line.strip()]
    return [(login, commit) for login, kind, commit in rows if kind == "Bot" and isinstance(login, str)]


def own_comments(repo, number):
    code, out, error = run_gh(["api", "user", "--jq", ".login"])
    if code != 0 or not out.strip():
        raise Stop("gh api user failed: %s" % error)
    login, rows = out.strip(), []
    for kind in COMMENTS:
        path = "repos/%s/%s" % (repo, kind % number)
        code, out, error = run_gh(["api", "--paginate", path, "--jq", ".[] | [.user.login, .html_url, .body] | @json"])
        if code != 0:
            raise Stop("gh api %s failed: %s" % (path, error))
        # Not splitlines(): it also splits at U+2028 and U+0085, which can stand inside a comment.
        rows += [json.loads(line) for line in out.split("\n") if line.strip()]
    return [(url, body or "") for author, url, body in rows if author == login]


def verify(run, checkout, number, repo, main):
    read_plan(run, checkout, number, repo, main)
    main_ref = "refs/remotes/origin/%s" % main
    pr = view(repo, number, "state,baseRefName,mergeCommit")
    if pr["state"] != "MERGED":
        return refuse("#%d is not merged." % number)
    merge = (pr.get("mergeCommit") or {}).get("oid")
    if not merge:
        raise Stop("GitHub names no merge commit for #%d" % number)
    if pr["baseRefName"] != main:
        return refuse("#%d merged into %s, not into %s. Its commits are not on %s."
                      % (number, pr["baseRefName"], main, main))
    fetch(checkout, [main])
    if git(checkout, "merge-base", "--is-ancestor", merge, main_ref).returncode != 0:
        raise Stop("the merge commit %s of #%d is not on %s after a fetch. Is --checkout a checkout of %s?"
                   % (merge, number, short(main_ref), repo))
    problems, named = [], {}
    parents = git_out(checkout, "rev-list", "--parents", "-n", "1", merge).split()[1:]
    ready = read_ready(run).get(str(number))
    if len(parents) == 2 and ready is None:
        say("note: `status` gave no `ready:` line for #%d in this run folder, so it did not check the merged commits "
            "together." % number)
    elif len(parents) == 2 and ready != {"main": parents[0], "head": parents[1]}:
        say("note: #%d merged %s into %s at %s. The last `ready:` line was for other commits (%s), so `status` did not "
            "check the merged commits together." % (number, parents[1], main, parents[0], json.dumps(ready)))
    if len(parents) != 2:
        problems.append("#%d was merged with a squash or a rebase, not with a merge commit. The gate check of a pull "
                        "request above it in the stack then refuses, and the commits of its branch are not on %s."
                        % (number, main))
    for url, body in own_comments(repo, number):
        for token in sorted(set(COMMIT.findall(body.lower()))):
            result = git(checkout, "rev-parse", "--verify", "--quiet", token + "^{commit}")
            if result.returncode not in (0, 1):
                raise Stop("git rev-parse failed for %s: %s" % (token, first_line(result)))
            full = result.stdout.strip()
            if result.returncode == 0 and full.startswith(token):
                named.setdefault(full, url)
            elif re.search("[0-9]", token) and re.search("[a-f]", token):
                # A word of digits only, or of letters only, is a number or a word, not a commit that is gone.
                problems.append("%s names %s. That is not one commit of this repository." % (url, token))
    for full, url in sorted(named.items()):
        code, out, error = run_script("github_writes.py", ["check-commit", "--repo", str(checkout), "--commit", full,
                                                           "--branch", main])
        if code == 1:
            problems.append("%s names %s. That commit is not on %s." % (url, full, short(main_ref)))
        elif code != 0:
            raise Stop("github_writes.py check-commit did not run: %s" % last_line(error or out))
    for problem in problems:
        refuse(problem)
    if problems:
        return 1
    say("verified: #%d is on %s with the merge commit %s. Commit ids checked: %d, all on %s."
        % (number, short(main_ref), merge, len(named), short(main_ref)))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("plan", "status", "verify"):
        command = commands.add_parser(name)
        command.add_argument("--run", required=True, type=Path)
        command.add_argument("--repo", required=True)
        command.add_argument("--main", default="main")
        if name == "plan":
            command.add_argument("--pr", type=int, action="append", required=True)
        else:
            command.add_argument("--checkout", required=True, type=Path)
            command.add_argument("--pr", type=int, required=True)
        if name == "status":
            command.add_argument("--allow-missing-gate-record", action="store_true")
    args = parser.parse_args(argv)
    try:
        args.run = args.run.expanduser().resolve()
        if not (args.run / "WORKLIST.md").is_file():
            return fail("not a run folder (it holds no WORKLIST.md): %s" % args.run)
        if args.command == "plan":
            return plan(args.run, args.repo, args.pr, args.main)
        checkout = args.checkout.expanduser().resolve()
        if args.command == "status":
            return status(args.run, checkout, args.pr, args.repo, args.main, args.allow_missing_gate_record)
        return verify(args.run, checkout, args.pr, args.repo, args.main)
    except (Stop, github_writes.GitDidNotRun) as stop:
        return fail(str(stop))
    except OSError as error:
        return fail("cannot read or write a file: %s" % error)
    except (ValueError, KeyError) as error:
        return fail("cannot read the answer of GitHub: %r" % error)
    except Exception as error:  # a crash must never look like exit 1 (refused)
        return fail("unexpected failure in land.py: %r" % error)


if __name__ == "__main__":
    sys.exit(main())
