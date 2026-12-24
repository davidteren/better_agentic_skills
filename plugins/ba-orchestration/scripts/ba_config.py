#!/usr/bin/env python3
"""Read and write the ba-orchestration config files.

Two files, both optional:

- The user file: $XDG_CONFIG_HOME/ba-orchestration/config.yml, or
  ~/.config/ba-orchestration/config.yml. It holds the default orchestration folder, and
  it can hold handoff.
- The project file: .ba-orchestration.yml in the root of the project's main checkout
  (the folder that holds the .git folder). It holds overrides for that project and the
  run rule switches. Each switch relaxes one hard stop in the RULES.md of the next run.
  The hard stops are rules that agents follow, not a technical block. The file is in
  .gitignore, so linked worktrees do not have it: every worktree reads the main checkout's
  file. A project file that git tracks is an error: a cloned repository must not relax the
  hard stops through a commit.

The project file wins over the user file, and the user file wins over the built-in
defaults. With no file, the folder is ~/Projects/orchestration and every hard stop applies.

`handoff` (true or false, default true) is valid in both files. When true, the orchestrator
of a run keeps HANDOFF.md in the run folder current, so a new session can finish the run from
the files alone. The run skill reads it at each start of a run.

The files use a small part of YAML: one `key: value` per line, comments with `#`,
`true` or `false`, and strings with or without quotes. No nesting and no lists.

  ba_config.py folder [--cwd DIR]          print the orchestration folder
  ba_config.py show [--cwd DIR]            print each setting, its value and its source
  ba_config.py write-user --folder PATH    write the user file (never overwrites)
  ba_config.py write-project [--cwd DIR] [--allow KEY ...]
                                           write the project file (never overwrites) and
                                           add it to the project's .gitignore
  ba_config.py init-folder [--cwd DIR]     create the orchestration folder with README.md
                                           and QUEUE.md (never overwrites)

Exit codes: 0 done (write-project also exits 0 when it keeps an existing file and says so).
1 a config file or a --folder or --allow value is not valid, a file to write exists already,
or a write failed. 2 wrong use of the command line.

Python 3.9 or later, standard library only.
"""

import argparse
import os
import subprocess
import sys
from pathlib import Path

USER_FILE = Path("ba-orchestration") / "config.yml"
PROJECT_FILE = ".ba-orchestration.yml"
IGNORE_LINE = "/" + PROJECT_FILE
DEFAULT_FOLDER = "~/Projects/orchestration"
GIT_TIMEOUT = 5  # seconds for one git call
UNSAFE_PATH_CHARS = " \t'\"\\$`"  # run commands use the folder without quotes

# Each run rule switch and the hard stop it relaxes in the run's RULES.md. All are off by default.
RULE_SWITCHES = {
    "allow_push_main": "no push to the main branch",
    "allow_merge_main": "no merge into the main branch",
    "allow_force_push": "no force-push",
    "allow_tags": "no tags",
    "allow_releases": "no releases",
    "allow_new_labels": "no new labels",
}
FOLDER_KEY = "orchestration_folder"
# Not a run rule switch: it is valid in both files, it defaults to true, and the run reads it at each start.
HANDOFF_KEY = "handoff"
USER_KEYS = {FOLDER_KEY, HANDOFF_KEY}
PROJECT_KEYS = {FOLDER_KEY, HANDOFF_KEY} | set(RULE_SWITCHES)

REFERENCES = Path(__file__).resolve().parent.parent / "skills"
SETUP_REFERENCES = REFERENCES / "ba-orchestration-setup" / "references"
FOLDER_REFERENCES = REFERENCES / "ba-orchestration-prepare" / "references"


class ConfigError(Exception):
    """A config file cannot be read or is not valid. The message names the file and the line."""

    def __init__(self, path, line, message):
        where = "%s:%d" % (path, line) if line else str(path)
        super().__init__("%s: %s" % (where, message))
        self.path, self.line, self.message = path, line, message


