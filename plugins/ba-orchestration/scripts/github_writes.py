#!/usr/bin/env python3
"""Check a commit before a GitHub reply names it, and log the GitHub writes of a run.

  github_writes.py check-commit --repo DIR --commit SHA --branch NAME
  github_writes.py log --run DIR --helper NAME --kind KIND --target URL [--commit SHA] [--note TEXT]
  github_writes.py unlogged --run DIR < urls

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
counts as not in the log.
For log and unlogged, DIR must hold WORKLIST.md, as each run folder does.

Exit 0: the commit is on the remote branch, the line was written, or every URL
is in the log. Exit 1: check-commit refused, with one "refused:" line (SHA is
not a commit id, it is not one commit of this repository, the commit is not on
the branch, or the remote has no such branch), or unlogged printed one
"unlogged:" line for each URL that the log does not hold. Exit 2: the command
did not do its work (bad arguments (for log, also a bad commit id), git failed,
the clone is shallow and does not show that the commit is on the branch,
the log cannot be read or written). Post no reply that names the commit on
exit 1 or exit 2 of check-commit.

Python 3.9 or later, standard library only.
"""

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import check_checkout

LOG_NAME = "github-writes.jsonl"
KINDS = ("comment", "reply", "label", "review-request", "pull-request", "issue", "edit", "merge")
SHA = re.compile(r"[0-9a-fA-F]{7,40}")
# Git sets these for a hook. Each one would make "git -C DIR" read another repository than DIR.
OTHER_REPO = ("GIT_DIR", "GIT_COMMON_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
              "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_NAMESPACE")


def fail(message):
    print("error: %s" % message, file=sys.stderr)
    return 2


def refuse(message):
    print("refused: %s" % message)
    return 1


class GitDidNotRun(Exception):
    pass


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


def logged_targets(run):
    """Return the set of targets in the log, or an error string."""
    path = run / LOG_NAME
    if not path.exists():
        return set()
    try:
        # Not splitlines(): a note can hold a character such as U+2028, which it also takes as a line end.
        # errors="replace": a line that was cut inside a character must not hide the other lines.
        lines = path.read_text(encoding="utf-8", errors="replace").split("\n")
    except OSError as error:
        return "cannot read %s: %s" % (LOG_NAME, error)
    targets = set()
    for number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except ValueError:
            entry = None
        if isinstance(entry, dict) and isinstance(entry.get("target"), str):
            targets.add(entry["target"])
        else:
            print("skipped: line %d of %s is broken" % (number, LOG_NAME), file=sys.stderr)
    return targets


def unlogged(run, text):
    targets = logged_targets(run)
    if isinstance(targets, str):
        return fail(targets)
    urls = list(dict.fromkeys(line.strip() for line in text.splitlines() if line.strip()))
    missing = [url for url in urls if url not in targets]
    for url in missing:
        print("unlogged: %s" % url)
    if missing:
        return 1
    print("all logged: %d" % len(urls))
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
        return unlogged(folder, sys.stdin.read())
    except GitDidNotRun as error:
        return fail(error)
    except Exception as error:  # a crash must never look like a commit that is on the remote
        return fail("unexpected failure in github_writes.py: %r" % error)


if __name__ == "__main__":
    sys.exit(main())
