# ba-project

Skills that set up a project so agents can work in it. You start each one by hand, in the project. Two of them leave
files as a change for you to review. The third proposes scheduled tasks, and creates one only on your yes.

This plugin works on its own. It does not need `ba-orchestration`.

**Start here:** run `/ba-project:ba-project-verify` first, in one project that you change often. The other two can wait.

| Your problem | Skill | What it does |
|---|---|---|
| "The agent says it works, but did it run the app?" | `/ba-project:ba-project-verify` | Runs the app, then writes a `verify` skill for the project: how to start it, what to check, how to stop it |
| "The agent makes choices that do not fit my project." | `/ba-project:ba-project-principles` | Drafts `docs/PRODUCT.md`, `docs/DESIGN.md` and `docs/SECURITY.md` (the threat model) from what the project already says |
| "I forget the regular upkeep." | `/ba-project:ba-project-routines` | Measures the upkeep the project needs, then proposes at most three scheduled tasks. Creates one only on your typed yes for it |

## Install

```sh
claude plugin marketplace add davidteren/better_agentic_skills
claude plugin install ba-project@better-agentic-skills
```

Then start a new Claude Code session in your project.

## After you create a `verify` skill

**From Claude Code 2.1.286, Claude runs it before each commit**, except for changes to docs or tests only. To stop this,
delete the folder `.claude/skills/verify/`. With more than one app, delete `<app folder>/.claude/skills/verify/` for each
app.

- A session that is already open may not do this. Start a new one.
- It needs the setting `includeGitInstructions`, which is on by default.
- For a skill in an app folder, the session must start in or below that folder.

## Good to know

- `ba-project-principles` and `ba-project-routines` use the GitHub command `gh`, signed in. Each run of a scheduled task counts against your usage.
- Claude does not start the three `ba-project` skills by itself. Only you can.
- No skill writes over a file you already have. It shows a diff and asks.
- In the documents, a line that starts with "Assumed:" is a guess until you confirm it.
- In a public repository, `ba-project-principles` asks before it writes down a security weakness that is still open.

See [CHANGELOG.md](CHANGELOG.md) for the versions. Licence: [MIT](LICENSE).
