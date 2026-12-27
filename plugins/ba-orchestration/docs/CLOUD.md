# Can an orchestrated run work in a cloud session?

**Not a complete run, not yet.** The run state is a folder on your computer, and a cloud session cannot open a pull request with `gh pr`. The build of one group can move first, with a new brief, one new step for the orchestrator, and no change to a script.

This is a study from [issue #114](https://github.com/davidteren/better_agentic_skills/issues/114). It changes no run behaviour. The code was read at commit `5def470`. No cloud session was started, so **every cloud fact here is not verified**: it comes from the official documentation, read on 27 Dec 2026. Paths are relative to `plugins/ba-orchestration/`.

## What a cloud session is

- A virtual machine that Anthropic manages. It clones the repository from GitHub and continues after you close the laptop ([cloud sessions][web]).
- It runs Ubuntu 24.04, with Python 3, git and `gh` installed ([environments][env]).
- It pauses when it is idle, and it can be deleted later. The conversation comes back. Files that were not pushed and commands that were running do not ([environment expired][expired]).
- It counts toward the limits of your plan. The machine has no separate charge ([cloud sessions][web]).

## Each part of the plugin

"Needs a change" also marks a part that the study could not settle. The reason then says "not known".

| Part | Mark | Why | Proof in the code | Cloud fact |
|---|---|---|---|---|
| Run folder | needs a change | It is outside every repository, so the clone does not have it. A run must not commit it. | `scripts/ba_config.py`: `resolve_folder`, `init_folder` | [What carries over][carry] |
| `QUEUE.md` | cannot work | It is one file on one computer. A copy in the cloud is a second list, and nothing joins the two. | `scripts/runstate.py`: `set_queue_row` | [What carries over][carry] |
| Run lock | needs a change | `fcntl` works on Linux, so the lock holds inside one session. It does not stop a second orchestrator on another machine. | `scripts/runstate.py`: `_mutex`, `_acquire` | [Environments][env] |
| Planning claim | needs a change | Same limit: it is one file in the orchestration folder. A run on your computer cannot see it. | `scripts/runstate.py`: `_plan_claim`, `_claim_sign` | [Environments][env] |
| Servers of the run (`resources.py`) | works in the cloud | It reads `/proc` on Linux. After the machine is deleted, the processes are gone too. | `scripts/resources.py`: `_system_start`, `carriers`, `record_state` | [Environment expired][expired] |
| Worktrees | needs a change | The git commands work, but a deleted machine takes each commit that is not pushed. Builder rule 9 says to push as few times as possible, so a cloud builder needs the opposite rule: push each commit. | `skills/ba-orchestration-prepare/references/templates/RULES.md`: builder rules 1 and 9 (text, no function); `scripts/worktree_cleanup.py`: `worktrees` | [Environment expired][expired] |
| Config files | needs a change | `~/.config` does not travel, and the script refuses a project file that is in git. With no file, the defaults apply and every hard stop holds. A setup script can write the user file. | `scripts/ba_config.py`: `user_path`, `is_tracked`, `load` | [Setup scripts][setup] |
| Plugin install | needs a change | Plugins on your computer do not travel. You add this plugin, compound-engineering and expectation-fit to your claude.ai account once. It is not known if the dependency check finds them there. | `scripts/check_deps.py`: `installed_plugins`, `check` | [Install a plugin][plugins] |
| The skill `cubic-loop` | needs a change | The gate needs it. It is a skill in `~/.claude/skills`, not a plugin, and that folder does not travel. A skill in the `.claude/skills` folder of the repository does. | `scripts/check_deps.py`: `needed_dependencies`, `has_skill` | [What carries over][carry] |
| Cubic review | needs a change | There is no browser to log in. It needs an API key, the command, and its hosts on the network list. A key in an environment variable is visible to each person who uses that environment. | `scripts/check_deps.py`: `needed_dependencies`, `check` | [Cubic in the cloud][cubic] |
| Open or read a pull request | needs a change | `gh pr` uses GraphQL, and the GitHub proxy refuses GraphQL. The REST calls (`gh api repos/...`) work for the attached repository. | `scripts/land.py`: `view`; `RULES.md`: builder rule 6 (text, no function) | [GitHub proxy][proxy] |
| Review threads (land and learn) | cannot work | The scripts read the threads with GraphQL. Your own token gets the same refusal. | `scripts/land.py`: `threads`; `scripts/learn.py`: `fetch` | [GitHub proxy][proxy] |
| Push a branch | works in the cloud | A push to a branch is allowed. The proxy also allows a push to `main`, so only the rule text and branch protection stop that. | `scripts/github_writes.py`: `check_commit` | [GitHub proxy][proxy] |
| Start of the helpers | works in the cloud | The Agent tool starts subagents there too. The plugin's own agents need the plugin install; without it, a general helper takes the brief. | `skills/ba-orchestration-prepare/references/templates/ORCHESTRATOR.main-branch.md`: "How helpers run" (text, no function); `agents/ba-builder.md` | [Subagents in the cloud][sub] |
| Model for the review gate | needs a change | The skill text says that the session tools that switch the model exist only in the desktop app. In a cloud session, you can type `/model` and `/effort` with a value. It is not known if the orchestrator can switch by itself, so start it on the review model. | `skills/ba-orchestration-run/SKILL.md`: "Outside the desktop app" (text, no function) | [Manage context][context] |
| Helpers after a pause | needs a change | A deleted machine stops the helpers, and only some can resume. The state files that a new helper reads are gone too. | `scripts/runstate.py`: `write_helper`, `helper_states` | [Environment expired][expired] |
| Run pane | needs a change | It reads the orchestration folder of the machine it runs on. It is not known if a cloud session shows it. | `hooks/register.tsx`: `register`; `scripts/run_snapshot.py`: `snapshot` | [What carries over][carry] |
| Cost numbers | needs a change | The script reads a transcript file that you name. It is not known where a cloud session keeps that file. | `scripts/transcript_cost.py`: `read_transcript` | none found |

The CI job of this repository runs the tests on Ubuntu 22.04 (`.github/workflows/test.yml`). That supports the Linux part of the lock, claim, `resources.py` and worktree rows. It does not prove a cloud session.

A cloud session can also use a folder on your computer through the desktop app. The app must then stay open ([documentation][folder]), so this does not remove the problem.

## Recommendation

**Move the build of one group first.** Choose a group whose issue already states the cause and the fix, so it needs no plan file. The orchestrator, the review gate, the pull request and the merge stay on your computer.

**The smallest change is one brief template for a cloud builder, plus one step in the two `ORCHESTRATOR` templates.** The brief keeps the five sections of `BRIEF.md`. It holds its rules in its own text, because the session cannot read `RULES.md` in the run folder. It says:

1. the issue, the base branch and the exact branch name;
2. the hard stops and "What cannot be undone", in full;
3. run the tests, commit, push each commit to that one branch, and open no pull request;
4. end with the commit, the test result, the open questions and the parked choices in the last message.

The new step for the orchestrator has three parts:

1. **Hand over.** It gives you the start command. You start the session and paste its last message back. The orchestrator can also look for the branch on GitHub, with a time limit. A fully automatic route is not verified.
2. **Review.** It fetches the branch and runs the two judging reviews.
3. **Finish.** It starts a normal builder on your computer. That builder makes the worktree, applies the findings, runs `/cubic-loop`, answers CI and the review threads, and writes the normal hand-back record.

A group with no plan file gets no verifier, so this first cloud build has the fewest checks.

This needs no plugin install, no cubic key, no change to the network list and no shared run state. The limit is clear: your computer can sleep during the build, but not during the gate. To move the orchestrator as well, the run state needs a private place that both machines can reach. Do not start that before the trial passes.

## The trial to do next

The trial uses your plan, so it needs your yes. Run it once, by hand, before you write the template and the step.

- **Before:** connect GitHub to cloud sessions, and turn on branch protection for `main`.
- **Work:** one small open issue in this repository, with the cause and the fix in its text and three files or fewer to change.
- **Do:** start one session with `claude --cloud "<the brief>"` from an up-to-date `main`. Close the laptop as soon as the session works, for 10 minutes or more, and note the times.
- **Probe:** the brief also asks for one `gh pr list` and its result, which tests the GraphQL row. A refusal is expected and does not fail the trial.
- **Expected size:** one session, one branch, one commit, about 100 changed lines or fewer, and less than 60 minutes. This is an estimate, not a measurement.
- **Pass:** the branch on GitHub has the commit, only the expected files changed, a commit or a session message has a time inside the closed period, and `python3 -m unittest discover tests` passes in a fresh worktree on your computer.
- **Stop rule:** stop at the first of these: 60 minutes passed; the session needs a second message from you; it needs a secret or a network change; it pushes to a branch other than its own.

If every pass point holds, write the template and the step. If the trial stops or one point fails, do not try again: write the reason in a new issue, and keep runs on your computer.

[web]: https://code.claude.com/docs/en/claude-code-on-the-web
[expired]: https://code.claude.com/docs/en/claude-code-on-the-web#environment-expired
[folder]: https://code.claude.com/docs/en/claude-code-on-the-web#use-a-folder-on-your-computer-from-a-cloud-session
[context]: https://code.claude.com/docs/en/claude-code-on-the-web#manage-context
[sub]: https://code.claude.com/docs/en/claude-code-on-the-web#use-subagents
[env]: https://code.claude.com/docs/en/cloud-environments
[carry]: https://code.claude.com/docs/en/cloud-environments#what-carries-over-from-your-setup
[setup]: https://code.claude.com/docs/en/cloud-environments#setup-scripts
[proxy]: https://code.claude.com/docs/en/cloud-environments#github-proxy
[plugins]: https://code.claude.com/docs/en/plugins/install#install-a-plugin
[cubic]: https://docs.cubic.dev/ide/cli-review#run-in-ci-and-cloud-agents
