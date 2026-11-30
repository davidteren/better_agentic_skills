"""PreToolUse hook: block the hard stops of an orchestrated run.

It reads the hook input (JSON) on stdin. It acts only on a git or gh call
in a repository that has a run marker (see scripts/run_marker.py).
Exit code 0 allows the command. Exit code 2 blocks it and sends the
message on stderr to the agent. Exit code 1 means the hook input could
not be read: the command goes ahead and Claude Code shows a notice.
"""

import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import run_marker  # noqa: E402

PUNCTUATION = "();<>|&\n"
GIT_OR_GH = re.compile(r"(?<![\w-])(git|gh)(?![\w-])")
HEREDOC = re.compile(r"(?<!<)<<(?!<)-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")
QUOTES_AND_ESCAPES = re.compile(r"[\"'\\]")
ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
SHELLS = {"bash", "sh", "zsh", "dash", "ksh"}
SHELL_TEXT_FLAG = re.compile(r"-[a-z]*c[a-z]*")
FORCE_FLAG_CLUSTER = re.compile(r"-[A-Za-z]*f[A-Za-z]*")
GIT_VALUE_OPTIONS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env"}
PUSH_VALUE_OPTIONS = {"-o", "--push-option", "--repo", "--receive-pack", "--exec"}
TAG_LIST_OPTIONS = {"-l", "--list", "--contains", "--no-contains", "--points-at", "--merged",
                    "--no-merged", "--column", "--no-column", "-v", "--verify", "--sort", "--format"}
TAG_LIST_PREFIXES = ("-n", "--sort=", "--format=", "--contains=", "--points-at=")
GH_COMMANDS = {"accessibility", "agent-task", "alias", "api", "attestation", "auth", "browse", "cache", "co",
               "codespace", "completion", "config", "copilot", "extension", "gist", "gpg-key", "help", "issue",
               "label", "org", "pr", "preview", "project", "release", "repo", "ruleset", "run", "search", "secret",
               "ssh-key", "status", "variable", "workflow"}
API_WRITE_FIELDS = {"-f", "--raw-field", "-F", "--field", "--input"}
API_PATHS = re.compile(r"(/merges?$|/git/refs(/|$)|/releases(/|$)|^/?repos/[^/]+/[^/]+/labels$)")
API_MUTATIONS = re.compile(r"\b(mergePullRequest|enablePullRequestAutoMerge|createRef|updateRefs?|deleteRef|"
                           r"createLabel|createRelease|updateRelease|deleteRelease)\b")
API_VALUE_OPTIONS = API_WRITE_FIELDS | {"-X", "--method", "-H", "--header", "-q", "--jq", "-t", "--template",
                                       "-p", "--preview", "--hostname", "--cache", "-R", "--repo"}
MARKER_READERS = {"cat", "ls", "head", "tail", "jq", "stat", "test", "["}
GH_VALUE_OPTIONS = {"-R", "--repo", "-b", "--body", "-F", "--body-file", "-t", "--subject",
                    "--match-head-commit", "-A", "--author-email"}
PLAIN = "Write each git or gh call as a plain command, in its own Bash call if needed."
STALE = ("If no orchestrator session of this run is open, the marker is stale: "
         "tell the owner, who clears it (plugin README).")
HARD_STOP = ("This is a hard stop of the run, not a question. Do not try another way. "
             "Note it in your report and continue.")
CANNOT_JUDGE = ("The guard could not judge this command. Write it once more as one plain command that names "
                "the branch or the pull request. If it is blocked again, note it in your report and continue.")
CANNOT_JUDGE_RULES = {"unparseable", "push-unknown-branch", "merge-base-unknown", "merge-not-alone"}
NO_MARKER_END = ("The guard blocks push, tag, merge, release and label calls in this repository. "
                 "Do not change or delete the file. Tell the owner in your report, and continue with other work.")


class Blocked(Exception):
    """The command breaks a hard stop. `rule` is the short rule name."""

    def __init__(self, rule, reason):
        super().__init__(reason)
        self.rule = rule
        self.reason = reason
        self.marker = None
        self.path = None


