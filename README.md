# better_agentic_skills

A Claude Code plugin marketplace with the skills from the better_agentic project that are ready to share.

Website: [davidteren.github.io/better_agentic_skills](https://davidteren.github.io/better_agentic_skills/)

**Tuned for Claude Code with Claude Fable, Opus and Sonnet models.** The skills are not yet tuned for other agents or models.

## What is here

| Plugin | What it does | Read |
|---|---|---|
| `ba-orchestration` | Runs a batch of work with one orchestrator: plan high, build lower, review, then you merge. | [ORCHESTRATION.md](ORCHESTRATION.md) |
| `ba-utils` | Daily utility skills. The first one ends a session. | [UTILITIES.md](UTILITIES.md) |
| `ba-project` | Sets up one project so agents can work in it. | [UTILITIES.md](UTILITIES.md) |

## Start

```sh
claude plugin marketplace add davidteren/better_agentic_skills
claude plugin install ba-orchestration@better-agentic-skills
```

Swap `ba-orchestration` for the plugin you want. Then follow its page above.

## More

- [CHANGELOG.md](CHANGELOG.md) for `ba-orchestration`. The other plugins keep their own changelog in their folder.
- Open work is in this repository's issues.
- MIT licence: [LICENSE](LICENSE).
