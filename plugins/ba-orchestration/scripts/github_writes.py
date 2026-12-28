#!/usr/bin/env python3
"""Check a commit before a GitHub reply names it, and log the GitHub writes of a run.

  github_writes.py check-commit --repo DIR --commit SHA --branch NAME
  github_writes.py log --run DIR --helper NAME --kind KIND --target URL [--commit SHA] [--note TEXT]
  github_writes.py unlogged --run DIR [--posts] < urls
  github_writes.py compare --run DIR --repo OWNER/NAME --since TIME

check-commit tells if the commit SHA is on the branch NAME of the remote
"origin". It asks the remote for the branch, fetches that one branch, and tests
if SHA is an ancestor of the head of the branch. The fetch updates
refs/remotes/origin/NAME. It changes no file and no local branch. NAME is the
branch without "origin/": the head branch of the pull request, or the branch
that the pull request merged into. SHA is 7 to 40 hex characters.

log appends one JSON line to github-writes.jsonl in the run folder DIR: the
time (UTC), the helper, the kind and the target, and the commit and the note
when they are given. URL is the https URL of the thing that was written.

unlogged reads URLs from standard input, one on each line, and prints each one
that is not the target of a line in the log. A missing log counts as empty. A
broken line is left out, with one "skipped:" line on standard error, so its URL
counts as not in the log. With --posts, only a line of the kind comment, reply or
review-request counts: the line of an edit holds the same URL as the post, and it
does not show that the post was logged.

compare asks GitHub (it only reads) for the writes of the account of gh in the
repository OWNER/NAME at or after TIME, in UTC, for example
2026-12-24T07:16:00Z. It prints one "unlogged:" line for each write with no
line of the same kind and target in the log. It covers new issues, comments and
labels on issues, new pull requests, merges, the text of a review, and edits
of a title or a text, one line for each edited thing. A label also needs its
name as the note, and each time that it was set needs its own line. The kinds
comment, reply and review-request count as one. It does not cover new comments,
replies, labels and review requests on a pull request, and also no close,
reopen, removed label, changed base or resolved thread. A "cut:" line on
standard error names a list that GitHub did not give in full. When no write is
unlogged, the last line then says "logged, in the part that was read:".
For log, unlogged and compare, DIR must hold WORKLIST.md, as each run folder
does.

Exit 0: the commit is on the remote branch, the line was written, or the log
holds every URL or write. Exit 1: check-commit refused, with one "refused:" line (SHA is
not a commit id, it is not one commit of this repository, the commit is not on
the branch, or the remote has no such branch), or unlogged or compare printed
one "unlogged:" line for each URL or write that the log does not hold. Exit 2:
the command did not do its work (bad arguments (for log, also a bad commit id),
git or gh failed, the clone is shallow and does not show that the commit is on
the branch, the log cannot be read or written). Post no reply that names the commit on
exit 1 or exit 2 of check-commit.

Python 3.9 or later, standard library only.
"""

import argparse
import json
import os
import re
import subprocess
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import check_checkout

LOG_NAME = "github-writes.jsonl"
KINDS = ("comment", "reply", "label", "review-request", "pull-request", "issue", "edit", "merge")
POSTS = ("comment", "reply", "review-request")
SHA = re.compile(r"[0-9a-fA-F]{7,40}")
REPO = re.compile(r"[A-Za-z0-9._-]+/[A-Za-z0-9._-]+")
# Git sets these for a hook. Each one would make "git -C DIR" read another repository than DIR.
OTHER_REPO = ("GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
              "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE")
