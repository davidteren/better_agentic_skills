---
name: ba-project-verify
description: Write a verify skill for this project, so an agent can start the app, check that it works and stop it. Runs each step first and writes only the steps that worked. Never writes over a verify skill that exists. The user starts it with /ba-project:ba-project-verify.
argument-hint: "[app folder]"
disable-model-invocation: true
---

# ba-project-verify

Write `.claude/skills/verify/SKILL.md` for this project. An agent that changes the code can then run the app and check
the result with no question to the user.

## Rules

1. **Run before you write.** Run each step in this session before you write it down. Leave out a step that did not run,
   and name it in the report with the reason. Never write a step from a README alone.
2. **Never write over a `verify` skill.** When one exists, keep it as it is. Show the diff between it and your version,
   and ask. Change it only after a yes. No answer is a no.
3. **No secret values.** Never write a password, token or key into the skill, not even a test one. Name the seed file
   or the example settings file that holds it. Do not print a value in the report.
4. **Local only.** Use the project's local or test setup. Never run a step against production, and never run a step that
   sends mail, takes money or deletes data that the seed cannot bring back.
5. **Leave no trace.** Stop only the processes that you started. Put logs in a temporary folder, not in the project. Use
   the test database when there is one. If not, name in the report the records that you added to the local database.

## Steps

### 1. Look at what exists

- Read `AGENTS.md`, `CLAUDE.md`, `README.md`, and the files that define the commands (for example `package.json`,
  `Makefile`, `bin/`, `Procfile`, `docker-compose.yml`).
- Look for `.claude/skills/verify/` and `.claude/skills/run-*/`, also in subfolders. A `run-*` skill holds a start
  command that worked: use it, and name it in the new skill in place of a copy.
- Count the apps. An app is a part with its own start command. With one app, the skill goes to `.claude/skills/verify/`
  at the root. With more than one, each app gets its own at `<app folder>/.claude/skills/verify/`. When the user named an
  app folder, do that app only.
- Find the project's own test command and run it once. The new skill names it and does not copy what it does. When it
  does not pass, rule 1 applies: leave it out and report it.

If nothing in the project can be started (for example a library), say so. Use its test command and one small real use of
it as the check. If that does not run either, write no skill and report why.

### 2. Run it

Do this for each app, and note the exact command and what you saw:

1. **Start** it. First check that its port is free. When the port is in use, do not start, check or stop anything on it:
   use a free port, or stop and say so. Find the sign that it is ready: a line in the output, or an address that
   answers. Do not use a fixed wait. A command-line tool has no start step, so go to 2.
2. **Test data.** Load the seed data when there is some. Note the seed file and which user in it to sign in with.
   Find out if the seed adds copies when it runs twice, and write that in the skill. Read the seed file for this. Run it
   twice only in a database that you can throw away.
3. **Key paths.** Choose 2 to 5 paths that a user of the app needs most. Do each one and note the result you saw. Use
   one path that must fail, such as a wrong input, when the app has one.
4. **Look.** Use what fits the app: the browser for a page, the simulator for a phone app, the output and exit code for
   a command. A page that loads is not proof. Look for the text or the state that the path must give.
5. **Stop** it from a new shell, and check that it stopped. Use the project's own stop command only when it stops
   nothing else. If not, the start step writes the process id and its start time (`ps -o lstart= -p <id>`) to a file in
   a temporary folder, because an agent's shell forgets variables. Before the stop, read the start time of that id
   again. When it differs, or the id is gone, stop nothing. A port or an id alone is not enough: another program can
   have it by then.

### 3. Write the skill

Keep it to one screen. Fill in this form, with only what ran:

````markdown
---
name: verify
description: Start <app>, check its key user paths and stop it. Use after a change to <what the app covers>.
---

# Verify <app>

Tests: run `<the project's test command>` first. This skill checks the running app.

## Start
Check that port <port> is free. If it is in use, do not start, check or stop anything on it: <use another port with
`<option>`, or stop and say so>. Then `<command>`, from `<folder>`. <It writes its process id and start time to
`<file in a temporary folder>`.> Ready when <sign>.

## Test data
`<seed command>`. Run it <each time, or once: a second run adds copies>. Sign in as the <role> user from `<seed file>`.

## Check
Look with <the browser, the simulator, the command output>.

1. <what to do>. Expect <what you saw>.
2. <what to do>. Expect <what you saw>.

## Stop
`<command>`, which works from a new shell. <It stops the process only when the id still has
the start time in the file.> Stop only what you started.
````

Leave out a section that does not apply. Do not add `disable-model-invocation`: agents must be able to use this one.

Then follow your version once from the top, as written. Do not load a seed again that adds copies: use a database that
you can throw away, or skip that step and say so in the report. Fix the skill when a step does not work. When a `verify`
skill exists, do this with a draft in a temporary folder, before you show the diff.

### 4. Report

Tell the user:

- The path of each skill you wrote, or the diff when one existed.
- What ran, and what was left out with the reason.
- From Claude Code 2.1.286, Claude runs a project skill named `verify` before each commit, except for changes to docs or
  tests only, unless `includeGitInstructions` is off. A skill in an app folder counts only when the session starts in or
  below that folder. A skill at the root also takes the place of the built-in `/verify`. To stop both, remove the skill
  folder.
- The files are a normal change for the user to review. Do not commit them unless the user asks.