class MarkerUnreadable(Exception):
    def __init__(self, path, error):
        super().__init__(str(error))
        self.path = path


class Markers:
    """Find the run marker for a folder. One lookup per folder."""

    def __init__(self):
        self.found = {}

    def find(self, folder):
        """Return (marker, path), or (None, None) when the folder's repository has no run."""
        if folder not in self.found:
            path = run_marker.marker_path(folder)
            if path is None or not path.exists():
                self.found[folder] = (None, None)
            else:
                try:
                    self.found[folder] = (run_marker.read_marker(path), path)
                except run_marker.MarkerError as error:
                    raise MarkerUnreadable(path, error)
        return self.found[folder]


class Resolvers:
    """Facts the guard reads from git and gh. Tests pass a fake in its place."""

    def current_branch(self, folder):
        return _output(["git", "-C", str(folder), "symbolic-ref", "--short", "HEAD"])

    def ref_is_tag(self, name, folder):
        return _output(["git", "-C", str(folder), "show-ref", "--verify", "refs/tags/" + name]) is not None

    def gh_alias(self, name, folder):
        """Return what a gh alias expands to, or None when there is no such alias."""
        for line in (_output(["gh", "alias", "list"], cwd=folder, timeout=10) or "").splitlines():
            alias, _, expansion = line.partition(":")
            if alias.strip() == name and expansion.strip():
                return expansion.strip().strip("'\"")
        return None

    def pr_base(self, pull_request, repo, folder):
        command = ["gh", "pr", "view"] + ([pull_request] if pull_request else [])
        command += (["--repo", repo] if repo else []) + ["--json", "baseRefName", "--jq", ".baseRefName"]
        return _output(command, cwd=folder, timeout=10)


def _output(command, cwd=None, timeout=5):
    try:
        result = subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    text = result.stdout.strip()
    return text if result.returncode == 0 and text else None


def strip_heredocs(command):
    """Remove here-document bodies. They are data, not commands."""
    kept, lines, index = [], command.split("\n"), 0
    while index < len(lines):
        line = lines[index]
        kept.append(line)
        for _quote, delimiter in HEREDOC.findall(line):
            index += 1
            while index < len(lines) and lines[index].strip() != delimiter:
                index += 1
            if index >= len(lines):
                raise ValueError("the here-document '%s' does not close" % delimiter)
        index += 1
    return "\n".join(kept)


def tokenize(command):
    """Split a shell command into words and operators. Raise ValueError on bad quoting."""
    command = command.replace("\\\n", "")  # a backslash-newline joins two lines into one
    lexer = shlex.shlex(strip_heredocs(command), posix=True, punctuation_chars=PUNCTUATION)
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    lexer.commenters = ""
    return [token.strip("`") for token in lexer]


def is_operator(token):
    return bool(token) and all(c in PUNCTUATION for c in token)


def segments(tokens):
    """Yield the simple commands: the words between ;, &&, ||, |, &, ( ) and newlines.

    A redirection (`2>&1`, `> file`) is dropped with its target. `<<` stays as a
    word, so a shell that reads a here-document can be seen. A lone `$` (the start
    of `$(...)`) is dropped. Each bracket is yielded on its own as the text "(" or
    ")", so the caller can undo a `cd` made inside a subshell.
    """
    current, skip_next = [], False
    for token in tokens:
        if skip_next:
            skip_next = False
            continue
        if is_operator(token) and ("(" in token or ")" in token):
            if current:
                yield current
            current = []
            for char in token:
                if char in "()":
                    yield char
            if "<" in token or ">" in token:
                skip_next = not token.startswith("<<")
            continue
        if is_operator(token) and ("<" in token or ">" in token):
            if token.startswith("<<"):
                current.append(token)
            else:
                if current and current[-1].isdigit() and len(current[-1]) == 1:
                    current.pop()
                skip_next = True
        elif is_operator(token):
            if current:
                yield current
            current = []
        elif token and token != "$":
            current.append(token)
    if current:
        yield current


