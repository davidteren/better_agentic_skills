#!/usr/bin/env python3
"""Read and write the ba-orchestration config files.

Two files, both optional:

- The user file: $XDG_CONFIG_HOME/ba-orchestration/config.yml, or
  ~/.config/ba-orchestration/config.yml. It holds the default orchestration folder, and
  it can hold handoff, owner_name and the model keys.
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

`owner_name` (default "the owner") is valid in both files. It is the name of the person who owns the
runs. The prepare skill writes it into the text of a run when it prepares the run. The words that
scripts read never hold it.

`model_planner`, `model_builder`, `model_verifier`, `model_orchestrator` and `model_gate` are valid in
both files. Each names the model of one role: fable, opus, sonnet or haiku. The first four have no
default: a key that is not set keeps the choice of the prepare skill. `model_gate` is the model of the
judging reviews before a pull request, and of a run that starts in a terminal. Its default is opus.
The prepare skill reads them when a run is prepared.

`plan_dir` names a folder inside the repository, for a copy of each group's plan. It is valid in
the project file only and has no default. The prepare skill reads it when a run is prepared.

These keys are valid in the project file only. `review_lenses` names the review skills that
the gate of a run must run (default: ce-code-review, fit-review, cubic-loop). `stage_plan`,
`stage_build`, `stage_verify` and `stage_open_pr` each name one skill for the main work of
that stage (default: the built-in steps). The skill of stage_build cannot be a review lens.
The prepare skill freezes these values into run-config.yml in the run folder (write-run). The
scripts of the run read that file, so a later change of the project file does not change a run.
Only an older run without the stage skills section in RULES.md can use the defaults when the
file is missing. A run-config.yml with no review_lenses line is not valid.

`routine_lenses` and `routine_verify` are valid in the project file only, and write-run freezes them too.
`routine_lenses` names the lenses of a routine group (RULES.md of a run says which group is routine). Each
one must be in review_lenses. The default is ce-code-review, and the whole list when the project has a
review_lenses line of its own. `routine_verify` (true or false, default false) says if a routine group
gets a verifier. A run-config.yml with no routine_lenses line runs every lens for each group.

The files use a small part of YAML: one `key: value` per line, comments with `#`,
`true` or `false`, and strings with or without quotes. No nesting and no lists.
`review_lenses` and `routine_lenses` take names with commas on one line.

  ba_config.py folder [--cwd DIR]          print the orchestration folder
  ba_config.py show [--cwd DIR]            print each setting, its value and its source
  ba_config.py write-user --folder PATH    write the user file (never overwrites)
  ba_config.py write-project [--cwd DIR] [--allow KEY ...]
                                           write the project file (never overwrites) and
                                           add it to the project's .gitignore
  ba_config.py init-folder [--cwd DIR]     create the orchestration folder with README.md
                                           and QUEUE.md (never overwrites)
  ba_config.py write-run [--cwd DIR] --run DIR
                                           write run-config.yml in the run folder from the
                                           project's settings (never overwrites; it names the
                                           project settings that a kept file does not hold)
  ba_config.py run-settings (--run DIR | --cwd DIR)
                                           print the review lenses and the stage skills of a
                                           run, or of a project outside a run

Exit codes: 0 done (write-project and write-run also exit 0 when they keep an existing file and
say so). 1 a config file or a --folder or --allow value is not valid, --run is not a run folder,
a file to write exists already, or a write failed. 2 wrong use of the command line.

Python 3.9 or later, standard library only.
"""

