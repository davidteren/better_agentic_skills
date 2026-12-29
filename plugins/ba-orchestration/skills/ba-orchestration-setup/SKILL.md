---
name: ba-orchestration-setup
description: Set up ba-orchestration on this computer and for one project. It explains why runs need one shared orchestration folder, asks where that folder goes (default ~/Projects/orchestration), creates it with README.md and QUEUE.md, checks the plugins a run needs, writes the user config file (~/.config/ba-orchestration/config.yml) and, when wanted, the project config file (.ba-orchestration.yml, added to .gitignore) with the run rule switches, which relax hard stops in the run's RULES.md. Use when the user says "set up the orchestrator", "set up ba-orchestration", "where do run folders go", "allow pushes to main during a run", "change the hard stops for this project", or "/ba-orchestration-setup". The prepare skill calls it when no config file exists. Next skill: ba-orchestration-prepare.
---

# ba-orchestration-setup

Before the three run skills (prepare, run, status). Run it once on a computer, and once in each project that needs its own settings. It is safe to run
again: it never overwrites a file.

Model and effort: any model at `medium`. This skill asks questions. A run never does.

All commands below call `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/ba_config.py"`. Below it is `ba_config.py`.

## 1. Show what is there now

Run `ba_config.py show --cwd <project folder>`. It prints the user file, the project file, and each setting with
its source: `project`, `user` or `default`. It also prints the review lenses and the stage skills.
It also prints the five `model_` keys. A change to them applies to the next run you prepare.

- **Exit 1:** a config file is not valid. Show the message (it names the file and the line) and stop. The user
  fixes that line and runs setup again.
- **A file exists:** do not rewrite it. Say its path and its values. If the user wants a change, name the file
  and the line to edit, and let the user edit it (or edit it yourself when the user asks). A change to the run rule
  switches applies to the next run you prepare. A change to `handoff` applies at the next start of a run.
  A change to `owner_name` applies to the next run you prepare.

## 2. Explain the orchestration folder

Say this in your own words, in three or four short lines:

- A run uses many sessions at once: the orchestrator, and planners and builders in their own git worktrees.
- They all read and write the same plain files: the run folder with its worklist, plans, reports and state.
- So the files live in one folder outside every repository, which every session can reach. A worktree cannot
  share a folder that lives inside another worktree.
- `QUEUE.md` at the top of that folder lists every run on this computer.

## 3. Ask where the folder goes

Only when no user file exists. Ask one question with these choices:

- `~/Projects/orchestration` (the default; recommended when `~/Projects` exists)
- `~/Desktop/orchestration`
- (The path may not hold a space, a tab, a quote, a backslash, `$` or a backtick: run commands use it as it is.)
- `~/orchestration`
- Another place (the user types an absolute path or a path that starts with `~/`)

Do not offer a folder inside a git repository. If the user names one, say why it does not work (step 2) and ask
again.

## 4. Ask what this project allows

Only when the current folder is in a git repository and it has no project file. Every run has hard stops in its
`RULES.md`. They are soft rules: agents follow them, and nothing blocks them technically. Each switch relaxes one
hard stop, and the prepare skill writes the relaxed rule into the run's `RULES.md`. Ask two multi-select questions of three switches each (a question takes
at most four choices): first `allow_push_main`, `allow_merge_main` and `allow_force_push`, then `allow_tags`,
`allow_releases` and `allow_new_labels`. Recommend none:

