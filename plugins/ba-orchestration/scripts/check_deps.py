#!/usr/bin/env python3
"""Check that the plugins and tools an orchestrated run needs are on this computer.

A run uses review skills and tools from other plugins. Without them a helper skips
a review lens and nobody is told. This script names each one as found or missing.

  check_deps.py [--run DIR] [--claude-dir DIR] [--claude-json FILE] [--cwd DIR] [--path PATH]

It checks what the review lenses and the stage skills in use need. With --run they come from
run-config.yml in that run folder. Without --run they come from the config files of
ba_config.py for the project in --cwd. A "not needed:" line names an item whose lens is not
in review_lenses and is no stage skill. It is not checked.

In a git checkout, --cwd can be a folder below the top. The project files below are then read from
--cwd and from each folder above it, up to the top of the checkout. Outside git: from --cwd only.

It reads, and writes nothing:

- <claude-dir>/plugins/installed_plugins.json: the installed plugins. A project or local
  install counts only inside its own project folder.
- "enabledPlugins" in <claude-dir>/settings.json, then <cwd>/.claude/settings.json and
  settings.local.json (a later file wins), to see a plugin that is turned off.
- <claude-dir>/skills/<skill>/SKILL.md, <cwd>/.claude/skills/ and each plugin's skills/ folder:
  the skills.
- <claude-json> ("mcpServers", and "projects"/<cwd>/"mcpServers") and <cwd>/.mcp.json:
  the MCP servers.
- PATH: the cubic command.
- <run>/run-config.yml with --run, else the ba-orchestration user file and project file: the
  review lenses and the stage skills. When run-config.yml is missing, ba_config.py checks
  RULES.md to see if the run needs that file.

Defaults: --claude-dir ~/.claude, --claude-json ~/.claude.json (both inside $CLAUDE_CONFIG_DIR
when it is set),
--cwd the current folder, --path $PATH.

Exit codes: 0 every required item is found (an optional item may be missing).
1 a required item is missing or turned off, or a Claude settings file cannot be read.
2 wrong use, the script failed, or a ba-orchestration config file is not valid (the "error:" line
names the file).

Python 3.9 or later, standard library only.
"""

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

import ba_config

REQUIRED = "required"
OPTIONAL = "optional"

# Each item: name, kind, the lens that needs it, what it gives the run, how to install it, and how to find it.
DEPENDENCIES = [
    {
        "name": "compound-engineering",
        "level": REQUIRED,
        "lens": "ce-code-review",
        "gives": "/ce-code-review",
        "install": "claude plugin marketplace add EveryInc/compound-engineering-plugin && "
                   "claude plugin install compound-engineering@compound-engineering-plugin",
        "plugin": "compound-engineering",
        "skills": ("ce-code-review",),
    },
    {
        "name": "expectation-fit",
        "level": REQUIRED,
        "lens": ba_config.FIT_LENS,
        "gives": "/fit-plan-assist, /fit-validate-plan, /fit-review",
        "install": "claude plugin marketplace add davidteren/expectation-fit && "
                   "claude plugin install expectation-fit@expectation-fit-marketplace",
        "plugin": "expectation-fit",
        "skills": ("fit-plan-assist", "fit-validate-plan", "fit-review"),
    },
    {
        "name": "cubic",
        "level": REQUIRED,
        "lens": ba_config.BUILDER_LENS,
        "gives": "the cubic command for `cubic review`",
        "install": "curl -fsSL https://cubic.dev/install | bash",
        "command": "cubic",
    },
    {
        "name": "cubic-loop",
        "level": REQUIRED,
        "lens": ba_config.BUILDER_LENS,
        "gives": "/cubic-loop",
        "install": "cubic setup (needs the cubic command first)",
        "skill": "cubic-loop",
    },
    {
        "name": "Augment context retrieval",
        "level": OPTIONAL,
        "lens": None,
        "gives": "codebase-retrieval (semantic code search). Without it, use exact search (grep, rg)",
        "install": "claude mcp add-json auggie --scope user "
                   "'{\"type\":\"stdio\",\"command\":\"auggie\",\"args\":[\"--mcp\"]}'",
        "mcp": ("auggie", "augment", "auggie-mcp"),  # the server names, matched whole
    },
]


