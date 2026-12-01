"""PreToolUse hook: block the hard stops of an orchestrated run.

It reads the hook input (JSON) on stdin. It acts only on a git or gh call
in a repository that has a run marker (see scripts/run_marker.py), and on a
change to the marker or to the project's config file (.ba-orchestration.yml),
by Bash or by the Write, Edit, MultiEdit and NotebookEdit tools. The project's
guard switches come from the marker only: run_marker.py copies them in when a
run starts.
Exit code 0 allows the command. Exit code 2 blocks it and sends the
message on stderr to the agent. Exit code 1 means the guard did not check
the command: the hook input could not be read, or the guard failed outside
a run. The command goes ahead and Claude Code shows a notice. A guard
failure inside a run blocks (exit code 2).
"""

import json
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path

MARKER_SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "run_marker.py"
sys.path.insert(0, str(MARKER_SCRIPT.parent))
import ba_config  # noqa: E402
import run_marker  # noqa: E402

# The guard switch that allows each rule, from the project's config file through the marker.
RULE_SWITCH = {rule: key for key, (rule, _text) in ba_config.GUARD_SWITCHES.items()}

PUNCTUATION = "();<>|&\n"
GH_TIMEOUT = 10  # seconds for one gh call; hooks/hooks.json allows for it
GUARD_BUDGET = 45  # seconds for all git and gh calls of one command; hooks/hooks.json allows 60
GIT_OR_GH = re.compile(r"(?<![\w-])(git|gh)(?![\w-])")
HEREDOC = re.compile(r"(?<!<)<<(?!<)-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")
QUOTES_AND_ESCAPES = re.compile(r"[\"'\\]")
ASSIGNMENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=")
GIT_CONFIG_ENV = re.compile(r"^(GIT_\w*|HOME|XDG_CONFIG_HOME)=")  # any of these can change where a push goes
# These also change the git settings of a push that names its branch (push.followTags, for example).
GIT_SETTINGS_ENV = re.compile(r"^(GIT_CONFIG\w*|GIT_DIR|GIT_COMMON_DIR|HOME|XDG_CONFIG_HOME)=")
SHELLS = {"bash", "sh", "zsh", "dash", "ksh"}
SHELL_TEXT_FLAG = re.compile(r"-[a-z]*c[a-z]*")
WRAPPERS = {"sudo", "env", "command", "exec", "nice", "nohup", "time"}
# The options of each wrapper that take the next word as their value.
WRAPPER_VALUE_OPTIONS = {
    "sudo": {"-u", "-g", "-C", "-D", "-h", "-p", "-r", "-t", "-U", "-T", "--user", "--group", "--chdir",
             "--host", "--prompt", "--role", "--type", "--other-user", "--close-from", "--command-timeout"},
    "env": {"-u", "-C", "-S", "--unset", "--chdir", "--split-string"},
    "nice": {"-n", "--adjustment"},
    "exec": {"-a"},
    "time": {"-f", "-o", "--format", "--output"},
}
FORCE_FLAG_CLUSTER = re.compile(r"-[A-Za-z]*f[A-Za-z]*")
DELETE_FLAG = re.compile(r"-[A-Za-z]*d[A-Za-z]*")
REF_SELECTORS = ("--tags", "--all", "--branches", "--mirror")
GIT_VALUE_OPTIONS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env"}
PUSH_VALUE_OPTIONS = {"-o", "--push-option", "--repo", "--receive-pack", "--exec"}
TAG_LIST_OPTIONS = {"--list", "--contains", "--no-contains", "--points-at", "--merged", "--no-merged", "--verify"}
TAG_CHANGE_OPTIONS = {"--delete", "--annotate", "--sign", "--no-sign", "--local-user", "--force", "--message",
                      "--file", "--edit", "--create-reflog", "--cleanup", "--trailer"}
TAG_CHANGE_LETTERS = "adsfmFeu"
TAG_VALUE_OPTIONS = {"--sort", "--format"}  # --color and --column take a value only after "="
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
RELEASE_READS = {None, "list", "view", "download", "verify", "verify-asset"}
# The gh release options that take the next word as their value.
RELEASE_VALUE_OPTIONS = {"-n", "--notes", "-F", "--notes-file", "-t", "--title", "--target", "--discussion-category",
                         "--notes-start-tag", "-R", "--repo", "--tag", "--pattern", "-D", "--dir", "-A",
                         "--archive", "-O", "--output", "-L", "--limit"}
MARKER_WRITERS = {"rm", "mv", "tee", "truncate", "ln", "unlink", "shred", "dd", "install", "rsync", "touch",
                  "chmod", "chown"}
MARKER_COPIERS = {"cp"}
PUSH_RISKY_OPTIONS = (("--force", "force-push"), ("--force-with-lease", "force-push"),
                      ("--force-if-includes", "force-push"), ("--mirror", "force-push"), ("--tags", "tag"),
                      ("--follow-tags", "tag"), ("--all", "push-main"), ("--branches", "push-main"))
IN_PLACE_EDITORS = {"sed", "perl", "gsed"}
INTERPRETERS = {"python", "python3", "perl", "ruby", "node", "osascript"} | SHELLS
WRAPPED_WRITERS = MARKER_WRITERS | MARKER_COPIERS | IN_PLACE_EDITORS | INTERPRETERS | {"find"}
GH_VALUE_OPTIONS = {"-R", "--repo", "-b", "--body", "-F", "--body-file", "-t", "--subject",
                    "--match-head-commit", "-A", "--author-email"}
