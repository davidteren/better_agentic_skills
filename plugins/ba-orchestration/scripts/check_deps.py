#!/usr/bin/env python3
"""Check that the plugins and tools an orchestrated run needs are on this computer.

A run uses review skills and tools from other plugins. Without them a helper skips
a review lens and nobody is told. This script names each one as found or missing.

  check_deps.py [--claude-dir DIR] [--claude-json FILE] [--cwd DIR] [--path PATH]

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

Defaults: --claude-dir ~/.claude, --claude-json ~/.claude.json (both inside $CLAUDE_CONFIG_DIR
when it is set),
--cwd the current folder, --path $PATH.

Exit codes: 0 every required item is found (an optional item may be missing).
1 a required item is missing or turned off. 2 wrong use, or the script failed.

Python 3.9 or later, standard library only.
"""

import argparse
import json
import os
import shutil
import sys
from pathlib import Path

REQUIRED = "required"
OPTIONAL = "optional"

# Each item: name, kind, what it gives the run, how to install it, and how to find it.
DEPENDENCIES = [
    {
        "name": "compound-engineering",
        "level": REQUIRED,
        "gives": "/ce-code-review",
        "install": "claude plugin marketplace add EveryInc/compound-engineering-plugin && "
                   "claude plugin install compound-engineering@compound-engineering-plugin",
        "plugin": "compound-engineering",
    },
    {
        "name": "expectation-fit",
        "level": REQUIRED,
        "gives": "/fit-plan-assist, /fit-validate-plan, /fit-review",
        "install": "claude plugin marketplace add davidteren/expectation-fit && "
                   "claude plugin install expectation-fit@expectation-fit-marketplace",
        "plugin": "expectation-fit",
    },
    {
        "name": "cubic",
        "level": REQUIRED,
        "gives": "the cubic command for `cubic review`",
        "install": "curl -fsSL https://cubic.dev/install | bash",
        "command": "cubic",
    },
    {
        "name": "cubic-loop",
        "level": REQUIRED,
        "gives": "/cubic-loop",
        "install": "cubic setup (needs the cubic command first)",
        "skill": "cubic-loop",
    },
    {
        "name": "Augment context retrieval",
        "level": OPTIONAL,
        "gives": "codebase-retrieval (semantic code search). Without it, use exact search (grep, rg)",
        "install": "claude mcp add-json auggie --scope user "
                   "'{\"type\":\"stdio\",\"command\":\"auggie\",\"args\":[\"--mcp\"]}'",
        "mcp": ("auggie", "augment"),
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
    if entry.get("scope") in ("project", "local") or project:
        if not project:
            return False
        root = Path(project).expanduser().resolve()
        return cwd == root or root in cwd.parents
    return True


def as_dict(value):
    return value if isinstance(value, dict) else {}


def installed_plugins(claude_dir, cwd):
    """Return a dict with the plugins that apply in cwd and what else the files say.

    "here": {name: [install paths]} for installs that apply in cwd and are not turned off.
    "off": {name: plugin key} for plugins turned off in the user or project settings.
    "elsewhere": {name: project path} for installs that apply only in another folder.
    "errors": the files that could not be read.
    """
    data, error = read_json(Path(claude_dir) / "plugins" / "installed_plugins.json")
    errors = [error] if error else []
    # The user settings first, then the project's own settings: a later file wins for a plugin it names.
    off = {}
    for settings_path in (Path(claude_dir) / "settings.json", cwd / ".claude" / "settings.json",
                          cwd / ".claude" / "settings.local.json"):
        settings, settings_error = read_json(settings_path)
        if settings_error:
            errors.append(settings_error)
        for key, value in as_dict(as_dict(settings).get("enabledPlugins")).items():
            name = key.split("@", 1)[0]
            if value is False:
                off[name] = key
            elif value is True:
                off.pop(name, None)
    here, elsewhere = {}, {}
    for key, entries in as_dict(as_dict(data).get("plugins")).items():
        name = key.split("@", 1)[0]
        for entry in entries if isinstance(entries, list) else []:
            if not (isinstance(entry, dict) and entry.get("installPath")):
                continue
            if not applies_here(entry, cwd):
                elsewhere.setdefault(name, entry.get("projectPath") or "another folder")
            elif name not in off:
                here.setdefault(name, []).append(entry["installPath"])
    return {"here": here, "off": off, "elsewhere": elsewhere, "errors": errors}


def mcp_servers(claude_json, cwd):
    """Return (set of MCP server names, error)."""
    names = set()
    data, error = read_json(claude_json)
    names.update(as_dict(as_dict(data).get("mcpServers")))
    project = as_dict(as_dict(as_dict(data).get("projects")).get(str(cwd)))
    names.update(as_dict(project.get("mcpServers")))
    local, local_error = read_json(Path(cwd) / ".mcp.json")
    names.update(as_dict(as_dict(local).get("mcpServers")))
    return names, error or local_error


def has_skill(skill, claude_dir, cwd, plugin_paths):
    """Look in the user skills, the project skills and the skills of each plugin that is on."""
    places = [Path(claude_dir) / "skills", cwd / ".claude" / "skills"]
    places += [Path(path) / "skills" for paths in plugin_paths.values() for path in paths]
    return any((place / skill / "SKILL.md").is_file() for place in places)


def check(claude_dir, claude_json, cwd, path):
    """Return (list of (dependency, found, note, fix), warnings)."""
    plugins = installed_plugins(claude_dir, cwd)
    servers, mcp_error = mcp_servers(claude_json, cwd)
    results = []
    for dep in DEPENDENCIES:
        note, fix = "", dep["install"]
        if "plugin" in dep:
            name = dep["plugin"]
            found = name in plugins["here"]
            if name in plugins["off"]:
                note = "installed but turned off in the settings"
                fix = "claude plugin enable %s" % plugins["off"][name]
            elif name in plugins["elsewhere"] and not found:
                note = "installed only for the project %s; run the check from the project folder, or pass --cwd" \
                       % plugins["elsewhere"][name]
        elif "command" in dep:
            found = shutil.which(dep["command"], path=path) is not None
        elif "skill" in dep:
            found = has_skill(dep["skill"], claude_dir, cwd, plugins["here"])
        else:
            found = any(any(word in name.lower() for word in dep["mcp"]) for name in servers)
            if mcp_error and not found:
                note = mcp_error
        results.append((dep, found, note, fix))
    return results, ["cannot read a config file, so the check may be wrong: %s" % text
                     for text in plugins["errors"]]


def report(results, warnings=()):
    """Return (exit code, text)."""
    lines = ["warning: %s" % text for text in warnings]
    missing_required = []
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
    if missing_required:
        lines.append("Not ready: missing %s. Install or enable each one, start a new session, and run the check "
                     "again. To go on without one, the owner lists it under \"Skipped review lenses\" in the "
                     "run's DECISIONS.md, with a reason." % ", ".join(missing_required))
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
    return parser


def main(argv=None):
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as error:
        return 0 if error.code == 0 else 2
    try:
        results, warnings = check(Path(args.claude_dir).expanduser(), Path(args.claude_json).expanduser(),
                                  Path(args.cwd).expanduser().resolve(), args.path)
        code, text = report(results, warnings)
    except Exception as error:  # a crash must never look like exit 1 ("missing")
        print("error: unexpected failure in check_deps.py: %r" % error, file=sys.stderr)
        return 2
    print(text)
    return code


if __name__ == "__main__":
    sys.exit(main())
