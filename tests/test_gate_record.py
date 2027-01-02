"""Check the gate record script (plugins/ba-orchestration/scripts/gate_record.py)."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from script_loader import SCRIPTS  # noqa: E402

SCRIPT = SCRIPTS / "gate_record.py"
CLEAN = "0,0,0,0"


def git(cwd, *args):
    result = subprocess.run(["git", "-c", "init.templateDir=", "-C", str(cwd), *args], capture_output=True, text=True)
    if result.returncode != 0:
        raise AssertionError("%s\n%s" % (" ".join(args), result.stderr))
    return result.stdout.strip()


class Base(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, str(self.root), True)
        self.repo = self.root / "project"
        self.repo.mkdir()
        git(self.repo, "init")
        git(self.repo, "symbolic-ref", "HEAD", "refs/heads/main")
        git(self.repo, "config", "user.email", "test@example.com")
        git(self.repo, "config", "user.name", "Test")
        self.records = self.root / "records"
        self.first = self.commit("one")

    def commit(self, text):
        (self.repo / "readme.txt").write_text(text + "\n", encoding="utf-8")
        git(self.repo, "add", "readme.txt")
        git(self.repo, "commit", "-m", text)
        return git(self.repo, "rev-parse", "HEAD")

    def run_script(self, *args, env=None):
        return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True,
                              env={**os.environ, "XDG_CONFIG_HOME": str(self.root / "no-config"), **(env or {})})

    def write(self, *args, place=None, model="Model A", effort="high", open_now=CLEAN, base="main", mode="full"):
        place = place or ("--dir", str(self.records))
        return self.run_script("write", "--repo", str(self.repo), *place, "--base", base, "--mode", mode,
                               "--open", open_now, "--model", model, "--effort", effort,
                               "--report", "/reports/gate.md", *args)

    def check(self, *args, place=None):
        place = place or ("--dir", str(self.records))
        return self.run_script("check", "--repo", str(self.repo), *place, *args)

    def run_with_lenses(self, lenses):
        """Make a run folder with these review lenses, and return the arguments that name it."""
        run = self.root / "run"
        run.mkdir()
        (run / "WORKLIST.md").write_text("", encoding="utf-8")
        (run / "run-config.yml").write_text("review_lenses: %s\n" % lenses, encoding="utf-8")
        return ("--run", str(run))

    def record(self, commit):
        return json.loads((self.records / (commit + ".json")).read_text(encoding="utf-8"))

    def write_all(self, **kwargs):
        return self.write("--ran", "ce-code-review=0,1,2,0", "--ran", "fit-review=0,0,1,1",
                          "--ran", "cubic-loop=0,0,0,0", **kwargs)


class WriteAndCheckTest(Base):
    def test_a_record_for_the_head_passes_the_check(self):
        result = self.write_all(open_now="0,0,2,1")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("written: %s" % (self.records / (self.first + ".json")), result.stdout)
        record = self.record(self.first)
        self.assertEqual({key: record[key] for key in ("schema_version", "repository", "head", "base", "mode",
                                                        "since", "open", "report")},
                         {"schema_version": 1, "repository": "project", "head": self.first, "base": "main",
                          "mode": "full", "since": None, "open": {"P0": 0, "P1": 0, "P2": 2, "P3": 1},
                          "report": "/reports/gate.md"})
        self.assertEqual(record["branch"], git(self.repo, "rev-parse", "--abbrev-ref", "HEAD"))
        self.assertRegex(record["time"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertEqual(sorted(record["lenses"]), ["ce-code-review", "cubic-loop", "fit-review"])
        lens = record["lenses"]["ce-code-review"]
        self.assertEqual((lens["result"], lens["findings"], lens["head"], lens["model"], lens["effort"]),
                         ("ran", {"P0": 0, "P1": 1, "P2": 2, "P3": 0}, self.first, "Model A", "high"))
        passed = self.check()
        self.assertEqual(passed.returncode, 0, passed.stdout + passed.stderr)
        self.assertIn("passed: %s (full, report /reports/gate.md)" % self.first, passed.stdout)
        self.assertTrue(passed.stdout.startswith("folder: "), passed.stdout)
        self.assertEqual(self.check("--commit", self.first[:10]).returncode, 0)

    def test_the_check_fails_after_a_new_commit(self):
        self.write_all()
        second = self.commit("two")
        third = self.commit("three")
        result = self.check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("refused: no gate record names the commit %s" % third, result.stdout)
        self.assertIn("last-recorded: %s" % self.first, result.stdout)
        self.assertNotIn(second, result.stdout)
        self.assertEqual(self.check("--commit", self.first).returncode, 0)

    def test_the_check_writes_nothing(self):
        result = self.check()
        self.assertEqual(result.returncode, 1)
        self.assertNotIn("last-recorded", result.stdout)
        self.assertFalse(self.records.exists())

    def test_an_open_p0_or_p1_fails_the_check(self):
        self.write_all(open_now="0,1,0,0")
        result = self.check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("findings are open (P1: 1)", result.stdout)
        self.write_all(open_now="2,0,0,0")
        self.assertIn("findings are open (P0: 2)", self.check().stdout)
        self.write_all(open_now="0,0,5,9")
        self.assertEqual(self.check().returncode, 0)

    def test_a_routine_group_passes_with_one_judging_review_and_can_become_full(self):
        """The calls of "Routine and full groups" in RULES.md, in order."""
        place = self.run_with_lenses("ce-code-review, fit-review, cubic-loop\nroutine_lenses: ce-code-review")
        self.write("--ran", "ce-code-review=0,0,1,0", "--skipped", "fit-review=routine group", place=place)
        self.assertIn("no entry for the lens cubic-loop", self.check(place=place).stdout)
        self.commit("the fix")  # the builder applies the finding, and its call runs no lens
        self.write("--since", self.first, "--skipped", "cubic-loop=routine group", place=place)
        unseen = self.check(place=place)
        self.assertEqual(unseen.returncode, 1, unseen.stdout + unseen.stderr)
        self.assertIn("no lens looked at this commit", unseen.stdout)
        self.write("--ran", "ce-code-review=0,0,0,0", place=place)  # the second judging run, on the fix
        passed = self.check(place=place)
        self.assertEqual(passed.returncode, 0, passed.stdout + passed.stderr)
        self.assertIn("skipped: fit-review: routine group", passed.stdout)
        self.assertIn("skipped: cubic-loop: routine group", passed.stdout)
        # The group becomes full: the lenses that were left out now have a real entry.
        self.write("--ran", "fit-review=0,0,0,0", "--ran", "cubic-loop=0,0,0,0", place=place)
        full = self.check(place=place)
        self.assertEqual(full.returncode, 0, full.stdout + full.stderr)
        self.assertNotIn("skipped:", full.stdout)

    def test_two_sessions_add_lenses_to_one_record(self):
        self.write("--ran", "ce-code-review=0,0,1,0", "--ran", "fit-review=0,0,0,0")
        result = self.check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("the record has no entry for the lens cubic-loop", result.stdout)
        self.write("--ran", "cubic-loop=0,0,0,0", model="Model B", effort="medium")
        self.assertEqual(self.check().returncode, 0)
        lenses = self.record(self.first)["lenses"]
        self.assertEqual((lenses["fit-review"]["model"], lenses["fit-review"]["effort"]), ("Model A", "high"))
        self.assertEqual((lenses["cubic-loop"]["model"], lenses["cubic-loop"]["effort"]), ("Model B", "medium"))

    def test_a_head_that_no_lens_looked_at_does_not_pass(self):
        # Issue #85: the judging lenses ran on the first commit, a fix followed, and cubic-loop is waived.
        self.write("--ran", "ce-code-review=0,0,1,0", "--ran", "fit-review=0,0,0,0")
        second = self.commit("two")
        result = self.write("--since", self.first, "--skipped", "cubic-loop=waived in DECISIONS.md", mode="new-commits")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        checked = self.check()
        self.assertEqual(checked.returncode, 1, checked.stdout + checked.stderr)
        self.assertIn("refused: %s: no lens looked at this commit" % second, checked.stdout)
        self.assertNotIn("passed:", checked.stdout)
        self.assertNotIn("no lens ran", checked.stdout)

    def test_a_lens_that_runs_on_that_head_makes_it_pass(self):
        self.write("--ran", "ce-code-review=0,0,1,0", "--ran", "fit-review=0,0,0,0")
        self.commit("two")
        self.write("--since", self.first, "--skipped", "cubic-loop=waived in DECISIONS.md", mode="new-commits")
        self.assertEqual(self.check().returncode, 1)
        self.write("--ran", "ce-code-review=0,0,0,0")
        checked = self.check()
        self.assertEqual(checked.returncode, 0, checked.stdout + checked.stderr)
        self.assertIn("note: fit-review looked at %s, not at this commit" % self.first[:12], checked.stdout)
        self.assertNotIn("note: ce-code-review", checked.stdout)

    def test_since_starts_from_the_lenses_of_an_earlier_record(self):
        self.write("--ran", "ce-code-review=0,2,0,0", "--ran", "fit-review=0,0,0,0", open_now="0,2,0,0")
        second = self.commit("two")
        result = self.write("--since", self.first[:12], "--ran", "cubic-loop=0,0,0,0", model="Model B",
                            effort="medium")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        record = self.record(second)
        self.assertEqual((record["head"], record["since"]), (second, self.first))
        self.assertEqual(record["lenses"]["ce-code-review"]["head"], self.first)
        self.assertEqual(record["lenses"]["ce-code-review"]["model"], "Model A")
        self.assertEqual(record["lenses"]["cubic-loop"]["head"], second)
        checked = self.check()
        self.assertEqual(checked.returncode, 0, checked.stdout)
        for lens in ("ce-code-review", "fit-review"):
            self.assertIn("note: %s looked at %s, not at this commit" % (lens, self.first[:12]), checked.stdout)
        self.assertNotIn("note: cubic-loop", checked.stdout)
        self.assertEqual(self.record(self.first)["open"]["P1"], 2)  # the earlier record did not change

    def test_since_is_refused_without_a_record_or_an_earlier_commit(self):
        second = self.commit("two")
        result = self.write("--since", self.first, "--ran", "cubic-loop=0,0,0,0")
        self.assertEqual(result.returncode, 1)
        self.assertIn("refused: no gate record names the --since commit %s" % self.first, result.stdout)
        self.write_all()
        result = self.write("--head", self.first, "--since", second, "--ran", "cubic-loop=0,0,0,0")
        self.assertEqual(result.returncode, 1)
        self.assertIn("is not an earlier commit of %s" % self.first, result.stdout)
        self.assertFalse((self.records / (self.first + ".json")).exists())

    def test_a_skipped_lens_is_named_with_its_reason(self):
        self.write("--ran", "ce-code-review=0,0,0,0", "--ran", "fit-review=0,0,0,0",
                   "--skipped", "cubic-loop=the cubic command is not installed")
        lens = self.record(self.first)["lenses"]["cubic-loop"]
        self.assertEqual((lens["result"], lens["reason"]), ("skipped", "the cubic command is not installed"))
        self.assertNotIn("findings", lens)
        self.assertEqual(self.check().returncode, 0)
        self.write("--skipped", "ce-code-review=not installed", "--skipped", "fit-review=not installed")
        result = self.check()
        self.assertEqual(result.returncode, 1)
        self.assertIn("no lens ran", result.stdout)

    def test_bad_arguments_write_nothing(self):
        for args in (("--ran", "my-review=0,0,0,0"), ("--ran", "fit-review=0,0"), ("--ran", "fit-review=none"),
                     ("--skipped", "fit-review="), (),
                     ("--ran", "fit-review=0,0,0,0", "--skipped", "fit-review=why"),
                     ("--ran", "fit-review=0,1,0,0", "--ran", "fit-review=0,0,0,0"),
                     ("--skipped", "fit-review=why", "--skipped", "fit-review=other")):
            with self.subTest(args=args):
                result = self.write(*args)
                self.assertEqual(result.returncode, 2, result.stdout)
                self.assertIn("error:", result.stderr)
        self.assertEqual(self.write("--ran", "fit-review=0,0,0,0", open_now="none").returncode, 2)
        self.assertEqual(self.write("--ran", "fit-review=0,0,0,0", effort="huge").returncode, 2)
        self.assertEqual(self.write("--ran", "fit-review=0,0,0,0", "--head", "no-such-commit").returncode, 2)
        self.assertFalse(self.records.exists())

    def test_a_record_that_cannot_be_read_is_an_error(self):
        self.records.mkdir()
        for text in ("{not json", "[]", '{"lenses": {}}'):
            (self.records / (self.first + ".json")).write_text(text, encoding="utf-8")
            result = self.check()
            self.assertEqual(result.returncode, 2, text)
            self.assertIn("error:", result.stderr)

    def test_a_record_of_another_commit_under_this_name_is_an_error(self):
        self.write_all()
        second = self.commit("two")
        shutil.copy(str(self.records / (self.first + ".json")), str(self.records / (second + ".json")))
        result = self.check()
        self.assertEqual(result.returncode, 2, result.stdout)
        self.assertIn("names another head commit: %s" % self.first, result.stderr)

    def edit(self, commit, change):
        record = self.record(commit)
        change(record)
        (self.records / (commit + ".json")).write_text(json.dumps(record), encoding="utf-8")

    def test_a_lens_entry_with_no_result_or_no_reason_fails_the_check(self):
        self.write_all()
        self.edit(self.first, lambda record: record["lenses"]["fit-review"].update(result="planned"))
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("the record has no entry for the lens fit-review", result.stdout)
        self.edit(self.first, lambda record: record["lenses"]["fit-review"].update(result="skipped", reason=" "))
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout)
        self.assertIn("the lens fit-review is skipped with no reason", result.stdout)

    def test_a_record_that_cannot_be_read_is_not_the_last_recorded_one(self):
        self.write_all()
        second = self.commit("two")
        (self.records / (second + ".json")).write_text("{", encoding="utf-8")
        self.commit("three")
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("last-recorded: %s" % self.first, result.stdout)

    def test_a_second_write_keeps_since(self):
        self.write_all()
        second = self.commit("two")
        self.write("--since", self.first, "--ran", "cubic-loop=0,0,0,0")
        self.write("--ran", "fit-review=0,0,0,0")
        self.assertEqual(self.record(second)["since"], self.first)

    def test_an_empty_model_report_or_base_is_an_error(self):
        for flag in ("--model", "--report", "--base"):
            with self.subTest(flag=flag):
                result = self.write("--ran", "fit-review=0,0,0,0", flag, " ")
                self.assertEqual(result.returncode, 2, result.stdout)
                self.assertIn("must not be empty", result.stderr)
        self.assertFalse(self.records.exists())


    def test_a_run_with_another_lens_takes_that_lens_only(self):
        place = self.run_with_lenses("gr-verify")
        refused = self.write("--ran", "cubic-loop=" + CLEAN, place=place)
        self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
        self.assertIn("LENS is one of gr-verify. Got: cubic-loop=", refused.stderr)
        self.assertEqual(self.write("--ran", "gr-verify=" + CLEAN, place=place).returncode, 0)
        result = self.check(place=place)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_the_check_asks_for_each_lens_of_the_run(self):
        place = self.run_with_lenses("gr-verify, cubic-loop")
        self.assertEqual(self.write("--ran", "gr-verify=" + CLEAN, place=place).returncode, 0)
        result = self.check(place=place)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("the record has no entry for the lens cubic-loop", result.stdout)
        self.assertNotIn("fit-review", result.stdout)
        self.assertEqual(self.write("--ran", "cubic-loop=" + CLEAN, place=place).returncode, 0)
        self.assertEqual(self.check(place=place).returncode, 0)


class TimesTest(Base):
    def test_times_are_stored_and_checked(self):
        value = "ce-code-review=2026-01-01T10:00:00Z,2026-01-01T10:05:00Z"
        done = self.write("--ran", "ce-code-review=0,0,0,0", "--time", value)
        self.assertEqual(done.returncode, 0, done.stderr)
        entry = self.record(self.first)["lenses"]["ce-code-review"]
        self.assertEqual((entry["started"], entry["ended"]), ("2026-01-01T10:00:00Z", "2026-01-01T10:05:00Z"))
        for bad in ("ce-code-review=2026-01-01T10:05:00Z,2026-01-01T10:00:00Z", "ce-code-review=10:00,10:05",
                    "ce-code-review=2026-13-01T10:00:00Z,2026-13-01T10:05:00Z",
                    "fit-review=2026-01-01T10:00:00Z,2026-01-01T10:05:00Z"):
            done = self.write("--ran", "ce-code-review=0,0,0,0", "--time", bad)
            self.assertEqual(done.returncode, 2, bad)


class ProjectLensesTest(Base):
    """Outside a run, the project config file of --repo gives the lenses."""

    def project_file(self, text):
        path = self.repo / ".ba-orchestration.yml"
        path.write_text(text, encoding="utf-8")
        return path

    def test_the_project_file_sets_the_lenses(self):
        self.project_file("review_lenses: gr-verify\n")
        self.assertEqual(self.write("--ran", "fit-review=" + CLEAN).returncode, 2)
        self.assertEqual(self.write("--ran", "gr-verify=" + CLEAN).returncode, 0)
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_a_project_file_that_is_not_valid_is_an_error(self):
        path = self.project_file("review_lenses: Not A Skill\n")
        for result in (self.write("--ran", "fit-review=" + CLEAN), self.check()):
            self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
            self.assertIn(str(path), result.stderr)
            self.assertNotIn("Traceback", result.stderr)


class FolderTest(Base):
    def test_the_folder_is_never_inside_the_repository(self):
        inside = ("--dir", str(self.repo / "gates"))
        for result in (self.write_all(place=inside), self.check(place=inside)):
            self.assertEqual(result.returncode, 2)
            self.assertIn("is inside the repository", result.stderr)
        self.assertFalse((self.repo / "gates").exists())

    def test_the_folder_is_not_in_a_linked_worktree_or_its_main_checkout(self):
        linked = self.root / "linked"
        git(self.repo, "worktree", "add", "-b", "other", str(linked))
        for folder in (self.repo, self.repo / "gates", linked, linked / "gates"):
            with self.subTest(folder=folder):
                result = self.run_script("check", "--repo", str(linked), "--dir", str(folder))
                self.assertEqual(result.returncode, 2, result.stdout)
                self.assertIn("is inside the repository", result.stderr)

    def test_the_folder_is_not_in_another_worktree_or_in_another_letter_case(self):
        linked = self.root / "linked"
        git(self.repo, "worktree", "add", "-b", "other", str(linked))
        folders = [linked / "gates"]
        if (self.root / "PROJECT").exists():  # the file system ignores the letter case
            folders.append(self.root / "PROJECT" / "gates")
        for folder in folders:
            with self.subTest(folder=folder):
                result = self.check(place=("--dir", str(folder)))
                self.assertEqual(result.returncode, 2, result.stdout)
                self.assertIn("is inside the repository", result.stderr)

    def test_a_run_folder_holds_the_records_in_gates(self):
        run = self.root / "run"
        run.mkdir()
        place = ("--run", str(run))
        result = self.write_all(place=place)
        self.assertEqual(result.returncode, 2)
        self.assertIn("is not a run folder", result.stderr)
        (run / "WORKLIST.md").write_text("", encoding="utf-8")
        self.assertEqual(self.write_all(place=place).returncode, 0)
        self.assertTrue((run / "gates" / (self.first + ".json")).is_file())
        self.assertEqual(self.check(place=place).returncode, 0)
        both = self.run_script("check", "--repo", str(self.repo), "--run", str(run), "--dir", str(self.records))
        self.assertEqual(both.returncode, 2)

    def test_without_a_folder_the_config_names_it(self):
        config = self.root / "config" / "ba-orchestration"
        config.mkdir(parents=True)
        folder = self.root / "orchestration"
        (config / "config.yml").write_text("orchestration_folder: %s\n" % folder, encoding="utf-8")
        env = {"XDG_CONFIG_HOME": str(self.root / "config")}
        result = self.run_script("write", "--repo", str(self.repo), "--base", "main", "--mode", "new-commits",
                                 "--open", CLEAN, "--model", "Model A", "--effort", "high", "--report", "r.md",
                                 "--ran", "ce-code-review=0,0,0,0", "--ran", "fit-review=0,0,0,0",
                                 "--ran", "cubic-loop=0,0,0,0", env=env)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((folder / "project" / "gates" / (self.first + ".json")).is_file())
        self.assertEqual(self.run_script("check", "--repo", str(self.repo), env=env).returncode, 0)

    def test_a_repository_with_no_main_checkout_needs_a_folder(self):
        separate = self.root / "separate"
        git(self.root, "init", "--separate-git-dir", str(self.root / "data"), str(separate))
        result = self.run_script("check", "--repo", str(separate))
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("has no main checkout. Pass --dir", result.stderr)

    def test_a_folder_that_is_not_a_repository_is_an_error(self):
        result = self.run_script("check", "--repo", str(self.root), "--dir", str(self.records))
        self.assertEqual(result.returncode, 2)
        self.assertIn("error:", result.stderr)


class BranchAndPlaceTest(Base):
    def test_a_record_of_another_branch_is_not_used(self):
        self.assertEqual(self.write_all().returncode, 0)
        git(self.repo, "checkout", "-b", "other")
        second = self.commit("two")
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertNotIn("last-recorded:", result.stdout)
        result = self.write("--since", self.first, "--ran", "cubic-loop=" + CLEAN)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("branch", result.stdout)
        self.assertFalse((self.records / (second + ".json")).exists())

    def test_a_folder_that_starts_with_a_tilde_is_in_the_home_folder(self):
        result = self.run_script("write", "--repo", str(self.repo), "--dir", "~/records", "--base", "main",
                                 "--mode", "full", "--open", CLEAN, "--model", "Model A", "--effort", "high",
                                 "--report", "/reports/gate.md", "--ran", "cubic-loop=" + CLEAN,
                                 env={"HOME": str(self.root)})
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertTrue((self.records / (self.first + ".json")).is_file())

    def test_a_pass_names_each_skipped_lens_and_keeps_it_out_of_the_note(self):
        result = self.write("--ran", "ce-code-review=" + CLEAN, "--skipped", "fit-review=not installed")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.commit("two")
        result = self.write("--since", self.first, "--ran", "cubic-loop=" + CLEAN)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        result = self.check()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("skipped: fit-review: not installed", result.stdout)
        self.assertIn("note: ce-code-review looked at %s, not at this commit" % self.first[:12], result.stdout)
        self.assertNotIn("note: fit-review", result.stdout)

    def test_new_open_counts_alone_need_a_record_that_exists(self):
        result = self.write()
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertFalse((self.records / (self.first + ".json")).exists())
        self.assertEqual(self.write_all(open_now="0,1,0,0").returncode, 0)
        self.assertEqual(self.check().returncode, 1)
        result = self.write(model="Model B", effort="medium")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.check().returncode, 0)
        record = self.record(self.first)
        self.assertEqual(sorted(entry["model"] for entry in record["lenses"].values()), ["Model A"] * 3)
        self.assertEqual((record["open_by"]["model"], record["open_by"]["effort"]), ("Model B", "medium"))


class FailureTest(Base):
    def assert_error(self, result, text):
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertRegex(result.stderr, r"\Aerror: [^\n]*\n\Z")
        self.assertIn(text, result.stderr)

    def test_a_crash_is_exit_2_and_not_a_refusal(self):
        code = ("import sys; sys.path.insert(0, %r); import gate_record\n"
                "def crash(*_): raise RuntimeError('boom')\n"
                "gate_record.commit_id = crash\n"
                "sys.exit(gate_record.main(['check', '--repo', %r, '--dir', %r]))"
                % (str(SCRIPTS), str(self.repo), str(self.records)))
        env = {**os.environ, "XDG_CONFIG_HOME": str(self.root / "no-config")}
        self.assert_error(subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env), "boom")

    def test_a_records_folder_that_cannot_be_read_is_an_error(self):
        self.write_all()
        self.addCleanup(self.records.chmod, 0o700)
        self.records.chmod(0)
        if os.access(str(self.records), os.X_OK):
            self.skipTest("this user can read the folder anyway")
        self.assert_error(self.check(), "cannot read the gate record")
        self.assert_error(self.write_all(), "cannot read the gate record")

    def test_a_record_that_cannot_be_written_is_an_error(self):
        self.records.mkdir(parents=True)
        self.addCleanup(self.records.chmod, 0o700)
        self.records.chmod(0o500)
        if os.access(str(self.records), os.W_OK):
            self.skipTest("this user can write to the folder anyway")
        self.assert_error(self.write_all(), "cannot write")

    def test_a_records_folder_that_is_a_file_is_an_error(self):
        (self.root / "file").write_text("", encoding="utf-8")
        self.assert_error(self.write_all(place=("--dir", str(self.root / "file" / "gates"))), "cannot read the gate record")
        self.assert_error(self.check(place=("--dir", str(self.root / "file"))), "cannot read the gate record")

    def test_a_config_that_cannot_be_used_is_an_error(self):
        config = self.root / "config" / "ba-orchestration"
        config.mkdir(parents=True)
        (config / "config.yml").write_text("no_such_key: 1\n", encoding="utf-8")
        result = self.run_script("check", "--repo", str(self.repo), env={"XDG_CONFIG_HOME": str(self.root / "config")})
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("error:", result.stderr)
        self.assertNotIn("Traceback", result.stderr)


class LensEntryTest(Base):
    def edit(self, change):
        record = self.record(self.first)
        change(record)
        (self.records / (self.first + ".json")).write_text(json.dumps(record), encoding="utf-8")

    def test_missing_open_counts_fail_the_check(self):
        self.write_all()
        for counts in ({}, {"P0": False, "P1": False}):
            with self.subTest(counts=counts):
                self.edit(lambda record: record.update(open=counts))
                result = self.check()
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn("findings are open", result.stdout)

    def test_a_ran_entry_with_no_commit_or_no_findings_fails_the_check(self):
        for change in ({"head": "passed: x\nrun this"}, {"head": None}, {"findings": None}, {"findings": {"P0": 0}}):
            with self.subTest(change=change):
                self.write_all()
                self.edit(lambda record: record["lenses"]["fit-review"].update(change))
                result = self.check()
                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn("the entry of the lens fit-review does not hold", result.stdout)
                self.assertNotIn("run this", result.stdout)

    def test_a_lens_that_the_script_does_not_know_does_not_count_as_ran(self):
        self.write("--skipped", "ce-code-review=a", "--skipped", "fit-review=b", "--skipped", "cubic-loop=c")
        self.edit(lambda record: record["lenses"].update(other={"result": "ran"}))
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("no lens ran", result.stdout)

    def test_the_git_variables_of_a_hook_do_not_change_the_folder(self):
        other = self.root / "elsewhere" / "other"
        other.mkdir(parents=True)
        git(other, "init")
        env = {"XDG_CONFIG_HOME": str(self.root / "config"), "HOME": str(self.root)}
        plain = self.run_script("check", "--repo", str(self.repo), env=env)
        hook = self.run_script("check", "--repo", str(self.repo), env=dict(env, GIT_DIR=str(other / ".git")))
        self.assertIn("project/gates", plain.stdout)
        self.assertEqual(hook.stdout, plain.stdout)

    def test_since_does_not_replace_the_entries_of_a_record_that_exists(self):
        self.write_all()
        second = self.commit("two")
        self.write("--since", self.first, "--ran", "cubic-loop=" + CLEAN)
        result = self.write("--since", self.first, "--ran", "fit-review=" + CLEAN)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.record(second)["lenses"]["cubic-loop"]["head"], second)

    def test_a_lens_that_did_not_finish_loses_its_earlier_entry(self):
        self.write_all()
        second = self.commit("two")
        result = self.write("--since", self.first, "--unfinished", "cubic-loop")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(sorted(self.record(second)["lenses"]), ["ce-code-review", "fit-review"])
        result = self.check()
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("the record has no entry for the lens cubic-loop", result.stdout)
        for args in (("--ran", "cubic-loop=" + CLEAN), ("--skipped", "cubic-loop=why")):
            self.assertEqual(self.write("--unfinished", "cubic-loop", *args).returncode, 2)

    def test_unfinished_takes_a_lens_in_use_only(self):
        self.write_all()
        result = self.write("--unfinished", "my-review")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("--unfinished takes LENS, and LENS is one of", result.stderr)

    def test_new_open_counts_alone_carry_the_entries_when_no_builder_lens_is_in_use(self):
        place = self.run_with_lenses("gr-verify")
        self.assertEqual(self.write("--ran", "gr-verify=0,1,0,0", open_now="0,1,0,0", place=place).returncode, 0)
        self.commit("two")
        refused = self.write(place=place)
        self.assertEqual(refused.returncode, 2, refused.stdout + refused.stderr)
        self.assertIn("give one --ran or --skipped or more", refused.stderr)
        result = self.write("--since", self.first, place=place)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        # The record carries the entries, and the check still refuses: no lens looked at the new head.
        result = self.check(place=place)
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("no lens looked at this commit", result.stdout)
        self.assertEqual(self.write("--ran", "gr-verify=" + CLEAN, place=place).returncode, 0)
        result = self.check(place=place)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_new_open_counts_alone_do_not_carry_the_entries_when_the_builder_lens_is_in_use(self):
        self.write_all()
        second = self.commit("two")
        result = self.write("--since", self.first)
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("give one --ran or --skipped or more. Only a record that exists takes new --open counts alone",
                      result.stderr)
        self.assertFalse((self.records / (second + ".json")).exists())

    def test_the_check_of_the_orchestrator_finds_the_record_of_the_builder(self):
        run = self.root / "run"
        run.mkdir()
        (run / "WORKLIST.md").write_text("", encoding="utf-8")
        linked = self.root / "linked"
        git(self.repo, "worktree", "add", "-b", "group", str(linked))
        git(linked, "commit", "--allow-empty", "-m", "two")
        self.repo, main = linked, self.repo
        self.assertEqual(self.write_all(place=("--run", str(run))).returncode, 0)
        self.repo = main
        git(main, "update-ref", "refs/remotes/origin/group", "group")
        result = self.check("--commit", "origin/group", place=("--run", str(run)))
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


class PullRequestBaseTest(Base):
    """main: one. lower: one, two. upper: one, two, three. The gate ran on upper against lower."""

    def setUp(self):
        super().setUp()
        git(self.repo, "checkout", "-q", "-b", "lower")
        self.lower = self.commit("two")
        git(self.repo, "checkout", "-q", "-b", "upper")
        self.upper = self.commit("three")

    def assert_refused(self, result):
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("does not start at ", result.stdout)

    def assert_passes(self, result):
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def merge(self, into, name):
        git(self.repo, "checkout", "-q", into)
        git(self.repo, "merge", "--no-ff", "-m", "merge", name)

    def test_a_pull_request_into_an_older_base_is_refused(self):
        self.assert_passes(self.write_all(base="lower"))
        self.assertEqual(self.record(self.upper)["lenses"]["fit-review"]["merge_base"], self.lower)
        self.assert_passes(self.check("--base", "lower"))
        self.assert_refused(self.check("--base", "main"))
        self.write_all(base="main")
        self.assert_passes(self.check("--base", "main"))
        self.assert_passes(self.check("--base", "lower"))

    def test_the_lower_branch_of_a_stack_can_merge_first(self):
        self.write_all(base="lower")
        self.merge("main", "lower")
        self.assert_passes(self.check("--commit", self.upper, "--base", "main"))

    def test_the_base_branch_can_be_merged_into_the_group_branch(self):
        self.write_all(base="lower")
        git(self.repo, "checkout", "-q", "lower")
        git(self.repo, "commit", "--allow-empty", "-m", "four")
        self.merge("upper", "lower")
        self.assert_passes(self.write("--since", self.upper, "--ran", "cubic-loop=" + CLEAN, base="lower",
                                      mode="new-commits"))
        self.assert_passes(self.check("--base", "lower"))
        self.assert_refused(self.check("--base", "main"))

    def test_a_clean_merge_of_the_base_with_a_record_needs_a_lens_of_its_own(self):
        # land.py takes the record below a clean merge only when the merge has no record (issue #85).
        self.write_all(base="lower")
        git(self.repo, "checkout", "-q", "lower")
        git(self.repo, "commit", "--allow-empty", "-m", "four")
        self.merge("upper", "lower")
        self.assert_passes(self.write("--since", self.upper, "--skipped", "cubic-loop=waived", base="lower",
                                      mode="new-commits"))
        result = self.check("--base", "lower")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("no lens looked at this commit", result.stdout)

    def test_a_review_of_new_commits_keeps_the_start_of_the_first_review(self):
        self.write_all(base="lower")
        third = self.commit("four")
        every = [part for lens in ("ce-code-review", "fit-review", "cubic-loop") for part in ("--ran", lens + "=" + CLEAN)]
        self.write("--since", self.upper, *every, base="main", mode="new-commits")
        self.assertEqual(self.record(third)["lenses"]["fit-review"]["merge_base"], self.lower)
        self.assert_refused(self.check("--base", "main"))
        self.write(*every, base="main")
        self.assert_passes(self.check("--base", "main"))

    def test_an_entry_with_no_start_or_an_unknown_start_does_not_pass_with_a_base(self):
        self.write("--ran", "fit-review=" + CLEAN, "--skipped", "ce-code-review=why", "--skipped", "cubic-loop=why",
                   base="lower")
        path = self.records / (self.upper + ".json")
        self.assert_passes(self.check("--base", "lower"))
        record = self.record(self.upper)
        del record["lenses"]["fit-review"]["merge_base"]
        path.write_text(json.dumps(record), encoding="utf-8")
        self.assert_passes(self.check())
        self.assert_refused(self.check("--base", "lower"))
        record["lenses"]["fit-review"]["merge_base"] = "a" * 40
        path.write_text(json.dumps(record), encoding="utf-8")
        result = self.check("--base", "lower")
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn("cannot compare", result.stderr)

    def test_a_base_that_is_no_commit_or_has_no_common_commit_is_an_error(self):
        result = self.write_all(base="no-such-branch")
        self.assertEqual((result.returncode, self.records.exists()), (2, False), result.stdout + result.stderr)
        self.write_all(base="lower")
        self.assertEqual(self.check("--base", "no-such-branch").returncode, 2)
        git(self.repo, "checkout", "-q", "--orphan", "alone")
        self.commit("alone")
        self.assertEqual(self.check("--commit", "upper", "--base", "alone").returncode, 2)


if __name__ == "__main__":
    unittest.main()
