"""Check that a run records the service versions of CI and names a matching local server (issue #46)."""

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "ba-orchestration"
PREPARE = PLUGIN / "skills" / "ba-orchestration-prepare" / "SKILL.md"
TEMPLATES = PREPARE.parent / "references" / "templates"
RUN_FILES = (TEMPLATES / "ORCHESTRATOR.main-branch.md", TEMPLATES / "ORCHESTRATOR.integration-branch.md")


def flat(text):
    return " ".join(text.split())


def section(path, heading):
    text = path.read_text(encoding="utf-8")
    return flat(text.split("\n## " + heading, 1)[1].split("\n## ", 1)[0])


class LocalServicesTest(unittest.TestCase):
    def test_rules_template_has_the_section(self):
        rules = section(TEMPLATES / "RULES.md", "Local services")
        for text in ("the version CI uses and the local version (of the server that the local gate connects to)",
                     "When the two differ, or the local version is not known,",
                     '"CI services: not known, <why>"',
                     "Each local gate of the run uses the matching local server when a line names one.",
                     "Start the server only with the command on that line, on the port on that line.",
                     "Run each local gate command with the setting on that line",
                     "If the line has no setting, do not start the server: do as rule 2 says.",
                     "Use it only when it is the version CI uses.",
                     "Install nothing, and pull no image.",
                     "use the project's own setting, never the setting on that line.",
                     'If no local server answers, write "none" as the local version, and name the tests',
                     '"Local gate version: <service>: local <version or not known>, CI <version>"',
                     'under "Servers started": the command, the port and the command that stops it',
                     '"Servers started: none"',
                     'to `STATE.md`, each one starting with "summary:"'):
            self.assertIn(text, rules, text)

    def test_the_section_is_above_the_project_rules(self):
        rules = (TEMPLATES / "RULES.md").read_text(encoding="utf-8")
        self.assertLess(rules.index("## Triage file (builder)"), rules.index("## Local services"))
        self.assertLess(rules.index("## Local services"), rules.index("<project rules:"))

    def test_prepare_reads_the_ci_config_and_installs_nothing(self):
        steps = section(PREPARE, "Steps")
        for text in ("**CI services.** Read the CI config",
                     "with a command that only reads",
                     "The local version is the version of the server that the local gate connects to.",
                     'the local version is "version not known", not a match',
                     "Install nothing, pull no image and start no server.",
                     "Do not guess a version.",
                     "its port, the setting that points the local gate at that port and its stop command to the line",
                     'Fill "Local services" in `RULES.md` from the CI services of step 1'):
            self.assertIn(text, steps, text)

    def test_builder_brief_points_to_the_section(self):
        sources = section(TEMPLATES / "BRIEF.md", "3. Tools and sources")
        self.assertIn('<Builder: the services for the local gate: "Local services" in `RULES.md`.', sources)
        self.assertIn("Install nothing.>", sources)
        self.assertIn("the command, the port and the gate setting of a matching local server", sources)

    def test_summary_names_each_server_the_run_started(self):
        for path in RUN_FILES:
            with self.subTest(file=path.name):
                close = section(path, "Phase 3: close")
                self.assertIn('Name each server that the run started: read "Servers started" in each '
                              "`reports/<group>.md`.", close)
                self.assertIn("the command that stops it", close)
                self.assertIn('"<group>: servers not reported"', close)
                self.assertIn('Read also the lines of `STATE.md` that start with "summary:"', close)
                self.assertIn('Copy each "Local gate version" line with its group', close)

    def test_the_gate_of_the_orchestrator_follows_the_section(self):
        close = section(TEMPLATES / "ORCHESTRATOR.integration-branch.md", "Phase 3: close")
        self.assertIn('Follow "Local services" in `RULES.md`.', close)


if __name__ == "__main__":
    unittest.main()
