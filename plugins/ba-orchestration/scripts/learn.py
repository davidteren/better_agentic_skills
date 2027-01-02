#!/usr/bin/env python3
"""Collect the lessons of a run, group the ones that repeat, and check a draft before it is posted.

  learn.py fetch   --run DIR --repo OWNER/NAME [--pr N ...]
  learn.py collect --run DIR
  learn.py group   --run DIR
  learn.py check   --run DIR [--plan] FILE
  learn.py post    --run DIR --key KEY [--comment-on N]

DIR is a run folder (it holds WORKLIST.md). Each command but post writes only in DIR/learn/.

fetch asks GitHub for each pull request (GraphQL queries through "gh api graphql", one for each page
of 100 threads, comments, reviews or commits, and at most 50 pages of one list) and saves the answer
as learn/pr-<N>.json: the review threads, the reviews, the comments and the commits. It removes
learn/groups.json first, also when a pull request then fails: that file is of the old answers.
Without --pr it takes the numbers from returns/*.json and runs.jsonl. With --pr it reads only the
numbers that --pr gives. A number that it cannot read (for example the number of an issue) gets one
"error:" line. The other numbers are still read and saved, and the exit code is then 2.

collect writes learn/items.jsonl new, one lesson item on each line, from "What to change next run"
in reports/RETRO.md, from the verifier records (the lines of runs.jsonl and returns/*-verifier.json)
and from the saved pull requests. The same fact in two records is one item. An item from a verifier
record holds a fixed sentence: with a count or a unit id, or one of two sentences on the plan copy.
The note of the verifier stays in the record. A second record of a group (a fix round) gives no
second item for the same unit or the same kind of count. It gives each item an id that stays the
same, and it sets the theme of the facts that it knows (a "run:" key). It prints the theme keys that
this run and the other runs use, so that the sort can use them again.

group reads the items and learn/themes.json (written by a model: {"<id>": {"theme": "<key>",
"scope": "plugin" or "project"}}; the theme "none" means no lesson), of this run and of each
other folder of the same project that holds learn data, also one with a later name. It
counts each theme, reads the "State" column of the learn/proposals.md files and the keys of the
learn/posted.jsonl files of the other runs, and writes learn/groups.json. The state of the newest day
wins. On the same day, a state that is not "open" wins. An item with no theme stops it (exit 1, one
"unsorted:" line for each). An item whose own scope is not the scope of themes.json counts as
project. A theme that has a project item, in this run or in another run, stays in the project.
When an item of another run cannot be read or is not sorted, or a folder with learn data has no
WORKLIST.md or no learn/items.jsonl, each theme counts as project: the
theme can be a project theme there. Each of the three gives one "note:" line. A broken line in
learn/items.jsonl of this run stops group (exit 1). When the retro, a record or a saved pull request
changed after collect, group stops too (exit 2): run collect again. fetch, collect, and a group that
stops, remove an old learn/groups.json, so post cannot use it.

check is the leak check. It reads the draft FILE and prints one "refused:" line for each text that
must not go into the public repository of the plugin: the name of the project, of the run folder
and of its repository, a login of a person, a file path or file name of a review thread or a record
("files" and "out_of_scope" in returns/*.json and in runs.jsonl), a number such as #12, a commit id, a web address
outside the repository of the plugin, an @name, a home path, an email address, a token. It also finds
a name that is split by Markdown, HTML or a line break, or that is encoded. It refuses a sentence
from a verifier note in runs.jsonl or returns/*-verifier.json, and gives the line without quoting it.
It compares whole words across lines, ignoring case. It keeps the parentheses of a call like open()
so that the word open alone can pass. A paraphrase or a part of a sentence can pass too. If a note says
only "not checked", the check refuses "The gate was not checked.": rephrase it. It allows the fixed sentences
from collect, such as "2 claims not checked."
It changes nothing. A run of the plugin's own repository keeps its name, its numbers and its paths:
the project folder has the name of the plugin, at least one pull request is saved, and each one is
of the plugin's repository.
The check knows only the names that it can read: the project folder, the run folder, the records and
the saved pull requests. When this list is not complete, it refuses each draft, with one "refused:"
line that gives each reason: runs.jsonl or the folder returns is not there; a record, or a line of
runs.jsonl, cannot be read or has no number and no null in "pr"; a pull request of the records or of
WORKLIST.md is not saved; a saved file cannot be read; the last fetch of a saved file failed; a saved
file holds only a part of the threads, comments or reviews, or names no author; no pull request of the
project is saved. No edit of the draft helps there. Run the fetch that the line names, and check again.
If the reason stays (fetch stops after 50 pages of one list, and it does not repair a record), the
user can post by hand. The check does not know a name in look-alike letters of another alphabet, a
customer or a class name. So the user reads each draft.

check --plan is for the plan of a group, before its copy goes into the repository of the project (plan_dir). The
names, the paths and the numbers of the project belong in a plan, so it looks only for a home folder path, an email
address and a token. It passes a placeholder such as /Users/<name>, a route such as /users/1, git@ and noreply@, and
the example domains. A route or a project path that starts with /home/ is refused too: write it without the first
slash. It prints the line and the kind, not the text. It does not know the name of a person or a
customer: the planner keeps those out.

post runs the same check on learn/drafts/<KEY>.md (":" in KEY becomes "_"; the first line is
"# <title>"), and only then makes one issue in the repository of the plugin, or one comment on the
issue N (the comment starts with the title). It refuses a key that is not a plugin lesson in
learn/groups.json, and a key that learn/posted.jsonl of this run or of another run of the project
holds. There is no option to post all the same. It writes the key to learn/posted.jsonl before it
calls gh, so a post that stops half-way is not made two times. Two posts of one project wait for each
other (a lock of the operating system on the project folder), so two sessions cannot post one key.
It logs the write in github-writes.jsonl.
Run post only when the user of the session typed the yes for that key in that session.

Exit 0: done, or the draft is clean. Exit 1: refused, with one "refused:" or "unsorted:" line for
each cause, and nothing was posted. Exit 2: the command did not do its work (bad arguments, a file
cannot be read or written, gh failed, a crash).
For post, exit 2 after a "posted:" line means: the post is there, and the "error:" line says what
was not recorded. Do not post the key again. Exit 2 with "gh failed" means: the post can be there.
Look at the issues. Only when the post is not there, remove the line of the key from
learn/posted.jsonl and post again. With another "error:" line, nothing was posted.

Python 3.9 or later, standard library only.
"""

import argparse
import contextlib
import fcntl
import hashlib
import html
import json
import os
import re
import subprocess
import sys
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote

import github_writes
from github_writes import fail, refuse

