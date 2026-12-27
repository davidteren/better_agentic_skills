# ba-project

Skills that set up a project so agents can work in it. You start each one by hand, in the project. Each one leaves its
result as a change for you to review.

This plugin works on its own. It does not need `ba-orchestration`.

| Skill | What it does |
|---|---|
| `/ba-project:ba-project-verify` | Runs the app, then writes a `verify` skill for the project: how to start it, what to check, how to stop it |
| `/ba-project:ba-project-principles` | Drafts `docs/PRODUCT.md`, `docs/DESIGN.md` and `docs/SECURITY.md` (the threat model) from what the project already says |

## Install

```sh
claude plugin marketplace add davidteren/better_agentic_skills
claude plugin install ba-project@better-agentic-skills
```

Then start a new Claude Code session in your project.

## Good to know

- Claude does not start these skills by itself. Only you can.
- No skill writes over a file you already have. It shows a diff and asks.
- From Claude Code 2.1.286, Claude runs a project skill named `verify` before each commit, except for changes to docs or
  tests only. Remove the `verify` skill if you do not want that.
- In the documents, a line that starts with "Assumed:" is a guess until you confirm it.
- In a public repository, `ba-project-principles` asks before it writes down a security weakness that is still open.

See [CHANGELOG.md](CHANGELOG.md) for the versions. Licence: [MIT](LICENSE).