| Switch | Agents may | Typical use |
|---|---|---|
| `allow_push_main` | push to the main branch | a new project or a proof of concept where agents push straight to main |
| `allow_merge_main` | merge a pull request into the main branch | a project where agents may merge their own pull requests. The main-branch run still leaves merges to the owner (issue #11) |
| `allow_force_push` | force-push | rewriting a feature branch after a rebase |
| `allow_tags` | create, change, delete and push tags | a project that tags builds |
| `allow_releases` | create, change and delete releases | a project where agents may publish releases (usually with `allow_tags`). No run template releases by itself. Without `allow_tags`, a release must use an existing tag (`gh release create --verify-tag`) |
| `allow_new_labels` | create new labels | a project where agents manage labels |

Add one line: "Example: on a greenfield project, choose `allow_push_main` and `allow_merge_main`."
Add one more line: "To enforce the branch stops for real (push, force-push, merge), use GitHub branch protection or a ruleset. Tags need a tag ruleset. Releases and labels have no such control."

Also ask whether this project needs its own orchestration folder. Default: no (it uses the folder from step 3).
Say what an own folder means: it gets its own `QUEUE.md`. The status skill sees its runs only when it runs in
this project (or with `--cwd` set to it). `runs_cost.py` sees them only when it runs in this project, or when
it gets that folder as its argument.

If the user wants no switch and no own folder, write no project file.

## 5. Confirm, then write

Show a short summary first: each file that will be written, with its full path and its values, and the
`.gitignore` line. Ask to go on. On no, write nothing and stop.

On yes, in this order:

1. User file (only when none exists): `ba_config.py write-user --folder <folder>`.
2. Project file (only when wanted): `ba_config.py write-project --cwd <project folder> --allow <switch>` (one
   `--allow` for each chosen switch). It writes `.ba-orchestration.yml` in the root of the main checkout, and adds
   `/.ba-orchestration.yml` to that root's `.gitignore`. For an own folder, edit the commented
   `orchestration_folder` line of the new file.
3. The folder: `ba_config.py init-folder --cwd <project folder>`. It creates the folder with `README.md` and
   `QUEUE.md`, and never overwrites them.

Each command prints one line per file. A file that exists already is kept and reported, and that is not an
error: `write-project` and `init-folder` exit 0 then. Exit 1 means a value is wrong, `write-user` found an
existing user file, or a write failed: show the message.

## 6. Check the dependencies

Run `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/check_deps.py" --cwd <project folder>`. Say each `missing:` line with
its `install:` or `enable:` line, and each `warning:` line. A missing item does not undo the setup.

## 7. Output

1. One line: the orchestration folder.
2. The output of `ba_config.py show --cwd <project folder>`.
3. What is missing from step 6, or "Every required plugin and tool is found."
4. The next step: "Run `/ba-orchestration-prepare` with a goal."

## Notes

- The project file is for one computer, so setup adds it to `.gitignore`. A project file that git tracks, or that is a
  symbolic link, is an error: setup and prepare stop on it. Keep it out of git. The switches are soft rules, not a
  security control. To enforce the branch stops for real (push, force-push, merge), use GitHub branch
  protection or a ruleset. Tags need a tag ruleset. Releases and labels have no such control.
- Every git worktree of the repository reads the one project file in the main checkout.
- A folder change leaves existing runs where they are. Do not move a prepared run: its files hold full paths to
  its own folder. Finish it in place, or prepare it again in the new folder.
- Setup does not ask about `handoff` (default `true`, valid in both files). To turn `HANDOFF.md` off, put the line
  `handoff: false` in a config file. The templates say more.
- Setup does not ask about `owner_name` (default "the owner", valid in both files). To put a name into the text of
  a run, the person adds a line such as `owner_name: Sam` to a config file by hand.
- Setup does not ask about `plan_dir` (no default, valid in the project file only). To keep a copy of each plan in
  the repository, put a line such as `plan_dir: docs/plans` in the project file. The builder commits the copy in the
  pull request of the group, so everyone who can read the repository can read the plan. The builder adds the file
  also when git ignores the folder. A change applies to the next run you prepare.
- Setup does not ask about `review_lenses`, `routine_lenses`, `routine_verify` and the `stage_*` keys. To set them, put the lines in the project file.
  The template has an example of each.
- Setup does not ask about the `model_` keys (`model_planner`, `model_builder`, `model_verifier`,
  `model_orchestrator`; no default) and `model_gate` (default `opus`), all valid in both files. To set one, the person adds the line to a config file by
  hand. The templates name the values and say more.
- The file format and every key are in the templates: `references/config.user.yml` and
  `references/config.project.yml`.
