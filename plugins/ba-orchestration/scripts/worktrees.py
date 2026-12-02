#!/usr/bin/env python3
"""Find and remove the worktrees of a run's builders.

Python 3.9 or later, standard library only.

Commands:
  worktrees.py list <run folder> [--repo <path>]     one line per builder worktree; removes nothing
  worktrees.py remove <run folder> [--repo <path>]   remove each worktree that `list` calls removable

A worktree is removable only when all of these are true:
  - every builder state that names its branch is finished (`done` or `stopped`)
  - `git status --porcelain --untracked-files=all` prints nothing in it
  - it has no ignored file (`git worktree remove` deletes those too)
  - no file is marked skip-worktree or assume-unchanged (status cannot see edits to those)
  - its pull request is merged (`gh pr view`)
  - its HEAD is the head commit of that merged pull request, so no commit is unpushed
The script keeps every other worktree and prints the reason. It never passes --force to
`git worktree remove`. `remove` also deletes the local branch (`git branch -D`), only when
its tip is still the head commit of the merged pull request.

The repository is --repo, or the project folder that the run's ORCHESTRATOR.md names.

Exit codes: 0 done (also when worktrees are kept), 2 wrong use, or something is broken.
"""

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from runstate import UsageError, check_run, helper_states

FINISHED = ("done", "stopped")


def git(repo, *args):
    try:
        done = subprocess.run(["git", "-C", str(repo)] + list(args), capture_output=True, text=True)
    except OSError as error:
        return 127, "", str(error)
    return done.returncode, done.stdout.strip(), done.stderr.strip()


def project_folder(run):
    try:
        text = (Path(run) / "ORCHESTRATOR.md").read_text(encoding="utf-8")
    except OSError:
        return None
    match = re.search(r"session in `([^`]+)`", text)
    return os.path.expanduser(match.group(1)) if match else None


def find_repo(run, repo_arg):
    if repo_arg:
        repo = Path(repo_arg).expanduser().resolve()
        if git(repo, "rev-parse", "--git-dir")[0] != 0:
            raise UsageError("not a git repository: %s" % repo)
        return repo
    folder = project_folder(run)
    if folder is None or git(folder, "rev-parse", "--git-dir")[0] != 0:
        raise UsageError("no project repository found for %s: pass --repo <path>" % run)
    return Path(folder).resolve()


def worktree_map(repo):
    """Return ({branch: worktree}, number of detached worktrees)."""
    code, out, err = git(repo, "worktree", "list", "--porcelain")
    if code != 0:
        raise UsageError("cannot list the worktrees of %s: %s" % (repo, err))
    trees, detached = {}, 0
    for index, block in enumerate(re.split(r"\n\s*\n", out)):
        lines = block.splitlines()
        path = next((line[len("worktree "):] for line in lines if line.startswith("worktree ")), None)
        branch = next((line[len("branch "):] for line in lines if line.startswith("branch ")), None)
        if path is None or branch is None:
            detached += "detached" in lines
            continue  # detached or bare: no branch to match
        if branch.startswith("refs/heads/"):
            branch = branch[len("refs/heads/"):]
        trees[branch] = {"path": path, "locked": any(line.startswith("locked") for line in lines),
                         "main": index == 0}
    return trees, detached


