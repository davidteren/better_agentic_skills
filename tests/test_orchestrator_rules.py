"""Check the orchestrator's own rules: who writes the close, builder count, second plan check, trial merge."""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import script_loader  # noqa: E402,F401  (turns off git trace2 for the temp repositories)

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "ba-orchestration"
TEMPLATES = PLUGIN / "skills" / "ba-orchestration-prepare" / "references" / "templates"
RUN = PLUGIN / "skills" / "ba-orchestration-run" / "SKILL.md"
MAIN = TEMPLATES / "ORCHESTRATOR.main-branch.md"
INTEGRATION = TEMPLATES / "ORCHESTRATOR.integration-branch.md"


def section(path, heading):
    text = path.read_text(encoding="utf-8")
    return " ".join(text.split("\n## " + heading, 1)[1].split("\n## ", 1)[0].split())


class OrchestratorRulesTest(unittest.TestCase):
    def test_the_orchestrator_writes_the_close(self):
        for path in (MAIN, INTEGRATION):
            with self.subTest(file=path.name):
                close = section(path, "Phase 3: close")
                self.assertIn("You write `reports/SUMMARY.md` and `reports/RETRO.md` yourself, one write each.", close)
                self.assertIn("A helper may draft the text", close)
                self.assertIn("It writes neither file", close)
                self.assertIn("add no `runs.jsonl` line", close)
                self.assertIn("If the run cap is passed, start no helper", close)
                self.assertIn('add one line to `STATE.md` that starts with "summary:"', close)
        run = section(RUN, "The run\n")
        self.assertIn("a helper may draft the text", run)
        self.assertIn("The orchestrator writes the two files itself, one write each.", run)

    def test_every_running_builder_counts(self):
        for path, cap, hold in (
                (MAIN, "Run at most two builders at the same time", "Hold the start or the resume if two run."),
                (INTEGRATION, "One builder at a time.", "Hold the start or the resume if one runs.")):
            with self.subTest(file=path.name):
                build = section(path, "Phase 2: build")
                self.assertIn(cap, build)
                self.assertIn("Count every running builder before you start or resume one: first builds, "
                              "fix rounds, resumed builders", build)
                self.assertIn(hold, build)
        self.assertIn("its group keeps the turn: start no builder for another group until this group is `merged`, "
                      "`blocked`, `blocked: review-loop` or final.",
                      section(INTEGRATION, "Phase 2: build"))

    def test_a_revised_plan_is_checked_again(self):
        for path in (MAIN, INTEGRATION):
            with self.subTest(file=path.name):
                plan = section(path, "Phase 1: plan")
                self.assertIn('After a "Revise first" verdict, run the plan check again on the revised plan. '
                              "Build a group only when its status is `plan-go` and its last plan check does not "
                              'say "Revise first".', plan)
                self.assertIn('"plan re-check <n>: <group>"', plan)
                self.assertIn('still says "Revise first" or is still missing after two re-checks that you sent, '
                              'set `plan-no-go`', plan)
                self.assertIn("Count those lines for each group. The planner's own second check (planner rule 9) "
                              "is not in this count.", plan)
                build = section(path, "Phase 2: build")
                self.assertIn('If it says "Revise first", or if it is missing, set the group back to `planning`', build)
                self.assertIn('remove the "waits for" note and set its status from its plan and its planner rows in '
                              '"Parked", in the order that "Parked groups", item 5, gives.', build)
                self.assertIn('a plan check that says "Revise first": the group keeps `planning`',
                              section(path, "How helpers run"))
        self.assertIn('the verdict is `no-go` or the plan check does not say "Revise first"', section(RUN, "Every start, in order"))
        self.assertIn('If its verdict is "Revise first", run it once more on the revised plan.',
                      section(TEMPLATES / "RULES.md", "Rules for a planner"))


