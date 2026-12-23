"""The review gate is one skill. The files that call it name the skill and the record check.

The order of the lenses is in the gate skill only (issue 56, acceptance checks 4 and 6).
"""
import re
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
REQUIRED = {"ce-code-review", "fit-plan-assist", "fit-validate-plan", "fit-review", "cubic-loop"}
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
        places = [text.index(step) for step in
                  ("1. `/ce-code-review`", "2. `/fit-review mode:agent`", "3. `/cubic-loop` in local mode")]
        self.assertEqual(places, sorted(places))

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

    def test_the_templates_give_the_run_folder_as_a_full_path(self):
        long_form = "<orchestration folder>/<project>/<run folder>"
        self.assertIn("run:" + long_form, flat(RULES))
        for path in [RULES] + ORCHESTRATORS:
            self.assertIn(long_form + "/tools/scripts/gate_record.py", flat(path), path.name)
            self.assertNotIn("run:<run folder>", flat(path), path.name)

    def test_the_record_check_looks_at_the_pushed_commit(self):
        for path in [RULES] + ORCHESTRATORS:
            with self.subTest(path=path.name):
                self.assertRegex(flat(path), r'fetch origin "<group branch>"` and (?:then )?the record check: '
                                             r'`[^`]*gate_record\.py" check [^`]*--commit "origin/<group branch>"`')

    def test_every_gate_call_of_a_builder_names_the_base(self):
        calls = {RULES: 3, TEMPLATES / "BRIEF.md": 3, PLUGIN / "agents" / "ba-builder.md": 3, RUN: 1,
                 ORCHESTRATORS[0]: 2, ORCHESTRATORS[1]: 2}
        for path, count in calls.items():
            with self.subTest(path=path.name):
                text = flat(path)
                self.assertGreaterEqual(text.count("`base:<base branch>`"), count)
                # A call with a mode or a lens list says the base just before it.
                for found in re.finditer(r"(?:run|runs) (?:it|the gate|`/ba-orchestration-gate`)(?: there| in its own "
                                         r"worktree)? with `(\w[\w-]*):", text):
                    self.assertEqual(found.group(1), "base", found.group(0))

    def test_the_orchestrator_skips_only_a_waived_judging_review(self):
        for path in ORCHESTRATORS:
            with self.subTest(path=path.name):
                self.assertIn("Add `skip:<lens>=<reason>` for a judging review that `DECISIONS.md` waives. Add no "
                              "`skip:` for `cubic-loop`", flat(path))
        self.assertIn("Give `skip:` only for a lens that nobody runs for this head", flat(GATE))

    def test_a_run_of_an_older_version_keeps_its_own_rules(self):
        for path in (RUN, PLUGIN / "agents" / "ba-builder.md"):
            self.assertIn("prepared with an older version", flat(path), path.name)


if __name__ == "__main__":
    unittest.main()
