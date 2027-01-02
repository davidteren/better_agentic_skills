#!/usr/bin/env python3
"""Write and check the gate record of a commit.

A gate record says which review lenses looked at one head commit and which findings
are still open. It is one JSON file for each head commit: <folder>/<full commit id>.json.
The skill ba-orchestration-gate writes it. The folder is never inside the repository:

- with --run DIR: DIR/gates. DIR is a run folder (it holds WORKLIST.md).
- with --dir DIR: DIR.
- with neither: <orchestration folder>/<project>/gates. The orchestration folder comes
  from the config files (ba_config.py). <project> is the name of the main checkout's folder.

  gate_record.py write --repo DIR [--run DIR | --dir DIR] [--head SHA] [--since SHA]
                       --base REF --mode full|new-commits
                       [--ran LENS=P0,P1,P2,P3 ...] [--time LENS=START,END ...] [--skipped LENS=REASON ...] [--unfinished LENS ...]
                       --open P0,P1,P2,P3 --model NAME --effort LEVEL --report PATH
  gate_record.py check --repo DIR [--run DIR | --dir DIR] [--commit SHA] [--base REF]

write adds lenses to the record of the head commit (--head, or HEAD of --repo). LENS is one
of the review lenses in use. With --run they come from the run-config.yml of the run folder,
and else from the key review_lenses in the project config file of --repo. With no such key
they are ce-code-review, fit-review and cubic-loop (ba_config.py). --ran gives the number of findings that the
lens reported, by priority. --time gives the start and the end of that review
(UTC, as 2026-01-31T10:00:00Z); an entry with no times is valid. --skipped gives the reason why the lens did not run.
--unfinished names a lens that started and did not finish: it gets no entry, and
the entry that it had goes away, so check refuses until the lens runs. --open
gives the findings that are open on the head now, over all lenses, by priority. When the
head has a record already, the given lenses replace the entries with the same name, the
other entries stay, and --open, --base, --mode and --report replace the old values. Two
sessions can thus add lenses to one record. When the head has no record and --since names
an earlier commit that has one, the new record starts with the lens entries of that
record. Each lens entry keeps the commit that the lens looked at, and the model and the
effort of the session that ran it. --since must be an ancestor of the head, and
its record must name the same branch. It is not used when the head has a record already.
When the head has a record, write with no --ran and no --skipped keeps every lens entry and
writes the new open counts. When the head has no record, such a call is refused, with one
exception: --since is given and cubic-loop, the lens of the builder, is not in use. The new
record then keeps the lens entries of the --since record and holds the new open counts. "open_by" in the record says which session gave the open counts:
its model, its effort, the head and the time.
--base must name a commit. Each lens entry that ran holds "merge_base": the commit where the
range that the lens reviewed starts, which is the merge base of --base and the head. With
--mode new-commits a lens that has a ran entry already looked only at later commits, so it
keeps the merge_base of that entry.

check passes when a record names the commit (--commit, or HEAD of --repo), the record
holds every lens in use as ran or as skipped with a reason, one lens or more ran on that
commit, and no P0 and no P1 finding is open. A record that holds only reviews of earlier
commits (written with --since and no --ran lens) does not pass. It writes nothing. With
--base, it also refuses when the review of a lens starts neither at that base nor at an
earlier commit of it: the merge_base of each entry that ran must be the merge base of
--base and the commit, or an ancestor of it. Give --base when a pull request opens: a pull
request into an older base shows commits that no lens looked at. When no record names the commit, it also prints
"last-recorded: SHA" for the nearest earlier commit that has a record of the branch that
--repo has checked out, if there is one.
It prints "folder: PATH" first. On a pass it prints one "note:" line for each lens that
looked at another commit than the one checked, with that commit, and one
"skipped: LENS: REASON" line for each skipped lens.

Exit 0: the record was written, or the check passed. Exit 1: refused, with one
"refused:" line for each reason. Exit 2: the command did not do its work (bad arguments,
git failed, --base names no commit, a ba-orchestration config file is not valid, the folder is inside the repository, a record cannot be read or written, a crash).
Open no pull request on exit 1 or exit 2 of check.

Python 3.9 or later, standard library only.
"""

import argparse
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

import ba_config
import github_writes
from github_writes import fail, refuse

PRIORITIES = ("P0", "P1", "P2", "P3")
BLOCKING = ("P0", "P1")
MODES = ("full", "new-commits")
EFFORTS = ("low", "medium", "high", "xhigh", "max")
COUNTS = re.compile(r"\d+,\d+,\d+,\d+")
STAMP = r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ"
TIMES = re.compile(r"(%s),(%s)" % (STAMP, STAMP))
HEX = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
WALK = 500  # how many earlier commits check reads to find the last recorded one


