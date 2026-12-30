"""The review gate is one skill. The files that call it name the skill and the record check.

The order of the lenses is in the gate skill only (issue 56, acceptance checks 4 and 6).
"""
import json
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "ba-orchestration"
SKILLS = PLUGIN / "skills"
TEMPLATES = SKILLS / "ba-orchestration-prepare" / "references" / "templates"
GATE = SKILLS / "ba-orchestration-gate" / "SKILL.md"

RULES = TEMPLATES / "RULES.md"
ORCHESTRATORS = [TEMPLATES / "ORCHESTRATOR.main-branch.md", TEMPLATES / "ORCHESTRATOR.integration-branch.md"]
RUN = SKILLS / "ba-orchestration-run" / "SKILL.md"
CALLERS = [RULES, TEMPLATES / "BRIEF.md", PLUGIN / "agents" / "ba-builder.md", RUN,
           SKILLS / "ba-orchestration-prepare" / "SKILL.md"] + ORCHESTRATORS

LENS = r"`/(?:ce-code-review|fit-review|cubic-loop)"
# Words that put one lens before or after another one.
ORDER = re.compile(r"\b(?:then|before|after) %s|%s`,? (?:then|before|after)\b" % (LENS, LENS))

# The skills of other plugins that this plugin may name: its "Requires" lists.
REQUIRED = {"ce-code-review", "ce-babysit-pr", "ce-compound", "fit-plan-assist", "fit-validate-plan", "fit-review", "cubic-loop"}
# Named only to say "do not run it".
FORBIDDEN = {"fit-audit", "fit-from-pr-learnings"}
# Commands of Claude Code itself.
BUILT_IN = {"rename"}
COMMAND = re.compile(r"`/([a-z][a-z0-9-]*)(?![a-z0-9/_.-])")


def flat(path):
    return " ".join(path.read_text(encoding="utf-8").split())


def text_files():
    files = sorted(SKILLS.rglob("*.md")) + sorted((PLUGIN / "agents").glob("*.md"))
    return [path for path in files if path != GATE]