import argparse
import os
import re
import subprocess
import sys
import unicodedata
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
# Not a run rule switch: it is valid in both files, and the prepare skill reads it when it prepares a run.
OWNER_KEY = "owner_name"
DEFAULT_OWNER = "the owner"
OWNER_MAX = 40
OWNER_EXTRA = " .'\u2019-"  # what a name can hold besides letters, digits and combining marks
# A model for each role. Valid in both files. A key that is not set keeps the choice of the
# prepare skill, except model_gate, which has a default. The values are the aliases an Agent call takes.
GATE_KEY = "model_gate"
MODEL_KEYS = ("model_planner", "model_builder", "model_verifier", "model_orchestrator", GATE_KEY)
DEFAULT_GATE_MODEL = "opus"  # not the strongest model: each judging review starts many agents on it
MODEL_ALIASES = ("fable", "opus", "sonnet", "haiku")
# Valid in the project file only, with no default. The prepare skill reads it when it writes a run.
PLAN_DIR_KEY = "plan_dir"
LENSES_KEY = "review_lenses"
STAGE_KEYS = ("stage_plan", "stage_build", "stage_verify", "stage_open_pr")
ROUTINE_LENSES_KEY = "routine_lenses"
ROUTINE_VERIFY_KEY = "routine_verify"
LIST_KEYS = (LENSES_KEY, ROUTINE_LENSES_KEY)
# write-run freezes these into the run folder
RUN_KEYS = set(LIST_KEYS) | {ROUTINE_VERIFY_KEY} | set(STAGE_KEYS)
USER_KEYS = {FOLDER_KEY, HANDOFF_KEY, OWNER_KEY} | set(MODEL_KEYS)
PROJECT_KEYS = ({FOLDER_KEY, HANDOFF_KEY, OWNER_KEY, PLAN_DIR_KEY} | RUN_KEYS | set(RULE_SWITCHES)
                | set(MODEL_KEYS))

# The one list of the default lens names. Every other script reads it from here.
DEFAULT_REVIEW_LENSES = ("ce-code-review", "fit-review", "cubic-loop")
DEFAULT_ROUTINE_LENSES = ("ce-code-review",)  # one judging review for a small or medium pull request
BUILDER_LENS = "cubic-loop"  # it edits and commits, so only the builder runs it
FIT_LENS = "fit-review"
PLANNER_FIT_TOOLS = ("fit-plan-assist", "fit-validate-plan")
RUN_CONFIG_FILE = "run-config.yml"
BUILT_IN = "built-in"  # how the commands print a stage with no skill
# What the show command says about a stage that has a skill.
STAGE_USE = {
    "stage_plan": " The planner calls this skill for its main work.",
    "stage_build": " The builder calls this skill for its main work.",
    "stage_verify": " The verifier calls this skill for its main work.",
    "stage_open_pr": " The orchestrator calls this skill to open the pull request.",
}
SKILL_NAME = re.compile(r"[a-z0-9][a-z0-9_-]*")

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
    build_line = 0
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
            if key in RUN_KEYS or key == PLAN_DIR_KEY:
                raise ConfigError(path, number, "the key '%s' belongs in the project file (%s), not in this file"
                                  % (key, PROJECT_FILE))
            raise ConfigError(path, number, "unknown key '%s'. Known keys: %s" % (key, ", ".join(sorted(allowed))))
        if key in values:
            raise ConfigError(path, number, "the key '%s' is set twice" % key)
        values[key] = _value(rest.strip(), key, path, number)
        if key == "stage_build":
            build_line = number
    # The builder records both jobs in tools_used. A build would count as a review.
    lenses = values.get(LENSES_KEY, DEFAULT_REVIEW_LENSES if allowed == PROJECT_KEYS else ())
    if build_line and values["stage_build"] in lenses:
        raise ConfigError(path, build_line, "'stage_build' names '%s', one of the review lenses. Choose another "
                                            "build skill or take the stage_build line out."
                          % values["stage_build"])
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
    if key in RUN_KEYS and key != ROUTINE_VERIFY_KEY:
        return _skills(value, key, path, number)
    if key == OWNER_KEY:
        return _owner_name(value.strip(), quoted, path, number)
    if not value:
        raise ConfigError(path, number, "the key '%s' has no value" % key)
    if key in MODEL_KEYS:
        if value not in MODEL_ALIASES:
            raise ConfigError(path, number, "'%s' takes one of %s (lower case), not '%s'"
                              % (key, ", ".join(MODEL_ALIASES), value))
        return value
    if key == PLAN_DIR_KEY:
        return _plan_dir(value, quoted, path, number)
    if key in RULE_SWITCHES or key in (HANDOFF_KEY, ROUTINE_VERIFY_KEY):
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


def _owner_name(value, quoted, path, number):
    """Read the value of owner_name: a short name that is safe in a Markdown table and in text for agents."""
    if not quoted and value in ("true", "false"):
        raise ConfigError(path, number, "'owner_name' takes a name, not %s" % value)
    problem = _owner_name_error(value)
    if problem:
        raise ConfigError(path, number, problem)
    return value