class Problem(Exception):
    """The command cannot do its work. The message goes to standard error and the exit code is 2."""


def git(repo, *args):
    try:
        return github_writes.run_git(repo, list(args))
    except github_writes.GitDidNotRun as error:
        raise Problem(str(error))


def commit_id(repo, name):
    result = git(repo, "rev-parse", "--verify", "--quiet", "--end-of-options", name + "^{commit}")
    if result.returncode != 0 or not result.stdout.strip():
        raise Problem("%s is not a commit of the repository %s" % (name, repo))
    return result.stdout.strip()


def merge_base(repo, base, commit):
    result = git(repo, "merge-base", commit_id(repo, base), commit)
    if result.returncode != 0:
        raise Problem("%s and %s have no common commit" % (base, commit))
    return result.stdout.strip()


def is_ancestor(repo, earlier, later):
    result = git(repo, "merge-base", "--is-ancestor", earlier, later)
    if result.returncode not in (0, 1):
        raise Problem("cannot compare %s with %s: %s" % (earlier, later, github_writes.first_line(result)))
    return result.returncode == 0


def records_folder(repo, run, folder):
    """Return the folder that holds the records. Raise Problem when it is inside the repository."""
    top = git(repo, "rev-parse", "--show-toplevel")
    if top.returncode != 0 or not top.stdout.strip():
        raise Problem("%s is not a git work tree: %s" % (repo, github_writes.first_line(top)))
    root = ba_config.project_root(repo)
    if run is not None:
        if not (run / "WORKLIST.md").is_file():
            raise Problem("%s is not a run folder (no WORKLIST.md)" % run)
        folder = run / "gates"
    elif folder is None:
        if root is None:
            raise Problem("%s has no main checkout. Pass --dir" % repo)
        try:
            folder = ba_config.resolve_folder(repo) / root.name / "gates"
        except ba_config.ConfigError as error:
            raise Problem(str(error))
    folder = folder.expanduser().resolve()
    # A linked worktree can be outside the main checkout, so test each checkout. samefile, because a path
    # in another letter case can be the same folder.
    trees = [Path(line[len("worktree "):]) for line in git(repo, "worktree", "list", "--porcelain").stdout.splitlines()
             if line.startswith("worktree ")]
    above = [one for one in [folder] + list(folder.parents) if one.exists()]
    for inside in [Path(top.stdout.strip())] + ([root] if root else []) + trees:
        if inside.exists() and any(one.samefile(inside) for one in above):
            raise Problem("the record folder %s is inside the repository. A gate record never goes there" % folder)
    return folder


def read_record(path):
    """Return the record, or None when there is no such file. Raise Problem when it cannot be read."""
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as error:
        raise Problem("cannot read the gate record %s: %s" % (path, error))
    if not isinstance(record, dict) or not isinstance(record.get("lenses"), dict) \
            or not isinstance(record.get("open"), dict):
        raise Problem("%s is not a gate record" % path)
    if record.get("head") != path.stem:
        raise Problem("%s names another head commit: %s" % (path, record.get("head")))
    return record


def counts(text, flag):
    if not COUNTS.fullmatch(text):
        raise Problem("%s takes four numbers for P0,P1,P2,P3, for example 0,0,2,1. Got: %s" % (flag, text))
    return dict(zip(PRIORITIES, (int(part) for part in text.split(","))))


def lenses_of(args):
    """Return the names of the review lenses in use: of the run with --run, else of the project of --repo."""
    try:
        settings = ba_config.settings_of_project(args.repo) if args.run is None else ba_config.settings_of_run(args.run)
    except ba_config.ConfigError as error:
        raise Problem(str(error))
    return settings[ba_config.LENSES_KEY]


def real_time(stamp):
    """False for a time that no clock shows, such as month 13: gate_cost.py cannot count with it."""
    try:
        datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return False
    return True


def lens_pairs(values, flag, lenses):
    pairs = {}
    for value in values:
        name, mark, rest = value.partition("=")
        if name not in lenses or not mark or not rest.strip():
            raise Problem("%s takes LENS=VALUE, and LENS is one of %s. Got: %s" % (flag, ", ".join(sorted(lenses)), value))
        if name in pairs:
            raise Problem("%s names the lens %s two times" % (flag, name))
        pairs[name] = rest.strip()
    return pairs


