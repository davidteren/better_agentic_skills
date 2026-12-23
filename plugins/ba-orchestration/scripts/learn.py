#!/usr/bin/env python3
"""Collect the lessons of a run, group the ones that repeat, and check a draft before it is posted.

  learn.py fetch   --run DIR --repo OWNER/NAME [--pr N ...]
  learn.py collect --run DIR
  learn.py group   --run DIR
  learn.py check   --run DIR FILE
  learn.py post    --run DIR --key KEY [--comment-on N]

DIR is a run folder (it holds WORKLIST.md). Each command but post writes only in DIR/learn/.

fetch asks GitHub one time for each pull request (one GraphQL query through "gh api graphql") and
saves the answer as learn/pr-<N>.json: the review threads, the comments and the commits. Without
--pr it takes the numbers from returns/*.json and runs.jsonl. With --pr it reads only the numbers
that --pr gives. A number that it cannot read (for
example the number of an issue) gets one "error:" line. The other numbers are still read and saved,
and the exit code is then 2.

collect writes learn/items.jsonl new, one lesson item on each line, from "What to change next run"
in reports/RETRO.md, from returns/*-verifier.json and from the saved pull requests. It gives each
item an id that stays the same, and it sets the theme of the facts that it knows (a "run:" key).
It prints the theme keys that this run and the earlier runs use, so that the sort can use them again.

group reads the items and learn/themes.json (written by a model: {"<id>": {"theme": "<key>",
"scope": "plugin" or "project"}}; the theme "none" means no lesson), of this run and of each
earlier run folder of the same project that holds learn/items.jsonl. It counts each theme, reads
the "State" column of the earlier learn/proposals.md files, and writes learn/groups.json. An item
with no theme stops it (exit 1, one "unsorted:" line for each). The scope of an item that has one
stays. A theme whose items have both scopes stays in the project, with one "note:" line.

check is the leak check. It reads the draft FILE and prints one "refused:" line for each text that
must not go into the public repository of the plugin: the name of the project, of the run folder
and of its repository, a login of a person, a file path or file name of a review thread, a number
such as #12, a commit id, a web address outside the repository of the plugin, an @name, a home path, an email
address, a token. It also finds a name that is split by Markdown, HTML or a line break, or that is
encoded. It changes nothing. A run of the plugin's own repository keeps its name, its numbers and
its paths: the project folder has the name of the plugin, and at least one pull request is saved, and each one is of
the repository of the plugin.
The check knows only the names that it can read: the project folder, the run folder and the saved pull
requests. It prints one "note:" line after "clean:" with each reason why this list is not complete:
runs.jsonl or the folder returns is not there; a record, or a line of runs.jsonl, cannot be read or
has no number and no null in "pr"; a pull request of the records or of WORKLIST.md is not saved; a
saved file cannot be read; a saved file holds only a part of the threads or comments; no pull request
of the project is saved. It does not know a name in look-alike letters of another alphabet, a
customer or a class name. So the user reads each draft.

post runs the same check on learn/drafts/<KEY>.md (":" in KEY becomes "-"; the first line is
"# <title>"), and only then makes one issue in the repository of the plugin, or one comment on the
issue N (the comment starts with the title). It refuses a key that is not a plugin lesson in
learn/groups.json, and a key that learn/posted.jsonl holds. It also refuses each draft while check has a reason for its
"note:" line. Run fetch first. If the reason stays (fetch reads only the first 100
threads, 100 comments and 50 comments of each thread), the user can post by hand.
There is no option to post all the same. It logs the write in github-writes.jsonl.
Run post only when the user of the session typed the yes for that key in that session.

Exit 0: done, or the draft is clean. Exit 1: refused, with one "refused:" or "unsorted:" line for
each cause, and nothing was written or posted. Exit 2: the command did not do its work (bad
arguments, a file cannot be read or written, gh failed, a crash).
For post, exit 2 after a "posted:" line means: the post is there, and the "error:" line says what
was not recorded. Do not post the key again. Exit 2 with "gh failed" means: the post can be there.
Look before you post the key again. With another "error:" line, nothing was posted.

Python 3.9 or later, standard library only.
"""

