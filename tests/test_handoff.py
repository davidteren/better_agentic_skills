"""Check the handoff file of a run: the form, the copy, and the rules that tell the orchestrator to write it."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from script_loader import ROOT, load_script  # noqa: E402

runstate = load_script("runstate")

SKILLS = ROOT / "plugins" / "ba-orchestration" / "skills"
TEMPLATES = SKILLS / "ba-orchestration-prepare" / "references" / "templates"
FORM = TEMPLATES / "HANDOFF.md"
RUN_SKILL = SKILLS / "ba-orchestration-run" / "SKILL.md"
STATUS_SKILL = SKILLS / "ba-orchestration-status" / "SKILL.md"
PREPARE_SKILL = SKILLS / "ba-orchestration-prepare" / "SKILL.md"
RUN_FILES = [TEMPLATES / "ORCHESTRATOR.main-branch.md", TEMPLATES / "ORCHESTRATOR.integration-branch.md"]
RULE_START = "- `HANDOFF.md` in the run folder lets a new session finish the run"
SHOW = 'tools/scripts/ba_config.py show --cwd "<project folder>"'


def flat(path):
    return " ".join(path.read_text(encoding="utf-8").split())


def lines(path):
    return [line for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


class FormTest(unittest.TestCase):
    def test_first_the_three_lines_and_last_the_start_prompt(self):
        form = lines(FORM)
        self.assertTrue(form[0].startswith("# ") and form[0].endswith(": handoff"), form[0])
        for line, label in zip(form[1:4], ("What this is", "What we finished", "What you do next")):
            self.assertTrue(line.startswith("- **%s:** " % label), line)
        self.assertEqual(form[-1], "/ba-orchestration-run <orchestration folder>/<project>/<run folder>")
        self.assertIn("Write complete only when a new start of the run has nothing to do", flat(FORM))

    def test_no_new_session_while_the_old_one_runs(self):
        self.assertIn("If it says running and the time above is at most %d minutes ago, start no session"
                      % (runstate.STALE_SECONDS // 60), flat(FORM))

    def test_what_must_happen_first_comes_before_the_start(self):
        text = FORM.read_text(encoding="utf-8")
        marker = 'starts with "Before the next start:"'
        self.assertIn('Start the line with "Before the next start:"',
                      text.split("\n## What needs the owner\n")[1].split("\n## ")[0])
        for section in ("Steps left", "Start a new session"):
            self.assertIn(marker, text.split("\n## %s\n" % section)[1].split("\n## ")[0], section)

    def test_the_sections_and_their_order(self):
        text = FORM.read_text(encoding="utf-8")
        places = [text.index("\n## %s\n" % name) for name in (
            "State of each group", "Steps left", "What needs the owner", "Hard stops", "Take over the run",
            "Start a new session")]
        self.assertEqual(places, sorted(places))

    def test_it_says_how_a_new_session_takes_over_the_lock(self):
        text = flat(FORM)
        for phrase in ("tools/scripts/runstate.py status", "takes over a stale lock by itself",
                       "Never delete `LOCK`", "%d minutes" % (runstate.STALE_SECONDS // 60),
                       "does not need the old session, its chat or its account"):
            self.assertIn(phrase, text)


class RulesTest(unittest.TestCase):
    def test_the_run_skill_copies_the_form_and_the_prepare_skill_does_not(self):
        self.assertIn('references/templates/HANDOFF.md" "<run folder>/tools/HANDOFF.md"',
                      RUN_SKILL.read_text(encoding="utf-8"))
        self.assertIn("Do not copy `RETRO.md` or `HANDOFF.md`", flat(PREPARE_SKILL))
        self.assertNotIn("templates/HANDOFF.md", PREPARE_SKILL.read_text(encoding="utf-8"))

    def test_the_run_skill_says_when_and_in_which_order(self):
        text = flat(RUN_SKILL)
        for phrase in ("## The handoff",
                       'At the same moments, write `HANDOFF.md` again ("The handoff").',
                       'Write `WORKLIST.md` first, then the stop block, then `HANDOFF.md` ("The handoff"), then '
                       "release the lock.",
                       'then the `handoff` setting ("The handoff").',
                       SHOW, "`handoff: false`: write no `HANDOFF.md`", "Not current:", "Delete nothing.",
                       "it does not stop the run", "Then write `HANDOFF.md` one time", "do not write `HANDOFF.md`",
                       "write `HANDOFF.md` between the two"):
            self.assertIn(phrase, text)

    def test_no_state_line_after_the_last_handoff(self):
        self.assertIn("Add no line to `STATE.md` after that: `runstate.py status` shows a `HANDOFF.md` that is older than "
                      "`STATE.md` as old. If you must add one, write `HANDOFF.md` again, "
                      "unless the setting `handoff` is `false`.", flat(RUN_SKILL))

    def test_the_status_skill_shows_the_handoff_file(self):
        text = flat(STATUS_SKILL)
        for phrase in ("Say its age, or that there is none.", "A line with `-> old` means",
                       "With no `handoff:` line, the setting `handoff` is `false`: say nothing about the file.",
                       "None of these lines makes a run unhealthy.",
                       "With a `fresh` lock that is normal:", "so do not say that it is old. With any other lock line, say",
                       "Say nothing about a missing file when the run has not started, or when the run folder has no `tools/HANDOFF.md`",
                       "3. The handoff file: its age"):
            self.assertIn(phrase, text)

    def test_both_run_files_hold_the_same_rule(self):
        rules = []
        for path in RUN_FILES:
            found = [line for line in lines(path) if line.startswith(RULE_START)]
            self.assertEqual(len(found), 1, path.name)
            rules.append(found[0])
            for phrase in ("Then write `HANDOFF.md` one last time",
                           '"Run state" says complete only when a new start of the run has nothing to do, now or later.',
                           "when a group ends as `parked`, `waiting`, `blocked`, `blocked: review-loop` or "
                           "`pr-open #N (not verified: model <model> refused)`",
                           'A group whose row says "final" does not count',
                           'start each line that must come first with "Before the next start:"'):
                self.assertIn(phrase, flat(path), path.name)
        self.assertIn("when the run took the merge-refused exit", flat(TEMPLATES / "ORCHESTRATOR.integration-branch.md"))
        self.assertEqual(rules[0], rules[1])
        for phrase in ("tools/HANDOFF.md", "first the three handoff lines, last the start prompt", SHOW,
                       "then the release of the lock", "you do not hold the lock", "one time at each start", "With `false`, write no",
                       "Add no line to `STATE.md` after that:",
                       "If you must add one, write `HANDOFF.md` again, unless the setting `handoff` is `false`."):
            self.assertIn(phrase, rules[0])


if __name__ == "__main__":
    unittest.main()