def write(args):
    # shortcut: no lock, because the sessions of one gate write one after the other. A lost lens entry makes
    # check refuse. Add a lock when two sessions write for one commit at the same time.
    repo = args.repo
    folder = records_folder(repo, args.run, args.dir)
    in_use = lenses_of(args)
    ran = {name: counts(text, "--ran") for name, text in lens_pairs(args.ran, "--ran", in_use).items()}
    skipped = lens_pairs(args.skipped, "--skipped", in_use)
    for name in args.unfinished:
        if name not in in_use:
            raise Problem("--unfinished takes LENS, and LENS is one of %s. Got: %s" % (", ".join(sorted(in_use)), name))
    times = {}
    for name, text in lens_pairs(args.time, "--time", in_use).items():
        found = TIMES.fullmatch(text)
        if name not in ran or not found or not all(map(real_time, found.groups())) or found.group(1) > found.group(2):
            raise Problem("--time takes LENS=START,END for a lens of --ran, in UTC as 2026-01-31T10:00:00Z. "
                          "Got: %s=%s" % (name, text))
        times[name] = {"started": found.group(1), "ended": found.group(2)}
    names = list(ran) + list(skipped) + sorted(set(args.unfinished))
    twice = sorted({name for name in names if names.count(name) > 1})
    if twice:
        raise Problem("%s is in two of --ran, --skipped and --unfinished" % ", ".join(twice))
    if not args.model.strip() or not args.report.strip() or not args.base.strip():
        raise Problem("--model, --report and --base must not be empty")
    head = commit_id(repo, args.head or "HEAD")
    path = folder / (head + ".json")
    record = read_record(path)
    # With no builder lens in use, a builder has no lens to give for the head that holds its fixes.
    carried = bool(args.since) and ba_config.BUILDER_LENS not in in_use
    if not ran and not skipped and not args.unfinished and record is None and not carried:
        raise Problem("give one --ran or --skipped or more. Only a record that exists takes new --open counts alone")
    branch = current_branch(repo)
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    since = None
    if record is not None:
        since = record.get("since")
        lenses = record["lenses"]
    elif args.since:
        since = commit_id(repo, args.since)
        earlier = read_record(folder / (since + ".json"))
        if earlier is None:
            return refuse("no gate record names the --since commit %s" % since)
        if not is_ancestor(repo, since, head):
            return refuse("the --since commit %s is not an earlier commit of %s" % (since, head))
        if earlier.get("branch") != branch:
            return refuse("the --since record %s is of the branch %s, not of the branch %s"
                          % (since, earlier.get("branch") or "(none)", branch or "(none)"))
        lenses = earlier["lenses"]
    else:
        lenses = {}
    start = merge_base(repo, args.base.strip(), head)
    by = {"head": head, "model": args.model.strip(), "effort": args.effort, "time": now}
    for name, found in ran.items():
        old = lenses.get(name)
        if args.mode == "new-commits" and isinstance(old, dict) and old.get("result") == "ran":
            start_of_lens = old.get("merge_base")  # it looked at later commits only, so its range starts where it did
        else:
            start_of_lens = start
        lenses[name] = dict(by, result="ran", findings=found, merge_base=start_of_lens, **times.get(name, {}))
    for name, reason in skipped.items():
        lenses[name] = dict(by, result="skipped", reason=reason)
    for name in args.unfinished:
        lenses.pop(name, None)
    root = ba_config.project_root(repo)
    record = {
        "schema_version": 1,
        "repository": root.name if root else Path(repo).resolve().name,
        "branch": branch,
        "head": head,
        "base": args.base.strip(),
        "mode": args.mode,
        "since": since,
        "lenses": lenses,
        "open": counts(args.open, "--open"),
        "open_by": by,
        "report": args.report.strip(),
        "time": now,
    }
    try:
        folder.mkdir(parents=True, exist_ok=True)
        draft = path.with_name(path.name + ".tmp-%d" % os.getpid())
        draft.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(str(draft), str(path))  # a reader never sees half a record
    except OSError as error:
        raise Problem("cannot write %s: %s" % (path, error))
    print("written: %s" % path)
    return 0