import argparse
import hashlib
import html
import json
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
# shortcut: the first 100 threads, comments and commits of a pull request; add pages when a "cut:" line shows up.
QUERY = """query($owner: String!, $name: String!, $number: Int!) {
  repository(owner: $owner, name: $name) { pullRequest(number: $number) {
    number headRefOid
    mergeCommit { oid }
    commits(last: 100) { totalCount nodes { commit { oid } } }
    comments(first: 100) { totalCount nodes { author { __typename login } body url } }
    reviewThreads(first: 100) { totalCount nodes { isResolved path
      comments(first: 50) { totalCount nodes { author { __typename login } body url } } } }
  } }
}"""

NOT_COMPLETE = ("So the leak check can miss a name of the project, and post refuses the draft. Run fetch first. "
                "If the reason stays, the user can post by hand.")
# A status cell of WORKLIST.md that starts with a state, or a state with its number at any other place.
LISTED = re.compile(r"\|[\s*_`]*(?:pr-open|verified|needs-fix|merged)\b[^|\n]*"
                    r"|\b(?:pr-open|verified|needs-fix|merged)\s*#\d+", re.I)
HTML_COMMENT = re.compile(r"<!--.*?-->", re.S)
URL = re.compile(r"(?<![a-z0-9])[a-z][a-z0-9+.-]*://[^\s<>()\[\]\"'`]+", re.I)
# A web address with no scheme. A path that starts with a file name, such as "a.py/b", is refused too.
BARE_URL = re.compile(r"(?<![\w.@-])(?:www\.[a-z0-9-]+|(?:[a-z0-9-]+\.)+[a-z]{2,}/)[^\s<>()\[\]\"'`]+", re.I)
COMMIT = re.compile(r"(?<![0-9A-Za-z])[0-9a-f]{7,40}(?![0-9A-Za-z])")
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
OTHER_REPO_NUMBER = re.compile(r"(?<![\w./-])([A-Za-z0-9._-]+/[A-Za-z0-9._-]+)#\d+")
NUMBER = re.compile(r"(?<![\w/])(?:#|GH-|(?:PR|pull request|issue)s?\s+#?)\d+", re.I)
COMMIT_ID = re.compile(r"(?<![0-9A-Za-z])(?=[a-f]*[0-9])(?=[0-9]*[a-f])[0-9a-f]{7,40}(?![0-9A-Za-z])")
PLUGIN_PLACE = r"(?:https?://)?(?:www\.)?github\.com/%s(?![\w-]|\.\w)" % re.escape(PLUGIN_REPO)
# Only the name of the repository and an issue number are taken out. The rest of a link is still checked.
PLUGIN_TEXT = re.compile(r"(?:%s|(?<![\w./-])%s(?![\w-]|\.\w))(?:#\d+|/(?:issues|pull)/\d+|/commit/[0-9a-f]+)?"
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


def read_lines(path):
    """Return the JSON objects of a .jsonl file. A broken line is left out, with one "skipped:" line."""
    found, problems = parse_lines(path) if path.is_file() else ([], [])
    for problem in problems:
        print("skipped: " + problem, file=sys.stderr)
    return [entry for _, entry in found]


def short(text):
    text = " ".join(HTML_COMMENT.sub(" ", text or "").split())
    return text if len(text) <= TEXT_LIMIT else text[:TEXT_LIMIT - 3] + "..."


def item_id(*parts):
    return hashlib.sha1("\x1f".join(str(part) for part in parts).encode("utf-8")).hexdigest()[:12]


def pull_requests(run):
    found = []
    for path in sorted((run / "learn").glob("pr-*.json")):
        data = read_json(path)
        if isinstance(data, dict) and isinstance(data.get("number"), int):
            found.append(data)
        else:
            print("skipped: learn/%s is not a saved pull request" % path.name, file=sys.stderr)
    return found


def nodes(data, name):
    part = data.get(name) or {}
    return [node for node in part.get("nodes") or [] if isinstance(node, dict)]


def login(node):
    return (node.get("author") or {}).get("login") or "unknown"


# fetch

def record_numbers(run):
    """Return (the pull request numbers of the records, one problem for each place that can hide a number)."""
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
    parts = [(name, data) for name in ("reviewThreads", "comments")]
    parts += [("comments of a thread", thread) for thread in nodes(data, "reviewThreads")]
    cut = []
    for name, holder in parts:
        key = "comments" if name == "comments of a thread" else name
        total = (holder.get(key) or {}).get("totalCount")
        if type(total) is not int or total > len(nodes(holder, key)):
            cut.append(name)
    return list(dict.fromkeys(cut))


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
    owner, name = repo.split("/")
    (run / "learn").mkdir(exist_ok=True)
    failed = 0  # One pull request that cannot be read does not lose the others.
    for number in numbers:
        code, out, error = run_gh(["api", "graphql", "-f", "owner=" + owner, "-f", "name=" + name,
                                   "-F", "number=%d" % number, "-f", "query=" + QUERY])
        if code != 0:
            failed += 1
            fail("gh failed for pull request %d: %s" % (number, error))
            continue
        try:
            data = json.loads(out)["data"]["repository"]["pullRequest"]
        except (ValueError, KeyError, TypeError):
            data = None
        if not isinstance(data, dict):
            failed += 1
            fail("%s has no pull request %d" % (repo, number))
            continue
        data["repo"] = repo
        (run / "learn" / ("pr-%d.json" % number)).write_text(json.dumps(data, indent=1) + "\n", encoding="utf-8")
        print("fetched: pull request %d: %d threads" % (number, len(nodes(data, "reviewThreads"))))
        commits = data.get("commits") or {}
        for part in cut_parts(data) + (["commits"] if commits.get("totalCount", 0) > len(nodes(data, "commits")) else []):
            print("cut: pull request %d has more %s than one query reads; the rest is not in the file" % (number, part))
    return 2 if failed else 0


def earlier_runs(run):
    """Return the earlier run folders of the same project that hold learn/items.jsonl, oldest first."""
    return sorted((folder for folder in run.parent.iterdir()
                   if folder.is_dir() and folder.name < run.name and (folder / "learn" / "items.jsonl").is_file()),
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


def verifier_items(run):
    found = []
    for path in sorted((run / "returns").glob("*-verifier.json")):
        try:
            record = read_json(path)
        except ValueError:
            record = None
        if not isinstance(record, dict):
            print("skipped: %s is not a record" % path.name, file=sys.stderr)
            continue
        facts = []
        for unit in record.get("units") or []:
            if isinstance(unit, dict) and unit.get("status") != "done":
                facts.append(("run:unit-not-done", "%s %s: %s" % (unit.get("unit"), unit.get("status"), unit.get("evidence"))))
        facts += [("run:file-outside-plan", entry) for entry in record.get("out_of_scope") or []]
        facts += [("run:hard-stop", entry) for entry in record.get("hard_stops") or []]
        claims = record.get("unchecked_claims") or []
        if claims:
            facts.append(("run:unchecked-claim", "%d claims not checked. The first one: %s" % (len(claims), claims[0])))
        for theme, entry in facts:
            text = short(entry if isinstance(entry, str) else json.dumps(entry, ensure_ascii=False))
            found.append({"id": item_id("verifier", record.get("group"), theme, text), "source": "verifier",
                          "group": record.get("group"), "pr": record.get("pr"), "text": text,
                          "theme": theme, "scope": "plugin"})
    return found


def pull_request_items(data):
    number, found = data["number"], []
    commits = [node.get("commit", {}).get("oid", "") for node in nodes(data, "commits")]
    commits += [(data.get("mergeCommit") or {}).get("oid", ""), data.get("headRefOid") or ""]
    all_commits = (data.get("commits") or {}).get("totalCount", 0) <= len(nodes(data, "commits"))
    for comment in nodes(data, "comments"):
        found.append({"id": item_id("comment", comment.get("url")), "source": "comment", "pr": number,
                      "author": login(comment), "text": short(comment.get("body")), "theme": "", "scope": ""})
    for thread in nodes(data, "reviewThreads"):
        comments = nodes(thread, "comments")
        if not comments:
            continue
        replies = " ".join(URL.sub(" ", HTML_COMMENT.sub(" ", comment.get("body") or "")) for comment in comments[1:])
        named = sorted({sha for sha in COMMIT.findall(replies) if re.search("[0-9]", sha) and re.search("[a-f]", sha)})
        found.append({"id": item_id("thread", comments[0].get("url")), "source": "thread", "pr": number,
                      "path": thread.get("path"), "author": login(comments[0]), "text": short(comments[0].get("body")),
                      "resolved": bool(thread.get("isResolved")), "replies": len(comments) - 1,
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


def collect(run):
    retro = retro_items(run)
    items = (retro or []) + verifier_items(run)
    for data in pull_requests(run):
        items += pull_request_items(data)
    unique = {}
    for item in items:
        item["run"] = run.name
        unique.setdefault(item["id"], item)
    (run / "learn").mkdir(exist_ok=True)
    lines = [json.dumps(item, ensure_ascii=False, sort_keys=True) for item in unique.values()]
    (run / "learn" / "items.jsonl").write_text("".join(line + "\n" for line in lines), encoding="utf-8")
    counts = {}
    for item in unique.values():
        counts[item["source"]] = counts.get(item["source"], 0) + 1
    if retro is None:
        print("retro: reports/RETRO.md is not written yet, so it gave no item")
    elif not retro:
        print('retro: no item under "What to change next run" in reports/RETRO.md')
    print("collected: %d items (%s)" % (len(unique), ", ".join("%s %d" % pair for pair in sorted(counts.items())) or "none"))
    known = {item["theme"] for folder in earlier_runs(run) + [run] for item in sorted_items(folder)[0]}
    print("known themes: %s" % (", ".join(sorted(key for key in known if not key.startswith("run:"))) or "none"))
    themes = run / "learn" / "themes.json"
    try:
        named = set(read_json(themes)) if themes.is_file() else set()
    except (ValueError, TypeError):
        named = set()
    print("to sort: %d items have no theme yet" % sum(
        1 for item in unique.values() if not item["theme"] and item["id"] not in named))
    return 0


# group

def sorted_items(folder):
    """Return (items with a theme and a scope, problems, notes). The theme of themes.json wins. A scope of the item stays."""
    items = read_lines(folder / "learn" / "items.jsonl")
    path, themes, problems = folder / "learn" / "themes.json", {}, []
    if path.is_file():
        try:
            themes = read_json(path)
        except ValueError:
            themes = None
        if not isinstance(themes, dict):
            return [], ["refused: learn/themes.json is not a JSON object"], []
    stale = sorted(set(themes) - {item.get("id") for item in items})
    notes = ["note: learn/themes.json names %d ids that are not items now; they are not counted: %s" % (
        len(stale), ", ".join(stale[:5]))] if stale else []
    done = []
    for item in items:
        entry = themes.get(item.get("id"))
        entry = entry if isinstance(entry, dict) else {}
        theme, scope = entry.get("theme") or item.get("theme"), item.get("scope") or entry.get("scope")
        if not theme:
            problems.append("unsorted: %s %s: %s" % (item.get("id"), item.get("source"), str(item.get("text"))[:80]))
        elif theme == "none":
            continue
        elif not isinstance(theme, str) or not THEME.fullmatch(theme) or len(theme) > 60:
            problems.append("refused: %s has the theme %r: use lower-case words with hyphens" % (item.get("id"), theme))
        elif scope not in SCOPES:
            problems.append("refused: %s has the scope %r: use plugin or project" % (item.get("id"), scope))
        else:
            done.append(dict(item, theme=theme, scope=scope))
    return done, problems, notes


def earlier_states(folder):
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
            word = re.split(r"[ (]", cells[-1], maxsplit=1)[0]
            if word.lower() in STATES:
                states[cells[key_cell]] = word.lower() + cells[-1][len(word):]
            else:
                print("note: %s has the state %r in %s/learn/proposals.md; it counts as open" % (
                    cells[key_cell], cells[-1], folder.name))
                states[cells[key_cell]] = "open"
    if key_cell is None and "|" in path.read_text(encoding="utf-8"):
        print("note: %s/learn/proposals.md has no table with the cells Key and State, so its states are not read" % folder.name)
    return states


def group(run):
    if not (run / "learn" / "items.jsonl").is_file():
        return fail("learn/items.jsonl is not there: run collect first")
    items, problems, notes = sorted_items(run)
    for line in problems + notes:
        print(line)
    if problems:
        return 1
    earlier = earlier_runs(run)
    seen_earlier, states = {}, {}
    for folder in earlier:
        old, old_problems, _ = sorted_items(folder)
        if old_problems == ["refused: learn/themes.json is not a JSON object"]:
            print("earlier run %s: left out, its learn/themes.json is not a JSON object" % folder.name)
        elif old_problems:
            print("earlier run %s: %d items or entries left out (not sorted, or wrong)" % (folder.name, len(old_problems)))
        for item in old:
            seen_earlier.setdefault(item["theme"], []).append(folder.name)
        states.update(earlier_states(folder))
    themes = []
    for key in sorted({item["theme"] for item in items}):
        own = [item for item in items if item["theme"] == key]
        plugin = sum(1 for item in own if item["scope"] == "plugin")
        if 0 < plugin < len(own):
            print("note: %s holds both scopes, so it stays in the project" % key)
        runs = seen_earlier.get(key, [])
        state = states.get(key, "")
        repeated = len(own) + len(runs) >= MIN_REPEAT
        from_retro = any(item["source"] == "retro" for item in own)
        themes.append({
            "key": key,
            # Only a theme with no project item goes to the public repository of the plugin.
            "scope": "plugin" if plugin == len(own) else "project",
            "seen_here": len(own), "seen_earlier": len(runs), "earlier_runs": sorted(set(runs)),
            "repeated": repeated, "from_retro": from_retro, "earlier_state": state,
            "propose": (repeated or from_retro) and re.split(r"[ (]", state, maxsplit=1)[0] in ("", "open"),
            "items": [item["id"] for item in own], "sample": own[0]["text"],
        })
    themes.sort(key=lambda theme: (-(theme["seen_here"] + theme["seen_earlier"]), theme["key"]))
    result = {"run": run.name, "earlier_runs": [folder.name for folder in earlier], "themes": themes}
    (run / "learn" / "groups.json").write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    for theme in themes:
        if theme["propose"]:
            print("propose: %s (%s): seen %d in this run, %d in earlier runs%s" % (
                theme["key"], theme["scope"], theme["seen_here"], theme["seen_earlier"],
                ", from the retro" if theme["from_retro"] else ""))
        elif theme["earlier_state"] and (theme["repeated"] or theme["from_retro"]):
            print("decided: %s: %s in an earlier run" % (theme["key"], theme["earlier_state"]))
    print("grouped: %d themes, %d to propose, %d seen one time" % (
        len(themes), sum(1 for theme in themes if theme["propose"]),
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


def known_names(run):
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
    for data in saved:
        if str(data.get("repo", "")).lower() != PLUGIN_REPO.lower():
            names["the repository of the project"].update(str(data.get("repo", "")).split("/"))
        threads = nodes(data, "reviewThreads")
        for path in (str(thread.get("path") or "") for thread in threads):
            file_name = path.split("/")[-1]
            names["a file path of the project"].update(
                [path] if "/" in path else [], [] if file_name.lower() in GENERAL_FILES else [file_name])
        people = nodes(data, "comments") + [comment for thread in threads for comment in nodes(thread, "comments")]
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


def unknown_names(run):
    """Return each reason why the list of names of the leak check is not complete. With one reason, post refuses."""
    saved = saved_files(run)
    names = known_names(run)
    numbers, reasons = record_numbers(run)
    for path, data in saved:
        if data is None:
            reasons.append("learn/%s cannot be read" % path.name)
        else:
            reasons += ["learn/%s holds only a part of the %s" % (path.name, part) for part in cut_parts(data)]
    files = {path.name for path, _ in saved}
    worklist = (run / "WORKLIST.md").read_text(encoding="utf-8")
    listed = {int(number) for cell in LISTED.findall(worklist) for number in re.findall(r"#(\d+)", cell)}
    reasons += ["pull request %d of the records or the worklist is not saved" % number
                for number in sorted(listed.union(numbers)) if "pr-%d.json" % number not in files]
    if not reasons and names is not None and not names["the repository of the project"]:
        reasons.append("no pull request of the project is saved")
    return reasons


def clean_text(text):
    """Same letters for the same look: no wide letters, no hidden characters."""
    return "".join(c for c in unicodedata.normalize("NFKC", text) if unicodedata.category(c) != "Cf")


def decoded(text):
    """Decode HTML entities and percent signs, line by line, so that a line keeps its number."""
    for _ in range(3):  # a text can be encoded more than one time
        text = "\n".join(" ".join(unquote(html.unescape(line)).splitlines()) for line in text.split("\n"))
    return clean_text(text)


def leak_problems(run, text):
    """Return one line for each text that must not go into the repository of the plugin."""
    names = known_names(run)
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

    # The text as it is written, and as a reader sees it on the page.
    seen = decoded(MARKUP.sub(lambda markup: "\n" * markup.group(0).count("\n"), text))
    for place in dict.fromkeys((decoded(text), seen)):
        for what, pattern in LEAKS:
            for match in pattern.finditer(place):
                add(place, match, what)
        no_url = URL.sub(lambda url: " " * len(url.group(0)), place)
        for where, pattern in ((place, URL), (no_url, BARE_URL)):
            for match in pattern.finditer(where):
                if not re.match(PLUGIN_PLACE, match.group(0), re.I) or "/.." in match.group(0):
                    add(where, match, "a URL outside the repository of the plugin")
        for match in OTHER_REPO_NUMBER.finditer(no_url):
            if match.group(1).lower() != PLUGIN_REPO.lower():
                add(no_url, match, "an issue or a pull request of another repository")
        # A link to the repository of the plugin is allowed, so its own words are not names of the project.
        plain = URL.sub(" ", PLUGIN_TEXT.sub(" ", place))
        for where in (plain, CAMEL.sub(" ", plain)):
            for what, pattern in checks:
                for match in pattern.finditer(where):
                    add(where, match, what)
    return [found[key] for key in sorted(found, key=lambda key: key[0])]


def check(run, path):
    try:
        text = Path(path).expanduser().read_text(encoding="utf-8")
    except (OSError, ValueError) as error:
        return fail("cannot read the draft: %s" % error)
    problems = leak_problems(run, text)
    for line in problems:
        refuse(line)
    if problems:
        return 1
    print("clean: %s" % path)
    reasons = unknown_names(run)
    if reasons:
        print("note: %s. %s" % ("; ".join(reasons), NOT_COMPLETE))
    return 0


def post(run, key, issue):
    if not THEME.fullmatch(key):
        return fail("--key is not a theme key: %s" % key)
    draft = run / "learn" / "drafts" / (key.replace(":", "-") + ".md")
    try:
        text = draft.read_text(encoding="utf-8")
        themes = read_json(run / "learn" / "groups.json")["themes"]
    except (OSError, ValueError, KeyError, TypeError) as error:
        return fail("cannot read the draft or learn/groups.json: %s" % error)
    theme = next((entry for entry in themes if isinstance(entry, dict) and entry.get("key") == key), None)
    if not theme or theme.get("scope") != "plugin":
        return refuse("%s is not a plugin lesson in learn/groups.json, so it does not go to %s" % (key, PLUGIN_REPO))
    posted = run / "learn" / "posted.jsonl"
    entries = read_lines(posted)
    if posted.is_file() and len(entries) != sum(1 for line in posted.read_text(encoding="utf-8").split("\n") if line.strip()):
        return fail("learn/posted.jsonl holds a broken line, so %s can be posted already. Repair the file first." % key)
    for entry in entries:
        if entry.get("key") == key:
            return refuse("%s is posted: %s" % (key, entry.get("url")))
    title, _, body = text.partition("\n")
    if not title.startswith("# ") or not title[2:].strip() or not body.strip():
        return fail('the draft does not start with "# <title>" and a body: %s' % draft)
    problems = leak_problems(run, text)
    reasons = unknown_names(run)
    if reasons:  # a post cannot be taken back, so a check that misses names is not enough
        problems.append("%s. %s" % ("; ".join(reasons), NOT_COMPLETE))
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
    try:  # before the post: a post that cannot be recorded can be posted two times
        posted.open("a", encoding="utf-8").close()
    except OSError as error:
        return fail("learn/posted.jsonl cannot be written (%s), so nothing was posted" % error)
    code, out, error = run_gh(args, body.strip() + "\n")
    if code == 127:
        return fail("gh is not on PATH, so nothing was posted")
    if code != 0:
        return fail("gh failed: %s. The post can be there all the same: look at the issues of %s before you post %s again."
                    % (error, PLUGIN_REPO, key))
    urls = [line.strip() for line in out.split("\n") if line.strip().startswith("https://")]
    url = urls[-1] if urls else "unknown"
    line = {"key": key, "kind": kind, "url": url, "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}
    print("posted: %s %s" % (kind, url))
    try:
        with posted.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(line) + "\n")
    except OSError as error:
        return fail("the post is there, but learn/posted.jsonl was not written (%s). Do not post %s again." % (error, key))
    if url == "unknown":
        return fail("gh printed no URL. learn/posted.jsonl holds %s now, so it is not posted again. "
                    "Look at the issues of %s." % (key, PLUGIN_REPO))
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
            return check(args.run, args.file)
        return post(args.run, args.key, args.comment_on)
    except (OSError, ValueError) as error:
        return fail("cannot read or write in %s: %s" % (args.run, error))
    except Exception as error:  # a crash must never look like exit 1 (refused)
        return fail("unexpected failure in learn.py: %r" % error)


if __name__ == "__main__":
    sys.exit(main())