# The issues and the pull requests that changed, with each thing on them that a write of the account can be.
# shortcut: one page of 100 for each list of an item, and the 1,000 items that a search gives. A longer list prints
# "cut:". Read the further pages when a run meets that line.
# On timelineItems, totalCount also counts the events of other types. filteredCount does not.
CHANGED = """
query($search: String!, $after: String) {
  search(type: ISSUE, query: $search, first: 25, after: $after) {
    issueCount
    pageInfo { hasNextPage endCursor }
    nodes {
      __typename
      ... on Issue {
        url createdAt author { login }
        userContentEdits(first: 100) { totalCount nodes { editedAt editor { login } } }
        timelineItems(last: 100, itemTypes: [RENAMED_TITLE_EVENT, LABELED_EVENT]) {
          totalCount: filteredCount nodes { ...event }
        }
        comments(last: 100) { totalCount nodes { url createdAt lastEditedAt author { login } editor { login } } }
      }
      ... on PullRequest {
        url createdAt mergedAt author { login } mergedBy { login }
        userContentEdits(first: 100) { totalCount nodes { editedAt editor { login } } }
        timelineItems(last: 100, itemTypes: [RENAMED_TITLE_EVENT]) {
          totalCount: filteredCount nodes { ...event }
        }
        comments(last: 100) { totalCount nodes { url lastEditedAt editor { login } } }
        reviews(last: 100) {
          totalCount nodes { url state body submittedAt lastEditedAt author { login } editor { login } }
        }
        reviewThreads(last: 100) {
          totalCount nodes { comments(last: 100) { totalCount nodes { url lastEditedAt editor { login } } } }
        }
      }
    }
  }
}
fragment event on IssueTimelineItems {
  __typename
  ... on RenamedTitleEvent { createdAt actor { login } }
  ... on LabeledEvent { createdAt actor { login } label { name } }
}
"""


def fail(message):
    print("error: %s" % message, file=sys.stderr)
    return 2


def refuse(message):
    print("refused: %s" % message)
    return 1


class GitDidNotRun(Exception):
    pass


class GhDidNotRun(Exception):
    """gh did not run or it failed, so nothing was compared."""


def git_env():
    return {name: value for name, value in check_checkout.base_env().items() if name not in OTHER_REPO}


def run_git(repo, args, env=None):
    try:
        return subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True, text=True, env=env or git_env(), timeout=check_checkout.DEFAULT_TIMEOUT,
        )
    except FileNotFoundError:
        raise GitDidNotRun("git is not on PATH")
    except subprocess.TimeoutExpired:
        raise GitDidNotRun("git timed out: %s" % args[0])


def first_line(result):
    lines = (result.stderr or result.stdout).strip().splitlines()
    return lines[0][:200] if lines else "exit %d" % result.returncode


def refuse_or_shallow(repo, commit, branch, message):
    # The command in the message holds no branch name: a branch name can hold shell characters.
    # A shallow clone does not hold the old commits, so "not found" and "no ancestor" prove nothing there.
    if run_git(repo, ["rev-parse", "--is-shallow-repository"]).stdout.strip() == "true":
        return fail("the clone is shallow, so the check cannot tell if %s is on origin/%s. "
                    "Push the commit if it is not pushed. The owner of the clone can deepen it with: "
                    "git fetch --unshallow origin" % (commit, branch))
    return refuse(message)


def check_commit(repo, commit, branch):
    if not SHA.fullmatch(commit):
        return refuse("%s is not a commit id (7 to 40 hex characters)" % commit)
    ref = "refs/heads/%s" % branch
    tracking = "refs/remotes/origin/%s" % branch
    # check-ref-format also refuses a pattern such as "*", which ls-remote would match against every branch.
    if run_git(repo, ["check-ref-format", ref]).returncode != 0:
        return fail("not a branch name: %s" % branch)
    env = check_checkout.ssh_env(repo, git_env(), check_checkout.DEFAULT_TIMEOUT)
    if isinstance(env, str):
        return fail("git %s" % env)
    remote = run_git(repo, ["ls-remote", "--exit-code", "--heads", "origin", ref], env)
    if remote.returncode == 2:
        hint = " (give the name without origin/)" if branch.startswith("origin/") else ""
        return refuse("origin has no branch %s%s" % (branch, hint))
    if remote.returncode != 0:
        return fail("git ls-remote failed: %s" % first_line(remote))
    fetch = run_git(repo, ["fetch", "--quiet", "--no-tags", "origin", "+%s:%s" % (ref, tracking)], env)
    if fetch.returncode != 0:
        return fail("git fetch failed: %s" % first_line(fetch))
    # The fetch ran first, so a commit that is on the remote branch is known here.
    found = run_git(repo, ["rev-parse", "--verify", "--quiet", "%s^{commit}" % commit])
    full = found.stdout.strip()
    # Without the second test, git takes a branch or a tag with the name SHA before the commit SHA.
    if found.returncode != 0 or not full.startswith(commit.lower()):
        return refuse_or_shallow(repo, commit, branch, "%s is not one commit of this repository. Give the full commit id." % commit)
    inside = run_git(repo, ["merge-base", "--is-ancestor", full, tracking])
    if inside.returncode == 0:
        print("on remote: %s origin/%s" % (full, branch))
        return 0
    if inside.returncode == 1:
        return refuse_or_shallow(
            repo, full, branch, "%s is not on origin/%s (it is not pushed there, or --branch is wrong)" % (full, branch))
    return fail("git merge-base failed: %s" % first_line(inside))


