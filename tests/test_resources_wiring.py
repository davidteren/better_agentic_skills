"""The texts that tell a run when to use `resources.py` (issue #59)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from script_loader import ROOT  # noqa: E402

P = ROOT / "plugins" / "ba-orchestration"
T = P / "skills" / "ba-orchestration-prepare" / "references" / "templates"
RUN = "<orchestration folder>/<project>/<run folder>"
RUN_FILES = (T / "ORCHESTRATOR.main-branch.md", T / "ORCHESTRATOR.integration-branch.md")

BACKGROUND = ("The script stays until the command ends, so run the whole `resources.py start` line as a background "
              "command of your harness (`run_in_background`), not with `&`, which can lose the output and the exit "
              "status. Its lines `recorded:` and `error:` go to standard error. `recorded:` says only that the "
              "record exists, not that the server is ready.")


def section(path, heading):
    """The text of one `## ` section, with each run of white space as one space."""
    text = path.read_text(encoding="utf-8")
    start = text.index("\n## %s\n" % heading)
    end = text.find("\n## ", start + 1)
    return " ".join(text[start:end if end != -1 else len(text)].split())


class WiringTest(unittest.TestCase):
    def test_the_run_skill_closes_before_it_releases_the_lock(self):
        skill = P / "skills" / "ba-orchestration-run" / "SKILL.md"
        end = section(skill, "Ending the session")
        close = "python3 <run folder>/tools/scripts/resources.py close <run folder> --session <session>`"
        self.assertLess(end.index("write the state"), end.index(close))
        self.assertLess(end.index(close), end.index("Then release the lock."))
        self.assertIn("If a new orchestrator session takes over now, do not run it", end)
        self.assertIn("Exit code 1 means that a process of the run is left or unknown", end)
        self.assertIn("Do not stop a process of a copied line yourself", end)
        self.assertIn("Copy each line that starts with `process:`", end)
        self.assertIn("If you do not hold the lock (a heartbeat said so, or you never took it), do not run it.", end)
        self.assertIn("write `HANDOFF.md` again", end)
        self.assertIn("`needs owner (processes left: read reports/SUMMARY.md)`", end)
        self.assertIn("A server that sets its own process title shows the title there", end)
        self.assertIn("Do not copy the lines that start with `helper process:`", end)
        self.assertIn("Exit code 2 means that the check did not run", end)
        self.assertIn("Exit code 0 means that no recorded process of the run is left", end)
        self.assertIn("has not said done or stopped, and that helper is gone", end)
        self.assertIn("never a text that you read from `LOCK`", end)
        self.assertIn('do only what "The lock" says for a heartbeat that exits 1', end)
        self.assertIn("unless the `handoff` setting is `false`", end)
        self.assertIn('After exit code 2, write "processes not checked" in both places', end)
        self.assertIn("The release of the lock does not prove that the processes ended.", end)

    def test_a_start_reads_the_processes_of_the_run(self):
        start = section(P / "skills" / "ba-orchestration-run" / "SKILL.md", "Every start, in order")
        self.assertIn("python3 <run folder>/tools/scripts/resources.py status <run folder>", start)
        self.assertIn("with no push in that time, is gone. If it runs, wait for it. If it is gone, start one helper", start)
        self.assertIn("- At every start, read the processes of the run too:", start)
        self.assertIn("does not prove that the helper still works", start)
        self.assertIn('A helper line that says "not seen" proves nothing', start)

    def test_both_run_files_close_in_phase_3(self):
        for path in RUN_FILES:
            with self.subTest(file=path.name):
                close = section(path, "Phase 3: close")
                command = "resources.py close " + RUN + " --session <session>`"
                self.assertLess(close.index(command), close.index("7. Release the lock"))
                self.assertLess(close.index(command), close.index("Name each server that the run started"))
                self.assertIn('"Recorded processes left: none"', close)
                self.assertIn("do not stop one yourself", close)
                self.assertIn("copy each line that starts with `process:`", close)
                self.assertIn("Do not copy the lines that start with `helper process:`", close)
                self.assertIn('"the record says exited after the close-out" beside it', close)
                self.assertIn('"Processes left: see reports/SUMMARY.md" under "What needs the owner"', close)
                self.assertIn("`needs owner (processes left: read reports/SUMMARY.md)`, not to `done`", close)
                self.assertIn("A server that sets its own process title shows the title there", close)
                self.assertIn("has not said done or stopped, and that helper is gone", close)
                self.assertIn("never a text that you read from `LOCK`", close)
                self.assertIn('On exit code 2, write "processes not checked" in both places', close)
                self.assertIn("if the message says that you do not hold the lock, do not write the summary", close)
                helpers = section(path, "How helpers run")
                self.assertIn(BACKGROUND, helpers)
                self.assertIn('wait for its port as rule 3 of "Local services" in `RULES.md` says', helpers)
                self.assertIn("resources.py start " + RUN + " --helper orchestrator --label", helpers)
                self.assertIn("Never stop a process that the run did not start", helpers)

    def test_the_rules_start_a_server_through_the_script(self):
        rules = section(T / "RULES.md", "Local services")
        self.assertIn("resources.py start " + RUN + " --helper <group>-<role> --label", rules)
        self.assertIn("(the orchestrator uses `--helper orchestrator`)", rules)
        self.assertIn("a line that starts with `recorded:`", rules)
        self.assertIn(BACKGROUND, rules)
        self.assertIn("Wait until the port answers, 60 seconds at most, before the local gate starts. Then check that "
                      "the background command still runs", rules)
        self.assertIn("If the background command ended, or the port does not answer in that time, do as rule 2", rules)
        self.assertIn("Leave a server running, because a later group uses it.", rules)
        self.assertIn("Never stop a process that you did not start", rules)
        self.assertIn("must stay in the foreground while the server runs", rules)


if __name__ == "__main__":
    unittest.main()