PLAIN = "Write each git or gh call as a plain command, in its own Bash call if needed."
STALE = ("If no orchestrator session of this run is open, the marker is stale: tell the owner, who clears it "
         "with: python3 \"%s\" --cwd \"%s\" clear")
HARD_STOP = ("This is a hard stop of the run, not a question. Do not try another way. "
             "Note it in your report and continue.")
CANNOT_JUDGE = ("The guard could not judge this command. Write it once more as one plain command that names "
                "the branch or the pull request. If it is blocked again, note it in your report and continue.")
CANNOT_JUDGE_RULES = {"unparseable", "push-unknown-branch", "merge-base-unknown", "merge-not-alone"}
# The files a run never changes by hand: the marker, and the project's config file (its switches are copied into
# the marker). Names are matched without case, because macOS and Windows file systems ignore case.
PROTECTED = {run_marker.MARKER_NAME: "marker", ba_config.PROJECT_FILE: "config"}
PROTECTED_REASON = {
    "marker": "A run never changes or deletes the run marker by hand. Reading it passes. The run skill clears its "
              "own marker with run_marker.py clear --run-folder.",
    "config": "A run never changes the project's config file (%s). Reading it passes. The owner changes it "
              "before a run starts; a run copies its guard switches when it starts." % ba_config.PROJECT_FILE,
}
FILE_TOOLS = {"Write", "Edit", "MultiEdit", "NotebookEdit"}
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


class OutOfTime(Exception):
    """The guard used its time budget. Inside a run the command is blocked (guard_fault)."""


_deadline = [None]


def _time_left(timeout):
    """Return the timeout for the next git or gh call. Raise OutOfTime when it no longer fits the budget.

    A hook that times out does not block, so the guard stops early and fails closed instead.
    """
    if _deadline[0] is not None and _deadline[0] - time.monotonic() < timeout:
        raise OutOfTime("the git and gh lookups of this command need more than %d seconds" % GUARD_BUDGET)
    return timeout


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
            _time_left(run_marker.GIT_TIMEOUT)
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

    def push_settings(self, folder):
        """Return the git settings that decide where a push with no refspec goes.

        A dict with `push.default` (or None), `remote_push` (True when any remote.<name>.push
        is set), and `merge` (the branch.<name>.merge of each branch, without refs/heads/).
        """
        text = _output(["git", "-C", str(folder), "config", "--get-regexp",
                        r"^(push\.default|push\.followtags|remote\..*\.(push|mirror)|branch\..*\.merge)$"]) or ""
        settings = {"push.default": None, "remote_push": False, "merge": {}, "follow_tags": False}
        for line in text.splitlines():
            key, _, value = line.partition(" ")
            if key == "push.default":
                settings["push.default"] = value.strip().lower()
            elif key == "push.followtags":
                settings["follow_tags"] = value.strip().lower() not in ("false", "no", "off", "0")
            elif key.startswith("remote.") and key.endswith(".push"):
                settings["remote_push"] = True
            elif key.startswith("remote.") and key.endswith(".mirror") \
                    and value.strip().lower() not in ("false", "no", "off", "0"):
                settings["remote_push"] = True  # a mirror remote pushes every branch
            elif key.startswith("branch.") and key.endswith(".merge"):
                value = value.strip()
                settings["merge"][key[len("branch."):-len(".merge")]] = \
                    value[len("refs/heads/"):] if value.startswith("refs/heads/") else value
        return settings

    def gh_alias(self, name, folder):
        """Return what a gh alias expands to, or None when there is no such alias."""
        for line in (_output(["gh", "alias", "list"], cwd=folder, timeout=GH_TIMEOUT) or "").splitlines():
            alias, _, expansion = line.partition(":")
            if alias.strip() == name and expansion.strip():
                return expansion.strip().strip("'\"")
        return None

    def pr_base(self, pull_request, repo, folder):
        command = ["gh", "pr", "view"] + ([pull_request] if pull_request else [])
        command += (["--repo", repo] if repo else []) + ["--json", "baseRefName", "--jq", ".baseRefName"]
        return _output(command, cwd=folder, timeout=GH_TIMEOUT)