def base_name(token):
    return token.rsplit("/", 1)[-1]


def check_command(command, cwd, markers, resolvers):
    """Raise Blocked when the command breaks a hard stop of a run."""

    def marker_for(folder):
        return markers.find(folder if folder is not None else cwd)

    def block(folder, rule, reason):
        marker, path = marker_for(folder)
        if marker is None:
            return
        blocked = Blocked(rule, reason)
        blocked.marker, blocked.path = marker, path
        raise blocked

    try:
        tokens = tokenize(command)
    except ValueError:
        block(cwd, "unparseable", "The guard cannot read this command (the quotes or a here-document do not "
                                  "close). " + PLAIN)
        return
    simple = [words for words in segments(tokens) if words not in ("(", ")")]
    alone = len(simple) == 1
    check_marker_mentions(command, simple, cwd, markers)
    folder, held_in_variable, saved = cwd, False, []
    for words in segments(tokens):
        if words == "(":
            saved.append(folder)
            continue
        if words == ")":
            if saved:
                folder = saved.pop()
            continue
        while words and ASSIGNMENT.match(words[0]):
            held_in_variable = held_in_variable or bool(GIT_OR_GH.search(words[0].split("=", 1)[1]))
            words = words[1:]
        if not words:
            continue
        first = words[0]
        computed = "$" in base_name(first) or (first == "eval" and any("$" in word for word in words[1:]))
        if computed and held_in_variable:
            block(folder, "unparseable", "A variable holds git or gh and the command runs a variable ('%s'). "
                                         "The guard cannot follow that. %s" % (first, PLAIN))
        if first == "eval" and any(GIT_OR_GH.search(word) for word in words[1:]):
            block(folder, "unparseable", "The guard cannot follow git or gh inside eval. " + PLAIN)
        for index, word in enumerate(words):
            if base_name(word) not in SHELLS:
                continue
            later = words[index + 1:]
            text = [later[i + 1] for i, flag in enumerate(later[:-1]) if SHELL_TEXT_FLAG.fullmatch(flag)]
            if any(GIT_OR_GH.search(item) for item in text) or any(item.startswith("<<") for item in later):
                block(folder, "unparseable", "The guard cannot follow git or gh in text that is passed to a shell. "
                                             + PLAIN)
        for index, word in enumerate(words):
            if base_name(word) == "run_marker.py":
                check_marker_script(words[index + 1:], folder, marker_for)
        if first == "cd":
            targets = [word for word in words[1:] if not word.startswith("-")]
            if len(targets) == 1 and "$" not in targets[0] and folder is not None:
                folder = os.path.normpath(os.path.join(folder, os.path.expanduser(targets[0])))
            else:
                folder = None
            continue
        starts = [i for i, word in enumerate(words) if base_name(word) in ("git", "gh")]
        for position, start in enumerate(starts):
            end = starts[position + 1] if position + 1 < len(starts) else len(words)
            arguments = words[start + 1:end]
            if base_name(words[start]) == "git":
                check_git(arguments, folder, marker_for, resolvers)
            else:
                check_gh(arguments, folder, marker_for, resolvers, alone)


def _blocked(marker, path, rule, reason):
    blocked = Blocked(rule, reason)
    blocked.marker, blocked.path = marker, path
    return blocked