def read_json(path):
    """Return (value, error). A missing file is (None, None)."""
    path = Path(path)
    if not path.is_file():
        return None, None
    try:
        return json.loads(path.read_text(encoding="utf-8")), None
    except (OSError, ValueError) as error:
        return None, "cannot read %s (%s)" % (path, error)


def applies_here(entry, cwd):
    """A user install applies everywhere. A project or local install applies only in its own folder."""
    project = entry.get("projectPath")
    scope = entry.get("scope")
    if scope == "user":
        return True  # a user install applies everywhere, even when it carries a projectPath
    if scope in ("project", "local") or project:
        if not project:
            return False
        root = Path(project).expanduser().resolve()
        return cwd == root or root in cwd.parents
    return True


def as_dict(value):
    return value if isinstance(value, dict) else {}


def project_folders(cwd):
    """Return cwd and the folders above it, up to the top of the git checkout. Outside git: cwd only."""
    folders = [cwd, *cwd.parents]
    for number, folder in enumerate(folders, start=1):
        if (folder / ".git").exists():  # a folder, or a file in a linked worktree
            return folders[:number]
    return [cwd]


def installed_plugins(claude_dir, cwd):
    """Return a dict with the plugins that apply in cwd and what else the files say.

    "here": {name: [install paths]} for installs that apply in cwd, are not turned off, and whose
    folder exists.
    "off": {name: plugin key} for installed plugins turned off in the user or project settings.
    "gone": {name: install path} for installs whose folder is missing.
    "elsewhere": {name: project path} for installs that apply only in another folder.
    "errors": the files that could not be read.

    Each install keeps its own key (name@marketplace), so a turned-off copy from one marketplace
    does not hide an enabled copy from another.
    """
    data, error = read_json(Path(claude_dir) / "plugins" / "installed_plugins.json")
    errors = [error] if error else []
    # The user settings first, then the project's own settings: a later file wins for a key it names.
    enabled = {}
    settings_paths = [Path(claude_dir) / "settings.json"]
    for folder in reversed(project_folders(cwd)):  # the folder nearest to cwd wins
        settings_paths += [folder / ".claude" / "settings.json", folder / ".claude" / "settings.local.json"]
    for settings_path in dict.fromkeys(settings_paths):
        settings, settings_error = read_json(settings_path)
        if settings_error:
            errors.append(settings_error)
        for key, value in as_dict(as_dict(settings).get("enabledPlugins")).items():
            if isinstance(value, bool):
                enabled[key] = value
    here, off, gone, elsewhere = {}, {}, {}, {}
    for key, entries in as_dict(as_dict(data).get("plugins")).items():
        name = key.split("@", 1)[0]
        for entry in entries if isinstance(entries, list) else []:
            if not (isinstance(entry, dict) and entry.get("installPath")):
                continue
            if not applies_here(entry, cwd):
                elsewhere.setdefault(name, entry.get("projectPath") or "another folder")
            elif enabled.get(key, enabled.get(name)) is False:
                off.setdefault(name, key)
            elif not Path(entry["installPath"]).is_dir():
                gone.setdefault(name, entry["installPath"])
            else:
                here.setdefault(name, []).append(entry["installPath"])
    return {"here": here, "off": off, "gone": gone, "elsewhere": elsewhere, "errors": errors}


def mcp_servers(claude_json, cwd):
    """Return (set of MCP server names, error)."""
    names = set()
    data, error = read_json(claude_json)
    names.update(as_dict(as_dict(data).get("mcpServers")))
    for folder in project_folders(cwd):
        project = as_dict(as_dict(as_dict(data).get("projects")).get(str(folder)))
        names.update(as_dict(project.get("mcpServers")))
        local, local_error = read_json(folder / ".mcp.json")
        names.update(as_dict(as_dict(local).get("mcpServers")))
        error = error or local_error
    return names, error


def has_skill(skill, claude_dir, cwd, plugin_paths):
    """Look in the user skills, the project skills and the skills of each plugin that is on."""
    places = [Path(claude_dir) / "skills"]
    places += [folder / ".claude" / "skills" for folder in project_folders(cwd)]
    places += [Path(path) / "skills" for paths in plugin_paths.values() for path in paths]
    return any((place / skill / "SKILL.md").is_file() for place in places)