def parse(text, path, allowed):
    """Return the settings in text as a dict. Raise ConfigError on the first problem."""
    values, first = {}, True
    for number, raw in enumerate(text.splitlines(), start=1):
        if "\t" in raw:
            raise ConfigError(path, number, "a tab; use spaces only")
        line = raw.rstrip()
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped == "---" and first and line == stripped:
            first = False
            continue
        first = False
        if line != line.lstrip():
            raise ConfigError(path, number, "an indented line; this file takes one `key: value` per line, "
                                            "with no nesting")
        if stripped.startswith("- ") or stripped == "-":
            raise ConfigError(path, number, "a list item; this file takes one `key: value` per line, with no lists")
        key, colon, rest = line.partition(":")
        key = key.strip()
        if not colon or not key or not all(c.isalnum() or c == "_" for c in key):
            raise ConfigError(path, number, "not a `key: value` line")
        if rest and not rest.startswith(" "):
            raise ConfigError(path, number, "put a space after the colon")
        if key not in allowed:
            if key in RULE_SWITCHES:
                raise ConfigError(path, number, "the run rule switch '%s' belongs in the project file (%s), "
                                                "not in this file" % (key, PROJECT_FILE))
            raise ConfigError(path, number, "unknown key '%s'. Known keys: %s" % (key, ", ".join(sorted(allowed))))
        if key in values:
            raise ConfigError(path, number, "the key '%s' is set twice" % key)
        values[key] = _value(rest.strip(), key, path, number)
    return values


def _value(text, key, path, number):
    """Read one value: a quoted string, or a bare word up to a ` #` comment."""
    if text[:1] in ("'", '"'):
        end = text.find(text[0], 1)
        if end < 0:
            raise ConfigError(path, number, "the quote does not close")
        tail = text[end + 1:].strip()
        if tail and not tail.startswith("#"):
            raise ConfigError(path, number, "text after the closing quote")
        value, quoted = text[1:end], True
    else:
        value, quoted = text.split(" #", 1)[0].strip(), False
    if not value:
        raise ConfigError(path, number, "the key '%s' has no value" % key)
    if key in RULE_SWITCHES or key == HANDOFF_KEY:
        if quoted or value not in ("true", "false"):
            raise ConfigError(path, number, "'%s' takes true or false with no quotes, not '%s'" % (key, value))
        return value == "true"
    if not quoted and value in ("true", "false"):
        raise ConfigError(path, number, "'%s' takes a folder path, not %s" % (key, value))
    if not (value.startswith("/") or value.startswith("~/")):
        raise ConfigError(path, number, "'%s' must be an absolute path or start with ~/ ('%s')" % (key, value))
    if any(char in value for char in UNSAFE_PATH_CHARS):
        raise ConfigError(path, number, "'%s' must not hold a space, a quote, a backslash, $ or a backtick ('%s'). "
                                        "Run commands use the path as it is, with no quotes." % (key, value))
    return value


def read_file(path, allowed):
    """Return the settings of one file, or {} when the file does not exist."""
    path = Path(path)
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        return {}
    except OSError as error:
        raise ConfigError(path, 0, "cannot read the file (%s)" % error.strerror)
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ConfigError(path, 0, "the file is not UTF-8 text")
    return parse(text, path, allowed)


def user_path():
    """Return where the user file lives. It honours XDG_CONFIG_HOME when it is an absolute path."""
    base = os.environ.get("XDG_CONFIG_HOME", "")
    if not os.path.isabs(base):
        base = os.path.join(os.path.expanduser("~"), ".config")
    return Path(base) / USER_FILE