def _owner_name_error(value):
    """Return what is wrong with a name, or None when it is good."""
    if not 1 <= len(value) <= OWNER_MAX:
        return "'owner_name' must have 1 to %d characters." % OWNER_MAX
    for char in value:
        if not (char.isalnum() or char in OWNER_EXTRA or unicodedata.category(char).startswith("M")):
            # A no-break space or a control character looks like nothing or like a space, so name its code point.
            shown = "'%s'" % char if char.isprintable() else "the character U+%04X" % ord(char)
            return ("'owner_name' cannot hold %s. Use 1 to %d characters: letters, digits, spaces, dots, "
                    "apostrophes and hyphens. Start with a letter or a digit." % (shown, OWNER_MAX))
    if not value[0].isalnum():
        return "'owner_name' must start with a letter or a digit, not '%s'." % value[0]
    return None


def _plan_dir(value, quoted, path, number):
    """Read the value of plan_dir: a folder inside the repository, with no "/" at the end."""
    if not quoted and value in ("true", "false"):
        raise ConfigError(path, number, "'plan_dir' takes a folder path, not %s" % value)
    if any(char in value for char in UNSAFE_PATH_CHARS):
        raise ConfigError(path, number, "'plan_dir' must not hold a space, a quote, a backslash, $ or a backtick "
                                        "('%s')." % value)
    folder = value[:-1] if value.endswith("/") else value
    parts = folder.split("/")
    if any(char in value for char in "#;&|<>(){}!"):
        raise ConfigError(path, number, "'plan_dir' must not hold a shell sign: # ; & | < > ( ) { } or ! "
                                        "('%s')." % value)
    # ":" at the start and "*", "?" and "[" are pathspec signs for the "git add" of the builder.
    if (value[0] in "/~-:" or any(char in value for char in "*?[")
            or any(part.lower() in ("", ".", "..", ".git") for part in parts)):
        raise ConfigError(path, number, "'plan_dir' must be a folder inside the repository, relative to its root, "
                                        "for example docs/plans ('%s')" % value)
    if folder.lower() == "none":
        raise ConfigError(path, number, "'plan_dir' cannot be the folder 'none': the run files use that word for no "
                                        "plan folder")
    return folder


def _skills(value, key, path, number):
    """Read the value of a run key: a tuple of names for a list of lenses, one name for a stage key."""
    example = "for example: %s: ce-code-review, gr-verify" % key
    if not value and key in LIST_KEYS:
        raise ConfigError(path, number, "'%s' has no value. Write the names on one line with commas, %s"
                          % (key, example))
    if not value:
        raise ConfigError(path, number, "the key '%s' has no value" % key)
    if value in ("true", "false"):
        raise ConfigError(path, number, "'%s' takes skill names, not true or false. To keep the built-in, remove "
                                        "the line." % key)
    if key in STAGE_KEYS:
        if value == BUILT_IN:
            raise ConfigError(path, number, "'built-in' is the word for no stage skill. Take the line out to use the "
                                            "built-in steps")
        return _skill_name(value, path, number)
    if value.startswith("["):
        raise ConfigError(path, number, "'%s' takes names with commas and no brackets, %s" % (key, example))
    if any(len(part.split()) > 1 for part in value.split(",")):
        raise ConfigError(path, number, "'%s' takes names with commas between them, %s" % (key, example))
    names = []
    for name in (part.strip() for part in value.split(",")):
        if not name:
            raise ConfigError(path, number, "'%s' has an empty name. Take the extra comma out" % key)
        if _skill_name(name, path, number) in names:
            raise ConfigError(path, number, "'%s' names '%s' twice" % (key, name))
        names.append(name)
    return tuple(names)


def _skill_name(name, path, number):
    if not SKILL_NAME.fullmatch(name):
        raise ConfigError(path, number, "'%s' is not a skill name. Write the bare name in lower case, with no '/' and "
                                        "no 'plugin:' before it" % name)
    return name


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
    settings[OWNER_KEY] = (DEFAULT_OWNER, "default")
    settings.update({key: (None, "default") for key in MODEL_KEYS})
    settings[GATE_KEY] = (DEFAULT_GATE_MODEL, "default")
    settings[PLAN_DIR_KEY] = ("", "default")
    settings[LENSES_KEY] = (DEFAULT_REVIEW_LENSES, "default")
    settings.update({key: (None, "default") for key in STAGE_KEYS})
    settings[ROUTINE_LENSES_KEY] = (None, "default")  # routine_of_project works out the default
    settings[ROUTINE_VERIFY_KEY] = (False, "default")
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