def check_git(arguments, folder, marker_for, resolvers):
    index, alias = 0, False
    while index < len(arguments) and arguments[index].startswith("-"):
        option = arguments[index]
        if option in ("-c", "--config-env") and index + 1 < len(arguments) and \
                arguments[index + 1].lower().startswith("alias."):
            alias = True
        if option.startswith("--config-env=") and option[len("--config-env="):].lower().startswith("alias."):
            alias = True
        if option == "-C" and index + 1 < len(arguments):
            target = os.path.expanduser(arguments[index + 1])
            folder = None if "$" in target or folder is None else os.path.normpath(os.path.join(folder, target))
        index += 2 if option in GIT_VALUE_OPTIONS else 1
    if index >= len(arguments):
        return
    subcommand, rest = arguments[index], arguments[index + 1:]
    if subcommand not in ("push", "tag", "send-pack") and not alias:
        return
    marker, path = marker_for(folder)
    if marker is None:
        return
    if alias or subcommand == "send-pack":
        raise _blocked(marker, path, "unparseable", "The guard cannot follow a git alias set with -c, or "
                                                    "send-pack. " + PLAIN)
    try:
        if subcommand == "push":
            check_push(rest, marker, folder, resolvers)
        else:
            first = rest[0] if rest else None
            if not (first is None or first in TAG_LIST_OPTIONS or first.startswith(TAG_LIST_PREFIXES)):
                raise Blocked("tag", "A run never creates, changes or deletes a tag.")
    except Blocked as blocked:
        raise _blocked(marker, path, blocked.rule, blocked.reason)


def check_push(rest, marker, folder, resolvers):
    main = marker["main_branch"]
    positional, index = [], 0
    while index < len(rest):
        word = rest[index]
        if word == "--":
            positional += rest[index + 1:]
            break
        if word.startswith("-"):
            if word in ("--force", "--mirror") or word.startswith(("--force-with-lease", "--force-if-includes")) \
                    or FORCE_FLAG_CLUSTER.fullmatch(word):
                raise Blocked("force-push", "A run never force-pushes ('%s')." % word)
            if word in ("--tags", "--follow-tags"):
                raise Blocked("tag", "A run never pushes tags ('%s')." % word)
            if word in ("--all", "--branches"):
                raise Blocked("push-main", "'%s' also pushes `%s`. Name one branch: git push origin <branch>."
                              % (word, main))
            index += 2 if word in PUSH_VALUE_OPTIONS else 1
            continue
        positional.append(word)
        index += 1
    refspecs = positional[1:]
    if "tag" in refspecs:
        raise Blocked("tag", "A run never pushes tags.")
    for refspec in refspecs or ["HEAD"]:
        if refspec.startswith("+"):
            raise Blocked("force-push", "A run never force-pushes ('%s' forces the update)." % refspec)
        source, _, target = refspec.partition(":")
        target = target or source
        if source.startswith("refs/tags/") or target.startswith("refs/tags/"):
            raise Blocked("tag", "A run never pushes tags ('%s')." % refspec)
        if "$" in target:
            raise Blocked("push-unknown-branch", "The guard cannot tell which branch this push updates ('%s'). "
                                                 "Name the branch in plain text: git push origin <branch>." % refspec)
        if target in ("HEAD", "@"):
            target = resolvers.current_branch(folder) if folder is not None else None
            if target is None:
                raise Blocked("push-unknown-branch", "The guard cannot tell which branch this push updates. "
                                                     "Name it: git push origin <branch>.")
        if target.startswith("refs/heads/"):
            target = target[len("refs/heads/"):]
        if target == main:
            raise Blocked("push-main", "A run never pushes to `%s`. The owner merges into it." % main)
        if ":" not in refspec and folder is not None and resolvers.ref_is_tag(source, folder):
            raise Blocked("tag", "A run never pushes tags ('%s' is a tag)." % source)


def check_marker_mentions(command, simple, cwd, markers):
    """Block a command that may change or delete the marker file. Reading it passes."""
    mentions = command.count(run_marker.MARKER_NAME)
    if not mentions:
        return
    read_mentions = 0
    for words in simple:
        named = [word for word in words if run_marker.MARKER_NAME in word]
        if named and base_name(words[0]) in MARKER_READERS:
            read_mentions += len(named)
    if read_mentions == mentions:
        return
    marker, path = markers.find(cwd)
    if marker is None:
        for word in [word for words in simple for word in words if run_marker.MARKER_NAME in word]:
            folder = os.path.dirname(os.path.join(cwd, os.path.expanduser(word)))
            if os.path.isdir(folder):
                marker, path = markers.find(folder)
                if marker is not None:
                    break
    if marker is not None:
        raise _blocked(marker, path, "marker", "A run never changes or deletes the run marker by hand. The run "
                                               "skill clears its own marker with run_marker.py clear --run-folder.")