def _output(command, cwd=None, timeout=run_marker.GIT_TIMEOUT):
    timeout = _time_left(timeout)
    try:
        result = subprocess.run(command, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    text = result.stdout.strip()
    return text if result.returncode == 0 and text else None


def read_shell(command):
    """Walk the command once and read its quotes as a shell does.

    Return (text, hidden). `text` is the command without here-document bodies, which
    are data. `hidden` lists each command substitution, $( ) or backticks, written
    inside double quotes: the tokenizer keeps those as one word, so the caller
    checks each one as a command of its own. A `<<` inside quotes is text, not a
    here-document. Raise ValueError when a here-document does not close.
    """
    kept, hidden, stack = [], [], []
    capture_depth, buffer = None, []
    lines, index = command.split("\n"), 0
    while index < len(lines):
        line, delimiters, i = lines[index], [], 0
        kept.append(line)
        while i < len(line):
            char, top = line[i], (stack[-1] if stack else None)
            step = 1
            if top == "'":
                if char == "'":
                    stack.pop()
            elif char == "\\":
                step = 2
            elif top == '"' and char == '"':
                stack.pop()
            elif char == "`" and top == "`":
                stack.pop()
            elif char == "`" or line.startswith("$(", i):
                step = 1 if char == "`" else 2
                if capture_depth is None and '"' in stack:
                    capture_depth, buffer = len(stack), []
                    stack.append(line[i:i + step])
                    i += step
                    continue
                stack.append(line[i:i + step])
            elif top == '"':
                pass
            elif char == "#" and starts_a_word(line, i):
                break  # a comment: a `<<` after it is not a here-document
            elif char in "'\"(":
                stack.append(char)
            elif char == ")" and top in ("(", "$("):
                stack.pop()
            elif line.startswith("<<", i) and not line.startswith("<<<", i) and line[i - 1:i] != "<":
                match = HEREDOC.match(line, i)
                if match:
                    delimiters.append((match.group(2), not match.group(1)))
                    step = match.end() - i
            if capture_depth is not None:
                if len(stack) <= capture_depth:
                    hidden.append("".join(buffer))
                    capture_depth = None
                else:
                    buffer.append(line[i:i + step])
            i += step
        if capture_depth is not None:
            buffer.append("\n")
        for delimiter, expands in delimiters:
            index += 1
            body = index
            while index < len(lines) and lines[index].strip() != delimiter:
                index += 1
            if index >= len(lines):
                raise ValueError("the here-document '%s' does not close" % delimiter)
            text = "\n".join(lines[body:index])
            # Escapes are not trusted here: a backslash-newline the shell joins can hide one.
            if expands and ("$(" in text or "`" in text):
                # An unquoted delimiter runs the $( ) and backticks of the body.
                raise ExpandingHereDocument(delimiter)
            if capture_depth is not None:
                # A substitution checked on its own needs its here-document body, or it does not close.
                buffer.append("\n".join(lines[body:index + 1]) + "\n")
        index += 1
    return "\n".join(kept), hidden


def starts_a_word(line, i):
    """True when position i starts a shell word: the line start, or a separator that no backslash escapes."""
    if i == 0:
        return True
    if line[i - 1] not in " \t;&|()":
        return False
    backslashes = len(line[:i - 1]) - len(line[:i - 1].rstrip("\\"))
    return backslashes % 2 == 0


class ExpandingHereDocument(ValueError):
    """A here-document with an unquoted delimiter runs command substitutions in its body."""

    def __init__(self, delimiter):
        super().__init__(delimiter)
        self.delimiter = delimiter


def tokenize(text):
    """Split shell text (from read_shell) into words and operators. Raise ValueError on bad quoting."""
    lexer = shlex.shlex(text, posix=True, punctuation_chars=PUNCTUATION)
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
    ")", so the caller can undo a `cd` made inside a subshell. A pipe is yielded as
    the text "|", so the caller can see a command that reads the output of another.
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
            if token in ("|", "|&"):
                yield "|"
        elif token and token != "$":
            current.append(token)
    if current:
        yield current


def base_name(token):
    return token.rsplit("/", 1)[-1]


def join_folder(folder, target):
    """Return the folder that `cd target` or `git -C target` leads to, or None when it is not known.

    An absolute or ~ target is known even when the current folder is not.
    """
    target = os.path.expanduser(target)
    if "$" in target or (folder is None and not os.path.isabs(target)):
        return None
    return os.path.normpath(os.path.join(folder or "", target))


def command_word(words):
    """Return the index of the word that names the program, after wrappers such as env or sudo."""
    index, wrapper = 0, None
    while index < len(words) and (base_name(words[index]) in WRAPPERS or words[index].startswith("-")
                                  or ASSIGNMENT.match(words[index])):
        word = words[index]
        if base_name(word) in WRAPPERS:
            wrapper = base_name(word)
        # A wrapper option such as `sudo -u alice` or `nice -n 5` takes the next word as its value.
        takes_value = word.startswith("-") and "=" not in word and word in WRAPPER_VALUE_OPTIONS.get(wrapper, ())
        index += 2 if takes_value else 1
    return index


def reads_stdin(words):
    """True when the words run a shell that reads its commands from stdin (no script, no -c)."""
    index = command_word(words)
    if index >= len(words) or base_name(words[index]) not in SHELLS:
        return False
    later = words[index + 1:]
    if any(SHELL_TEXT_FLAG.fullmatch(word) for word in later):
        return False
    return "-s" in later or all(word.startswith("-") for word in later)


def block_in_run(marker_for, folder, rule, reason):
    """Raise Blocked when the folder's repository has a run."""
    marker, path = marker_for(folder)
    if marker is not None:
        raise _blocked(marker, path, rule, reason)


def check_command(command, cwd, markers, resolvers, nested=False):
    """Raise Blocked when the command breaks a hard stop of a run.

    `nested` is set for a command substitution checked on its own: it never runs alone.
    """

    def marker_for(folder):
        return markers.find(folder if folder is not None else cwd)

    command = command.replace("\\\n", "")  # a backslash-newline joins two lines into one
    try:
        text, hidden = read_shell(command)
        tokens = tokenize(text)
    except ExpandingHereDocument as error:
        block_in_run(marker_for, cwd, "unparseable", "The here-document '%s' has an unquoted delimiter, so the "
                                                     "$( ) or backticks in its body run as commands. Quote the "
                                                     "delimiter (<<'%s') or run the command on its own. %s"
                                                     % (error.delimiter, error.delimiter, PLAIN))
        return
    except ValueError:
        block_in_run(marker_for, cwd, "unparseable", "The guard cannot read this command (the quotes or a "
                                                     "here-document do not close). " + PLAIN)
        return
    for substitution in hidden:
        check_command(substitution, cwd, markers, resolvers, nested=True)
    simple = [words for words in segments(tokens) if words not in ("(", ")", "|")]
    # A substitution or a second git call can change state before the checked call runs.
    alone = len(simple) == 1 and not nested and not hidden and "$(" not in command and "`" not in command \
        and sum(base_name(word) in ("git", "gh") for word in simple[0]) <= 1 if simple else False
    check_marker_mentions(command, tokens, simple, cwd, markers)
    folder, held_in_variable, saved, piped, here_document = cwd, False, [], False, False
    # An export earlier in the same call reaches every later command.
    exported = [word for words in simple if words and words[0] in ("export", "declare", "typeset", "local", "readonly")
                for word in words[1:]]
    exported_config = any(GIT_CONFIG_ENV.match(word) for word in exported)
    exported_settings = any(GIT_SETTINGS_ENV.match(word) for word in exported)
    for words in segments(tokens):
        if words == "|":
            piped = True
            continue
        if words == "(":
            saved.append(folder)
            continue
        if words == ")":
            if saved:
                folder = saved.pop()
            continue
        after_pipe, piped = piped, False
        if after_pipe and reads_stdin(words) and (here_document or GIT_OR_GH.search(command)):
            block_in_run(marker_for, folder, "unparseable", "The guard cannot follow commands that are piped "
                                                            "into a shell. " + PLAIN)
        here_document = here_document or any(word.startswith("<<") for word in words)
        config_env_held, settings_env_held = exported_config, exported_settings
        while words and ASSIGNMENT.match(words[0]):
            config_env_held = config_env_held or bool(GIT_CONFIG_ENV.match(words[0]))
            settings_env_held = settings_env_held or bool(GIT_SETTINGS_ENV.match(words[0]))
            held_in_variable = held_in_variable or bool(GIT_OR_GH.search(words[0].split("=", 1)[1]))
            words = words[1:]
        if not words:
            continue
        first = words[0]
        computed = "$" in base_name(first) or (first == "eval" and any("$" in word for word in words[1:]))
        if computed and held_in_variable:
            block_in_run(marker_for, folder, "unparseable", "A variable holds git or gh and the command runs a "
                                                            "variable ('%s'). The guard cannot follow that. %s"
                                                            % (first, PLAIN))
        if first == "eval" and any(GIT_OR_GH.search(word) for word in words[1:]):
            block_in_run(marker_for, folder, "unparseable", "The guard cannot follow git or gh inside eval. "
                                                            + PLAIN)
        for index, word in enumerate(words):
            if base_name(word) not in SHELLS:
                continue
            later = words[index + 1:]
            text = [later[i + 1] for i, flag in enumerate(later[:-1]) if SHELL_TEXT_FLAG.fullmatch(flag)]
            if any(GIT_OR_GH.search(item) for item in text) or any(item.startswith("<<") for item in later):
                block_in_run(marker_for, folder, "unparseable", "The guard cannot follow git or gh in text that "
                                                                "is passed to a shell. " + PLAIN)
        for index, word in enumerate(words):
            if base_name(word) == "run_marker.py":
                check_marker_script(words[index + 1:], folder, marker_for)
            if base_name(word) == "ba_config.py" and "write-project" in words[index + 1:]:
                block_in_run(marker_for, folder, "config", PROTECTED_REASON["config"])
        if first == "cd":
            targets = [word for word in words[1:] if not word.startswith("-")]
            folder = join_folder(folder, targets[0]) if len(targets) == 1 else None
            continue
        starts = [i for i, word in enumerate(words) if base_name(word) in ("git", "gh")]
        for position, start in enumerate(starts):
            end = starts[position + 1] if position + 1 < len(starts) else len(words)
            arguments = words[start + 1:end]
            if base_name(words[start]) == "git":
                config_env = config_env_held or any(GIT_CONFIG_ENV.match(word) for word in words[:start])
                settings_env = settings_env_held or any(GIT_SETTINGS_ENV.match(word) for word in words[:start])
                check_git(arguments, folder, marker_for, resolvers, config_env, alone, settings_env)
            else:
                check_gh(arguments, folder, marker_for, resolvers, alone)


def _blocked(marker, path, rule, reason):
    blocked = Blocked(rule, reason)
    blocked.marker, blocked.path = marker, path
    return blocked


def check_git(arguments, folder, marker_for, resolvers, config_env=False, alone=True, settings_env=False):
    index, alias, push_config = 0, False, settings_env
    alone = alone and not config_env  # a GIT_* or HOME setting can change where a push with no branch goes
    while index < len(arguments) and arguments[index].startswith("-"):
        option = arguments[index]
        value = arguments[index + 1] if option in ("-c", "--config-env") and index + 1 < len(arguments) else \
            option.split("=", 1)[1] if option.startswith("--config-env=") else ""
        push_config = push_config or value.lower().startswith(("push.", "remote.", "branch.", "include")) \
            or option.split("=", 1)[0] in ("--git-dir", "--work-tree", "--namespace", "--bare")
        if option in ("-c", "--config-env") and index + 1 < len(arguments) and \
                arguments[index + 1].lower().startswith("alias."):
            alias = True
        if option.startswith("--config-env=") and option[len("--config-env="):].lower().startswith("alias."):
            alias = True
        if option == "-C" and index + 1 < len(arguments):
            folder = join_folder(folder, arguments[index + 1])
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
    if subcommand == "push" and push_config:
        raise _blocked(marker, path, "push-unknown-branch", "A -c, --config-env, --git-dir, GIT_CONFIG_*, GIT_DIR "
                                                            "or HOME setting changes what this push does. Push "
                                                            "without it: "
                                                            "git push origin <branch>.")
    try:
        if subcommand == "push":
            check_push(rest, marker, folder, resolvers, alone)
        else:
            check_tag(rest, marker)
    except Blocked as blocked:
        raise _blocked(marker, path, blocked.rule, blocked.reason)


def permits(marker, rule):
    """True when the run's guard switch for this rule is on. A rule with no switch is never permitted."""
    return run_marker.allows(marker, RULE_SWITCH.get(rule, ""))


def deny(marker, rule, reason):
    """Raise Blocked for the rule, unless the run's guard switch for that rule is on."""
    if not permits(marker, rule):
        raise Blocked(rule, reason)


def check_tag(rest, marker):
    """Let `git tag` pass only when it lists or verifies tags, or when the run allows tags."""
    if permits(marker, "tag"):
        return
    lists, names, index = False, [], 0
    while index < len(rest):
        word = rest[index]
        option = word.split("=", 1)[0]
        if word == "--":
            names += rest[index + 1:]
            break
        if word.startswith("--"):
            # Git takes a unique start of a long option ('--annot' for '--annotate'), so match starts too.
            if option not in TAG_LIST_OPTIONS | TAG_VALUE_OPTIONS and len(option) > 2 \
                    and any(change.startswith(option) for change in TAG_CHANGE_OPTIONS):
                raise Blocked("tag", "A run never creates, changes or deletes a tag ('%s')." % word)
            lists = lists or (len(option) > 2 and any(item.startswith(option) for item in TAG_LIST_OPTIONS))
            index += 2 if word in TAG_VALUE_OPTIONS else 1
            continue
        if word.startswith("-") and len(word) > 1:
            letters = word[1:]
            if letters[0] == "n" and letters[1:].isdigit():
                lists = True
            elif set(letters) & set(TAG_CHANGE_LETTERS):
                raise Blocked("tag", "A run never creates, changes or deletes a tag ('%s')." % word)
            else:
                lists = lists or bool(set(letters) & set("lnv"))
            index += 1
            continue
        names.append(word)
        index += 1
    if names and not lists:
        raise Blocked("tag", "A run never creates a tag ('git tag %s'). To list tags: git tag -l." % names[0])


def check_push(rest, marker, folder, resolvers, alone=True):
    main = marker["main_branch"]
    positional, index, no_follow_tags, selects, deletes = [], 0, False, False, False
    while index < len(rest):
        word = rest[index]
        if word == "--":
            positional += rest[index + 1:]
            break
        if word.startswith("-"):
            no_follow_tags = no_follow_tags or word == "--no-follow-tags"
            name = word.split("=", 1)[0]
            # These options choose the refs themselves, so git does not add the current branch.
            selects = selects or (len(name) > 2 and any(option.startswith(name) for option in REF_SELECTORS))
            deletes = deletes or bool(DELETE_FLAG.fullmatch(word)) or (len(name) > 3 and "--delete".startswith(name))
            if len(name) > 3 and "--prune".startswith(name):
                # --prune deletes every remote branch with no local copy, the main branch among them.
                deny(marker, "force-push", "'%s' deletes remote branches, maybe `%s`. Deleting a branch of the "
                                           "remote counts as a force-push." % (word, main))
                deny(marker, "push-main", "'%s' can delete `%s`." % (word, main))
            rule = risky_push_option(word)
            if rule == "force-push" or FORCE_FLAG_CLUSTER.fullmatch(word):
                deny(marker, "force-push", "A run never force-pushes ('%s')." % word)
                if rule == "force-push" and "--mirror".startswith(word.split("=", 1)[0]):
                    deny(marker, "push-main", "'%s' also updates `%s` and every other branch." % (word, main))
                    deny(marker, "tag", "'%s' also pushes every tag." % word)
            if rule == "tag":
                deny(marker, "tag", "A run never pushes tags ('%s')." % word)
            if rule == "push-main":
                deny(marker, "push-main", "'%s' also pushes `%s`. Name one branch: git push origin <branch>."
                     % (word, main))
            # Git takes a unique start of a long option, so '--push-o' takes a value as '--push-option' does.
            takes_value = word in PUSH_VALUE_OPTIONS or (
                word.startswith("--") and "=" not in word and len(word) > 2
                and any(option.startswith(word) for option in PUSH_VALUE_OPTIONS if option.startswith("--")))
            index += 2 if takes_value else 1
            continue
        positional.append(word)
        index += 1
    # The shell can expand these into several words ({origin,x:main}, ?, [..], ~) in any word, an option value
    # too, and git refuses them in a ref name. The tokenizer drops quotes, so the raw word decides.
    for word in rest:
        if any(char in word for char in "{}?[]~") or "$" in word:
            raise Blocked("push-unknown-branch", "The guard cannot tell which refs this push updates ('%s'). Name "
                                                 "the remote and the branch in plain text: git push origin <branch>."
                          % word)
    refspecs = positional[1:]
    if "tag" in refspecs:
        deny(marker, "tag", "A run never pushes tags.")
    if not no_follow_tags and folder is None:
        raise Blocked("push-unknown-branch", "The guard cannot tell which repository this push runs in, so it "
                                             "cannot read push.followTags. Run it from the repository folder.")
    if not no_follow_tags and resolvers.push_settings(folder).get("follow_tags"):
        deny(marker, "tag", "push.followTags is set, so this push also pushes tags. Add --no-follow-tags: "
                            "git push --no-follow-tags origin <branch>.")
    if not refspecs and selects:
        return  # --tags, --all, --branches or --mirror: judged above, and they push no current branch
    if not refspecs:
        if not alone:
            # Another command in the same call could change the git settings the guard reads.
            raise Blocked("push-unknown-branch", "A push with no branch must be the only command in its Bash "
                                                 "call, with no variable settings. Name the branch: "
                                                 "git push origin <branch>.")
        check_implicit_push(marker, folder, resolvers)
        return
    for refspec in refspecs:
        if refspec.startswith("+"):
            deny(marker, "force-push", "A run never force-pushes ('%s' forces the update)." % refspec)
            refspec = refspec[1:]
        if refspec == ":":
            deny(marker, "push-main", "':' pushes every matching branch, `%s` among them. Name one branch: "
                                      "git push origin <branch>." % main)
            continue
        if "*" in refspec:
            check_glob_refspec(refspec, marker, main, deletes)
            continue
        source, _, target = refspec.partition(":")
        target = target or source
        if source.startswith("refs/tags/") or target.startswith("refs/tags/"):
            deny(marker, "tag", "A run never pushes tags ('%s')." % refspec)
            if target.startswith("refs/tags/"):
                continue  # a tag target is judged; a branch target from a tag source is checked below
        if "$" in target:
            raise Blocked("push-unknown-branch", "The guard cannot tell which branch this push updates ('%s'). "
                                                 "Name the branch in plain text: git push origin <branch>." % refspec)
        if target in ("HEAD", "@"):
            target = resolvers.current_branch(folder) if folder is not None else None
            if target is None:
                raise Blocked("push-unknown-branch", "The guard cannot tell which branch this push updates. "
                                                     "Name it: git push origin <branch>.")
        for prefix in ("refs/heads/", "heads/", "refs/"):
            if target.startswith(prefix):
                target = target[len(prefix):]
                break
        if target == main:
            deny(marker, "push-main", "A run never pushes to `%s`. The owner merges into it." % main)
            if deletes or (":" in refspec and not source):
                deny(marker, "force-push", "'%s' deletes `%s`. Deleting the main branch counts as a force-push."
                     % (refspec, main))
        if ":" not in refspec and folder is not None and resolvers.ref_is_tag(source, folder):
            deny(marker, "tag", "A run never pushes tags ('%s' is a tag)." % source)


def check_glob_refspec(refspec, marker, main, deletes):
    """A `*` refspec: judge it by the namespaces its source and its target can match."""
    if "$" in refspec:
        raise Blocked("push-unknown-branch", "The guard cannot tell which refs this push updates ('%s'). Name the "
                                             "refs in plain text." % refspec)
    source, _, target = refspec.partition(":")
    destination = target or source
    if deletes or not source:
        deny(marker, "force-push", "'%s' can delete several branches. Deleting a branch of the remote counts as "
                                   "a force-push." % refspec)
    if source.startswith("refs/tags/") and destination.startswith("refs/tags/"):
        deny(marker, "tag", "A run never pushes tags ('%s')." % refspec)
        return
    deny(marker, "push-main", "'%s' can push several branches, `%s` among them. Name one branch: "
                              "git push origin <branch>." % (refspec, main))
    if not (source.startswith("refs/heads/") and destination.startswith("refs/heads/")):
        deny(marker, "tag", "'%s' can also match tags. Name one branch: git push origin <branch>." % refspec)


def risky_push_option(word):
    """Return the rule a push option breaks, or None. Git takes a unique start of a long option, so
    '--al' counts as '--all'. A start that fits several options (git refuses it) counts as the strictest."""
    name = word.split("=", 1)[0]
    if not name.startswith("--") or len(name) < 3:
        return None
    for option, rule in PUSH_RISKY_OPTIONS:
        if option.startswith(name):
            return rule
    return None


def check_implicit_push(marker, folder, resolvers):
    """A push with no refspec: git picks the target from push.default and the remote's push refspecs."""
    main = marker["main_branch"]
    current = resolvers.current_branch(folder) if folder is not None else None
    if current is None:
        raise Blocked("push-unknown-branch", "The guard cannot tell which branch this push updates. "
                                             "Name it: git push origin <branch>.")
    settings = resolvers.push_settings(folder)
    mode = settings.get("push.default") or "simple"
    if settings.get("remote_push"):
        raise Blocked("push-unknown-branch", "A remote.<name>.push setting decides what this push updates. "
                                             "Name the branch: git push origin <branch>.")
    if mode == "matching":
        deny(marker, "push-main", "push.default is 'matching', so this push also updates `%s`. Name one "
                                  "branch: git push origin <branch>." % main)
    targets = {current}
    if mode in ("upstream", "tracking"):
        targets.add(settings.get("merge", {}).get(current) or current)
    if main in targets:
        deny(marker, "push-main", "A run never pushes to `%s`. The owner merges into it." % main)
    for target in targets:
        if resolvers.ref_is_tag(target, folder):
            deny(marker, "tag", "A run never pushes tags ('%s' is a tag)." % target)


def writes_protected(words, name):
    """Return the words that name a protected file in a command that may change or delete it."""
    index = command_word(words)
    if words and base_name(words[0]) in WRAPPERS:
        # After a wrapper, an option table can be wrong: fail closed. A string that a wrapper splits into a
        # command (env -S) and names the marker counts as a write, and every writer word is judged with its
        # own arguments.
        if any(name in word.lower() and any(c in word for c in " \t") for word in words[1:]):
            return [word for word in words[1:] if name in word.lower()]
        for position in range(1, len(words)):
            if base_name(words[position]) in WRAPPED_WRITERS:
                named = _writes_protected_at(words, position, name)
                if named:
                    return named
    return _writes_protected_at(words, index, name)


def _writes_protected_at(words, index, name):
    """Judge the program at words[index] with the words after it."""
    if index >= len(words):
        return []
    program, later = base_name(words[index]), words[index + 1:]
    named = [word for word in later if name in word.lower()]
    if not named:
        return []
    short = [word for word in later if word.startswith("-") and not word.startswith("--")]
    if program in MARKER_WRITERS \
            or (program in MARKER_COPIERS and (name in later[-1].lower() or any(
                word.startswith("--target-directory") or (word in short and "t" in word) for word in later))) \
            or (program in IN_PLACE_EDITORS and (any("i" in word for word in short)
                                                 or any(word.startswith("--in-place") for word in later))) \
            or (program == "find" and any(word in ("-delete", "-exec", "-execdir", "-ok") for word in later)) \
            or (program in INTERPRETERS and later[:2] != ["-m", "json.tool"]):
        return named
    return []


def check_marker_mentions(command, tokens, simple, cwd, markers):
    """Block a command that may change or delete the marker or the project's config file.

    Reading one (cat, grep, jq, python3 -m json.tool) or naming it in text, such as a
    commit message, passes. A write is: a program that writes, moves or deletes
    files and names the file, a redirection onto it, `sed -i` or `perl -i` on it,
    `find -delete` or `-exec`, or a program that runs code (python, a shell) and
    names it, also in a here-document it reads.
    """
    lowered = command.lower()
    for name, rule in PROTECTED.items():
        if name not in lowered:
            continue
        named = [tokens[i + 1] for i, token in enumerate(tokens[:-1])
                 if is_operator(token) and ">" in token and name in tokens[i + 1].lower()]
        for words in simple:
            named += writes_protected(words, name)
        in_a_body = lowered.count(name) > sum(token.lower().count(name) for token in tokens)
        runs_a_body = any(base_name(words[command_word(words)]) in INTERPRETERS
                          and any(w.startswith("<<") for w in words)
                          for words in simple if command_word(words) < len(words))
        if not named and not (in_a_body and runs_a_body):
            continue
        # A `cd` earlier in the command moves where a relative name points, so judge every folder it reaches.
        for base in folders_reached(simple, cwd):
            candidates = [base] + [os.path.dirname(os.path.join(base, os.path.expanduser(word))) for word in named]
            for folder in candidates:
                if os.path.isdir(folder):
                    marker, path = markers.find(folder)
                    if marker is not None:
                        raise _blocked(marker, path, rule, PROTECTED_REASON[rule])


def folders_reached(simple, cwd):
    """Return the hook folder and every folder a `cd` in the command leads to, in order."""
    folders, folder = [cwd], cwd
    for words in simple:
        if words and words[0] in ("builtin", "command") and words[1:2] == ["cd"]:
            words = words[1:]
        if words and words[0] in ("cd", "pushd"):
            targets = [word for word in words[1:] if not word.startswith("-")]
            folder = join_folder(folder, targets[0]) if len(targets) == 1 else None
            if folder is not None and folder not in folders:
                folders.append(folder)
            folder = folder or cwd
    return folders


def check_file_tool(tool_input, cwd, markers):
    """Block a Write, Edit, MultiEdit or NotebookEdit call on a protected file while its repository has a run."""
    if not isinstance(tool_input, dict):
        raise ValueError("the tool input is not an object")
    target = tool_input.get("file_path") or tool_input.get("notebook_path")
    if not isinstance(target, str) or not target:
        raise ValueError("the tool input names no file")
    target = os.path.normpath(os.path.join(cwd, os.path.expanduser(target)))
    # A symbolic link can carry another name than the file it writes, so judge both paths.
    for candidate in dict.fromkeys((target, os.path.realpath(target))):
        rule = PROTECTED.get(os.path.basename(candidate).lower())
        if rule is None:
            continue
        folder = os.path.dirname(candidate)
        while folder and not os.path.isdir(folder) and os.path.dirname(folder) != folder:
            folder = os.path.dirname(folder)
        marker, path = markers.find(folder)
        if marker is not None:
            raise _blocked(marker, path, rule, PROTECTED_REASON[rule])


def check_marker_script(arguments, folder, marker_for):
    """Let `run_marker.py clear` pass only with the run folder of the marker it would remove."""
    target, run_folder, command, index = folder, None, None, 0
    while index < len(arguments):
        word = arguments[index]
        option, equals, value = word.partition("=")
        if option in ("--cwd", "--run-folder") and (equals or index + 1 < len(arguments)):
            value = value if equals else arguments[index + 1]
            if option == "--cwd":
                target = join_folder(folder, value)
            else:
                run_folder = os.path.expanduser(value)
            index += 1 if equals else 2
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


def release_tag_change(action, arguments):
    """Return why a `gh release` write may create, move or delete a tag, or None when it cannot.

    Flags are read as gh reads them: the value of an option is skipped, the last occurrence of a
    flag wins, and a value other than true or false counts as a tag change (fail closed).
    """
    flags, index = {}, arguments.index("release") + 1 if "release" in arguments else 0
    while index < len(arguments):
        word = arguments[index]
        if word == "--":
            break  # every word after a bare -- is a file name, not a flag
        name, equals, value = word.partition("=")
        if word.startswith("-") and not equals and name in RELEASE_VALUE_OPTIONS:
            flags[name] = arguments[index + 1] if index + 1 < len(arguments) else ""
            index += 2
            continue
        if word.startswith("--"):
            # gh reads 1, t and true as true, and 0, f and false as false.
            value = value.lower() if equals else "true"
            flags[name] = {"1": "true", "t": "true", "0": "false", "f": "false"}.get(value, value)
        index += 1
    if action in ("create", "new"):
        if flags.get("--verify-tag") != "true":
            return ("'gh release %s' creates the tag when it does not exist. Add --verify-tag, so the tag must "
                    "exist already." % action)
    elif action == "delete":
        if flags.get("--cleanup-tag", "false") != "false":
            return "'gh release delete --cleanup-tag' also deletes the tag."
    elif action == "edit":
        if any(flag in flags for flag in ("--tag", "--draft", "--target")):
            return "'gh release edit' with --tag, --draft or --target can create or move a tag."
    elif action not in ("upload", "delete-asset"):
        return "'gh release %s' may change a tag." % action
    return None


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
    if group == "release" and action not in RELEASE_READS:
        if not permits(marker, "release"):
            raise _blocked(marker, path, "release", "A run never makes or changes a release ('gh release %s')."
                           % action)
        # A release can also create, move or delete its tag, which needs the tag switch.
        if not permits(marker, "tag"):
            reason = release_tag_change(action, arguments)
            if reason:
                raise _blocked(marker, path, "tag", reason)
    if group == "label" and action in ("create", "clone") and not permits(marker, "label"):
        raise _blocked(marker, path, "label", "A run never creates a label ('gh label %s')." % action)
    if group == "pr" and action == "merge":
        allowed = [branch for branch in (marker.get("merge_branch"),) if branch]
        if permits(marker, "merge"):
            allowed.append(marker["main_branch"])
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
        if base not in allowed:
            raise _blocked(marker, path, "merge", "This run may merge only into %s. This pull request targets `%s`."
                           % (" or ".join("`%s`" % branch for branch in allowed), base))


def decide(hook_input, resolvers=None, markers=None):
    """Return (exit code, message) for one hook input."""
    tool = hook_input.get("tool_name")
    if tool != "Bash" and tool not in FILE_TOOLS:
        return 0, ""
    cwd = hook_input.get("cwd")
    if not isinstance(cwd, str) or not cwd:
        cwd = os.getcwd()
    markers = markers or Markers()
    _deadline[0] = time.monotonic() + GUARD_BUDGET
    try:
        if tool in FILE_TOOLS:
            check_file_tool(hook_input.get("tool_input"), cwd, markers)
            return 0, ""
        command = (hook_input.get("tool_input") or {}).get("command") or ""
        loose = QUOTES_AND_ESCAPES.sub("", command)
        if not (GIT_OR_GH.search(loose) or "run_marker" in loose or "ba_config" in loose
                or any(name in loose.lower() for name in PROTECTED)):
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
    """The message for a block: the rule and reason, the run, the switch note, the stale-marker note, and the
    last line."""
    marker = blocked.marker
    last = CANNOT_JUDGE if blocked.rule in CANNOT_JUDGE_RULES else HARD_STOP
    switch = switch_note(blocked.rule, marker)
    return "ba-orchestration run guard: blocked (%s). %s\nRun: %s, started %s. Marker: %s.\n%s%s\n%s" % (
        blocked.rule, blocked.reason, marker["run_folder"], marker.get("started", "(not recorded)"),
        blocked.path, switch + "\n" if switch else "", stale_note(blocked.path), last)


def switch_note(rule, marker):
    """Say which switch of the project's config file allows the rule, or why no switch applies now."""
    if marker.get("config_error"):
        return ("A config file was not valid when this run started, so every guard blocks: %s. "
                "The owner fixes the file before the next run." % marker["config_error"])
    key = RULE_SWITCH.get(rule)
    if key is None or run_marker.allows(marker, key):
        return ""  # no switch, or the switch is on and something else blocks the command
    where = marker.get("config") or "%s in the main checkout" % ba_config.PROJECT_FILE
    note = ("The owner can allow this in this project with `%s: true` in %s. The owner sets it before a run "
            "starts: a run copies the switches when it starts, so a change applies to the next run. Do not "
            "change the file during a run." % (key, where))
    if rule == "merge":
        note = note.replace("allow this", "allow a merge into `%s`" % marker["main_branch"])
    if rule == "force-push":
        note += " A force-push to the main branch also needs allow_push_main."
    return note


def stale_note(path):
    """Tell the agent how the owner clears a stale marker, with the real script and repository."""
    path = Path(path)
    repository = path.parent.parent if path.parent.name == ".git" else path.parent
    return STALE % (MARKER_SCRIPT, repository)


def guard_fault(error, cwd, markers):
    """A fault inside a run blocks. A fault outside a run only shows a notice."""
    try:
        in_a_run = markers.find(cwd)[0] is not None
    except Exception:  # an unreadable marker, or a folder the guard may not read: fail closed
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