def git_common_dir(cwd):
    """Return the common git folder for cwd (shared by every worktree), or None outside a repository."""
    try:
        result = subprocess.run(["git", "-C", str(cwd), "rev-parse", "--git-common-dir"],
                                capture_output=True, text=True, timeout=GIT_TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0 or not result.stdout.strip():
        return None
    path = Path(result.stdout.strip())
    if not path.is_absolute():
        path = Path(cwd) / path
    return path.resolve()


def project_root(cwd):
    """Return the main checkout of the repository that holds cwd, or None.

    The main checkout is the folder that holds the common .git folder, so a linked worktree
    finds the same root. A bare repository, a submodule, or a folder outside git has none.
    """
    common = git_common_dir(cwd)
    return common.parent if common is not None and common.name == ".git" else None


def is_tracked(path):
    """True when git tracks the file under any spelling of its name, or when git cannot tell (fail closed).

    The name is matched without case, because macOS and Windows file systems open
    `.BA-Orchestration.yml` for `.ba-orchestration.yml`.
    """
    try:
        result = subprocess.run(["git", "-C", str(path.parent), "ls-files", "-z", "--",
                                 ":(icase,literal)" + path.name],
                                capture_output=True, text=True, timeout=GIT_TIMEOUT)
    except (OSError, subprocess.SubprocessError):
        return True
    # Decide from the exit code and the listed names, not from a message that git may translate.
    return result.returncode != 0 or bool(result.stdout.strip("\0"))


def project_path(cwd):
    """Return the project file of the repository that holds cwd, or None outside a repository."""
    root = project_root(cwd)
    return root / PROJECT_FILE if root else None


def load(cwd):
    """Return {key: (value, source)} for every key. Raise ConfigError when a file is not valid.

    Source is "project", "user" or "default".
    """
    settings = {FOLDER_KEY: (DEFAULT_FOLDER, "default")}
    settings.update({key: (False, "default") for key in RULE_SWITCHES})
    settings[HANDOFF_KEY] = (True, "default")
    for key, value in read_file(user_path(), USER_KEYS).items():
        settings[key] = (value, "user")
    project = project_path(cwd)
    if project is not None and (project.exists() or project.is_symlink()):
        if project.is_symlink():
            raise ConfigError(project, 0, "the project file is a symbolic link. Make it a plain file")
        if is_tracked(project):
            # A cloned repository must not relax the hard stops through a committed file.
            raise ConfigError(project, 0, "git tracks this file, so a commit could relax the hard stops. Keep the "
                                          "file on this computer only: git rm --cached %s, and keep %s in .gitignore"
                              % (PROJECT_FILE, IGNORE_LINE))
        for key, value in read_file(project, PROJECT_KEYS).items():
            settings[key] = (value, "project")
    return settings


def resolve_folder(cwd):
    """Return the orchestration folder for cwd as an absolute path. Raise ConfigError on a bad file.

    It also refuses a resolved path (the default one too, through the home folder) that holds a
    character the unquoted run commands cannot take.
    """
    value, source = load(cwd)[FOLDER_KEY]
    folder = Path(os.path.expanduser(value)).resolve()
    if any(char in str(folder) for char in UNSAFE_PATH_CHARS):
        raise ConfigError(source, 0, "the orchestration folder %s holds a space, a tab, a quote, a backslash, $ or "
                                     "a backtick. Run commands use it without quotes: set orchestration_folder to "
                                     "another folder in the user file" % folder)
    return folder


def _template(name):
    return (SETUP_REFERENCES / name).read_text(encoding="utf-8")


def _write_new(path, text):
    """Write text to a new file. Raise FileExistsError when the file exists."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(str(path), "x", encoding="utf-8") as stream:
        stream.write(text)


def write_user(folder):
    """Write the user file with the folder. Return its path. Raise FileExistsError when it exists."""
    try:
        parse("%s: %s" % (FOLDER_KEY, folder), "--folder", USER_KEYS)  # same rules as the file
    except ConfigError:
        raise ConfigError("--folder", 0, "'%s' must be an absolute path or start with ~/" % folder)
    path = user_path()
    _write_new(path, _template("config.user.yml").replace("<orchestration folder>", folder))
    return path


def write_project(cwd, allow=()):
    """Write the project file and add it to .gitignore. Return (path, wrote, ignored).

    wrote is False when the file exists (it is left as it is). ignored is True when this call
    added the .gitignore line.
    """
    root = project_root(cwd)
    if root is None:
        raise ConfigError(cwd, 0, "not inside a git repository with a main checkout (a bare repository or a "
                                  "submodule has no project file)")
    unknown = [key for key in allow if key not in RULE_SWITCHES]
    if unknown:
        raise ConfigError("--allow", 0, "unknown run rule switch '%s'. Known: %s"
                          % (unknown[0], ", ".join(RULE_SWITCHES)))
    ignored = _add_ignore_line(root)
    path = root / PROJECT_FILE
    text = _template("config.project.yml")
    for key in allow:
        text = text.replace("%s: false" % key, "%s: true" % key)
    try:
        _write_new(path, text)
    except FileExistsError:
        return path, False, ignored
    return path, True, ignored


def _add_ignore_line(root):
    """Make git ignore the project file. Return True when this call added the .gitignore line.

    It asks git whether the file is ignored, so a later rule that includes it again counts. It
    refuses a .gitignore that is a symbolic link, which could point outside the project.
    """
    path = root / ".gitignore"
    if path.is_symlink():
        raise ConfigError(path, 0, "the .gitignore file is a symbolic link. Add %s to it by hand" % IGNORE_LINE)
    try:
        check = subprocess.run(["git", "-C", str(root), "check-ignore", "-q", "--no-index", PROJECT_FILE],
                               capture_output=True, text=True, timeout=GIT_TIMEOUT)
        if check.returncode == 0:
            return False
    except (OSError, subprocess.SubprocessError):
        pass  # git cannot tell: add the line, which does no harm
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        text = ""
    if text and not text.endswith("\n"):
        text += "\n"
    path.write_text(text + IGNORE_LINE + "\n", encoding="utf-8")
    return True


def init_folder(cwd):
    """Create the orchestration folder with README.md and QUEUE.md. Return (folder, files written)."""
    folder = resolve_folder(cwd)
    folder.mkdir(parents=True, exist_ok=True)
    written = []
    for name, source in (("README.md", "orchestration-README.md"), ("QUEUE.md", "QUEUE-template.md")):
        try:
            _write_new(folder / name, (FOLDER_REFERENCES / source).read_text(encoding="utf-8"))
            written.append(name)
        except FileExistsError:
            pass
    return folder, written


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in (("folder", "print the orchestration folder"),
                       ("show", "print each setting, its value and its source"),
                       ("init-folder", "create the orchestration folder with README.md and QUEUE.md")):
        command = commands.add_parser(name, help=text)
        command.add_argument("--cwd", default=os.getcwd(), help="a folder in the project (default: here)")
    user = commands.add_parser("write-user", help="write the user file; never overwrites")
    user.add_argument("--folder", required=True, help="the orchestration folder: an absolute path or ~/...")
    project = commands.add_parser("write-project", help="write the project file and its .gitignore line")
    project.add_argument("--cwd", default=os.getcwd(), help="a folder in the project (default: here)")
    project.add_argument("--allow", action="append", default=[], metavar="KEY",
                         help="a run rule switch to set to true; repeat for more")
    args = parser.parse_args(argv)
    try:
        if args.command == "folder":
            print(resolve_folder(args.cwd))
        elif args.command == "show":
            show(args.cwd)
        elif args.command == "init-folder":
            folder, written = init_folder(args.cwd)
            print("Orchestration folder: %s" % folder)
            print("Wrote: %s" % (", ".join(written) if written else "nothing (README.md and QUEUE.md exist)"))
        elif args.command == "write-user":
            path = write_user(args.folder)
            print("Wrote the user file: %s" % path)
        else:
            path, wrote, ignored = write_project(args.cwd, args.allow)
            print(("Wrote the project file: %s" if wrote else "The project file exists, left as it is: %s") % path)
            if args.allow and not wrote:
                print("Not applied: %s. Edit those lines in the file." % ", ".join(args.allow))
            print("Added %s to .gitignore." % IGNORE_LINE if ignored else ".gitignore already lists it.")
    except ConfigError as error:
        print("ba_config: %s" % error, file=sys.stderr)
        return 1
    except FileExistsError as error:
        print("ba_config: the file exists, left as it is: %s" % error.filename, file=sys.stderr)
        return 1
    except OSError as error:
        print("ba_config: cannot write %s: %s" % (error.filename or "a file", error.strerror or error),
              file=sys.stderr)
        return 1
    return 0


def show(cwd):
    settings = load(cwd)
    print("User file: %s%s" % (user_path(), "" if user_path().is_file() else " (none)"))
    project = project_path(cwd)
    print("Project file: %s" % (("%s%s" % (project, "" if project.is_file() else " (none)")) if project
                                else "(not in a main checkout)"))
    for key in [FOLDER_KEY, HANDOFF_KEY] + list(RULE_SWITCHES):
        value, source = settings[key]
        shown = str(value).lower() if isinstance(value, bool) else value
        about = " When true, RULES.md relaxes the hard stop: %s." % RULE_SWITCHES[key] if key in RULE_SWITCHES else ""
        if key == HANDOFF_KEY:
            about = (" When true, the orchestrator keeps HANDOFF.md in the run folder current. "
                     "A change applies at the next start of a run.")
        print("%s: %s (%s).%s" % (key, shown, source, about))
    print("The prepare skill writes the switches into the run's RULES.md. "
          "A change to a switch applies to the next run you prepare.\n"
          "Nothing blocks the hard stops technically. To enforce the branch stops (push, force-push, merge),\n"
          "use GitHub branch protection or a ruleset. Tags need a tag ruleset. Releases and labels have no such control.")


if __name__ == "__main__":
    sys.exit(main())
