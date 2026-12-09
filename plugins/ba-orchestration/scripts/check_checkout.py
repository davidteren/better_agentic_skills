#!/usr/bin/env python3
"""Report a stale or dirty project checkout before prepare or a run.

  check_checkout.py [--cwd DIR] [--remote NAME] [--timeout SECONDS]

Fetches the named remote and does not change the checkout (no pull, no
switch, no commit). Exit 0: on the main branch, clean, not behind, and with
no unpushed commits. Exit 1: one line per finding on stdout, in this order:

  behind: <count>
  ahead: <count>
  branch: <name>
  dirty: <count> files
  main: <remote>/<name>

`ahead:` is unpushed commits on the main branch only. The last line, `main:`,
is not a finding: it names the remote ref of the main branch, to read instead
of the working files. Exit 2: the check did not run. The reason is one line on
stderr, starting with "error:". A git command that takes longer than --timeout
seconds is exit 2. SSH batch mode is added to GIT_SSH_COMMAND or
core.sshCommand, and an explicit BatchMode=no there is turned into yes. A
GIT_SSH wrapper is left as it is.

Python 3.9 or later, standard library only.
"""

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

# A prepare or a run calls this before anything else. 120 seconds is enough for
# an ordinary fetch and short enough that a stalled remote cannot hold the session.
# Revisit the number if a real repository needs longer.
DEFAULT_TIMEOUT = 120

BATCH_MODE = re.compile(r"batchmode", re.IGNORECASE)
BATCH_MODE_OFF = re.compile(r"batchmode(\s*=\s*|\s+)no\b", re.IGNORECASE)


class TimedOut:
    def __init__(self, command):
        self.command = command


def fail(message):
    print("error: %s" % message, file=sys.stderr)
    return 2


def base_env():
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    return env


def ssh_env(cwd, base, timeout):
    """Environment for a network git command.

    Git prefers GIT_SSH_COMMAND over core.sshCommand and over GIT_SSH. Leave a
    command the user already set, and only force BatchMode=yes so a prompt
    cannot hang the check. A custom GIT_SSH wrapper is left untouched. Returns
    an error string when the config lookup times out.
    """
    env = dict(base)
    current = env.get("GIT_SSH_COMMAND")
    if not current:
        shown = run_git(cwd, ["config", "--get", "core.sshCommand"], timeout, env)
        if isinstance(shown, TimedOut):
            return "config timed out"
        if shown is not None and shown.returncode == 0:
            current = shown.stdout.strip()
    if current:
        current = BATCH_MODE_OFF.sub("BatchMode=yes", current)
        if not BATCH_MODE.search(current):
            current = current + " -o BatchMode=yes"
        env["GIT_SSH_COMMAND"] = current
        return env
    if env.get("GIT_SSH"):
        return env
    env["GIT_SSH_COMMAND"] = "ssh -o BatchMode=yes"
    return env


def run_git(cwd, args, timeout, env=None):
    if env is None:
        env = base_env()
    try:
        return subprocess.run(
            ["git", "-C", str(cwd), *args],
            capture_output=True, text=True, env=env, timeout=timeout,
        )
    except FileNotFoundError:
        return None
    except subprocess.TimeoutExpired:
        return TimedOut(args[0] if args else "git")


def first_line(text):
    for line in (text or "").splitlines():
        line = line.strip()
        if line:
            return line[:200]
    return "git failed"


def git_ok(result):
    """Return the completed process, or an error string."""
    if result is None:
        return "git is not on PATH"
    if isinstance(result, TimedOut):
        return "%s timed out" % result.command
    if result.returncode != 0:
        return None
    return result


def branch_from_ls_remote(text, remote):
    """Read the default branch from `git ls-remote --symref` output.

    The line is `ref: refs/heads/main<TAB>HEAD`. Splitting on any whitespace
    makes the first word `ref:`, so the tab is the separator.
    """
    prefix = "ref: refs/heads/"
    for line in text.splitlines():
        head = line.split("\t", 1)[0]
        if head.startswith(prefix):
            name = head[len(prefix):]
            if name:
                return name, "%s/%s" % (remote, name)
    return None