# Plugin lessons go to the repository of the plugin. It is not an option: a draft has one public target.
PLUGIN_REPO = "davidteren/better_agentic_skills"
MIN_REPEAT = 2
TEXT_LIMIT = 300
SCOPES = ("plugin", "project")
STATES = ("open", "accepted", "rejected", "posted")
THEME = re.compile(r"(?:run:)?[a-z0-9]+(?:-[a-z0-9]+)*")
REPO = re.compile(r"[A-Za-z0-9._-]+/[A-Za-z0-9._-]+")
# A unit id of a plan, such as U2. Another text in "unit" of a verifier record can be a text of the project.
UNIT_ID = re.compile(r"U?[0-9]{1,3}[a-z]?")
NOTE_WORD = re.compile(r"[^\W_]+")
# Keep "ok ? 1 : 0" together because "1 : 0" would also match "1.0". The last dot of "i.e." or "e.g."
# belongs to the abbreviation. The dot after a file name such as worker.c can end a sentence.
NOTE_END = re.compile(r"""(?<!\s)(?<!\b(?:i\.e|e\.g))[.!?]["'”’)\]`*_~]*\s+|\n+""", re.I)
# A label such as "#12: ", "tool error: " or "src/worker.py:12: ".
NOTE_LABEL = re.compile(r"^(?:[^:]{1,40}|[^:\s]+)(?::[0-9]+)*:\s+")
EMPTY_PARENS = re.compile(r"(?<=\w)\s*\(\s*\)")
# Only the fixed sentences of verifier_items, never a whole line that might also hold a note. It reads the words of a
# draft with one space between them, so Markdown, letter case and a line break change nothing.
FIXED_SENTENCE = re.compile(r"\b(?:Unit (?:%s|in row [0-9]+ of the record) is (?:not|partly) done"
                            r"|[0-9]+ (?:files? changed that neither the plan nor the report names"
                            r"|hard stops? broken|claims? not checked)"
                            r"|The plan copy (?:differs from the plan|is missing from the diff))\b" % UNIT_ID.pattern, re.I)
PLAN_COPY_FACTS = {"differs": "The plan copy differs from the plan.",
                   "missing": "The plan copy is missing from the diff."}
# shortcut: 50 pages for each list of a pull request and for the comments of one thread; a larger one stays "cut:".
# Raise it when a real pull request gives that line (issue 122).
PAGES = 50
LISTS = ("reviewThreads", "comments", "reviews", "commits")  # each name is also the name of its cursor in QUERY
QUERY = """query($owner: String!, $name: String!, $number: Int!,
  $reviewThreads: String, $comments: String, $reviews: String, $commits: String) {
  repository(owner: $owner, name: $name) { pullRequest(number: $number) {
    number headRefOid author { __typename login }
    mergeCommit { oid }
    commits(first: 100, after: $commits) { totalCount pageInfo { hasNextPage endCursor } nodes { commit { oid } } }
    comments(first: 100, after: $comments) { totalCount pageInfo { hasNextPage endCursor }
      nodes { author { __typename login } body url } }
    reviews(first: 100, after: $reviews) { totalCount pageInfo { hasNextPage endCursor }
      nodes { author { __typename login } body url } }
    reviewThreads(first: 100, after: $reviewThreads) { totalCount pageInfo { hasNextPage endCursor }
      nodes { id isResolved path
      comments(first: 50) { totalCount pageInfo { hasNextPage endCursor } nodes { author { __typename login } body url } } } }
  } }
}"""
THREAD_QUERY = """query($id: ID!, $after: String!) {
  node(id: $id) { ... on PullRequestReviewThread {
    comments(first: 100, after: $after) { pageInfo { hasNextPage endCursor } nodes { author { __typename login } body url } } } }
}"""

BROKEN_SORT = "refused: learn/themes.json is not a JSON object"
INCOMPLETE = "it holds learn data and no "
# A status cell of WORKLIST.md that starts with a state, or a state with its number at any other place.
LISTED = re.compile(r"\|[\s*_`]*(?:pr-open|verified|needs-fix|merged)\b[^|\n]*"
                    r"|\b(?:pr-open|verified|needs-fix|merged)\s*#\d+", re.I)
HTML_COMMENT = re.compile(r"<!--.*?-->", re.S)
URL = re.compile(r"(?<![a-z0-9])[a-z][a-z0-9+.-]*://[^\s<>()\[\]\"'`]+", re.I)
# A web address with no scheme. A path that starts with a file name, such as "a.py/b", is refused too.
BARE_URL = re.compile(r"(?<![\w.@-])(?:www\.[a-z0-9-]+|(?:[a-z0-9-]+\.)+[a-z]{2,}/)[^\s<>()\[\]\"'`]+", re.I)
RETRO_ITEM = re.compile(r"\s*(?:\d+\.|[-*])\s+(.+)")
TAG = re.compile(r"(plugin|project)\s*:\s*(.+)", re.I)
MARKUP = re.compile(r"<!--.*?-->|<[^<>]*>|\]\([^()]*\)|[*~`\\]", re.S)
CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
TOKEN = re.compile(r"(?<![0-9A-Za-z])(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_\w{20,}|sk-[A-Za-z0-9_-]{20,}|[sr]k_live_\w{16,}"
                   r"|xox[a-z]-[A-Za-z0-9-]{10,}|glpat-[A-Za-z0-9_-]{16,}|npm_[A-Za-z0-9]{20,}|AIza[A-Za-z0-9_-]{30,}"
                   r"|AKIA[0-9A-Z]{16})|-----BEGIN [A-Z ]*PRIVATE KEY")