class GateWiringTest(unittest.TestCase):
    def test_every_caller_names_the_gate_skill(self):
        for path in CALLERS:
            with self.subTest(path=path.name):
                self.assertIn("/ba-orchestration-gate", flat(path))

    def test_the_run_files_name_the_record_check(self):
        for path in [RULES, RUN] + ORCHESTRATORS:
            with self.subTest(path=path.name):
                self.assertRegex(flat(path), r'gate_record\.py"? check')

    def test_no_file_but_the_gate_skill_holds_the_lens_order(self):
        for path in text_files() + [PLUGIN / "docs" / "FILES.md", PLUGIN / "docs" / "README.md"]:
            with self.subTest(path=str(path.relative_to(ROOT))):
                self.assertEqual(ORDER.findall(flat(path)), [])

    def test_the_gate_skill_holds_the_lens_order(self):
        text = flat(GATE)
        steps = ("1. `/ce-code-review`", "2. `/fit-review mode:agent`", "3. `/cubic-loop` in local mode")
        self.assertEqual([text.count(step) for step in steps], [1, 1, 1])
        places = [text.index(step) for step in steps]
        self.assertEqual(places, sorted(places))

    def test_each_judging_lens_writes_a_findings_file(self):
        # Issue #101: the findings go to files, and the reply gives counts and paths only.
        text = flat(GATE)
        for part in ("`<report path without .md>-<first 7 characters of the head>-<lens>.md`",
                     "The file of `/fit-review` ends in `.json`",
                     "put the lowest number that is not used yet (`-2`, `-3` and so on) before the ending: never "
                     "write over an earlier review",
                     "with the path of its findings file. Tell it to write its full result there",
                     "tell it to change no file of the repository",
                     "check that its findings file is there. If it is not, write the full result of the lens to it "
                     "yourself",
                     "`/ce-code-review` on the range, with no `mode:`. Review only, no fix. It writes `report.md`",
                     "Copy that file to the findings file",
                     "`/fit-review mode:agent` on the range, with `out:<findings file>`",
                     "the number of findings, the worst priority (`none` with no finding) and the path of its "
                     "findings file (`/cubic-loop` has none)",
                     "a `/ce-code-review` answer that gives a reason and no report",
                     "do not run the lens again inside this call: the session that needs the result makes the whole "
                     "call again, one time",
                     "not finished with the error and, when it has one, the path of its findings file",
                     "Before that call, set the `status` of its findings: `fixed <sha>` for each one that a commit "
                     "fixed, and `declined: <reason>` for each one that the report calls not valid",
                     "a result with the `status` `failed` or `degraded`, or a `/fit-review` result with a "
                     "`failed` in `coverage.lens_status`) did not run and is not skipped",
                     "A result with the `status` `skipped` looked at nothing: give no `--ran`",
                     "Put no finding in the reply",
                     "give the session that owns the commits the report path, not the findings"):
            with self.subTest(part=part):
                self.assertIn(part, text)

    def test_no_file_sends_the_findings_in_a_message(self):
        # Issue #101: each finding in a message stays in the orchestrator's session to the end of the run.
        sends = re.compile(r"\b[Ss]ends? (?:back )?(?:only )?(?:(?:the|them|its|all|each) )?"
                           r"(?:open )?(?:P0 and P1 )?findings?\b"
                           r"|sent you the findings|findings back")
        for bad in ("Send the open findings to the builder", "sends findings", "send each open P0 and P1 finding"):
            self.assertTrue(sends.search(bad), bad)
        for path in CALLERS + [GATE, PLUGIN / "docs" / "FILES.md", PLUGIN / "docs" / "README.md",
                               PLUGIN / "scripts" / "handback.py"]:
            with self.subTest(path=path.name):
                self.assertIn("the path of the gate report", flat(path))
                self.assertEqual(sends.findall(flat(path)), [])

    def test_the_orchestrator_gives_the_builder_paths(self):
        for path in ORCHESTRATORS:
            with self.subTest(path=path.name):
                text = flat(path)
                self.assertIn('and put no finding of the two reviews in the message: "The gate report is '
                              '`<path of the gate report>`', text)
                self.assertIn('Send the builder the message of phase 2 that starts with "The gate report is". Do not open '
                              "the findings files", text)
                self.assertIn('with "No judging review ran, so there is no gate report."', text)
                self.assertIn("make the judging call again one time on the same head", text)
                self.assertIn("When it again does not finish, send no message: record the builder's line with step 5 "
                              "(`record-missing`, without `--complete`), and set the group to `blocked` with the lens, "
                              "its error and the path of the gate report. Then switch the session back", text)
                self.assertIn("make this call again one time on the same head, before you send the builder a "
                              "message or run the check. This retry does not count as a third judging run", text)
                self.assertIn('"the record has no entry for the lens <judging lens>" never goes to the builder', text)
                self.assertIn("<When you found something with the review rule files: one line for each finding", text)
                self.assertIn('"Fix only the open P0 and P1 findings of the last section, and the lines below"', text)
                self.assertIn("each of your own lines from the review rule files that you did not send", text)

    def test_no_file_names_a_skill_outside_the_plugin_and_its_requires_list(self):
        own = {path.parent.name for path in SKILLS.glob("*/SKILL.md")}
        allowed = own | REQUIRED | FORBIDDEN | BUILT_IN
        for path in text_files() + [GATE]:
            with self.subTest(path=str(path.relative_to(ROOT))):
                self.assertEqual(sorted(set(COMMAND.findall(path.read_text(encoding="utf-8"))) - allowed), [])

    def test_the_gate_skill_names_only_its_own_requires_list(self):
        text = GATE.read_text(encoding="utf-8")
        requires = text.split("## Requires", 1)[1].split("\n## ", 1)[0]
        for name in sorted(set(COMMAND.findall(text)) - {"ba-orchestration-gate"}):
            with self.subTest(name=name):
                self.assertIn("`/%s`" % name, requires)

    def test_the_orchestrator_runs_the_judging_reviews_a_second_time(self):
        # Issues #83 and #85. The refusal words come from gate_record.py, the size limit from the gate skill.
        words = "no lens looked at this commit"
        limit = ("add a code file, change more than about 50 lines of code, or change a public contract "
                 "(a skill name, a file format, a schema field)")
        self.assertIn(words, (PLUGIN / "scripts" / "gate_record.py").read_text(encoding="utf-8"))
        self.assertIn(limit, flat(GATE))
        self.assertIn("it makes the judging call a second time", flat(GATE))
        self.assertIn("run the judging call a second time", flat(RUN))
        for path in (GATE, RUN):  # A run that was prepared before 0.11.2 has no such bullet.
            self.assertIn("the run was prepared before 0.11.2: run no second judging call", flat(path), path.name)
        for path in ORCHESTRATORS:
            with self.subTest(path=path.name):
                text = flat(path)
                self.assertIn("**The judging reviews, a second time.**", text)
                self.assertIn('each `refused:` line has the words "%s". Only a review clears that line' % words, text)
                self.assertIn("first look for the large fix round of the next bullet, then open the pull request", text)
                self.assertIn("Exit 2, a check that then still refuses, or no fix round left", text)
                self.assertIn("log --no-merges --stat --summary", text)
                self.assertIn('has the words "%s", send no line to the builder' % words, text)
                self.assertIn(limit, text)
                self.assertIn("This case counts one time for each group", text)
                self.assertIn("reviewed by the builder's lens only", text)
                self.assertIn("second judging run on <head>, <n> findings left for the owner", text)
                self.assertIn("run the gate at the top level on <head> with base:<base branch> lenses:judging run:", text)
                self.assertIn("run the judging call of builder rule 5 again on the pushed head", text)
                self.assertIn("do not run the judging call a third time", text)

    def test_every_copy_of_the_check_rule_asks_for_a_lens_on_that_commit(self):
        # Issue #85: a record that holds only reviews of earlier commits does not pass.
        copies = [ROOT / "ORCHESTRATION.md", PLUGIN / "README.md", PLUGIN / "docs" / "FILES.md",
                  PLUGIN / "scripts" / "gate_record.py", GATE, RULES]
        for path in copies:
            with self.subTest(path=path.name):
                text = flat(path)
                self.assertIn("one lens or more ran on that commit", text)
                self.assertNotRegex(text, r"one lens or more ran(?! on that commit)")

    def test_the_templates_give_the_run_folder_as_a_full_path(self):
        long_form = "<orchestration folder>/<project>/<run folder>"
        self.assertIn("run:" + long_form, flat(RULES))
        for path in [RULES] + ORCHESTRATORS:
            # Each record check, not only one command of the file.
            runs = re.findall(r'gate_record\.py" check [^`]*?--run "([^"]*)"', flat(path))
            self.assertEqual(set(runs), {long_form}, path.name)
            self.assertNotIn("run:<run folder>", flat(path), path.name)

    def test_the_gate_scripts_never_come_from_the_run_folder(self):
        # Issue #85: each helper of a run can write in tools/scripts of the run folder.
        self.assertIn("`<scripts>` is always `${CLAUDE_PLUGIN_ROOT}/scripts`, the folder of the installed plugin, "
                      "also when `run:` is given. Never use `<run folder>/tools/scripts`", flat(GATE))
        self.assertNotIn("the scripts come from `tools/scripts/`", flat(GATE))
        self.assertIn("If it shows the words `${CLAUDE_PLUGIN_ROOT}` with the dollar sign", flat(GATE))
        for path in [RULES] + ORCHESTRATORS:
            with self.subTest(path=path.name):
                text = flat(path)
                self.assertIn('python3 "<plugin scripts>/gate_record.py" check', text)
                self.assertNotIn("tools/scripts/gate_record.py", text)
                self.assertIn("`<plugin scripts>` is the `scripts` folder of the installed plugin", text)
        self.assertIn("`<plugin scripts>` in the run rules is `${CLAUDE_PLUGIN_ROOT}/scripts`", flat(RUN))

    def test_a_run_of_before_0_8_25_does_not_check_with_the_copy(self):
        self.assertIn("run the record check with `${CLAUDE_PLUGIN_ROOT}/scripts/gate_record.py` in its place", flat(RUN))
        self.assertIn("run the check with `<scripts>/gate_record.py` in its place", flat(GATE))

    def test_a_gate_run_for_the_owner_names_the_judging_lenses(self):
        # The default lenses:all runs /cubic-loop, also when the run waives it.
        for path in [GATE, RUN] + ORCHESTRATORS:
            with self.subTest(path=path.relative_to(SKILLS)):
                calls = re.findall(r'run the gate at the top level on <head> with ([^"]*)"', flat(path))
                self.assertEqual(len(calls), 1)
                self.assertIn("base:<base branch> lenses:judging run:", calls[0])

    def test_the_gate_and_run_skills_name_the_waived_lenses_in_that_call(self):
        for path in (GATE, RUN):
            with self.subTest(path=path.relative_to(SKILLS)):
                text = flat(path)
                self.assertIn("Add `skip:<lens>=<reason>` to that text for a judging lens that `DECISIONS.md` waives",
                              text)
                self.assertIn("When it waives each judging lens, name no gate call", text)

    def test_the_orchestrator_checks_the_new_head_and_the_new_base(self):
        for path in ORCHESTRATORS:
            with self.subTest(path=path.name):
                text = flat(path)
                self.assertIn("After its push, run the fetch again and then the check", text)
                self.assertIn("Run the fetch and the record check again: when the builder pushed", text)
                self.assertIn("A lens that `DECISIONS.md` waives does not have to run. The commits", text)
                second = text.split("**The judging reviews, a second time.**", 1)[1]
                self.assertIn("does not start at the base (the base moved), run the judging call again first", second)
                self.assertIn("with `--patch` in place of `--stat --summary`", second)

    def test_the_record_check_looks_at_the_pushed_commit_and_the_base(self):
        # The full refspecs: a clone of one branch has no origin/<other branch> after a plain fetch.
        fetch = " ".join('"+refs/heads/<%s branch>:refs/remotes/origin/<%s branch>"' % (name, name)
                         for name in ("group", "base"))
        for path in [RULES] + ORCHESTRATORS:
            with self.subTest(path=path.name):
                self.assertRegex(flat(path), "fetch origin " + re.escape(fetch) + r'` and (?:then )?the record check: '
                                             r'`[^`]*gate_record\.py" check [^`]*--commit "origin/<group branch>" '
                                             r'--base "origin/<base branch>"`')

    def test_rule_5_holds_each_gate_call_with_every_argument(self):
        rules = RULES.read_text(encoding="utf-8").split("## Rules for a builder", 1)[1]
        rule = re.search(r"^5\. .*?(?=^6\. )", rules, re.M | re.S).group(0)
        calls = [dict(part.split(":", 1) for part in re.split(r" (?=[a-z]+:)", call))
                 for call in re.findall(r"`/ba-orchestration-gate ([^`]*)`", rule)]
        run = "<orchestration folder>/<project>/<run folder>"
        every = {"worktree": "<worktree>", "base": "<base branch>", "plan": "<the group's plan file>", "run": run}
        report = run + "/reports/<group>-gate.md"
        self.assertEqual(calls, [
            dict(every, worktree="<the builder's worktree>", mode="full", lenses="judging", report=report),
            dict(every, mode="full", lenses="cubic-loop"),
            dict(every, mode="new-commits", lenses="cubic-loop"),
            dict(every, mode="full", lenses="all", report=report)])
        self.assertIn("Add `skip:<lens>=<reason>` to each call for a lens that", rule)

    def test_the_other_files_point_to_the_calls_of_rule_5(self):
        for path in [one for one in CALLERS if one != RULES] + [PLUGIN / "docs" / "FILES.md", GATE]:
            with self.subTest(path=path.name):
                self.assertRegex(flat(path), "[Bb]uilder rule 5")
                self.assertEqual(re.findall(r"`/ba-orchestration-gate [^`]*`", flat(path)), [])

    def test_a_subagent_runs_the_author_self_check_before_its_first_return(self):
        for path in (RULES, TEMPLATES / "BRIEF.md", PLUGIN / "agents" / "ba-builder.md"):
            with self.subTest(path=path.name):
                self.assertIn("the project's author self-check", flat(path))

    def test_the_hook_example_reads_the_command_only(self):
        script = (PLUGIN / "README.md").read_text(encoding="utf-8").split("```sh\n#!/bin/sh\n", 1)[1].split("```", 1)[0]
        with tempfile.TemporaryDirectory() as folder:
            record = Path(folder) / "gate_record.py"
            record.write_text("import sys\nprint('refused: made up')\nsys.exit(1)\n", encoding="utf-8")
            script = re.sub(r'GATE_RECORD=.*', 'GATE_RECORD="%s"' % record, script)
            words = "gh pr " + "create"
            for tool_input, code, line in (
                    ({"command": words + " --base main --fill"}, 2, "made up"), ({"command": "git status"}, 0, ""),
                    ({"command": words + " --fill"}, 2, "Name the base"),
                    ({"command": words + " --base dev"}, 2, "Name the base"),
                    ({"command": words + " --base main -B dev"}, 2, "one time"),
                    ({"command": "git status", "description": "Before " + words}, 0, "")):
                with self.subTest(tool_input=tool_input):
                    result = subprocess.run(["sh", "-c", script], input=json.dumps({"tool_input": tool_input}),
                                            capture_output=True, text=True)
                    self.assertEqual(result.returncode, code, result.stderr)
                    self.assertIn(line, result.stderr)

    def test_the_orchestrator_skips_only_a_waived_judging_review(self):
        for path in ORCHESTRATORS:
            with self.subTest(path=path.name):
                self.assertIn("Add `skip:<lens>=<reason>` for a judging review that `DECISIONS.md` waives. Add no "
                              "`skip:` for `cubic-loop`", flat(path))
        self.assertIn("Give `skip:` only for a lens that nobody runs for this head", flat(GATE))

    def test_the_gate_skill_reads_the_lens_list_from_the_config_script(self):
        text = flat(GATE)
        self.assertIn('ba_config.py" run-settings --run "<run folder>"', text)
        self.assertIn('ba_config.py" run-settings --cwd "<main checkout>"', text)
        steps = GATE.read_text(encoding="utf-8").split("\n## Steps\n", 1)[1].split("\n## ", 1)[0]
        step_5 = re.search(r"^5\. .*?(?=^6\. )", steps, re.M | re.S).group(0)
        step_5_flat = " ".join(step_5.split())
        for words in ("Run only the lenses of the list", "at its place among the judging lenses",
                      "when `/cubic-loop` is in the list, run it and write the record again"):
            self.assertIn(words, step_5_flat)
        self.assertIsNone(re.search(r"^\s*4\.", step_5, re.M))

    def test_a_run_of_an_older_version_keeps_its_own_rules(self):
        for path in (RUN, PLUGIN / "agents" / "ba-builder.md"):
            self.assertIn("prepared with an older version", flat(path), path.name)


if __name__ == "__main__":
    unittest.main()