def way_out(name, settings, settings_path):
    """Say how to take a skill out of the settings, as the second way on next to an install."""
    stages = [key for key in ba_config.STAGE_KEYS if settings[key] == name]
    if settings[ba_config.LENSES_KEY] != (name,):
        lines = [ba_config.LENSES_KEY] * (name in settings[ba_config.LENSES_KEY]) + stages
        where = " (the lines %s)" % " and ".join(lines) if len(lines) > 1 else ""
        return "take %s out of %s%s" % (name, settings_path, where)
    # It is the only lens. The review_lenses line cannot be empty, and run-config.yml cannot go without the line.
    build = settings["stage_build"]
    if build in ba_config.DEFAULT_REVIEW_LENSES:
        text = ("replace %s with an installed judging lens other than %s in %s "
                "(in review_lenses and, if set, routine_lenses)" % (name, build, settings_path))
    elif Path(settings_path).name == ba_config.RUN_CONFIG_FILE:
        text = "put the default lenses in the review_lenses line of %s (%s)" \
               % (settings_path, ", ".join(ba_config.DEFAULT_REVIEW_LENSES))
    else:
        text = "remove the review_lenses line from %s to use the default lenses" % settings_path
    return text + "".join(", and remove its %s line" % key for key in stages)


def skill_entries(settings, settings_path):
    """Return one entry for each skill that the settings name and DEPENDENCIES does not cover.

    That is each lens that is not a default lens, and each stage skill. A skill with two uses gives one entry.
    """
    uses = {name: ["the review lens `/%s`" % name] for name in settings[ba_config.LENSES_KEY]
            if name not in ba_config.DEFAULT_REVIEW_LENSES}
    stage_skills = set()
    for key in ba_config.STAGE_KEYS:
        if settings[key]:
            stage_skills.add(settings[key])
            uses.setdefault(settings[key], []).append("the stage skill of %s" % key)
    return [{"name": name, "level": REQUIRED, "gives": " and ".join(gives), "skill": name,
             "stage": name in stage_skills,
             "install": "the plugin or the skill that gives /%s, or %s"
                        % (name, way_out(name, settings, settings_path))}
            for name, gives in uses.items()]


def needed_dependencies(settings):
    """Return (the entries of DEPENDENCIES that the settings need, the entries that nothing needs).

    A stage skill gets its own entry from skill_entries. A command that the skill needs is not in that entry, so it
    is taken from here, and marked: a stage skill cannot be skipped, so its command cannot be skipped either.
    """
    lenses = settings[ba_config.LENSES_KEY]
    stage_skills = {settings[key] for key in ba_config.STAGE_KEYS if settings[key]}
    needed, not_needed = [], []
    for dep in DEPENDENCIES:
        for_stage = "command" in dep and dep["lens"] in stage_skills
        if for_stage and dep["lens"] not in lenses:
            needed.append(dict(dep, stage=True, gives="%s, for the stage skill /%s" % (dep["gives"], dep["lens"])))
        elif dep["lens"] is None or dep["lens"] in lenses:
            needed.append(dict(dep, stage=for_stage))
        elif dep["lens"] not in stage_skills:
            not_needed.append(dep)
    return needed, not_needed


def check(claude_dir, claude_json, cwd, path, settings, settings_path):
    """Return (list of (dependency, found, note, fix), warnings, the dependencies that nothing needs)."""
    plugins = installed_plugins(claude_dir, cwd)
    servers, mcp_error = mcp_servers(claude_json, cwd)
    needed, not_needed = needed_dependencies(settings)
    results = []
    for dep in needed + skill_entries(settings, settings_path):
        note, fix = "", dep["install"]
        if "plugin" in dep:
            name = dep["plugin"]
            paths = plugins["here"].get(name, [])
            lacking = [skill for skill in dep.get("skills", ())
                       if not any((Path(path) / "skills" / skill / "SKILL.md").is_file() for path in paths)]
            found = bool(paths) and not lacking
            if paths and lacking:
                note = "installed, but its skills %s are missing; reinstall it" % ", ".join(lacking)
            elif found:
                pass
            elif name in plugins["off"]:
                note = "installed but turned off in the settings"
                fix = "claude plugin enable %s" % plugins["off"][name]
            elif name in plugins["gone"]:
                note = "listed as installed, but its folder %s is missing; reinstall it" % plugins["gone"][name]
            elif name in plugins["elsewhere"]:
                note = "installed only for the project %s; run the check from the project folder, or pass --cwd" \
                       % plugins["elsewhere"][name]
        elif "command" in dep:
            found = shutil.which(dep["command"], path=path) is not None
        elif "skill" in dep:
            found = has_skill(dep["skill"], claude_dir, cwd, plugins["here"])
        else:
            found = any(name.lower() in dep["mcp"] for name in servers)
            if mcp_error and not found:
                note = mcp_error
        results.append((dep, found, note, fix))
    return results, ["cannot read a config file, so the check may be wrong: %s" % text
                     for text in plugins["errors"]], not_needed