LEAKS = (
    ("a home path", re.compile(r"(?:/Users/|/home/|[A-Z]:\\Users\\)[^\s/\\]+|/var/folders/\S*", re.I)),
    ("an email address", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")),
    ("an @name, which notifies a person", re.compile(r"(?<![\w/.@%+-])@[A-Za-z0-9][A-Za-z0-9-]*")),
    ("a token", TOKEN),
)
# For a plan. A route (/users/1), a folder of the project (views/home/x), a package (tool@1.2.3) and an image (a@2x.png)
# are normal there, so these two are narrower than the ones of LEAKS. A compiler option (-I/Users/x) is still a path.
# A route such as /home/index looks like a home folder, so it is refused: a false alarm costs less than a leak.
PLAN_LEAKS = (
    ("a home path", re.compile(r"(?:(?<![\w.)}\]])|(?<=[\s`'\"]-[A-Za-z]))(?:(?:/mnt/[a-z])?/Users/|/home/|[A-Za-z]:[\\/]+[Uu]sers[\\/]+)\w"
                               r"|/var/folders/\w")),
    ("an email address", re.compile(r"(?<![\w.%+-])(?!(?:git|noreply)@)[\w.%+-]+@"
                                    r"(?!\d+x\.|(?:[\w-]+\.)*example\.(?:com|org|net)(?![A-Za-z0-9-]|\.\w))(?:[A-Za-z0-9-]+\.)+"
                                    r"(?!(?:test|example|invalid)(?![A-Za-z0-9-]))[A-Za-z]{2,}(?![A-Za-z0-9])", re.I)),
    ("a token", TOKEN),
)
OTHER_REPO_NUMBER = re.compile(r"(?<![\w./-])([A-Za-z0-9._-]+/[A-Za-z0-9._-]+)#\d+")
NUMBER = re.compile(r"(?<![\w/])(?:#|GH-|(?:PR|pull request|issue)s?\s+#?)\d+", re.I)
COMMIT_ID = re.compile(r"(?<![0-9A-Za-z])(?=[a-f]*[0-9])(?=[0-9]*[a-f])[0-9a-f]{7,40}(?![0-9A-Za-z])")
PLUGIN_PLACE = r"(?:https?://)?(?:www\.)?github\.com/%s(?![\w-]|\.\w)" % re.escape(PLUGIN_REPO)
# Only the name of the repository and an issue number are taken out. The rest of a link is still checked.
PLUGIN_TEXT = re.compile(r"(?:%s|(?<![\w./-])%s(?![\w-]|\.\w))(?:#\d+|/(?:issues|pull)/\d+|/commit/[0-9a-f]+)?/?"
                         % (PLUGIN_PLACE, re.escape(PLUGIN_REPO)), re.I)
# File names that many projects have, so they name no project.
GENERAL_FILES = {"readme.md", "agents.md", "claude.md", "changelog.md", "contributing.md", "license", "makefile",
                 "dockerfile", "gemfile", "rakefile", "package.json", "tsconfig.json", "pyproject.toml", "setup.py",
                 "requirements.txt", "conftest.py", "__init__.py", "__main__.py", "main.py", "index.html", "index.js",
                 "index.ts", ".gitignore", "ci.yml", "skill.md", "plugin.json"}


def run_gh(args, text=None):
    """Run gh. Return (exit code, standard output, first line of the error)."""
    try:
        result = subprocess.run(["gh", *args], input=text, capture_output=True, timeout=120,
                                encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return 127, "", "gh is not on PATH"
    except subprocess.TimeoutExpired:
        return 124, "", "gh timed out"
    return result.returncode, result.stdout, github_writes.first_line(result)


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def parse_lines(path):
    """Return ([(line number, JSON object)], one problem for each broken line) of a .jsonl file."""
    found, problems = [], []
    for number, line in enumerate(path.read_text(encoding="utf-8").split("\n"), 1):
        try:
            entry = json.loads(line) if line.strip() else None
        except ValueError:
            entry = line
        if isinstance(entry, dict):
            found.append((number, entry))
        elif line.strip():
            problems.append("line %d of %s is not a JSON object" % (number, path.name))
    return found, problems


def short(text):
    text = " ".join(HTML_COMMENT.sub(" ", text or "").split())
    return text if len(text) <= TEXT_LIMIT else text[:TEXT_LIMIT - 3] + "..."


def count(number, word):
    return "%d %s%s" % (number, word, "" if number == 1 else "s")


def item_id(*parts):
    return hashlib.sha1("\x1f".join(str(part) for part in parts).encode("utf-8")).hexdigest()[:12]


def nodes(data, name):
    part = data.get(name) or {}
    return [node for node in part.get("nodes") or [] if isinstance(node, dict)]


def login(node):
    return (node.get("author") or {}).get("login") or "unknown"


def read_records(run):
    """Return ([(place, record)] of runs.jsonl and of returns/*.json, one problem for each that cannot be read)."""
    records, problems = [], []
    if (run / "runs.jsonl").is_file():
        try:
            lines, problems = parse_lines(run / "runs.jsonl")
            records = [("line %d of runs.jsonl" % number, entry) for number, entry in lines]
        except (OSError, ValueError):
            problems = ["runs.jsonl cannot be read"]
    else:
        problems = ["runs.jsonl is not there"]
    if not (run / "returns").is_dir():
        problems.append("the folder returns is not there")
    for path in sorted((run / "returns").glob("*.json")):
        try:
            records.append(("returns/" + path.name, read_json(path)))
        except (OSError, ValueError):
            problems.append("returns/%s cannot be read" % path.name)
    return records, problems


# fetch

def record_numbers(run):
    """Return (the pull request numbers of the records, one problem for each place that can hide a number)."""
    return numbers_in_records(*read_records(run))


def numbers_in_records(records, problems):
    numbers = set()
    for place, record in records:
        number = record.get("pr", "") if isinstance(record, dict) else ""
        if type(number) is int and number > 0:
            numbers.add(number)
        elif number is not None:
            problems.append('%s has no pull request number and no null in "pr"' % place)
        rows = record.get("prs", []) if isinstance(record, dict) else []  # a group with more than one pull request
        for row in rows if isinstance(rows, list) else [None]:
            number = row.get("pr") if isinstance(row, dict) else None
            if type(number) is int and number > 0:
                numbers.add(number)
            else:
                problems.append('%s has an entry in "prs" with no pull request number' % place)
    return sorted(numbers), problems


def cut_parts(data):
    """Return the parts of a saved pull request that hold names and that are not complete, or do not say so."""
    parts = [(name, data) for name in ("reviewThreads", "comments", "reviews")]
    parts += [("comments of a thread", thread) for thread in nodes(data, "reviewThreads")]
    cut = []
    for name, holder in parts:
        key = "comments" if name == "comments of a thread" else name
        total = (holder.get(key) or {}).get("totalCount")
        if type(total) is not int or total > len(nodes(holder, key)):
            cut.append(name)
    return list(dict.fromkeys(cut))


def mark_stale(path):
    """Mark a saved pull request whose new fetch failed: it can miss a name that came later."""
    try:
        data = dict(read_json(path), stale=True)
    except (OSError, ValueError, TypeError):  # not there, or the check refuses the file already
        return
    path.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")


def ask(args, keys):
    """Ask GitHub one query. Return (the object at KEYS of the answer or None, the error of gh or None)."""
    code, out, error = run_gh(["api", "graphql"] + args)
    if code != 0:
        return None, error or "no error text"
    try:
        value = json.loads(out)["data"]
        for key in keys:
            value = value[key]
    except (ValueError, KeyError, TypeError):
        value = None
    return (value if isinstance(value, dict) else None), None


def page_end(part):
    """Return (the cursor at the end of this page or None, True when GitHub names a page after it)."""
    info = part.get("pageInfo") if isinstance(part, dict) else None
    info = info if isinstance(info, dict) else {}
    cursor = info.get("endCursor") if isinstance(info.get("endCursor"), str) and info.get("endCursor") else None
    return cursor, cursor is not None and info.get("hasNextPage") is True


def read_pull_request(repo, number):
    """Return (the pull request with each page that GitHub gives, None) or (None, the fault).

    A page that fails is a fault of the whole pull request: a file with a part of the pages is not written.
    After PAGES pages a list stays short, and cut_parts then finds it in the saved file."""
    owner, name = repo.split("/")
    first = ["-f", "owner=" + owner, "-f", "name=" + name, "-F", "number=%d" % number, "-f", "query=" + QUERY]
    pull, error = ask(first, ("repository", "pullRequest"))
    if error:
        return None, "gh failed for pull request %d: %s" % (number, error)
    if pull is None:
        return None, "%s has no pull request %d" % (repo, number)
    ends = {part: page_end(pull.get(part)) for part in LISTS}
    for _ in range(PAGES - 1):
        more = [part for part in LISTS if ends[part][1]]
        if not more:
            break
        # One call reads the next page of each list that has one. A list at its end gets its last cursor too,
        # so GitHub does not send its first page again.
        args = first + [arg for part in LISTS if ends[part][0] for arg in ("-f", "%s=%s" % (part, ends[part][0]))]
        page, error = ask(args, ("repository", "pullRequest"))
        if page is None:
            return None, "gh failed for pull request %d: %s" % (number, error or "a later page holds no pull request")
        for part in more:
            pull[part]["nodes"] = nodes(pull, part) + nodes(page, part)
            cursor, again = page_end(page.get(part))
            ends[part] = (cursor or ends[part][0], again)
    for thread in nodes(pull, "reviewThreads"):
        comments = thread.get("comments")
        cursor, again = page_end(comments)
        for _ in range(PAGES - 1):
            if not again or not isinstance(thread.get("id"), str):
                break
            page, error = ask(["-f", "id=" + thread["id"], "-f", "after=" + cursor, "-f", "query=" + THREAD_QUERY],
                              ("node", "comments"))
            if page is None:
                return None, "gh failed for pull request %d: %s" % (number, error or "a thread holds no later page")
            comments["nodes"] = nodes(thread, "comments") + nodes({"comments": page}, "comments")
            cursor, again = page_end(page)
    # A cursor in the file would be the one of the first page. The counts say what is complete.
    for part in [pull.get(name) for name in LISTS] + [thread.get("comments") for thread in nodes(pull, "reviewThreads")]:
        if isinstance(part, dict):
            part.pop("pageInfo", None)
    return pull, None


def fetch(run, repo, numbers):
    if not REPO.fullmatch(repo):
        return fail("--repo is not OWNER/NAME: %s" % repo)
    if not numbers:
        numbers, problems = record_numbers(run)
        for problem in problems:
            print("skipped: " + problem, file=sys.stderr)
    numbers = sorted(set(numbers))
    if not numbers:
        print("fetched: 0 (the records of the run name no pull request)")
        return 0
    (run / "learn").mkdir(exist_ok=True)
    (run / "learn" / "groups.json").unlink(missing_ok=True)  # it is of the old answers, also when a fetch fails
    failed = 0  # One pull request that cannot be read does not lose the others.
    for number in numbers:
        path = run / "learn" / ("pr-%d.json" % number)
        data, fault = read_pull_request(repo, number)
        if fault:
            failed += 1
            mark_stale(path)
            fail(fault)
            continue
        data["repo"] = repo
        path.write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
        print("fetched: pull request %d: %s" % (number, count(len(nodes(data, "reviewThreads")), "thread")))
        commits = data.get("commits") or {}
        for part in cut_parts(data) + (["commits"] if commits.get("totalCount", 0) > len(nodes(data, "commits")) else []):
            print("cut: pull request %d has more %s than fetch read; the rest is not in the file" % (number, part))
    return 2 if failed else 0


def other_runs(run):
    """Return each other folder of the same project that holds learn data, in the order of the names."""
    return sorted((folder for folder in run.parent.iterdir()
                   if folder.name != run.name and any((folder / "learn").glob("*"))),
                  key=lambda folder: folder.name)


# collect

def retro_items(run):
    path = run / "reports" / "RETRO.md"
    if not path.is_file():
        return None
    section = path.read_text(encoding="utf-8").partition("\n## What to change next run")[2].partition("\n## ")[0]
    found = []
    for line in section.split("\n")[1:]:
        match = RETRO_ITEM.match(line)
        if not match or match.group(1).startswith("<"):
            continue
        entry = match.group(1).replace("**", "").strip()  # "**plugin:** text" is the same tag in bold
        tag = TAG.fullmatch(entry)
        text = short(tag.group(2) if tag else entry)
        found.append({"id": item_id("retro", text), "source": "retro", "text": text,
                      "theme": "", "scope": tag.group(1).lower() if tag else ""})
    return found


def is_verifier(place, record):
    return isinstance(record, dict) and (place.endswith("-verifier.json") or record.get("role") == "verifier")


def verifier_items(run):
    """Return (the items of each verifier record, one line for each record that cannot be read)."""
    records, skipped = read_records(run)
    rules = run / "RULES.md"
    # Before 1.2.0 the verifier did not read the copy at the head commit, so its `missing` can be an unchanged copy.
    read_head = rules.is_file() and "--plan-copy-text" in rules.read_text(encoding="utf-8", errors="replace")
    found = []
    for place, record in records:
        if not is_verifier(place, record):
            if place.endswith("-verifier.json"):
                skipped.append("%s is not a record" % place)
            continue
        # A verifier item has the scope "plugin", so its text is a fixed sentence with counts and a unit id, or
        # one of the two sentences on the plan copy. The evidence, the file names and the claims stay in the
        # record: they are text of the project (issue 88).
        facts = []
        for row, unit in enumerate(record.get("units") or [], 1):
            if isinstance(unit, dict) and unit.get("status") != "done":
                row_name, key = "in row %d of the record" % row, unit.get("unit")
                key = key.strip() if isinstance(key, str) and key.strip() else row_name
                name = key if UNIT_ID.fullmatch(key) else row_name
                facts.append(("run:unit-not-done", key,
                              "Unit %s is %s." % (name, "partly done" if unit.get("status") == "partly" else "not done")))
        # A file that the pull request names ("noted") is no lesson.
        outside = [entry for entry in record.get("out_of_scope") or [] if isinstance(entry, str) or not entry.get("noted")]
        for theme, entries, word, rest in (("run:file-outside-plan", outside, "file", "changed that neither the plan nor the report names"),
                                           ("run:hard-stop", record.get("hard_stops"), "hard stop", "broken"),
                                           ("run:unchecked-claim", record.get("unchecked_claims"), "claim", "not checked")):
            if entries:
                facts.append((theme, "count", "%s %s." % (count(len(entries), word), rest)))
        # A copy that the builder's report gives a reason for ("noted") is no lesson, like a noted file.
        copy = record.get("plan_copy")
        state = copy.get("state") if isinstance(copy, dict) else None
        if (isinstance(state, str) and state in PLAN_COPY_FACTS and not copy.get("noted")
                and (state != "missing" or read_head)):
            facts.append(("run:plan-copy-not-same", "state", PLAN_COPY_FACTS[state]))
        # The id is a hash of the unit as the record names it or of the word "count" or "state", not of the
        # sentence. So a second record of a group (a fix round) with another status, count or row order is the same
        # item, and the first record that is read gives the sentence.
        for theme, key, text in facts:
            found.append({"id": item_id("verifier", record.get("group"), theme, key), "source": "verifier",
                          "group": record.get("group"), "pr": record.get("pr"), "text": text,
                          "theme": theme, "scope": "plugin"})
    return found, skipped


def pull_request_items(data):
    number, found = data["number"], []
    commits = [node.get("commit", {}).get("oid", "") for node in nodes(data, "commits")]
    commits += [(data.get("mergeCommit") or {}).get("oid", ""), data.get("headRefOid") or ""]
    all_commits = (data.get("commits") or {}).get("totalCount", 0) <= len(nodes(data, "commits"))
    written = [("comment", comment) for comment in nodes(data, "comments")]
    written += [("review", review) for review in nodes(data, "reviews") if short(review.get("body"))]
    for source, entry in written:
        found.append({"id": item_id(source, entry.get("url")), "source": source, "pr": number,
                      "author": login(entry), "text": short(entry.get("body")), "theme": "", "scope": ""})
    for thread in nodes(data, "reviewThreads"):
        comments = nodes(thread, "comments")
        if not comments:
            continue
        replies = " ".join(URL.sub(" ", HTML_COMMENT.sub(" ", comment.get("body") or "")) for comment in comments[1:])
        named = sorted(set(COMMIT_ID.findall(replies)))
        found.append({"id": item_id("thread", comments[0].get("url")), "source": "thread", "pr": number,
                      "path": thread.get("path"), "author": login(comments[0]), "text": short(comments[0].get("body")),
                      "resolved": bool(thread.get("isResolved")), "replies": len(comments) - 1,
                      "reply_texts": [short(comment.get("body")) for comment in comments[1:]],
                      "fix_commits": named, "theme": "", "scope": ""})
        for sha in named:
            # With a cut commit list, a commit that is not in the list proves nothing.
            if all_commits and not any(oid.startswith(sha) for oid in commits):
                text = ("A reply names the commit %s, which is not a commit of pull request %d. "
                        "It can be a commit of the base branch: look before you call the reply false." % (sha, number))
                found.append({"id": item_id("reply", number, comments[0].get("url"), sha), "source": "reply", "pr": number,
                              "path": thread.get("path"), "text": text,
                              "theme": "run:reply-names-unknown-commit", "scope": "plugin"})
    return found


def gather(run):
    """Return (the lesson items, the items of the retro or None, one line for each source that cannot be read)."""
    retro = retro_items(run)
    items, skipped = verifier_items(run)
    items = (retro or []) + items
    for path, data in saved_files(run):
        if data is None:
            skipped.append("learn/%s cannot be read, so it gave no item: delete it and run fetch again" % path.name)
        else:
            items += pull_request_items(data)
    unique = {}
    for item in items:
        item["run"] = run.name
        unique.setdefault(item["id"], item)
    return list(unique.values()), retro, skipped


def item_lines(items):
    return "".join(json.dumps(item, ensure_ascii=False, sort_keys=True) + "\n" for item in items)


def collect(run):
    items, retro, skipped = gather(run)
    for line in skipped:
        print("skipped: " + line, file=sys.stderr)
    (run / "learn").mkdir(exist_ok=True)
    (run / "learn" / "groups.json").unlink(missing_ok=True)  # it is of the old items
    (run / "learn" / "items.jsonl").write_text(item_lines(items), encoding="utf-8")
    counts = {}
    for item in items:
        counts[item["source"]] = counts.get(item["source"], 0) + 1
    if retro is None:
        print("retro: reports/RETRO.md is not written yet, so it gave no item")
    elif not retro:
        print('retro: no item under "What to change next run" in reports/RETRO.md')
    print("collected: %s (%s)" % (
        count(len(items), "item"), ", ".join("%s %d" % pair for pair in sorted(counts.items())) or "none"))
    known = {item["theme"] for folder in other_runs(run) + [run] for item in sorted_items(folder)[0]}
    print("known themes: %s" % (", ".join(sorted(key for key in known if not key.startswith("run:"))) or "none"))
    themes = run / "learn" / "themes.json"
    try:
        named = set(read_json(themes)) if themes.is_file() else set()
    except (ValueError, TypeError):
        named = set()
    print("to sort: %s with no theme yet" % count(sum(
        1 for item in items if not item["theme"] and item["id"] not in named), "item"))
    return 0


# group

def sorted_items(folder):
    """Return (items with a theme and a scope, problems, notes). The theme of themes.json wins. Two scopes give project."""
    missing = [name for name in ("WORKLIST.md", "learn/items.jsonl") if not (folder / name).is_file()]
    if missing:  # a folder with learn data can hold a project theme, so this is not "no items"
        return [], [INCOMPLETE + " and no ".join(missing)], []
    entries, problems = parse_lines(folder / "learn" / "items.jsonl")
    items, problems = [entry for _, entry in entries], ["refused: " + problem for problem in problems]
    path, themes = folder / "learn" / "themes.json", {}
    if path.is_file():
        try:
            themes = read_json(path)
        except ValueError:
            themes = None
        if not isinstance(themes, dict):
            return [], [BROKEN_SORT], []
    stale = sorted(set(themes) - {item.get("id") for item in items})
    notes = ["note: learn/themes.json names %s with no item now, not counted: %s" % (
        count(len(stale), "id"), ", ".join(stale[:5]))] if stale else []
    done = []
    for item in items:
        entry = themes.get(item.get("id"))
        entry = entry if isinstance(entry, dict) else {}
        theme, own, given = entry.get("theme") or item.get("theme"), item.get("scope"), entry.get("scope")
        scope = given or own
        if not theme:
            problems.append("unsorted: %s %s: %s" % (item.get("id"), item.get("source"), str(item.get("text"))[:80]))
        elif theme == "none":
            continue
        elif not isinstance(theme, str) or not THEME.fullmatch(theme) or len(theme) > 60:
            problems.append("refused: %s has the theme %r: use lower-case words with hyphens" % (item.get("id"), theme))
        elif scope not in SCOPES:
            problems.append("refused: %s has the scope %r: use plugin or project" % (item.get("id"), scope))
        else:
            if own and own != scope:
                notes.append("note: %s has the scope %s, and learn/themes.json says %s, so it counts as project" % (
                    item.get("id"), own, scope))
                scope = "project"
            done.append(dict(item, theme=theme, scope=scope))
    return done, problems, notes


def table_states(folder):
    """Return {key: state} from the table in learn/proposals.md."""
    path, states, key_cell = folder / "learn" / "proposals.md", {}, None
    if not path.is_file():
        return states
    for line in path.read_text(encoding="utf-8").split("\n"):
        cells = [cell.strip().strip("`") for cell in line.strip().strip("|").split("|")] if line.strip().startswith("|") else []
        if "Key" in cells and "State" in cells:
            key_cell = cells.index("Key")
        elif key_cell is not None and len(cells) > key_cell + 1 and THEME.fullmatch(cells[key_cell]):
            # The State is the last cell, so a "|" in another cell does not move it.
            start = re.match(r"[`*_\s]*([A-Za-z]+)", cells[-1])
            word = start.group(1).lower() if start else ""
            if word in STATES:
                states[cells[key_cell]] = word + cells[-1][start.end():]
            else:
                print("note: %s has the state %r in %s/learn/proposals.md; it counts as open" % (
                    cells[key_cell], cells[-1], folder.name))
                states[cells[key_cell]] = "open"
    if key_cell is None and "|" in path.read_text(encoding="utf-8"):
        print("note: %s/learn/proposals.md has no table with the cells Key and State, so its states are not read" % folder.name)
    return states


def posted_keys(folder):
    """Return ({key: URL} of learn/posted.jsonl, one problem for each broken line)."""
    path = folder / "learn" / "posted.jsonl"
    entries, problems = parse_lines(path) if path.is_file() else ([], [])
    return {entry.get("key"): entry.get("url") for _, entry in entries}, problems


def group(run):
    (run / "learn" / "groups.json").unlink(missing_ok=True)  # a group that stops must leave no old answer for post
    if not (run / "learn" / "items.jsonl").is_file():
        return fail("learn/items.jsonl is not there: run collect first")
    items, problems, notes = sorted_items(run)
    for line in problems + notes:
        print(line)
    if problems:
        return 1
    if (run / "learn" / "items.jsonl").read_text(encoding="utf-8") != item_lines(gather(run)[0]):
        return fail("learn/items.jsonl is not of the retro, the records and the saved pull requests of now: "
                    "run collect again")
    others = other_runs(run)
    seen_other, states, days, in_project, unread = {}, {}, {}, set(), False
    for folder in others:
        old, old_problems, _ = sorted_items(folder)
        if old_problems == [BROKEN_SORT]:
            print("other run %s: left out, its learn/themes.json is not a JSON object" % folder.name)
        elif old_problems and old_problems[0].startswith(INCOMPLETE):
            print("other run %s: left out, %s" % (folder.name, old_problems[0]))
        elif old_problems:
            print("other run %s: %s left out (not sorted, or wrong)" % (folder.name, count(len(old_problems), "item")))
        if old_problems:
            unread = True
            print("note: a project theme of %s can be unknown, so each theme of this run counts as project. Repair its "
                  "learn/items.jsonl and learn/themes.json, and run group again" % folder.name)
        for item in old:
            seen_other.setdefault(item["theme"], []).append(folder.name)
            if item["scope"] == "project":
                in_project.add(item["theme"])
        for key, state in table_states(folder).items():
            # Names of one day give no order, so there an open state never hides a decided one.
            if days.get(key) == folder.name[:10] and state.startswith("open"):
                continue
            states[key], days[key] = state, folder.name[:10]
    # The record of the script wins over a state that a person writes in a table.
    for folder in sorted(run.parent.iterdir(), key=lambda folder: folder.name):
        if folder.name != run.name:
            keys, broken = posted_keys(folder)
            states.update((key, "posted %s" % url) for key, url in keys.items())
            for problem in broken:
                print("note: %s (other run %s), so post refuses each draft" % (problem, folder.name))
    themes = []
    for key in sorted({item["theme"] for item in items}):
        own = [item for item in items if item["theme"] == key]
        plugin = sum(1 for item in own if item["scope"] == "plugin")
        to_plugin = plugin == len(own) and key not in in_project and not unread
        if plugin and not to_plugin and not unread:
            print("note: %s holds both scopes, so it stays in the project" % key)
        runs = seen_other.get(key, [])
        state = states.get(key, "")
        repeated = len(own) + len(runs) >= MIN_REPEAT
        from_retro = any(item["source"] == "retro" for item in own)
        themes.append({
            "key": key,
            # Only a theme with no project item goes to the public repository of the plugin.
            "scope": "plugin" if to_plugin else "project",
            "seen_here": len(own), "seen_other": len(runs), "other_runs": sorted(set(runs)),
            "repeated": repeated, "from_retro": from_retro, "other_state": state,
            "propose": (repeated or from_retro) and re.match("[a-z]*", state).group() in ("", "open"),
            "items": [item["id"] for item in own], "sample": own[0]["text"],
        })
    themes.sort(key=lambda theme: (-(theme["seen_here"] + theme["seen_other"]), theme["key"]))
    result = {"run": run.name, "other_runs": [folder.name for folder in others], "themes": themes}
    (run / "learn" / "groups.json").write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    for theme in themes:
        if theme["propose"]:
            print("propose: %s (%s): seen %d in this run, %d in other runs%s" % (
                theme["key"], theme["scope"], theme["seen_here"], theme["seen_other"],
                ", from the retro" if theme["from_retro"] else ""))
        elif theme["other_state"] and (theme["repeated"] or theme["from_retro"]):
            print("decided: %s: %s in another run" % (theme["key"], theme["other_state"]))
    print("grouped: %s, %d to propose, %d seen one time" % (
        count(len(themes), "theme"), sum(1 for theme in themes if theme["propose"]),
        sum(1 for theme in themes if not theme["repeated"] and not theme["from_retro"])))
    return 0


# check and post

def name_pattern(name):
    """Match the name in any case, also when it is split. A digit can touch it, a letter cannot."""
    words = re.findall(r"[^\W_]+", name)
    letters = "".join(words)
    # A short name is split only between its words: "a p i" in a normal sentence is not the name "api".
    parts = letters if len(letters) >= 5 else words
    return re.compile(r"(?<![^\W\d_])%ss?(?![^\W\d_])" % r"[\W_]{0,4}".join(parts), re.I) if words else None


def record_paths(records):
    """Return the file paths that the records name in "files" and "out_of_scope"."""
    paths = []
    for _, record in records:
        for part in ("files", "out_of_scope") if isinstance(record, dict) else ():
            entries = record.get(part) or []
            for entry in [entries] if isinstance(entries, str) else entries:
                paths.append(str(entry.get("file") if isinstance(entry, dict) else entry).split(":")[0])
    return paths


def known_names(run, records):
    """Return the names that a draft must not hold, by kind, or None for a run of the plugin itself."""
    saved = [data or {} for _, data in saved_files(run)]
    repos = {str(data.get("repo", "")).lower() for data in saved}
    # The name, the numbers and the paths of the plugin are public. Both signs must agree: the name of the
    # project folder, and each saved pull request. One of them alone must not switch the check off, and with
    # no saved pull request, or with one that cannot be read, there is no proof.
    if run.parent.name.lower() == PLUGIN_REPO.split("/")[1].lower() and repos == {PLUGIN_REPO.lower()}:
        return None
    names = {"the name of the project": {run.parent.name}, "the name of the run folder": {run.name},
             "the repository of the project": set(), "the login of a person": set(), "a file path of the project": set()}
    paths = record_paths(records)
    paths += [str(thread.get("path") or "") for data in saved for thread in nodes(data, "reviewThreads")]
    for path in paths:
        file_name = path.split("/")[-1]
        names["a file path of the project"].update(
            [path] if "/" in path else [], [] if file_name.lower() in GENERAL_FILES else [file_name])
    for data in saved:
        if str(data.get("repo", "")).lower() != PLUGIN_REPO.lower():
            names["the repository of the project"].update(str(data.get("repo", "")).split("/"))
        people = [data] + nodes(data, "comments") + nodes(data, "reviews")
        people += [comment for thread in nodes(data, "reviewThreads") for comment in nodes(thread, "comments")]
        names["the login of a person"].update(
            login(node) for node in people if (node.get("author") or {}).get("__typename") == "User")
    return names


def saved_files(run):
    """Return (path, data) for each learn/pr-<N>.json. The data is None when the file cannot be read."""
    found = []
    for path in sorted((run / "learn").glob("pr-*.json")):
        try:
            data = read_json(path)
            good = (path.name == "pr-%d.json" % data["number"] and REPO.fullmatch(data["repo"])
                    and all(isinstance(data[part]["nodes"], list) for part in ("reviewThreads", "comments")))
        except (OSError, ValueError, KeyError, TypeError):
            good = False
        found.append((path, data if good else None))
    return found


def unknown_names(run, names, records, reasons):
    """Return one line with each reason why the list of names of the leak check is not complete, or ""."""
    saved = saved_files(run)
    numbers, reasons = numbers_in_records(records, reasons)
    for path, data in saved:
        if data is None:
            reasons.append("learn/%s cannot be read" % path.name)
        else:
            if data.get("stale"):
                reasons.append("the last fetch of learn/%s failed, so the file is old" % path.name)
            if "author" not in data:  # null is an answer of GitHub: a deleted account
                reasons.append("learn/%s names no author, so it is of an older fetch" % path.name)
            reasons += ["learn/%s holds only a part of the %s" % (path.name, part) for part in cut_parts(data)]
    files = {path.name for path, _ in saved}
    worklist = (run / "WORKLIST.md").read_text(encoding="utf-8")
    listed = {int(number) for cell in LISTED.findall(worklist) for number in re.findall(r"#(\d+)", cell)}
    reasons += ["pull request %d of the records or the worklist is not saved" % number
                for number in sorted(listed.union(numbers)) if "pr-%d.json" % number not in files]
    if not reasons and names is not None and not names["the repository of the project"]:
        reasons.append("no pull request of the project is saved")
    if not reasons:
        return ""
    # With --pr, fetch reads only the numbers that it gets, so the command names each one.
    wanted = listed.union(numbers, (int(name[3:-5]) for name in files if name[3:-5].isdigit()))
    options = "".join(" --pr %d" % number for number in sorted(wanted))
    return ("%s. So the leak check can miss a name of the project. Run fetch first%s, and check again. If the reason "
            "stays, the user can post by hand." % ("; ".join(reasons), " with" + options if options else ""))


def clean_text(text):
    """Same letters for the same look: no wide letters, no hidden characters."""
    return "".join(c for c in unicodedata.normalize("NFKC", text) if unicodedata.category(c) != "Cf")


def decoded(text):
    """Decode HTML entities and percent signs, line by line, so that a line keeps its number."""
    for _ in range(3):  # a text can be encoded more than one time
        text = "\n".join(" ".join(unquote(html.unescape(line)).splitlines()) for line in text.split("\n"))
    return clean_text(text)


def text_forms(text):
    """The text as it is written, and as a reader sees it on the page. Keep the line numbers."""
    seen = decoded(MARKUP.sub(lambda markup: "\n" * markup.group(0).count("\n"), text))
    return dict.fromkeys((decoded(text), seen))


def verifier_notes(record):
    """The free text of a verifier record, including units marked done and files marked noted."""
    yield record.get("outcome")
    for field in ("hard_stops", "unchecked_claims", "open_questions"):
        entries = record.get(field) or []
        yield from (entries if isinstance(entries, list) else [entries])
    for field, key in (("units", "evidence"), ("out_of_scope", "evidence"), ("tools_skipped", "reason")):
        entries = record.get(field) or []
        for entry in entries if isinstance(entries, list) else [entries]:
            if isinstance(entry, dict):
                yield entry.get(key)
                if field == "units" and not UNIT_ID.fullmatch(str(entry.get("unit")).strip()):
                    yield entry.get("unit")  # a text of the project in place of an id
            elif field == "out_of_scope" and isinstance(entry, str):
                yield entry.partition(":")[2]  # older records: "file: reason"
    plan = record.get("plan_copy")
    if isinstance(plan, dict):
        yield plan.get("evidence")


def verifier_sentences(records):
    """Group sentences by their first word. A single word can be a name or a call in a quoted diff."""
    sentences = {}
    for place, record in records:  # all rounds, even when collect gives them one item
        if not is_verifier(place, record):
            continue
        for note in verifier_notes(record):
            if not isinstance(note, str):
                continue
            for form in text_forms(note):
                parts = [part.strip() for part in NOTE_END.split(form) if NOTE_WORD.search(part)]
                # A copy can drop a label such as "#12: ". A rest of 1 to 3 words is often only a version number.
                rests = [NOTE_LABEL.sub("", part, count=1) for part in parts]
                for sentence in parts + [rest for rest in rests if len(NOTE_WORD.findall(rest)) > 3]:
                    words = tuple(word.casefold() for word in NOTE_WORD.findall(sentence))
                    # Keep a camel-case name. For a common word, match open() but leave "open" alone.
                    needs_call = len(words) == 1 and not CAMEL.search(sentence)
                    if not needs_call or EMPTY_PARENS.search(sentence):
                        sentences.setdefault(words[0], set()).add((words, needs_call))
    return sentences


def verifier_lines(text, sentences):
    """Give the first line of each copied sentence. The fixed sentences of collect are public."""
    if not sentences:
        return
    matches = list(NOTE_WORD.finditer(text))
    words = tuple(match.group().casefold() for match in matches)
    # A note can overlap two adjacent fixed sentences. Only their own words are public.
    line, fixed_words = " ".join(words), set()
    for fact in FIXED_SENTENCE.finditer(line):
        first = line.count(" ", 0, fact.start())
        # A call such as not_checked() can have the same words as part of a fixed sentence.
        for place in range(first, first + fact.group().count(" ") + 1):
            if not EMPTY_PARENS.match(text, matches[place].end()):
                fixed_words.add(place)
    for index, word in enumerate(words):
        for note, needs_call in sentences.get(word, ()):
            if needs_call and not EMPTY_PARENS.match(text, matches[index].end()):
                continue
            end = index + len(note)
            if words[index:end] == note and any(place not in fixed_words for place in range(index, end)):
                yield text.count("\n", 0, matches[index].start()) + 1


def leak_problems(run, text):
    """Return one line for each text that must not go to the plugin, and one line when the check can miss a name."""
    # Check the notes, the paths and the completeness of the records from the same read.
    records, problems = read_records(run)
    names = known_names(run, records)
    checks = []
    if names is not None:
        checks = [(what, name_pattern(word)) for what, words in names.items() for word in sorted(words) if name_pattern(word)]
        checks += [("a number of an issue or a pull request", NUMBER), ("a commit id", COMMIT_ID)]
    found = {}

    def add(place, match, what):
        shown = " ".join(TOKEN.sub(lambda token: token.group(0)[:6] + "...", match.group(0)).split())[:80]
        number = place.count("\n", 0, match.start()) + 1
        same = re.sub(r"[\W_]+", "", shown).lower()
        found.setdefault((number, what, same), "line %d: %s: %s" % (number, what, shown))

    sentences = verifier_sentences(records)
    for place in text_forms(text):
        for number in verifier_lines(place, sentences):
            what = "a sentence from a verifier note"
            found[number, what, ""] = "line %d: %s" % (number, what)
        for what, pattern in LEAKS:
            for match in pattern.finditer(place):
                add(place, match, what)
        plain = PLUGIN_TEXT.sub(" ", place)
        no_url = URL.sub(lambda url: " " * len(url.group(0)), place)
        for where, pattern in ((place, URL), (no_url, BARE_URL), (plain, URL), (plain, BARE_URL)):
            # plain: an address in a plugin link
            for match in pattern.finditer(where):
                if not re.match(PLUGIN_PLACE, match.group(0), re.I) or "/.." in match.group(0):
                    add(where, match, "a URL outside the repository of the plugin")
        for where in (no_url, plain):
            for match in OTHER_REPO_NUMBER.finditer(where):
                if match.group(1).lower() != PLUGIN_REPO.lower():
                    add(where, match, "an issue or a pull request of another repository")
        for where in (plain, CAMEL.sub(" ", plain)):
            for what, pattern in checks:
                for match in pattern.finditer(where):
                    add(where, match, what)
    unknown = unknown_names(run, names, records, problems)
    return [found[key] for key in sorted(found, key=lambda key: key[0])] + ([unknown] if unknown else [])


def plan_problems(text):
    """Return one line for each private text in a plan. It never quotes the text: a report can repeat the line."""
    place = decoded(text)
    found = sorted({(place.count("\n", 0, match.start()) + 1, what)
                    for what, pattern in PLAN_LEAKS for match in pattern.finditer(place)})
    return ["line %d: %s" % entry for entry in found]


def check(run, path, plan=False):
    try:
        text = Path(path).expanduser().read_text(encoding="utf-8")
    except (OSError, ValueError) as error:
        return fail("cannot read the %s: %s" % ("plan" if plan else "draft", error))
    problems = plan_problems(text) if plan else leak_problems(run, text)
    for line in problems:
        refuse(line)
    if problems:
        return 1
    print("clean: %s" % path)
    return 0


@contextlib.contextmanager
def post_lock(run):
    """Let one post of the project run at a time, from the look for the key to the record of the address."""
    handle = os.open(str(run.parent), os.O_RDONLY)  # the folder itself: no lock file stays behind
    try:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield
    finally:
        os.close(handle)


def post(run, key, issue):
    if not THEME.fullmatch(key):
        return fail("--key is not a theme key: %s" % key)
    if issue is not None and issue < 1:
        return fail("--comment-on is not an issue number: %d" % issue)
    if not (run / "learn" / "groups.json").is_file():
        return fail("learn/groups.json is not there. fetch and collect remove it: run collect, sort the new items, "
                    "run group, and post again")
    draft = run / "learn" / "drafts" / (key.replace(":", "_") + ".md")
    try:
        text = draft.read_text(encoding="utf-8")
        themes = read_json(run / "learn" / "groups.json")["themes"]
    except (OSError, ValueError, KeyError, TypeError) as error:
        return fail("cannot read the draft or learn/groups.json: %s" % error)
    theme = next((entry for entry in themes if isinstance(entry, dict) and entry.get("key") == key), None)
    if not theme or theme.get("scope") != "plugin":
        return refuse("%s is not a plugin lesson in learn/groups.json, so it does not go to %s" % (key, PLUGIN_REPO))
    posted = run / "learn" / "posted.jsonl"
    for folder in sorted(run.parent.iterdir()):
        keys, broken = posted_keys(folder)
        if broken:
            return fail("learn/posted.jsonl holds a broken line (%s, run %s), so %s can be posted already. "
                        "Repair the file first." % (broken[0], folder.name, key))
        if keys.get(key) == "unknown":
            return refuse("%s can be posted already (run %s). Look at the issues of %s. Only when the post is not there, "
                          "remove its line from learn/posted.jsonl." % (key, folder.name, PLUGIN_REPO))
        if key in keys:
            return refuse("%s is posted: %s (run %s)" % (key, keys[key], folder.name))
    title, _, body = text.partition("\n")
    if not title.startswith("# ") or not title[2:].strip() or not body.strip():
        return fail('the draft does not start with "# <title>" and a body: %s' % draft)
    problems = leak_problems(run, text)
    for line in problems:
        refuse(line)
    if problems:
        return 1
    if issue is not None:
        kind, args = "comment", ["issue", "comment", str(issue), "--repo", PLUGIN_REPO, "--body-file", "-"]
        # A comment has no title field, so the title that the user saw is its first line.
        body = "**%s**\n\n%s" % (title[2:].strip(), body.strip())
    else:
        kind, args = "issue", ["issue", "create", "--repo", PLUGIN_REPO, "--title", title[2:].strip(), "--body-file", "-"]
    entry = {"key": key, "kind": kind, "url": "unknown", "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    line = json.dumps(entry) + "\n"
    try:  # before the post: a post with no record can be made two times
        old = posted.read_text(encoding="utf-8") if posted.exists() else ""
        old += "\n" if old and not old.endswith("\n") else ""
        posted.write_text(old + line, encoding="utf-8")
    except OSError as error:
        return fail("learn/posted.jsonl cannot be written (%s), so nothing was posted" % error)
    code, out, error = run_gh(args, body.strip() + "\n")
    if code == 127:
        posted.write_text(posted.read_text(encoding="utf-8").replace(line, ""), encoding="utf-8")
        return fail("gh is not on PATH, so nothing was posted")
    if code != 0:
        return fail("gh failed: %s. The post can be there all the same: look at the issues of %s. learn/posted.jsonl holds "
                    "%s now. Only when the post is not there, remove that line and post again." % (error, PLUGIN_REPO, key))
    urls = [text.strip() for text in out.split("\n") if text.strip().startswith("https://")]
    url = urls[-1] if urls else "unknown"
    print("posted: %s %s" % (kind, url))
    if not urls:
        return fail("gh printed no URL. learn/posted.jsonl holds %s now, so it is not posted again. "
                    "Look at the issues of %s." % (key, PLUGIN_REPO))
    try:
        # Change only this line: a hand can edit the file during the call of gh.
        now = posted.read_text(encoding="utf-8")
        posted.write_text(now.replace(line, json.dumps(dict(entry, url=url)) + "\n"), encoding="utf-8")
    except OSError as error:
        return fail("the post is there, but learn/posted.jsonl was not written (%s). Do not post %s again." % (error, key))
    return github_writes.log_write(run, "learn", kind, url, None, key)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("fetch", "collect", "group", "check", "post"):
        command = commands.add_parser(name)
        command.add_argument("--run", required=True, type=Path)
        if name == "fetch":
            command.add_argument("--repo", required=True)
            command.add_argument("--pr", type=int, action="append", default=[])
        elif name == "check":
            command.add_argument("--plan", action="store_true")
            command.add_argument("file")
        elif name == "post":
            command.add_argument("--key", required=True)
            command.add_argument("--comment-on", type=int)
    args = parser.parse_args(argv)
    try:
        # A full path: the leak check takes the name of the project and of the run folder from it.
        args.run = args.run.expanduser().resolve()
        if not (args.run / "WORKLIST.md").is_file():
            return fail("not a run folder (it holds no WORKLIST.md): %s" % args.run)
        if args.command == "fetch":
            return fetch(args.run, args.repo, args.pr)
        if args.command == "collect":
            return collect(args.run)
        if args.command == "group":
            return group(args.run)
        if args.command == "check":
            return check(args.run, args.file, args.plan)
        with post_lock(args.run):
            return post(args.run, args.key, args.comment_on)
    except (OSError, ValueError) as error:
        return fail("cannot read or write in %s: %s" % (args.run, error))
    except Exception as error:  # a crash must never look like exit 1 (refused)
        return fail("unexpected failure in learn.py: %r" % error)


if __name__ == "__main__":
    sys.exit(main())