def pr_state(repo, ref):
    try:
        done = subprocess.run(["gh", "pr", "view", ref, "--json", "number,state,headRefOid"],
                              cwd=str(repo), capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if done.returncode != 0:
        return None
    try:
        data = json.loads(done.stdout)
    except ValueError:
        return None
    return data if isinstance(data, dict) and data.get("state") else None


def folder_size(path):
    total = 0
    for folder, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += os.lstat(os.path.join(folder, name)).st_size
            except OSError:
                pass
    return total


def first_lines(out):
    lines = out.splitlines()
    return "%d (first: %s)" % (len(lines), lines[0])


def judge(repo, helpers, tree, pr_lookup, cwd):
    """Return (verdict, reason, pr, head). The first check that fails decides."""
    path = tree["path"]
    if tree["main"]:
        return "kept", "the main checkout holds this branch", None, None
    if tree["locked"]:
        return "kept", "the worktree is locked", None, None
    for helper in helpers:
        if helper.get("moment") not in FINISHED:
            return ("kept", "the builder has not finished (state %s: %s)" % (helper["name"], helper.get("moment")),
                    None, None)
    here, there = os.path.realpath(cwd), os.path.realpath(path)
    if here == there or here.startswith(there + os.sep):
        return "kept", "the current folder is inside this worktree", None, None
    code, out, err = git(path, "--no-optional-locks", "status", "--porcelain", "--untracked-files=all")
    if code != 0:
        return "not checked", "cannot read git status: %s" % err, None, None
    if out:
        return "kept", "uncommitted or untracked files: %d" % len(out.splitlines()), None, None
    code, out, err = git(path, "ls-files", "--others", "--ignored", "--exclude-standard", "--directory")
    if code != 0:
        return "not checked", "cannot list ignored files: %s" % err, None, None
    if out:
        return "kept", "ignored files: %s" % first_lines(out), None, None
    code, out, err = git(path, "ls-files", "-v")
    if code != 0:
        return "not checked", "cannot read the file flags: %s" % err, None, None
    hidden = "\n".join(line[2:] for line in out.splitlines() if line[:1] == "S" or line[:1].islower())
    if hidden:
        return "kept", "files marked skip-worktree or assume-unchanged: %s" % first_lines(hidden), None, None
    code, head, err = git(path, "rev-parse", "HEAD")
    if code != 0:
        return "not checked", "cannot read HEAD: %s" % err, None, None
    ref = str(next((h["pr"] for h in helpers if h.get("pr")), helpers[0]["branch"]))
    pr = pr_lookup(repo, ref)
    if pr is None:
        return ("not checked", "cannot read a pull request for %s (none exists, or gh is not installed or not "
                "signed in)" % ref, None, head)
    number = pr.get("number")
    if pr["state"] != "MERGED":
        return "kept", "pull request #%s is %s, not merged" % (number, str(pr["state"]).lower()), None, head
    if head != pr.get("headRefOid"):
        return ("kept", "HEAD is not the head of merged pull request #%s: the worktree has a commit that is not "
                "in the pull request, or it is behind the pull request" % number, None, head)
    return "removable", "", number, head


def unchecked(group, reason):
    return {"group": group, "branch": None, "path": None, "size": 0, "verdict": "not checked", "reason": reason,
            "pr": None, "head": None}


def builder_worktrees(run, repo, pr_lookup, cwd):
    trees, detached = worktree_map(repo)
    found, skipped, branches = [], [], {}
    if not (Path(run) / "state").is_dir():
        return [unchecked("state", "the run has no state/ folder, so no builder can be matched")], skipped
    for name, helper in helper_states(run):
        if helper is None:
            skipped.append(name)
            continue
        if helper["role"] != "builder":
            continue
        branch = helper.get("branch")
        if not isinstance(branch, str) or not branch:
            found.append(unchecked(helper["group"], "%s names no branch, so its worktree cannot be matched" % name))
            continue
        branches.setdefault(branch, []).append(dict(helper, name=name))
    for branch, helpers in branches.items():
        group = ", ".join(dict.fromkeys(h["group"] for h in helpers))
        tree = trees.get(branch)
        if tree is None:
            if detached:  # the worktree may still exist with its branch checked out elsewhere
                found.append(unchecked(group, "no worktree holds %s, and %d detached worktrees exist" %
                                       (branch, detached)))
            continue  # the normal state after a removal
        verdict, reason, pr, head = judge(repo, helpers, tree, pr_lookup, cwd)
        found.append({"group": group, "branch": branch, "path": tree["path"],
                      "size": folder_size(tree["path"]), "verdict": verdict, "reason": reason, "pr": pr,
                      "head": head})
    return found, skipped


def remove_one(repo, row):
    code, _out, err = git(repo, "worktree", "remove", row["path"])  # never --force: git refuses a dirty tree
    if code != 0:
        row["verdict"], row["reason"] = "kept", "git did not remove it: %s" % err
        return
    row["verdict"] = "removed"
    code, tip, _err = git(repo, "rev-parse", "--verify", "-q", "refs/heads/" + row["branch"])
    if code != 0:
        row["reason"] = "no local branch to delete"
    elif tip != row["head"]:
        row["reason"] = "local branch kept: its tip moved after the check"
    else:
        code, _out, err = git(repo, "branch", "-D", row["branch"])
        row["reason"] = "local branch deleted" if code == 0 else "local branch kept: git refused: %s" % err


def megabytes(size):
    return "%.1f MB" % (size / 1048576.0)


def report(command, repo, found, skipped):
    lines = ["repository: %s" % repo]
    for row in found:
        if row["path"] is None:  # a builder state that matches no worktree we can see
            lines.append("%s: %s: %s" % (row["group"], row["verdict"], row["reason"]))
            continue
        head = "%s: %s, %s, %s" % (row["group"], row["verdict"], megabytes(row["size"]), row["path"])
        if row["verdict"] in ("removable", "removed"):
            text = "%s (%s, pull request #%s merged)" % (head, row["branch"], row["pr"])
            lines.append(text + (", " + row["reason"] if row["verdict"] == "removed" else ""))
        else:
            lines.append("%s (%s): %s" % (head, row["branch"], row["reason"]))
    for name in skipped:
        lines.append("%s: cannot read the state file, skipped" % name)
    done_word = "removable" if command == "list" else "removed"
    counts = {}
    for word in (done_word, "kept", "not checked"):
        rows = [row for row in found if row["verdict"] == word]
        counts[word] = (len(rows), sum(row["size"] for row in rows))
    lines.append("worktrees: found %d, %s" % (len(found), ", ".join(
        "%s %d (%s)" % (word, count, megabytes(size)) for word, (count, size) in counts.items())))
    return "\n".join(lines)


def build_parser():
    parser = argparse.ArgumentParser(description="Find and remove the worktrees of a run's builders.")
    sub = parser.add_subparsers(dest="command")
    for name in ("list", "remove"):
        cmd = sub.add_parser(name)
        cmd.add_argument("run_folder")
        cmd.add_argument("--repo")
    return parser


def dispatch(args, pr_lookup=pr_state, cwd=None):
    run = check_run(args.run_folder)
    repo = find_repo(run, args.repo)
    found, skipped = builder_worktrees(run, repo, pr_lookup, cwd or os.getcwd())
    if args.command == "remove":
        for row in found:
            if row["verdict"] == "removable":
                remove_one(repo, row)
    return 0, report(args.command, repo, found, skipped)


def main(argv=None):
    parser = build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as stop:
        return 2 if stop.code else 0
    if not args.command:
        parser.print_usage(sys.stderr)
        return 2
    try:
        code, message = dispatch(args)
    except UsageError as error:
        print("error: %s" % error, file=sys.stderr)
        return 2
    except Exception as error:  # a crash must never look like a clean run
        print("error: unexpected failure in %s: %r" % (args.command, error), file=sys.stderr)
        return 2
    if message:
        print(message, file=sys.stdout if code == 0 else sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