def gate_order(lenses):
    """Return the lenses in the order that the gate runs them: the builder's lens is the last one."""
    return tuple(name for name in lenses if name != BUILDER_LENS) \
        + tuple(name for name in lenses if name == BUILDER_LENS)


def judging_lenses(lenses):
    """Return the lenses that the orchestrator runs, in gate order. They report and change no file."""
    return tuple(name for name in gate_order(lenses) if name != BUILDER_LENS)


def required_tools(lenses):
    """Return the lenses, and the Expectation Fit calls of a planner when fit-review is a lens."""
    return tuple(lenses) + (PLANNER_FIT_TOOLS if FIT_LENS in lenses else ())


def routine_lenses(names, lenses, path):
    """Return the lenses of a routine group, in the order of lenses. Raise ConfigError for a name that is not in
    lenses, and for a list with no judging lens when lenses has one: the orchestrator checks the mark of a routine
    group at its judging call, and the builder waits for that call."""
    for name in names:
        if name not in lenses:
            raise ConfigError(path, 0, "'%s' names '%s', and that is not one of the review lenses (%s)"
                              % (ROUTINE_LENSES_KEY, name, ", ".join(lenses)))
    if judging_lenses(lenses) and not judging_lenses(names):
        raise ConfigError(path, 0, "'%s' needs a judging lens: add one of %s"
                          % (ROUTINE_LENSES_KEY, ", ".join(judging_lenses(lenses))))
    return tuple(name for name in lenses if name in names)


def routine_of_project(loaded, cwd):
    """Return the lenses of a routine group from the result of load. A review_lenses line of the project's own
    holds for every group, so with one the default is that whole list."""
    names, lenses = loaded[ROUTINE_LENSES_KEY][0], loaded[LENSES_KEY][0]
    if names is None:
        names = DEFAULT_ROUTINE_LENSES if loaded[LENSES_KEY][1] == "default" else lenses
    return routine_lenses(names, lenses, project_path(cwd) or PROJECT_FILE)


def settings_of_project(cwd):
    """Return {key: value} from the config files: a tuple for each list of lenses, a name or None for each stage
    key, and True or False for routine_verify."""
    loaded = load(cwd)
    settings = {key: loaded[key][0] for key in RUN_KEYS}
    settings[ROUTINE_LENSES_KEY] = routine_of_project(loaded, cwd)
    return settings


def run_config_path(run):
    """Return <run>/run-config.yml. Raise ConfigError when run is not a run folder."""
    run = Path(run).expanduser()
    if not (run / "WORKLIST.md").is_file():
        raise ConfigError("--run", 0, "not a run folder: %s (no WORKLIST.md)" % run)
    return run / RUN_CONFIG_FILE


RESTORE = ("Restore the run-config.yml from when this run was prepared. With no copy, rename what is left of the file, run "
           "ba_config.py write-run --cwd <project folder> --run <run folder>, and compare every setting in it with the "
           "renamed file and with what this run was prepared with, because the project file can be newer.")


def _check_missing_run_config(path):
    """Only runs prepared before 0.9.0 had no run-config.yml and no section for stage skills."""
    rules = path.with_name("RULES.md")
    if not os.path.lexists(rules):
        return
    try:
        text = rules.read_text(encoding="utf-8-sig") if rules.is_file() else None
    except (OSError, UnicodeDecodeError):
        text = None
    if text is None:
        raise ConfigError(path, 0, "the file is missing and RULES.md cannot be read. Check both files.")
    heading = r" {0,3}##[ \t]+Stage skills and review lenses(?:[ \t]+#+)?"
    if any(re.fullmatch(heading, line.rstrip()) for line in text.splitlines()):
        raise ConfigError(path, 0, "the file is missing. " + RESTORE)


