# Utility and setup skills

Small skills that work on their own. None of them needs `ba-orchestration` ([ORCHESTRATION.md](ORCHESTRATION.md)).
They are written for Claude Code with Claude models, and are not yet tuned for other agents or models.

## ba-utils: daily work

| Skill | What it does |
|---|---|
| `/ba-utils:ba-session-end` | Ends a session: closes out unfinished work, saves memory, records the cost, names the session and archives it in the desktop app. |

Details: [plugins/ba-utils/README.md](plugins/ba-utils/README.md).

## ba-project: set up a project for agents

You start each skill by hand and review what it wrote. Details: [plugins/ba-project/README.md](plugins/ba-project/README.md).

| Skill | What it does |
|---|---|
| `/ba-project:ba-project-verify` | Runs the app, then writes a `verify` skill for the project from the steps that worked. |
| `/ba-project:ba-project-principles` | Drafts `docs/PRODUCT.md`, `docs/DESIGN.md` and `docs/SECURITY.md` (the threat model) from what the project already says. Each line names its source. |
| `/ba-project:ba-project-routines` | Measures the upkeep the project needs, then proposes at most three scheduled tasks. It creates one only on your typed yes for that task. |

## Install, update and uninstall

Add the marketplace once:

```sh
claude plugin marketplace add davidteren/better_agentic_skills
```

Then install the plugins you want:

```sh
claude plugin install ba-utils@better-agentic-skills
claude plugin install ba-project@better-agentic-skills
```

To update, run `claude plugin marketplace update better-agentic-skills`, then `claude plugin update <plugin>@better-agentic-skills`.
Restart Claude Code to load the new version. To uninstall, run `claude plugin uninstall <plugin>@better-agentic-skills`.
When you want none of the plugins, also run `claude plugin marketplace remove better-agentic-skills`.
