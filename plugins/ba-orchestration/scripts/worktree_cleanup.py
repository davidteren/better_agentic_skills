#!/usr/bin/env python3
"""Decide whether a builder worktree can be removed, and remove it only when it can.

  worktree_cleanup.py check  --repo DIR --branch NAME --base REF
  worktree_cleanup.py remove --repo DIR --branch NAME --base REF
  worktree_cleanup.py stale  --repo DIR --base REF

check and remove look at the one worktree whose branch is NAME. remove deletes
that worktree and the local branch only when the worktree is clean and every
commit is already in REF. Clean means no changed, untracked or ignored file:
git worktree remove deletes ignored files with the folder, so a worktree that
holds any (build output too) is kept. It never uses --force, and it never
deletes the main checkout. A squash merge does not count: those commits are not
in REF, so the worktree is kept. That is a default to revisit.

stale lists worktrees whose commit is contained in REF, or that have no branch
(detached), with the size of the directory in bytes. A branch whose remote was
deleted is not detected. It removes nothing.

Exit 0: check says remove, remove did, stale listed (even if the list is
empty), or the branch has no worktree. Exit 1: kept, with one reason line, or
remove took the worktree away but kept the branch ("branch kept"). Exit 2: the
check did not run, REF does not exist (all three commands), or git worktree
remove failed after the check. Do not assume what is left on exit 2.

Python 3.9 or later, standard library only.
"""

import argparse
import os
import subprocess
import sys
from pathlib import Path


def fail(message):
    print("error: %s" % message, file=sys.stderr)
    return 2


def run_git(repo, args):
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    try:
        return subprocess.run(
            ["git", "-C", str(repo), *args],
            capture_output=True, text=True, env=env, timeout=60,
        )
    except FileNotFoundError:
        return None
    except subprocess.TimeoutExpired:
        return "timeout"


def git_ok(result):
    if result is None:
        return "git is not on PATH"
    if result == "timeout":
        return "git timed out"
    if result.returncode != 0:
        return None
    return result


def worktrees(repo):
    """Return a list of {path, branch or None, detached} or an error string."""
    shown = run_git(repo, ["worktree", "list", "--porcelain"])
    if isinstance(shown, str) or shown is None:
        return "git is not on PATH" if shown is None else shown
    if shown.returncode != 0:
        return "not a git repository"
    found = []
    current = None
    for line in shown.stdout.splitlines():
        if line.startswith("worktree "):
            if current:
                found.append(current)
            current = {"path": Path(line[len("worktree "):]), "branch": None, "detached": False}
        elif current is not None and line.startswith("branch "):
            ref = line[len("branch "):]
            prefix = "refs/heads/"
            current["branch"] = ref[len(prefix):] if ref.startswith(prefix) else ref
        elif current is not None and line == "detached":
            current["detached"] = True
    if current:
        found.append(current)
    return found


def directory_size(path):
    total = 0
    for root, dirs, files in os.walk(path, followlinks=False):
        for name in files:
            try:
                total += (Path(root) / name).stat().st_size
            except OSError:
                continue
    return total


def is_main_checkout(repo, path):
    common = git_ok(run_git(repo, ["rev-parse", "--path-format=absolute", "--git-common-dir"]))
    this = git_ok(run_git(path, ["rev-parse", "--path-format=absolute", "--git-dir"]))
    if isinstance(common, str) or isinstance(this, str) or common is None or this is None:
        return False
    return Path(common.stdout.strip()).resolve() == Path(this.stdout.strip()).resolve()


def contained(repo, base, commit):
    """True when commit is in base, False when it is not, 'missing' when base
    does not exist, None when git failed."""
    shown = run_git(repo, ["merge-base", "--is-ancestor", commit, base])
    if shown is None or shown == "timeout":
        return None
    if shown.returncode == 0:
        return True
    if shown.returncode == 1:
        return False
    if shown.returncode == 128:
        return "missing"
    return None