def settings_of_run(run):
    """Return the settings of one run, in the form of settings_of_project.

    They come from run-config.yml in the run folder. An older run folder has no such file: it gives the
    defaults. A file with no review_lenses line is an error, because write_run always writes that line. A file
    that was cut short must not turn a run to the defaults.
    """
    path = run_config_path(run)
    values = read_file(path, RUN_KEYS)
    if LENSES_KEY not in values:
        if os.path.lexists(path):
            raise ConfigError(path, 0, "the file has no review_lenses line. " + RESTORE)
        _check_missing_run_config(path)
    settings = dict.fromkeys(STAGE_KEYS)
    settings[LENSES_KEY] = DEFAULT_REVIEW_LENSES
    settings[ROUTINE_VERIFY_KEY] = False
    settings.update(values)
    # An older run has no such line, and its rules know no routine group: every lens holds for each group.
    settings[ROUTINE_LENSES_KEY] = routine_lenses(values.get(ROUTINE_LENSES_KEY, settings[LENSES_KEY]),
                                                  settings[LENSES_KEY], path)
    return settings


def write_run(cwd, run):
    """Write run-config.yml of a run from the project's settings. Return (path, wrote).

    wrote is False when the file exists (it is left as it is).
    """
    path = run_config_path(run)
    settings = settings_of_project(cwd)
    lines = ["# The review lenses and the stage skills of this run. "
             'Written by "ba_config.py write-run" when the run was',
             "# prepared, from the project file .ba-orchestration.yml. The scripts of the run read this file.",
             "# To change a value for this run, edit this file before the run starts. Keep the review_lenses line.",
             "%s: %s" % (LENSES_KEY, ", ".join(settings[LENSES_KEY]))]
    lines += ["%s: %s" % (ROUTINE_LENSES_KEY, ", ".join(settings[ROUTINE_LENSES_KEY])),
              "%s: %s" % (ROUTINE_VERIFY_KEY, _shown(settings[ROUTINE_VERIFY_KEY]))]
    lines += ["%s: %s" % (key, settings[key]) for key in STAGE_KEYS if settings[key]]
    try:
        _write_new(path, "\n".join(lines) + "\n")
    except FileExistsError:
        return path, False
    return path, True


def _shown(value):
    """Return a setting as the config files write it."""
    if isinstance(value, bool):
        return str(value).lower()
    return ", ".join(value) if isinstance(value, tuple) else value or BUILT_IN


def not_applied(cwd, run):
    """Say which project settings a kept run-config.yml does not hold, or return None when both agree."""
    kept, wanted = settings_of_run(run), settings_of_project(cwd)
    keys = [LENSES_KEY] + list(STAGE_KEYS) + [ROUTINE_VERIFY_KEY]
    # With all lenses for a routine group on both sides, a change of review_lenses says it already.
    if any(one[ROUTINE_LENSES_KEY] != one[LENSES_KEY] for one in (kept, wanted)):
        keys.insert(1, ROUTINE_LENSES_KEY)
    changed = ["%s: %s" % (key, _shown(wanted[key])) for key in keys if kept[key] != wanted[key]]
    if not changed:
        return None
    return ("Not applied: the project file now gives %s. This run keeps %s. To use the new values, edit that file, "
            "or remove it and run write-run again." % (" and ".join(changed), run_config_path(run)))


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
    freeze = commands.add_parser("write-run", help="write run-config.yml in a run folder; never overwrites")
    freeze.add_argument("--cwd", default=os.getcwd(), help="a folder in the project (default: here)")
    freeze.add_argument("--run", required=True, help="the run folder (it holds WORKLIST.md)")
    lenses = commands.add_parser("run-settings", help="print the review lenses and the stage skills")
    place = lenses.add_mutually_exclusive_group(required=True)
    place.add_argument("--run", help="a run folder: read its run-config.yml")
    place.add_argument("--cwd", help="a folder in the project: read the project file")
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
        elif args.command == "write-run":
            path, wrote = write_run(args.cwd, args.run)
            note = None if wrote else not_applied(args.cwd, args.run)
            print("written: %s" % path if wrote else "kept: %s exists" % path)
            if note:
                print(note)
        elif args.command == "run-settings":
            run_settings(args.run, args.cwd)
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