def log_write(run, helper, kind, target, commit, note):
    helper = helper.strip()
    target = target.strip()
    if not helper:
        return fail("--helper is empty")
    if not target.startswith("https://"):
        return fail("the target is not an https URL: %s" % target)
    if commit and not SHA.fullmatch(commit):
        return fail("%s is not a commit id (7 to 40 hex characters)" % commit)
    line = {
        "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "helper": helper,
        "kind": kind,
        "target": target,
    }
    if commit:
        line["commit"] = commit
    if note:
        line["note"] = note
    data = (json.dumps(line, ensure_ascii=False) + "\n").encode("utf-8")
    try:
        # One write on an append-only handle: two helpers that log at the same moment do not mix their lines.
        handle = os.open(str(run / LOG_NAME), os.O_RDWR | os.O_APPEND | os.O_CREAT, 0o644)
        try:
            size = os.fstat(handle).st_size
            if size and os.pread(handle, 1, size - 1) != b"\n":
                # An earlier write was cut short. Start a new line, so that this entry stays whole.
                data = b"\n" + data
            written = os.write(handle, data)
        finally:
            os.close(handle)
        if written != len(data):
            return fail("cannot write %s: only %d of %d bytes were written" % (LOG_NAME, written, len(data)))
    except OSError as error:
        return fail("cannot write %s: %s" % (LOG_NAME, error))
    print("logged: %s %s" % (kind, target))
    return 0


def logged_entries(run):
    """Return the lines of the log that have a target, or an error string."""
    path = run / LOG_NAME
    if not path.exists():
        return []
    try:
        # Not splitlines(): a note can hold a character such as U+2028, which it also takes as a line end.
        # Bytes, decoded line by line: a line that was cut inside a character must not hide the other lines.
        lines = path.read_bytes().split(b"\n")
    except OSError as error:
        return "cannot read %s: %s" % (LOG_NAME, error)
    entries = []
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            entry = json.loads(line.decode("utf-8"))
        except ValueError:
            entry = None
        if isinstance(entry, dict) and isinstance(entry.get("target"), str):
            entries.append(entry)
        else:
            print("skipped: line %d of %s is broken" % (number, LOG_NAME), file=sys.stderr)
    return entries


def unlogged(run, text, posts):
    entries = logged_entries(run)
    if isinstance(entries, str):
        return fail(entries)
    targets = {entry["target"] for entry in entries if not posts or entry.get("kind") in POSTS}
    urls = list(dict.fromkeys(line.strip() for line in text.splitlines() if line.strip()))
    missing = [url for url in urls if url not in targets]
    for url in missing:
        print("unlogged: %s" % url)
    if missing:
        return 1
    print("all logged: %d" % len(urls))
    return 0


