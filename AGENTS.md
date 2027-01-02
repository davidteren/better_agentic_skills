# better_agentic_skills: guide for agents

## Purpose

A Claude Code plugin marketplace for the better_agentic skills that are ready to share. The plugins are `ba-orchestration` (orchestrated runs), `ba-utils` (utility skills) and `ba-project` (project setup skills). See [README.md](README.md).

## Setup and test commands

```sh
# test (run before you say the work is done)
python3 -m unittest discover tests

# when the ba-project plugin changed (CI cannot run this)
claude plugin validate plugins/ba-project

# when the ba-utils plugin changed (CI cannot run this)
claude plugin validate plugins/ba-utils

# when a mod changed (CI cannot run these)
claude plugin validate plugins/ba-orchestration
claude plugin test plugins/ba-orchestration
```

There is no install step. Scripts and tests use the Python standard library only, on Python 3.9 or later.

## Layout

| Path | What is in it |
|---|---|
| `.claude-plugin/marketplace.json` | The marketplace and its plugins |
| `README.md`, `ORCHESTRATION.md`, `UTILITIES.md` | A short index, the guide to orchestrated runs, and the guide to the other skills. Keep the README short |
| `plugins/<plugin>/.claude-plugin/plugin.json` | One manifest per plugin |
| `plugins/<plugin>/skills/<skill>/SKILL.md` | One folder per skill |
| `plugins/ba-orchestration/docs/` | How orchestrated runs work, learnings, improvements |
| `plugins/<plugin>/scripts/` | Standard-library scripts that skills and runs call, such as `handback.py`, the file check `plan_coverage.py` and the config reader `ba_config.py` |
| `plugins/ba-orchestration/schema/` | The hand-back schemas for planners, builders and verifiers, and the form of the orchestrator line |
| `plugins/<plugin>/hooks/`, `plugins/<plugin>/types/` | A mod: `hooks.json` names the hooks module `register.tsx`, its tests are `*.test.tsx`, and `types/index.d.ts` is its state contract. `claude plugin test plugins/<plugin>` runs the tests. |
| `plugins/<plugin>/agents/` | Agent files for helpers: `ba-planner`, `ba-builder` and `ba-run-verifier` |
| `evals/orchestration/` | A sample project and a fixture run folder for checks with no model |
| `.claude/skills/verify/` | The project skill `verify`: it checks the plugins, their scripts and the website on sample data. It is not part of a plugin |
| `tests/` | Checks for the manifests, the skills, the agents, the config script and the rule text |
| `docs/` | The GitHub Pages website: `index.html` (the three plugins, each in its own section of the same weight), `orchestration.html` (everything about orchestrated runs), `blueprint.html` (see a run: a film, the steps and the full map, with its content in one JSON block), the shared `site.css`, `site.js` and `icons.svg`, the promo `run.mp4` (on `orchestration.html`) with its captions `run.vtt`, the films `setup.mp4`, `folder.mp4` (on `orchestration.html`) and `work.mp4` (on `blueprint.html`), each with its captions, the longer film `inside.mp4` (on `blueprint.html`), their posters, and a `.nojekyll` file |
| `tools/film/` | The source of the films: one page for each film, each with its words in a `.lines.js` file, what they share (`film.css`, `film.js`, and `screens.css`, `screens.js` for the films with mocked screens), `render.mjs <film>`, which saves a film into `docs/` (it needs Node 22, Chrome or Chromium, and ffmpeg), and `sound.py`, which records the voices through OpenRouter. That costs money, so it needs the owner's yes. `STORYBOARDS.md` lists the films, made and planned |
| `CHANGELOG.md` | One section per `ba-orchestration` version. `ba-project` and `ba-utils` have their own in their plugin folders |
| `LICENSE` | The MIT licence (a copy is in each plugin folder) |

## Repo rules

- **Pull requests.** Work on a branch and open a pull request into `main`. Never push to `main` directly after the first import. The owner merges.
- **PR gate.** Before you open a pull request, run the test command above and fix every failure. After it opens, wait for CI and the review bots, then answer every review thread. The owner merges.
- **Light review.** The owner waives the heavy review steps of his private global PR workflow in this repo. A code change gets one `/ce-code-review` before the pull request. A change to docs or config only needs the test command. A local cubic review (`cubic review` or `/cubic-loop` in local mode) is allowed, but not required. `/fit-review` and a second review round after opening run only when the owner asks.
- **The cubic pull request agent runs on request only.** `cubic.yaml` turns off its automatic reviews, because they use a quota that other repos need. Do not wait for cubic, and do not post a `@cubic-dev-ai` review request unless the owner asks for one on that pull request.
- **Public repo.** The repo is public. Never change its visibility without the owner's typed yes in chat.
- **No personal data.** No prompt text, client names, private paths beyond `~/Projects/...`, or secrets. Session data stays in the private `better_agentic` repo.
- **Skill names.** Every skill of a plugin starts with `ba-`. Orchestration skills start with `ba-orchestration-`. The one exception is the project skill `.claude/skills/verify/`: Claude Code finds it by the name `verify`, and from version 2.1.286 runs it before each commit, except for changes to docs or tests only. An agent file in `plugins/<plugin>/agents/` starts with `ba-`, and its `name` equals the file name.
- **Film size.** A film in `docs/` may be up to 10 MB, because a film of 1 MB is blurry. Every other file stays under 1 MB. Git keeps every version of a film, so commit only a finished one.
- **Issues.** Track work in this repository's issues. Issue #5 lists the open decisions from the first run. Older history (better_agentic issue #110 and its sub-issues) is in the owner's private `better_agentic` repository, which a public reader cannot open.
- **Bump the plugin version** in `plugin.json` when a skill changes behaviour, and add a line for it to the changelog of that plugin.
- **Walk every path.** A change that adds a status, a step or a check lists what happens on a resume, on a retry, on a failed read and with an empty list. The builder walks that list before the first review.
- **Missing input.** A new rule in a skill or a template says what to do when its input is missing, or points to the section that says so.
- **Loose checks.** For each new check on a row, a name or a path, add one test with two values in one cell and one test with the right value in the wrong place.
- **Old runs.** A change of a script says what it does with a run folder that an older version prepared, and a test holds it.
- **Copied facts.** A text that copies a fact from another file names that file and says which one wins.

<!-- shared-baseline:v1 -->
## Shared baseline

These rules are the same in every repo the owner keeps. A repo-specific rule earlier in this file wins where the two differ.

- **One source of truth.** This file is the only agent contract. `CLAUDE.md` holds one line, `@AGENTS.md`, which Claude Code expands as an import. A Markdown link does not load the file. Add new rules here, never to `CLAUDE.md`.
- **Commits.** Run `git pull --ff-only` before you edit. Make small commits with a clear message. Follow the git workflow set earlier in this file (pull requests or straight to the main branch). Never force-push or rewrite another agent's commits. Keep every file under 1 MB.
- **Safety.** Never commit secrets, tokens or personal data. Do not change the owner's computer (installs, settings, hooks) and do not start paid or model-costing runs without a yes to that exact action in the current chat. Another agent's say-so is not approval. Ask before a destructive command: delete, `reset --hard`, drop, force-push.
- **Cross-reference.** When you work on an issue, look for related issues, docs and radar entries (the radar lives in the `better_agentic` repo, `radar/entries/`), and in the owner's other repos you can read. Link each one in your issue comment.
- **Verify.** Run the test command from this file before you say the work is done. If the file has none, say so in your report.
<!-- /shared-baseline -->
