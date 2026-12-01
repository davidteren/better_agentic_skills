"""Write, read and clear the run marker of an orchestrated run.

The marker is one JSON file in the repository's common git folder:
<git common dir>/ba-orchestration-run.json. Every worktree of the
repository shares that folder, so every helper of the run sees the marker.
The run guard (hooks/run_guard.py) acts only while the marker exists.

When the marker is written, it copies the guard switches of the project's config file
(.ba-orchestration.yml, see ba_config.py) into the marker. The guard reads the switches
from the marker only, so a change to the config file applies to the next run. A config
file that is not valid gives every switch off (every guard on) and a warning.
"""

import argparse
import datetime
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import ba_config

MARKER_NAME = "ba-orchestration-run.json"
REQUIRED = ("run_folder", "main_branch")
GIT_TIMEOUT = 5  # seconds for one git call; hooks/hooks.json allows for it


class MarkerError(Exception):
    """The marker file cannot be used, or cannot be written."""


def git_common_dir(cwd):
    """Return the common git folder for cwd, or None outside a repository."""
    try:
        result = subprocess.run(
            ["git", "-C", str(cwd), "rev-parse", "--git-common-dir"],
            capture_output=True, text=True, timeout=GIT_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0 or not result.stdout.strip():
        return None
    path = Path(result.stdout.strip())
    if not path.is_absolute():
        path = Path(cwd) / path
    return path.resolve()


def marker_path(cwd):
    """Return where the marker for this repository lives, or None outside a repository."""
    common = git_common_dir(cwd)
    return common / MARKER_NAME if common else None


def read_marker(path):
    """Return the marker as a dict. Raise MarkerError when it is not valid."""
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise MarkerError(str(error))
    if not isinstance(data, dict):
        raise MarkerError("the file does not hold a JSON object")
    for key in REQUIRED:
        if not isinstance(data.get(key), str) or not data[key].strip():
            raise MarkerError("the field '%s' is missing or empty" % key)
    merge_branch = data.get("merge_branch")
    if merge_branch is not None and (not isinstance(merge_branch, str) or not merge_branch.strip()):
        raise MarkerError("the field 'merge_branch' must be a branch name or null")
    if merge_branch == data["main_branch"]:
        raise MarkerError("the field 'merge_branch' equals 'main_branch'")
    guards = data.get("guards", {})
    if not isinstance(guards, dict):
        raise MarkerError("the field 'guards' must be an object of guard switches")
    for key, value in guards.items():
        if key not in ba_config.GUARD_SWITCHES:
            raise MarkerError("the field 'guards' holds an unknown switch '%s'" % key)
        if not isinstance(value, bool):
            raise MarkerError("the guard switch '%s' must be true or false" % key)
    for key in ("config", "config_error"):
        if data.get(key) is not None and not isinstance(data[key], str):
            raise MarkerError("the field '%s' must be text or null" % key)
    return data


def allows(marker, key):
    """True when the marker's guard switch `key` is on. A marker with no switches allows nothing."""
    return marker.get("guards", {}).get(key) is True


def write_marker(cwd, run_folder, main_branch, merge_branch=None):
    """Write the marker and return its path. Refuse to take over another run's marker.

    The same run folder may write again (a resumed orchestrator session), but only
    with the same main branch and merge branch. That write keeps the marker as it is,
    so it never replaces a marker that another run wrote after the check.
    """
    path = marker_path(cwd)
    if path is None:
        raise MarkerError("%s is not inside a git repository" % cwd)
    if not isinstance(main_branch, str) or not main_branch.strip():
        raise MarkerError("the main branch must be a branch name")
    if merge_branch is not None and not merge_branch.strip():
        raise MarkerError("the merge branch must be a branch name, or left out")
    main_branch = main_branch.strip()
    merge_branch = merge_branch.strip() if merge_branch is not None else None
    if merge_branch and merge_branch == main_branch:
        raise MarkerError("the merge branch must not be the main branch (%s)" % main_branch)
    run_folder = str(Path(run_folder).expanduser().resolve())
    if path.exists():
        held = read_existing(path)
        if held["run_folder"] != run_folder:
            raise MarkerError("another run holds this repository: %s (%s). If that run is dead, the owner "
                              "clears the marker (plugin README). Do not clear it yourself."
                              % (held["run_folder"], path))
        if held["main_branch"] != main_branch or held.get("merge_branch") != (merge_branch or None):
            raise MarkerError("the marker of this run names main branch %s and merge branch %s. A resumed "
                              "session must not change them. The owner clears the marker to change them (%s)."
                              % (held["main_branch"], held.get("merge_branch"), path))
        return path
    switches, config, error = ba_config.guard_settings(cwd)
    data = {
        "run_folder": run_folder,
        "main_branch": main_branch,
        "merge_branch": merge_branch or None,
        "started": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "guards": switches,
        "config": str(config) if config else None,
        "config_error": error,
    }
    _write_atomic(path, json.dumps(data, indent=2) + "\n")
    return path


def config_notes(cwd, marker):
    """Return warning lines about the guard switches of a written marker.

    One line when the config file was not valid at the start, and one line for each switch
    that the config file now sets to another value than the marker holds (a resumed run).
    """
    if marker.get("config_error"):
        return ["the config file is not valid: %s. Every guard stays on for this run. Fix the file before "
                "the next run." % marker["config_error"]]
    switches, config, error = ba_config.guard_settings(cwd)
    if error:
        return ["the config file is not valid now: %s. This run keeps the guard switches from its start."
                % error]
    held = marker.get("guards", {})
    return ["%s is %s in %s, but this run keeps %s from its start. The change applies to the next run."
            % (key, str(value).lower(), config, str(held.get(key) is True).lower())
            for key, value in switches.items() if value != (held.get(key) is True)]


def _write_atomic(path, text):
    """Write text to path through a temporary file, so a reader never sees half a marker.

    The write uses a hard link, which fails when another session made the marker
    in the meantime.
    """
    handle, temporary = tempfile.mkstemp(prefix=".ba-orchestration-run.", dir=str(path.parent))
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            stream.write(text)
        try:
            os.link(temporary, str(path))
        except FileExistsError:
            raise MarkerError("another session wrote a marker at the same time: %s. Read it and try again."
                              % path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def read_existing(path):
    """Read a marker that is in place. Name the file when it cannot be read."""
    try:
        return read_marker(path)
    except MarkerError as error:
        raise MarkerError("the run marker cannot be read: %s (%s). It was left in place. The owner checks it "
                          "and clears it (plugin README). Do not clear it yourself." % (path, error))


def clear_marker(cwd, run_folder=None):
    """Remove the marker. Return its path, or None when there was none.

    With run_folder, remove it only when that run holds it. Without it, remove any
    marker: that is the owner's tool for a stale marker.
    """
    path = marker_path(cwd)
    if path is None:
        raise MarkerError("%s is not inside a git repository" % cwd)
    if not path.exists():
        return None
    if run_folder is not None:
        run_folder = str(Path(run_folder).expanduser().resolve())
        held_by = read_existing(path)["run_folder"]
        if held_by != run_folder:
            raise MarkerError("the marker belongs to another run: %s (%s). It was left in place."
                              % (held_by, path))
    path.unlink()
    return path


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cwd", default=os.getcwd(),
                        help="a folder inside the repository (default: the current folder)")
    commands = parser.add_subparsers(dest="command", required=True)
    write = commands.add_parser("write", help="write the marker when an orchestrator session starts")
    write.add_argument("--run-folder", required=True)
    write.add_argument("--main-branch", required=True)
    write.add_argument("--merge-branch", default=None, help="the integration branch that may take merges")
    clear = commands.add_parser("clear", help="remove the marker when the orchestrator session ends")
    clear.add_argument("--run-folder", default=None,
                       help="remove the marker only when this run holds it (without it: any marker)")
    args = parser.parse_args(argv)
    try:
        if args.command == "write":
            path = write_marker(args.cwd, args.run_folder, args.main_branch, args.merge_branch)
            marker = read_marker(path)
            print("Run marker written: %s" % path)
            allowed = [key for key in ba_config.GUARD_SWITCHES if allows(marker, key)]
            print("Guard switches on: %s" % (", ".join(allowed) if allowed else "none (every guard is on)"))
            for note in config_notes(args.cwd, marker):
                print("warning: %s" % note, file=sys.stderr)
        else:
            path = clear_marker(args.cwd, args.run_folder)
            print("Run marker removed: %s" % path if path else "No run marker to remove.")
    except MarkerError as error:
        print("run_marker: %s" % error, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