def check_marker_script(arguments, folder, marker_for):
    """Let `run_marker.py clear` pass only with the run folder of the marker it would remove."""
    target, run_folder, command, index = folder, None, None, 0
    while index < len(arguments):
        word = arguments[index]
        if word in ("--cwd", "--run-folder") and index + 1 < len(arguments):
            value = os.path.expanduser(arguments[index + 1])
            if word == "--cwd":
                target = None if "$" in value or folder is None else os.path.normpath(os.path.join(folder, value))
            else:
                run_folder = value
            index += 2
            continue
        if command is None and not word.startswith("-"):
            command = word
        index += 1
    if command != "clear":
        return
    marker, path = marker_for(target)
    if marker is None:
        return
    if run_folder is None or "$" in run_folder or \
            os.path.realpath(os.path.join(folder or "", run_folder)) != os.path.realpath(marker["run_folder"]):
        raise _blocked(marker, path, "marker", "Only the run's own orchestrator clears its marker, with "
                                               "--run-folder set to the run folder. The owner clears a stale one.")


def check_gh_api(words, marker, path):
    """Block a gh api call that merges, changes refs, or makes releases or labels."""
    method, index = None, words.index("api") + 1
    while index < len(words):
        word = words[index]
        if word in ("-X", "--method") and index + 1 < len(words):
            method = words[index + 1].upper()
        elif word.startswith("--method="):
            method = word.split("=", 1)[1].upper()
        elif word.startswith("-X") and len(word) > 2:
            method = word[2:].upper()
        # Skip the value of an option, so a value such as "-H -X" is not read as the method.
        index += 2 if word in API_VALUE_OPTIONS else 1
    writes = method not in (None, "GET") or (method is None and any(word in API_WRITE_FIELDS for word in words))
    endpoint, index = "", words.index("api") + 1
    while index < len(words):
        if words[index].startswith("-"):
            index += 2 if words[index] in API_VALUE_OPTIONS else 1
            continue
        endpoint = words[index]
        break
    if endpoint == "graphql":
        if any(API_MUTATIONS.search(word) for word in words):
            raise _blocked(marker, path, "api", "A run never merges, changes refs, or makes releases or labels "
                                                "through gh api graphql.")
        return
    if writes and API_PATHS.search(endpoint.split("?", 1)[0]):
        raise _blocked(marker, path, "api", "A run never merges, changes refs, or makes releases or labels "
                                            "through gh api ('%s %s')." % (method or "POST", endpoint))