def main_branch(cwd, remote, timeout, env):
    """Return (short name, remote ref) for the remote's default branch, or an error string.

    Ask the remote which branch HEAD is, so a renamed default branch is not
    read from a stale origin/HEAD. Once the remote names it, that branch wins:
    fetch it into its remote-tracking ref (a single-branch clone does not), or
    fail. Only when the remote names none, fall back to the local remote HEAD,
    then to main or master.
    """
    listed = run_git(cwd, ["ls-remote", "--symref", remote, "HEAD"], timeout, env)
    if isinstance(listed, TimedOut):
        return "ls-remote timed out"
    if listed is not None and listed.returncode == 0:
        found = branch_from_ls_remote(listed.stdout, remote)
        if found:
            name, ref = found
            tracking = "refs/remotes/%s/%s" % (remote, name)
            fetched = run_git(
                cwd, ["fetch", "--no-tags", remote, "+refs/heads/%s:%s" % (name, tracking)], timeout, env)
            if fetched is None:
                return "git is not on PATH"
            if isinstance(fetched, TimedOut):
                return "fetch timed out"
            if fetched.returncode != 0:
                return "cannot fetch the default branch %s: %s" % (
                    name, first_line(fetched.stderr + fetched.stdout))
            return name, ref
    shown = git_ok(run_git(cwd, ["symbolic-ref", "--quiet", "refs/remotes/%s/HEAD" % remote], timeout))
    if isinstance(shown, str):
        return shown
    if shown is not None:
        ref = shown.stdout.strip()
        prefix = "refs/remotes/%s/" % remote
        if ref.startswith(prefix) and ref != prefix:
            name = ref[len(prefix):]
            return name, "%s/%s" % (remote, name)
    for name in ("main", "master"):
        verify = git_ok(run_git(
            cwd, ["show-ref", "--verify", "--quiet", "refs/remotes/%s/%s" % (remote, name)], timeout))
        if isinstance(verify, str):
            return verify
        if verify is not None:
            return name, "%s/%s" % (remote, name)
    return None


def findings(cwd, remote, timeout):
    """Return a list of finding lines, or an error string."""
    inside = git_ok(run_git(cwd, ["rev-parse", "--is-inside-work-tree"], timeout))
    if isinstance(inside, str):
        return inside
    if inside is None or inside.stdout.strip() != "true":
        return "not a git repository"
    remote_url = git_ok(run_git(cwd, ["remote", "get-url", remote], timeout))
    if isinstance(remote_url, str):
        return remote_url
    if remote_url is None:
        return "no remote"
    network = ssh_env(cwd, base_env(), timeout)
    if isinstance(network, str):
        return network
    fetched = run_git(cwd, ["fetch", "--no-tags", remote], timeout, network)
    if fetched is None:
        return "git is not on PATH"
    if isinstance(fetched, TimedOut):
        return "fetch timed out"
    if fetched.returncode != 0:
        return "fetch failed: %s" % first_line(fetched.stderr + fetched.stdout)
    branch = main_branch(cwd, remote, timeout, network)
    if isinstance(branch, str):
        return branch
    if branch is None:
        return "cannot tell the main branch"
    main_name, main_ref = branch
    head = git_ok(run_git(cwd, ["rev-parse", "--abbrev-ref", "HEAD"], timeout))
    behind = git_ok(run_git(cwd, ["rev-list", "--count", "HEAD..%s" % main_ref], timeout))
    status = git_ok(run_git(cwd, ["status", "--porcelain", "--untracked-files=all"], timeout))
    for result in (head, behind, status):
        if isinstance(result, str):
            return result
        if result is None:
            return "git failed"
    lines = []
    try:
        behind_count = int(behind.stdout.strip() or "0")
    except ValueError:
        return "git failed: bad behind count"
    current = head.stdout.strip()
    ahead_count = 0
    if current == main_name:
        ahead = git_ok(run_git(cwd, ["rev-list", "--count", "%s..HEAD" % main_ref], timeout))
        if isinstance(ahead, str):
            return ahead
        if ahead is None:
            return "git failed"
        try:
            ahead_count = int(ahead.stdout.strip() or "0")
        except ValueError:
            return "git failed: bad ahead count"
    if behind_count > 0:
        lines.append("behind: %d" % behind_count)
    if ahead_count > 0:
        lines.append("ahead: %d" % ahead_count)
    if current == "HEAD":
        lines.append("branch: detached")
    elif current != main_name:
        lines.append("branch: %s" % current)
    dirty = [line for line in status.stdout.splitlines() if line.strip()]
    if dirty:
        lines.append("dirty: %d files" % len(dirty))
    if lines:
        lines.append("main: %s" % main_ref)
    return lines


def build_parser():
    parser = argparse.ArgumentParser(
        description="Report a stale or dirty project checkout. Fetches, and does not update the checkout.")
    parser.add_argument("--cwd", default=os.getcwd(), help="the project folder (default: the current folder)")
    parser.add_argument("--remote", default="origin", help="the remote to fetch (default: origin)")
    parser.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT,
                        help="seconds for each git command (default: %d)" % DEFAULT_TIMEOUT)
    return parser


def main(argv=None):
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as error:
        return 0 if error.code == 0 else 2
    cwd = Path(args.cwd).expanduser()
    try:
        cwd = cwd.resolve()
    except OSError as error:
        return fail("cannot read the project folder: %s" % error)
    if not cwd.is_dir():
        return fail("not a folder: %s" % cwd)
    if args.timeout < 1:
        return fail("timeout must be at least 1 second")
    try:
        result = findings(cwd, args.remote, args.timeout)
    except Exception as error:  # a crash must never look like exit 1 (findings)
        return fail("unexpected failure in check_checkout.py: %r" % error)
    if isinstance(result, str):
        return fail(result)
    if result:
        print("\n".join(result))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