TRIAL_RULES = {
    "shared": (
        "The clone takes the `core.sshCommand` of the checkout, if there is one. Never print that setting",
        "After step 1 and before step 2, test",
        "The trial pushes nothing, writes nothing on GitHub and fixes nothing on a branch.",
        "A pull request in a stack comes after the one it is based on.",
        "- Order: take each open pull request of the run.",
        'names each one in its "Status" cell in `WORKLIST.md`, the lowest of the stack first.',
        "`gh pr view <number> --repo <owner>/<repo> --json headRefName,headRefOid`",
        'merge --no-ff --no-edit "<head commit>"',
        "A branch name or a file name can hold shell code, also inside double quotes: never put one in a command.",
        "Then run `git add -u` and `git commit --no-edit` in the clone.",
        'write "not merged" and the error, leave out that pull request and each one that is based on it, and go on',
        "Solve a conflict only when both changes can stay",
        'write "not solved", and leave out that pull request and each one that is based on it.',
        "Run the project's full local gate once in it, after the last merge.",
        "In this case too, remove `<trial folder>` if `mktemp` made it, and nothing else.",
        'the first line is "Trial merge: not run, <why>".',
        'Follow "Local services" in `RULES.md`. If it fails, write the names of the failed tests.',
        'Then remove `<trial folder>`, and nothing else.',
        'write "Trial merge: not run, <why>" and go on.',
        "The trial never blocks the close.",
        'write the result under the heading "## Suggested merge order" of the summary.',
        "`1. #<number> <title>`",
        "`Conflicts:` one line for each. Start the line with `#<number> (<branch>)` of the pull request that did not "
        "merge, or with the branch name when it has no pull request. Then write what it conflicts with",
        'write "not tested", never "none".',
        '`Local gate on the merged result:` "passed, with #<numbers>"',
        "The numbers are the pull requests that the result holds.",
        "`Merge method:` a merge commit for each one, never a squash.",
        'a failed gate, and a trial or a gate that a failed command stopped, also in "what else needs <owner name>". In each of these cases, set this run\'s `QUEUE.md` row to '
        "`needs owner (trial merge: read reports/SUMMARY.md)`, not to `done`.",
        'the section "## Suggested merge order" from "The trial merge".',
    ),
    "ORCHESTRATOR.main-branch.md": (
        "A numbered list in the tested order, one line for each pull request",
        "is the head branch of a pull request that is merged into `<main branch>`, the list also holds the merged one, "
        "before the open one: `1. #<number> <title>, already merged`.",
        'The trial does not merge it again, and no "with #<numbers>" names it.',
        'If the trial merged no pull request, run no gate and write "not run, nothing merged".',
        'write "Trial merge: not run, no open pull request"',
    ),
    "ORCHESTRATOR.integration-branch.md": (
        "Then test the last merge.",
        "use the result of step 1 and run no second gate.",
        "A numbered list with one line, for the pull request from `<integration branch>` into `<main branch>`",
        "Put no other pull request in this list.",
        "When the last merge is not solved or not merged, run no gate: there is no merged result",
    ),
}