def run_settings(run, cwd):
    """Print the lenses in gate order, how a plan is checked, and the skill of each stage."""
    if run is not None:
        settings, path = settings_of_run(run), run_config_path(run)
        source = str(path) if path.exists() else "default (no %s in %s)" % (RUN_CONFIG_FILE, path.parent)
    else:
        loaded = load(cwd)
        settings = settings_of_project(cwd)
        source = str(project_path(cwd)) if any(loaded[key][1] == "project" for key in RUN_KEYS) else "default"
    print("source: %s" % source)
    for name in gate_order(settings[LENSES_KEY]):
        print("lens: %s (%s)" % (name, "builder" if name == BUILDER_LENS else "judging"))
    print("plan check: %s" % (" and ".join(PLANNER_FIT_TOOLS) if FIT_LENS in settings[LENSES_KEY]
                              else "second opinion (%s is not a lens)" % FIT_LENS))
    for key in STAGE_KEYS:
        print("%s: %s" % (key, settings[key] or BUILT_IN))
    for name in gate_order(settings[ROUTINE_LENSES_KEY]):
        print("routine lens: %s" % name)
    print("routine verify: %s" % _shown(settings[ROUTINE_VERIFY_KEY]))


def _about_lenses(lenses):
    """Return the sentences of the show command that are true for these lenses."""
    about = " The prepare skill writes it into %s of the next run you prepare." % RUN_CONFIG_FILE
    if BUILDER_LENS in lenses:
        about += " %s is the builder's lens." % BUILDER_LENS
    if judging_lenses(lenses):
        about += " Each %s is a judging lens: the orchestrator runs it, and it only reports." \
                 % ("other lens" if BUILDER_LENS in lenses else "lens")
    if FIT_LENS not in lenses:
        about += " %s is not in the list, so a planner makes no Expectation Fit call." % FIT_LENS
    return about


def show(cwd):
    settings = load(cwd)
    print("User file: %s%s" % (user_path(), "" if user_path().is_file() else " (none)"))
    project = project_path(cwd)
    print("Project file: %s" % (("%s%s" % (project, "" if project.is_file() else " (none)")) if project
                                else "(not in a main checkout)"))
    for key in ([FOLDER_KEY, HANDOFF_KEY, OWNER_KEY, PLAN_DIR_KEY] + list(LIST_KEYS) + [ROUTINE_VERIFY_KEY]
                + list(STAGE_KEYS) + list(MODEL_KEYS) + list(RULE_SWITCHES)):
        value, source = settings[key]
        shown = str(value).lower() if isinstance(value, bool) else value
        about = " When true, RULES.md relaxes the hard stop: %s." % RULE_SWITCHES[key] if key in RULE_SWITCHES else ""
        if key == HANDOFF_KEY:
            about = (" When true, the orchestrator keeps HANDOFF.md in the run folder current. "
                     "A change applies at the next start of a run.")
        elif key == OWNER_KEY:
            about = (" The prepare skill writes this name into the files of a run. "
                     "A change applies to the next run you prepare.")
            if source == "default":
                about += (" To use your name, add the line owner_name: <your name> to the user file or the "
                          "project file.")
        elif key == PLAN_DIR_KEY:
            shown = value or "not set"
            about = (" When set, the builder commits a copy of each group's plan to this folder of the repository. "
                     "A change applies to the next run you prepare.")
        elif key == LENSES_KEY:
            shown, about = ", ".join(value), _about_lenses(value)
        elif key == ROUTINE_LENSES_KEY:
            shown = ", ".join(routine_of_project(settings, cwd))
            source = settings[LENSES_KEY][1] if value is None else source  # the default follows review_lenses
            about = " The lenses of a routine group. RULES.md of a run says which group is routine."
        elif key == ROUTINE_VERIFY_KEY:
            about = " When true, a routine group gets a verifier too."
        elif key in STAGE_KEYS:
            shown, about = value or BUILT_IN, STAGE_USE[key] if value else ""
        elif key in MODEL_KEYS:
            shown = value or "not set"
        print("%s: %s (%s).%s" % (key, shown, source, about))
    print("The prepare skill writes the switches into the run's RULES.md. "
          "A change to a switch applies to the next run you prepare.\n"
          "The prepare skill writes the model_ keys into the run's WORKLIST.md and its start command. "
          "A key that is not set keeps the prepare skill's own choice. "
          "model_gate is the model of the judging reviews and of the terminal start line. "
          "A change applies to the next run you prepare.\n"
          "Nothing blocks the hard stops technically. To enforce the branch stops (push, force-push, merge),\n"
          "use GitHub branch protection or a ruleset. Tags need a tag ruleset. Releases and labels have no such control.")


if __name__ == "__main__":
    sys.exit(main())
