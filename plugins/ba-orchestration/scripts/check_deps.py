#!/usr/bin/env python3
"""Check that the plugins and tools an orchestrated run needs are on this computer.

A run uses review skills and tools from other plugins. Without them a helper skips
a review lens and nobody is told. This script names each one as found or missing.

  check_deps.py [--claude-dir DIR] [--claude-json FILE] [--cwd DIR] [--path PATH]

It reads, and writes nothing:

- <claude-dir>/plugins/installed_plugins.json: the installed plugins. A project or local
  install counts only inside its own project folder.
- <claude-dir>/settings.json: "enabledPlugins", to see a plugin that is turned off.
- <claude-dir>/skills/<skill>/SKILL.md, <cwd>/.claude/skills/ and each plugin's skills/ folder:
  the skills.
- <claude-json> ("mcpServers", and "projects"/<cwd>/"mcpServers") and <cwd>/.mcp.json:
  the MCP servers.
- PATH: the cubic command.

Defaults: --claude-dir ~/.claude, --claude-json ~/.claude.json (both inside $CLAUDE_CONFIG_DIR
when it is set),
--cwd the current folder, --path $PATH.

Exit codes: 0 every required item is found (an optional item may be missing).
1 a required item is missing. 2 wrong use.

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
        "install": "cubic setup (or copy the cubic-loop skill to ~/.claude/skills/cubic-loop/)",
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


def installed_plugins(claude_dir, cwd):
    """Return ({plugin name: [install paths]}, {plugin name turned off}, error).

    Only installs that apply in cwd count.
    """
    data, error = read_json(Path(claude_dir) / "plugins" / "installed_plugins.json")
    plugins = {}
    if isinstance(data, dict) and isinstance(data.get("plugins"), dict):
        for key, entries in data["plugins"].items():
            name = key.split("@", 1)[0]
            for entry in entries if isinstance(entries, list) else []:
                if isinstance(entry, dict) and entry.get("installPath") and applies_here(entry, cwd):
                    plugins.setdefault(name, []).append(entry["installPath"])
    settings, settings_error = read_json(Path(claude_dir) / "settings.json")
    turned_off = set()
    if isinstance(settings, dict) and isinstance(settings.get("enabledPlugins"), dict):
        for key, value in settings["enabledPlugins"].items():
            if value is False:
                turned_off.add(key.split("@", 1)[0])
    return plugins, turned_off, error or settings_error


def mcp_servers(claude_json, cwd):
    """Return (set of MCP server names, error)."""
    names = set()
    data, error = read_json(claude_json)
    if isinstance(data, dict):
        names.update((data.get("mcpServers") or {}).keys())
        project = (data.get("projects") or {}).get(str(cwd)) or {}
        names.update((project.get("mcpServers") or {}).keys())
    local, local_error = read_json(Path(cwd) / ".mcp.json")
    if isinstance(local, dict):
        names.update((local.get("mcpServers") or {}).keys())
    return names, error or local_error


def has_skill(skill, claude_dir, cwd, plugin_paths):
    places = [Path(claude_dir) / "skills", cwd / ".claude" / "skills"]
    places += [Path(path) / "skills" for paths in plugin_paths.values() for path in paths]
    return any((place / skill / "SKILL.md").is_file() for place in places)


def check(claude_dir, claude_json, cwd, path):
    """Return a list of (dependency, found, note)."""
    plugins, turned_off, plugin_error = installed_plugins(claude_dir, Path(cwd))
    servers, mcp_error = mcp_servers(claude_json, cwd)
    results = []
    for dep in DEPENDENCIES:
        note = ""
        if "plugin" in dep:
            found = dep["plugin"] in plugins and dep["plugin"] not in turned_off
            if dep["plugin"] in turned_off:
                note = "installed but turned off in settings.json"
            elif plugin_error and not found:
                note = plugin_error
        elif "command" in dep:
            found = shutil.which(dep["command"], path=path) is not None
        elif "skill" in dep:
            found = has_skill(dep["skill"], claude_dir, Path(cwd), plugins)
        else:
            found = any(any(word in name.lower() for word in dep["mcp"]) for name in servers)
            if mcp_error and not found:
                note = mcp_error
        results.append((dep, found, note))
    return results


def report(results):
    """Return (exit code, text)."""
    lines = []
    missing_required = []
    for dep, found, note in results:
        label = "%s (%s, gives %s)" % (dep["name"], dep["level"], dep["gives"])
        if found:
            lines.append("found: %s" % label)
            continue
        word = "missing" if dep["level"] == REQUIRED else "warning: missing"
        lines.append("%s: %s%s" % (word, label, " [%s]" % note if note else ""))
        lines.append("  install: %s" % dep["install"])
        if dep["level"] == REQUIRED:
            missing_required.append(dep["name"])
    if missing_required:
        lines.append("Not ready: %s missing. Install it, start a new session, and run the check again. "
                     "A run that goes on without it records the lens as skipped, with a reason."
                     % ", ".join(missing_required))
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
    parser.add_argument("--cwd", default=os.getcwd())
    parser.add_argument("--path", default=os.environ.get("PATH", ""))
    return parser


def main(argv=None):
    try:
        args = build_parser().parse_args(argv)
    except SystemExit as error:
        return 0 if error.code == 0 else 2
    code, text = report(check(Path(args.claude_dir).expanduser(), Path(args.claude_json).expanduser(),
                              Path(args.cwd).expanduser().resolve(), args.path))
    print(text)
    return code


if __name__ == "__main__":
    sys.exit(main())