class TrialMergeTest(unittest.TestCase):
    """The step in Phase 3 that tests the merge order in a scratch clone."""

    def test_both_templates_hold_the_step(self):
        for path in (MAIN, INTEGRATION):
            close = section(path, "Phase 3: close")
            for words in TRIAL_RULES["shared"] + TRIAL_RULES[path.name]:
                with self.subTest(file=path.name, words=words):
                    self.assertIn(words, close)
            after = path.read_text(encoding="utf-8").split("the learn step never blocks the close.", 1)[1]
            self.assertIn("**The trial merge.**", after.split("\n1. ", 1)[0])

    def test_the_owner_merges_with_a_merge_commit(self):
        self.assertIn("for each pull request, never a squash: the trial merge tested only merge commits",
                      section(MAIN, "After the run (the owner)"))
        self.assertIn("merge it with a merge commit.", section(INTEGRATION, "After the run (the owner)"))

    def run_line(self, line, names=()):
        for name, value in dict(names).items():
            line = line.replace("<%s>" % name, str(value))
        self.assertNotIn("<", line, "a placeholder that the test does not know")
        return subprocess.run(["sh", "-c", line], capture_output=True, text=True, env=self.env)

    def test_the_commands_push_nothing_and_stop_on_a_conflict(self):
        root = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, str(root), True)
        (root / "tmp").mkdir()
        self.env = {**os.environ, "TMPDIR": str(root / "tmp"), "GIT_CONFIG_GLOBAL": os.devnull,
                    "GIT_CONFIG_SYSTEM": os.devnull}
        project = root / "project"

        def git(*args):
            done = subprocess.run(["git", "-c", "user.name=T", "-c", "user.email=t@example.com", "-C", str(project),
                                   *args], capture_output=True, text=True, env=self.env)
            self.assertEqual(done.returncode, 0, done.stderr)
            return done.stdout

        subprocess.run(["git", "init", "--quiet", "--bare", "-b", "main", str(root / "origin.git")], check=True,
                       env=self.env)
        subprocess.run(["git", "clone", "--quiet", str(root / "origin.git"), str(project)], check=True, env=self.env,
                       capture_output=True)
        git("checkout", "-B", "main")
        for branch in ("main", "one", "two"):
            git("checkout", "-B", branch, *([] if branch == "main" else ["main"]))
            (project / "notes.txt").write_text(branch + "\n", encoding="utf-8")
            git("add", "notes.txt")
            git("commit", "-m", branch)
            git("push", "origin", branch)
        git("checkout", "-B", "integration", "main")
        (project / "more.txt").write_text("more\n", encoding="utf-8")
        git("add", "more.txt")
        git("commit", "-m", "integration")
        git("push", "origin", "integration")
        refs = git("ls-remote", "origin")

        for path in (MAIN, INTEGRATION):
            with self.subTest(file=path.name):
                text = path.read_text(encoding="utf-8").split("**The trial merge.**", 1)[1].split("\n1. ", 1)[0]
                block = [line.strip() for line in text.split("```sh\n", 1)[1].split("```", 1)[0].strip().split("\n")]
                # The clone takes the SSH setting of the checkout: none, then one with spaces and quotes.
                setting = "ssh -i '/a key' -o \"BatchMode yes\""
                for value in ("", setting):
                    if value:
                        git("config", "core.sshCommand", value)
                    folder = self.run_line(block[0]).stdout.strip()
                    done = self.run_line(block[1], {"trial folder": folder, "project folder": project})
                    self.assertEqual((done.returncode, done.stdout), (0, ""), done.stderr)
                    shown = self.run_line('git -C "%s/repo" config --local core.sshCommand' % folder)
                    self.assertEqual((shown.returncode, shown.stdout.strip()), (0 if value else 1, value))
                git("config", "--unset", "core.sshCommand")
                made = self.run_line(block[0])
                names = {"trial folder": made.stdout.strip(), "project folder": project, "main branch": "main",
                         "integration branch": "integration"}
                self.assertTrue(names["trial folder"].startswith(str(root / "tmp")), made.stderr)
                for line in block[1:]:
                    done = self.run_line(line, names)
                    self.assertEqual(done.returncode, 0, line + "\n" + done.stderr)
                clone = 'git -C "<trial folder>/repo" '

                def commit_of(name):
                    return self.run_line(clone + "rev-parse " + name, names).stdout.strip()

                start = "origin/main" if path == MAIN else "origin/integration"
                self.assertEqual(commit_of("HEAD"), commit_of(start))
                merge = re.search(r'`(git -C "<trial folder>/repo" merge [^`]*"<head commit>")`', text).group(1)
                one, two = commit_of("origin/one"), commit_of("origin/two")
                files = re.search(r'`(git -C "<trial folder>/repo" diff --name-only [^`]*)`', text).group(1)
                self.assertEqual(self.run_line(merge, {**names, "head commit": one}).returncode, 0)
                self.assertNotEqual(self.run_line(merge, {**names, "head commit": two}).returncode, 0)
                self.assertEqual(self.run_line(files, names).stdout, "notes.txt\n")
                self.assertEqual(self.run_line(clone + "merge --abort", names).returncode, 0)
                # The solution of a conflict, with no file name in a command.
                before = commit_of("HEAD")
                self.assertNotEqual(self.run_line(merge, {**names, "head commit": two}).returncode, 0)
                Path(names["trial folder"], "repo", "notes.txt").write_text("one\ntwo\n", encoding="utf-8")
                for command in ("add -u", "commit --no-edit"):
                    self.assertEqual(self.run_line(clone + command, names).returncode, 0)
                self.assertEqual(commit_of("HEAD^2"), two)
                self.assertEqual(self.run_line(clone + "reset --hard " + before, names).returncode, 0)
                if path == INTEGRATION:
                    last = re.search(r'`(git -C "<trial folder>/repo" merge [^`]*"<commit>")`', text).group(1)
                    switch = re.search(r'`(git -C "<trial folder>/repo" checkout --detach [^`]*)`', text).group(1)
                    same = re.search(r'`(git -C "<trial folder>/repo" diff --quiet [^`]*)`', text).group(1)
                    # First with the merged pull request, then as in a run with no open pull request.
                    for commit, code in ((commit_of("HEAD"), 1), (commit_of("origin/integration"), 0)):
                        self.assertEqual(self.run_line(switch, names).returncode, 0)
                        self.assertEqual(commit_of("HEAD"), commit_of("origin/main"))
                        done = self.run_line(last, {**names, "commit": commit})
                        self.assertEqual(done.returncode, 0, done.stderr)
                        self.assertEqual(self.run_line(same, names).returncode, code)
                pushed = self.run_line(clone + "push origin HEAD:refs/heads/main", names)
                self.assertNotEqual(pushed.returncode, 0)
                self.assertIn("no-push", pushed.stderr)
        self.assertEqual(git("ls-remote", "origin"), refs)


if __name__ == "__main__":
    unittest.main()