def current_branch(repo):
    branch = git(repo, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    return "" if branch == "HEAD" else branch


def last_recorded(repo, folder, commit):
    """Return the nearest earlier commit that has a record of the branch that the repo has checked out."""
    if not folder.is_dir():
        return None
    branch = current_branch(repo)
    for line in git(repo, "rev-list", "-n", str(WALK), commit).stdout.split()[1:]:
        path = folder / (line + ".json")
        try:
            # A record of another branch does not count: in a stack, the base branch has its own records.
            if (read_record(path) or {}).get("branch") == branch:
                return line
        except Problem:
            continue
    return None


def complete(entry):
    """True when an entry that ran names a commit and holds a number of findings for each priority."""
    found = entry.get("findings")
    return bool(HEX.fullmatch(str(entry.get("head")))) and isinstance(found, dict) \
        and all(type(found.get(level)) is int for level in PRIORITIES)  # a bool is no count


def reaches(repo, seen, start):
    """True when a review that starts at the commit seen holds every commit after start."""
    return bool(HEX.fullmatch(str(seen))) and is_ancestor(repo, seen, start)


def check(args):
    repo = args.repo
    folder = records_folder(repo, args.run, args.dir)
    in_use = lenses_of(args)
    commit = commit_id(repo, args.commit or "HEAD")
    start = merge_base(repo, args.base, commit) if args.base is not None else None
    path = folder / (commit + ".json")
    print("folder: %s" % folder)
    record = read_record(path)
    if record is None:
        code = refuse("no gate record names the commit %s in %s" % (commit, folder))
        earlier = last_recorded(repo, folder, commit)
        if earlier:
            print("last-recorded: %s" % earlier)
        return code
    reasons = []
    lenses = record["lenses"]
    for name in sorted(in_use):
        entry = lenses.get(name)
        if not isinstance(entry, dict) or entry.get("result") not in ("ran", "skipped"):
            reasons.append("the record has no entry for the lens %s" % name)
        elif entry["result"] == "skipped" and not str(entry.get("reason", "")).strip():
            reasons.append("the lens %s is skipped with no reason" % name)
        elif entry["result"] == "ran" and not complete(entry):
            reasons.append("the entry of the lens %s does not hold its commit and its findings" % name)
        elif entry["result"] == "ran" and start and not reaches(repo, entry.get("merge_base"), start):
            reasons.append("the review of the lens %s does not start at %s or at an earlier commit of it. Run the gate again with mode:full"
                           % (name, args.base))
    ran = [lenses[name] for name in in_use if isinstance(lenses.get(name), dict) and lenses[name].get("result") == "ran"]
    if not ran:
        reasons.append("no lens ran")
    elif not any(entry.get("head") == commit for entry in ran):
        # A --since record can hold only reviews of earlier commits (issue #85).
        reasons.append("no lens looked at this commit: each review is of an earlier commit. "
                       "Run the gate again on this commit with a lens that is not skipped")
    counts = {level: record["open"].get(level) for level in BLOCKING}
    still = ["%s: %s" % item for item in counts.items() if type(item[1]) is not int or item[1] != 0]
    if still:
        reasons.append("findings are open (%s)" % ", ".join(still))
    for reason in reasons:
        refuse("%s: %s" % (commit, reason))
    if reasons:
        return 1
    print("passed: %s (%s, report %s)" % (commit, record.get("mode"), record.get("report")))
    for name in sorted(in_use):
        if lenses[name]["result"] == "skipped":
            print("skipped: %s: %s" % (name, lenses[name]["reason"]))
        elif lenses[name].get("head") != commit:
            print("note: %s looked at %s, not at this commit" % (name, lenses[name]["head"][:12]))
    return 0


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("write", "check"):
        command = commands.add_parser(name)
        command.add_argument("--repo", required=True, type=Path, help="the checkout or worktree")
        place = command.add_mutually_exclusive_group()
        place.add_argument("--run", type=Path, help="a run folder: the records are in its gates folder")
        place.add_argument("--dir", type=Path, help="the folder that holds the records")
    writer, checker = commands.choices["write"], commands.choices["check"]
    writer.add_argument("--head", help="the commit the record names (default: HEAD of --repo)")
    writer.add_argument("--since", help="an earlier commit with a record: start from its lens entries")
    writer.add_argument("--base", required=True, help="the base branch of the review")
    writer.add_argument("--mode", required=True, choices=MODES)
    writer.add_argument("--ran", action="append", default=[], metavar="LENS=P0,P1,P2,P3")
    writer.add_argument("--skipped", action="append", default=[], metavar="LENS=REASON")
    writer.add_argument("--unfinished", action="append", default=[], metavar="LENS",
                        help="a lens that started and did not finish: it gets no entry")
    writer.add_argument("--time", action="append", default=[], metavar="LENS=START,END",
                        help="when the review of a --ran lens started and ended, in UTC: gate_cost.py reads it")
    writer.add_argument("--open", required=True, metavar="P0,P1,P2,P3")
    writer.add_argument("--model", required=True)
    writer.add_argument("--effort", required=True, choices=EFFORTS)
    writer.add_argument("--report", required=True, help="the path of the gate report")
    checker.add_argument("--commit", help="the commit to check (default: HEAD of --repo)")
    checker.add_argument("--base", help="the base of the pull request: refuse a review that starts neither there nor at an earlier commit of it")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    for name in github_writes.OTHER_REPO:  # ba_config starts git too, and --repo names the repository
        os.environ.pop(name, None)
    try:
        for name in ("repo", "run", "dir"):
            if getattr(args, name) is not None:
                setattr(args, name, getattr(args, name).expanduser())
        return write(args) if args.command == "write" else check(args)
    except Problem as error:
        return fail(str(error))
    except Exception as error:  # a crash must never exit 1, which means refused
        return fail("unexpected failure in gate_record.py: %r" % error)


if __name__ == "__main__":
    sys.exit(main())
