# ba-utils

Utility skills for daily work with agents. Each one works on its own. You do not need `ba-orchestration`.

| Skill | What it does |
|---|---|
| `/ba-utils:ba-session-end` | Ends a session. It lists unfinished work, commits what you approve, removes a merged worktree, saves memory, records the cost and names the session. In the desktop app it then archives the session. |

## Install

```sh
claude plugin marketplace add davidteren/better_agentic_skills
claude plugin install ba-utils@better-agentic-skills
```

## ba-session-end

- **Model:** Sonnet at `high`. The model applies when you type the command. A long session with work to save
  also starts one Opus helper.
- **Asks first:** it asks one question before it commits, removes or files anything. When nothing needs an
  action, it asks nothing.
- **Archives:** in the desktop app it archives the session at the end, when nothing is left open.
- **Needs:** `git` and `python3` 3.9 or later. `gh` for issues and pull requests.
- **Optional:** the MemPalace MCP server, for long-term memory. Without it, the skill says what it did not save.
- **Where it runs:** the Claude desktop app and the Claude Code terminal. The skill has steps for Grok, but the
  Claude paths get the most use.
- **What it writes:** one line for each session in `~/.agent-stats/sessions.jsonl`, on your computer. The cost is
  an estimate from a price table in the script, not a bill. A model that is not in the table can be priced as an
  older model or listed as unpriced.