def run_gh(args):
    """Run gh. Return (exit code, standard output, first line of the error)."""
    try:
        result = subprocess.run(["gh", *args], capture_output=True, timeout=120, encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return 127, "", "gh is not on PATH"
    except subprocess.TimeoutExpired:
        return 124, "", "gh timed out"
    return result.returncode, result.stdout, first_line(result)


def ask_gh(*args):
    """Return the standard output of gh. Raise GhDidNotRun when gh fails or answers nothing."""
    code, output, error = run_gh(["api", *args])
    if code != 0:
        raise GhDidNotRun("gh api %s failed: %s" % (args[0], error))
    if not output.strip():
        raise GhDidNotRun("gh api %s gave no answer" % args[0])
    return output


def changed_items(name, since, cut):
    """Return each issue and pull request of the repository that changed at or after since. A short list calls cut."""
    items, cursor = {}, None  # by URL: an item that changes during the search can stand on two pages
    while True:
        args = ["graphql", "-f", "query=" + CHANGED, "-f", "search=repo:%s updated:>=%s" % (name, since)]
        found = json.loads(ask_gh(*args, *(["-f", "after=" + cursor] if cursor else [])))["data"]["search"]
        items.update((item["url"], item) for item in found["nodes"])
        if not found["pageInfo"]["hasNextPage"]:
            break
        cursor = found["pageInfo"]["endCursor"]
        if not cursor:
            raise GhDidNotRun("GitHub gave no cursor for the next page of the search")
    if len(items) < found["issueCount"]:
        cut("the search gave %d of %d issues and pull requests" % (len(items), found["issueCount"]))
    return items.values()


def item_writes(item, account, since, cut):
    """Return (kind, URL, label name or None) for each write of the account on one item. A short list calls cut."""
    url = item["url"]

    def nodes(parent, key):
        part = parent.get(key) or {"nodes": [], "totalCount": 0}  # an issue has no reviews and no threads
        if part["totalCount"] > len(part["nodes"]):
            cut("%s: read %d of %d %s" % (url, len(part["nodes"]), part["totalCount"], key))
        return part["nodes"]

    def mine(user, at):
        # GitHub gives each time as YYYY-MM-DDTHH:MM:SSZ, so the text order is the time order.
        return bool(user and at) and user["login"] == account and at >= since

    issue = item["__typename"] == "Issue"
    comments, reviews = nodes(item, "comments"), nodes(item, "reviews")
    replies = [reply for thread in nodes(item, "reviewThreads") for reply in nodes(thread, "comments")]
    events = nodes(item, "timelineItems")
    writes = []
    if mine(item["author"], item["createdAt"]):
        writes.append(("issue" if issue else "pull-request", url, None))
    if mine(item.get("mergedBy"), item.get("mergedAt")):
        writes.append(("merge", url, None))
    # The first entry of the edit list can be the text at the creation. That is no edit.
    if any(mine(edit["editor"], edit["editedAt"]) and edit["editedAt"] > item["createdAt"]
           for edit in nodes(item, "userContentEdits")) \
            or any(event["__typename"] == "RenamedTitleEvent" and mine(event["actor"], event["createdAt"])
                   for event in events):
        writes.append(("edit", url, None))
    if issue:
        writes += [("label", url, event["label"]["name"]) for event in events
                   if event["__typename"] == "LabeledEvent" and mine(event["actor"], event["createdAt"])]
        writes += [("comment", comment["url"], None) for comment in comments
                   if mine(comment["author"], comment["createdAt"])]
    # A reply on a thread also makes a review: the state COMMENTED and no text. That is no summary.
    writes += [("comment", review["url"], None) for review in reviews
               if mine(review["author"], review["submittedAt"])
               and (review["body"] or review["state"] != "COMMENTED")]
    writes += [("edit", text["url"], None) for text in comments + reviews + replies
               if mine(text["editor"], text["lastEditedAt"])]
    return writes


def compare(run, repo, since):
    if not REPO.fullmatch(repo):
        return fail("--repo is <owner>/<name> on GitHub, not a folder: %s" % repo)
    form = "%Y-%m-%dT%H:%M:%SZ"
    try:
        # strptime also takes "T7:16:00Z", which does not sort as text.
        since = datetime.strptime(since, form).strftime(form)
    except ValueError:
        return fail("--since is not a UTC time such as 2026-12-24T07:16:00Z: %s" % since)
    entries = logged_entries(run)
    if isinstance(entries, str):
        return fail(entries)
    short = []

    def cut(text):
        short.append(text)
        print("cut: " + text, file=sys.stderr)

    try:
        account = ask_gh("user", "--jq", ".login").strip()
        # A search in a repository that does not exist gives an empty list and no error. This call gives the error.
        name = ask_gh("repos/" + repo, "--jq", ".full_name").strip()
        writes = [write for item in changed_items(name, since, cut)
                  for write in item_writes(item, account, since, cut)]
    except (ValueError, KeyError, TypeError, AttributeError) as error:
        return fail("GitHub gave an answer in another form: %r" % error)
    held = Counter()
    for entry in entries:
        # A comment that answers a review or that starts one can stand in the log as another kind.
        kind = "comment" if entry.get("kind") in POSTS else entry.get("kind")
        held[kind, entry["target"], entry.get("note") if kind == "label" else None] += 1
    # Only a label can be there two times: it was removed and set again. Each time needs its own line.
    missing = list((Counter(writes) - held).elements())
    for kind, url, label in missing:
        print("unlogged: %s %s%s" % (kind, url, " (%s)" % label if label else ""))
    if missing:
        return 1
    print("%s: %d" % ("logged, in the part that was read" if short else "all logged", len(writes)))
    return 0


def build_parser():
    parser = argparse.ArgumentParser(description="Check a commit before a reply names it, and log GitHub writes.")
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser("check-commit", help="exit 0 only when the commit is on the remote branch")
    check.add_argument("--repo", required=True, help="a checkout or worktree of the repository")
    check.add_argument("--commit", required=True, help="the commit id that the reply names")
    check.add_argument("--branch", required=True, help="the branch on origin, without origin/")
    log = commands.add_parser("log", help="append one line to github-writes.jsonl")
    log.add_argument("--run", required=True, help="the run folder")
    log.add_argument("--helper", required=True, help="<group>-<role>, or orchestrator")
    log.add_argument("--kind", required=True, choices=KINDS)
    log.add_argument("--target", required=True, help="the https URL of the thing that was written")
    log.add_argument("--commit", help="the commit id that a reply names")
    log.add_argument("--note", help="a label name, a reviewer name or a few words")
    missing = commands.add_parser("unlogged", help="print each URL on standard input that the log does not hold")
    missing.add_argument("--run", required=True, help="the run folder")
    missing.add_argument("--posts", action="store_true", help="count only the lines of a comment, a reply or a review "
                                                              "request, not the line of an edit")
    against = commands.add_parser("compare", help="print the issues, new pull requests, merges, review "
                                                 "texts and edits on GitHub that the log does not hold")
    against.add_argument("--run", required=True, help="the run folder")
    against.add_argument("--repo", required=True, help="the repository on GitHub, as owner/name")
    against.add_argument("--since", required=True, help="the start of the run in UTC, as 2026-12-24T07:16:00Z")
    return parser


def main(argv=None):
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as error:
        return 0 if error.code == 0 else 2
    try:
        folder = Path(args.repo if args.command == "check-commit" else args.run).expanduser()
        if not folder.is_dir():
            return fail("not a folder: %s" % folder)
        if args.command == "check-commit":
            return check_commit(folder, args.commit, args.branch)
        if not (folder / "WORKLIST.md").is_file():
            return fail("not a run folder: %s (no WORKLIST.md)" % folder)
        if args.command == "log":
            return log_write(folder, args.helper, args.kind, args.target, args.commit, args.note)
        if args.command == "compare":
            return compare(folder, args.repo, args.since)
        return unlogged(folder, sys.stdin.read(), args.posts)
    except (GitDidNotRun, GhDidNotRun) as error:
        return fail(error)
    except Exception as error:  # a crash must never look like a commit that is on the remote
        return fail("unexpected failure in github_writes.py: %r" % error)


if __name__ == "__main__":
    sys.exit(main())