def verdict(repo, branch, base):
    """Return (action, line, path, commit). action is 'remove', 'keep', 'absent',
    or an error string. path and commit are set only for 'remove'."""
    listed = worktrees(repo)
    if isinstance(listed, str):
        return listed, "", None, None
    matches = [item for item in listed if item["branch"] == branch]
    if not matches:
        return "absent", "absent: no worktree for %s" % branch, None, None
    if len(matches) > 1:
        return "keep", "keep: more than one worktree for %s" % branch, None, None
    item = matches[0]
    path = item["path"]
    if is_main_checkout(repo, path):
        return "keep", "keep: main checkout", None, None
    status = git_ok(run_git(path, ["status", "--porcelain", "--untracked-files=all", "--ignored=matching"]))
    if isinstance(status, str):
        return status, "", None, None
    if status is None:
        return "keep", "keep: cannot read status of %s" % path, None, None
    lines = [line for line in status.stdout.splitlines() if line.strip()]
    ignored = [line for line in lines if line.startswith("!!")]
    dirty = [line for line in lines if not line.startswith("!!")]
    if dirty:
        return "keep", "keep: dirty (%d files) %s" % (len(dirty), path), None, None
    if ignored:
        return "keep", "keep: ignored files (%d) %s" % (len(ignored), path), None, None
    head = git_ok(run_git(path, ["rev-parse", "HEAD"]))
    if isinstance(head, str) or head is None:
        return "keep", "keep: cannot read HEAD of %s" % path, None, None
    commit = head.stdout.strip()
    inside = contained(repo, base, commit)
    if inside == "missing":
        return "the base does not exist: %s" % base, "", None, None
    if inside is None:
        return "keep", "keep: cannot tell if %s is in %s" % (branch, base), None, None
    if not inside:
        on_remote = contained(repo, "origin/%s" % branch, commit)
        if on_remote is True:
            return "keep", "keep: not merged %s" % path, None, None
        return "keep", "keep: unpushed %s" % path, None, None
    return "remove", "remove: clean and merged %s" % path, path, commit


def remove_worktree(repo, branch, base):
    action, line, path, commit = verdict(repo, branch, base)
    if action in ("absent",):
        print(line)
        return 0
    if action != "remove":
        if line:
            print(line)
        else:
            return fail(action)
        return 1 if action == "keep" else 2
    removed = run_git(repo, ["worktree", "remove", str(path)])
    if removed is None or removed == "timeout" or removed.returncode != 0:
        detail = ""
        if removed not in (None, "timeout"):
            detail = (removed.stderr or removed.stdout).strip().splitlines()
            detail = detail[0][:200] if detail else ""
        return fail("worktree remove failed%s" % (": " + detail if detail else ""))
    # Not git branch -d: it checks HEAD or the upstream, not REF. The old value guards against a moved branch.
    deleted = run_git(repo, ["update-ref", "-d", "refs/heads/%s" % branch, commit])
    if deleted is None or deleted == "timeout" or deleted.returncode != 0:
        print("remove: worktree gone, branch kept %s" % branch)
        return 1
    print(line)
    return 0


def stale(repo, base):
    listed = worktrees(repo)
    if isinstance(listed, str):
        return fail(listed)
    lines = []
    for item in listed:
        path = item["path"]
        if is_main_checkout(repo, path):
            continue
        if item["detached"] or not item["branch"]:
            reason = "branch gone"
        else:
            head = git_ok(run_git(path, ["rev-parse", "HEAD"]))
            if isinstance(head, str) or head is None:
                reason = "branch gone"
            else:
                inside = contained(repo, base, head.stdout.strip())
                if inside == "missing":
                    return fail("the base does not exist: %s" % base)
                if inside is None:
                    continue
                if not inside:
                    continue
                reason = "merged"
        try:
            size = directory_size(path)
        except OSError:
            size = 0
        lines.append("stale: %s %d %s" % (path, size, reason))
    if lines:
        print("\n".join(lines))
    return 0


def build_parser():
    parser = argparse.ArgumentParser(description="Remove a builder worktree only when it is clean and merged.")
    parser.add_argument("command", choices=("check", "remove", "stale"))
    parser.add_argument("--repo", required=True, help="the main checkout")
    parser.add_argument("--branch", help="the builder branch (check and remove)")
    parser.add_argument("--base", required=True, help="the ref a merged branch is contained in, such as origin/main")
    return parser


def main(argv=None):
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as error:
        return 0 if error.code == 0 else 2
    if args.command in ("check", "remove") and not args.branch:
        return fail("check and remove need --branch")
    repo = Path(args.repo).expanduser()
    try:
        repo = repo.resolve()
    except OSError as error:
        return fail("cannot read the repository: %s" % error)
    if not repo.is_dir():
        return fail("not a folder: %s" % repo)
    try:
        if args.command == "stale":
            return stale(repo, args.base)
        action, line, _, _ = verdict(repo, args.branch, args.base)
        if args.command == "check":
            if action in ("remove", "absent", "keep"):
                print(line)
                return 0 if action in ("remove", "absent") else 1
            return fail(action)
        return remove_worktree(repo, args.branch, args.base)
    except Exception as error:  # a crash must never look like a successful remove
        return fail("unexpected failure in worktree_cleanup.py: %r" % error)


if __name__ == "__main__":
    sys.exit(main())