def report(results, warnings=(), not_needed=(), settings_path=""):
    """Return (exit code, text)."""
    lines = ["warning: %s" % text for text in warnings]
    missing_required, missing_stage = [], []
    for dep, found, note, fix in results:
        label = "%s (%s, gives %s)" % (dep["name"], dep["level"], dep["gives"])
        if found:
            lines.append("found: %s" % label)
            continue
        word = "missing" if dep["level"] == REQUIRED else "warning: missing"
        lines.append("%s: %s%s" % (word, label, " [%s]" % note if note else ""))
        lines.append("  %s: %s" % ("enable" if fix.startswith("claude plugin enable") else "install", fix))
        if dep["level"] == REQUIRED:
            missing_required.append(dep["name"])
            if dep.get("stage"):
                missing_stage.append(dep["name"])
    lines += ["not needed: %s (its lens %s is not in review_lenses)" % (dep["name"], dep["lens"])
              for dep in not_needed]
    if missing_required:
        stage = " A stage skill cannot be skipped: install %s, or take the stage line that needs it out of %s." \
                % (", ".join(missing_stage), settings_path) if missing_stage else ""
        waivable = [name for name in missing_required if name not in missing_stage]
        waiver = " To go on without %s, the owner lists it under \"Skipped review lenses\" in the run's " \
                 "DECISIONS.md, with a reason." \
                 % (" or ".join(waivable) if missing_stage else "one") if waivable else ""
        lines.append("Not ready: missing %s. Install or enable each one, start a new session, and run the check "
                     "again.%s%s" % (", ".join(missing_required), waiver, stage))
        return 1, "\n".join(lines)
    if warnings:
        lines.append("Not ready: a config file cannot be read, so a plugin that is turned off may look found. "
                     "Fix the file named above and run the check again.")
        return 1, "\n".join(lines)
    lines.append("Ready: every required plugin and tool is found.")
    return 0, "\n".join(lines)


def build_parser():
    home = Path.home()
    config_dir = os.environ.get("CLAUDE_CONFIG_DIR")
    claude_dir = config_dir or str(home / ".claude")
    claude_json = str(Path(config_dir) / ".claude.json") if config_dir else str(home / ".claude.json")
    parser = argparse.ArgumentParser(description="Check the plugins and tools an orchestrated run needs.")
    parser.add_argument("--claude-dir", default=claude_dir)
    parser.add_argument("--claude-json", default=claude_json)
    parser.add_argument("--cwd", default=os.getcwd(), help="the project folder (default: the current folder)")
    parser.add_argument("--path", default=os.environ.get("PATH", ""))
    parser.add_argument("--run", help="a run folder: take the review lenses and the stage skills from its "
                                      "run-config.yml, not from the project")
    return parser


def read_settings(run, cwd):
    """Return (the lenses and the stage skills, the file that sets them as text)."""
    if run is not None:
        return ba_config.settings_of_run(run), str(ba_config.run_config_path(run))
    return ba_config.settings_of_project(cwd), str(ba_config.project_path(cwd) or ba_config.PROJECT_FILE)


def main(argv=None):
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as error:
        return 0 if error.code == 0 else 2
    try:
        cwd = Path(args.cwd).expanduser().resolve()
        settings, settings_path = read_settings(args.run, cwd)
        results, warnings, not_needed = check(Path(args.claude_dir).expanduser(),
                                              Path(args.claude_json).expanduser(),
                                              cwd, args.path, settings, settings_path)
        code, text = report(results, warnings, not_needed, settings_path)
    except ba_config.ConfigError as error:
        print("error: %s" % error, file=sys.stderr)
        return 2
    except Exception as error:  # a crash must never look like exit 1 ("missing")
        print("error: unexpected failure in check_deps.py: %r" % error, file=sys.stderr)
        return 2
    print(text)
    return code


if __name__ == "__main__":
    sys.exit(main())