def check_gh(arguments, folder, marker_for, resolvers, alone=True):
    repo, positional, index = None, [], 0
    while index < len(arguments):
        word = arguments[index]
        if word.startswith("-"):
            if word in ("-R", "--repo") and index + 1 < len(arguments):
                repo = arguments[index + 1]
            elif word.startswith("--repo="):
                repo = word.split("=", 1)[1]
            index += 2 if word in GH_VALUE_OPTIONS else 1
            continue
        positional.append(word)
        index += 1
    group = positional[0] if positional else None
    action = positional[1] if len(positional) > 1 else None
    known = group is None or group in GH_COMMANDS
    if known and (group, action) != ("pr", "merge") and group not in ("release", "label", "api"):
        return
    marker, path = marker_for(folder)
    if marker is None:
        return
    if not known:
        expansion = resolvers.gh_alias(group, folder) if folder is not None else None
        if expansion is None:
            return
        if expansion.startswith("!"):
            raise _blocked(marker, path, "unparseable", "The gh alias '%s' runs a shell command. The guard cannot "
                                                        "follow that. %s" % (group, PLAIN))
        index = arguments.index(group)
        check_gh(arguments[:index] + shlex.split(expansion) + arguments[index + 1:], folder, marker_for,
                 resolvers, alone)
        return
    if group == "api":
        check_gh_api(arguments, marker, path)
        return
    if group == "release" and action not in (None, "list", "view"):
        raise _blocked(marker, path, "release", "A run never makes or changes a release ('gh release %s')." % action)
    if group == "label" and action in ("create", "clone"):
        raise _blocked(marker, path, "label", "A run never creates a label ('gh label %s')." % action)
    if group == "pr" and action == "merge":
        allowed = marker.get("merge_branch")
        if not allowed:
            raise _blocked(marker, path, "merge", "A run never merges a pull request. The owner merges into `%s`."
                           % marker["main_branch"])
        if not alone:
            raise _blocked(marker, path, "merge-not-alone", "A merge must be the only command in its Bash call, "
                                                            "so its base branch cannot change after the check.")
        pull_request = positional[2] if len(positional) > 2 else None
        base = resolvers.pr_base(pull_request, repo, folder)
        if base is None:
            raise _blocked(marker, path, "merge-base-unknown",
                           "The guard cannot read the base branch of this pull request, so it blocks the merge.")
        if base != allowed:
            raise _blocked(marker, path, "merge",
                           "This run may merge only into `%s`. This pull request targets `%s`." % (allowed, base))


def decide(hook_input, resolvers=None, markers=None):
    """Return (exit code, message) for one hook input."""
    if hook_input.get("tool_name") != "Bash":
        return 0, ""
    cwd = hook_input.get("cwd")
    if not isinstance(cwd, str) or not cwd:
        cwd = os.getcwd()
    markers = markers or Markers()
    try:
        command = (hook_input.get("tool_input") or {}).get("command") or ""
        loose = QUOTES_AND_ESCAPES.sub("", command)
        if not (GIT_OR_GH.search(loose) or "run_marker" in loose or run_marker.MARKER_NAME in loose):
            return 0, ""
        check_command(command, cwd, markers, resolvers or Resolvers())
    except Blocked as blocked:
        return 2, block_message(blocked)
    except MarkerUnreadable as error:
        return 2, ("ba-orchestration run guard: blocked (marker-unreadable). The run marker cannot be read: %s.\n"
                   "Marker: %s.\n%s" % (error, error.path, NO_MARKER_END))
    except Exception as error:  # a fault in the guard must not let a hard stop through
        return guard_fault(error, cwd, markers)
    return 0, ""


def block_message(blocked):
    """The message for a block: the rule and reason, the run, the stale-marker note, and the last line."""
    marker = blocked.marker
    last = CANNOT_JUDGE if blocked.rule in CANNOT_JUDGE_RULES else HARD_STOP
    return "ba-orchestration run guard: blocked (%s). %s\nRun: %s, started %s. Marker: %s.\n%s\n%s" % (
        blocked.rule, blocked.reason, marker["run_folder"], marker.get("started", "(not recorded)"),
        blocked.path, STALE, last)


def guard_fault(error, cwd, markers):
    """A fault inside a run blocks. A fault outside a run only shows a notice."""
    try:
        in_a_run = markers.find(cwd)[0] is not None
    except MarkerUnreadable:
        in_a_run = True
    text = "ba-orchestration run guard: the guard failed on this command: %r." % (error,)
    if not in_a_run:
        return 1, text
    return 2, "%s It blocks the command, because a run is active here.\nMarker: %s.\n%s" % (
        text, run_marker.marker_path(cwd), NO_MARKER_END)


def main():
    try:
        hook_input = json.loads(sys.stdin.read())
        if not isinstance(hook_input, dict):
            raise ValueError("the hook input is not a JSON object")
    except ValueError as error:
        print("ba-orchestration run guard: cannot read the hook input (%s). "
              "The guard did not check this command." % error, file=sys.stderr)
        return 1
    code, message = decide(hook_input)
    if message:
        print(message, file=sys.stderr)
    return code


if __name__ == "__main__":
    sys.exit(main())
