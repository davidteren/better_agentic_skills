"""Check the run marker script (plugins/ba-orchestration/scripts/run_marker.py)."""

import contextlib
import io
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "plugins" / "ba-orchestration" / "scripts"))
import run_marker  # noqa: E402


class MarkerTest(unittest.TestCase):
    def setUp(self):
        # A tool on the computer can write into .git while the folder is removed, so ignore cleanup errors.
        base = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, str(base), True)
        self.base = base
        self.repo = base / "myapp"
        self.repo.mkdir()
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.repo)], check=True)
        self.plain = base / "plain"
        self.plain.mkdir()
        self.run = base / "orchestration" / "myapp" / "2026-01-15-billing-fixes"
        self.other_run = base / "orchestration" / "myapp" / "2026-01-20-other"

    def main(self, *argv):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return run_marker.main(list(argv))

    def test_write_read_clear(self):
        path = run_marker.write_marker(self.repo, self.run, "main")
        self.assertEqual(path, self.repo / ".git" / "ba-orchestration-run.json")
        data = run_marker.read_marker(path)
        self.assertEqual(data["main_branch"], "main")
        self.assertIsNone(data["merge_branch"])
        self.assertTrue(data["started"])
        self.assertEqual(run_marker.clear_marker(self.repo), path)
        self.assertFalse(path.exists())
        self.assertIsNone(run_marker.clear_marker(self.repo))

    def test_integration_mode(self):
        path = run_marker.write_marker(self.repo, self.run, "main", "integration/v2.0")
        self.assertEqual(run_marker.read_marker(path)["merge_branch"], "integration/v2.0")

    def test_same_run_writes_again(self):
        path = run_marker.write_marker(self.repo, self.run, "main")
        before = path.read_text(encoding="utf-8")
        self.assertEqual(run_marker.write_marker(self.repo, self.run, "main"), path)
        # A resumed run keeps its marker: it never replaces a file that another run may have written meanwhile.
        self.assertEqual(path.read_text(encoding="utf-8"), before)

    def test_branch_names_are_stored_stripped(self):
        path = run_marker.write_marker(self.repo, self.run, " main ", " integration/v2.0 ")
        data = run_marker.read_marker(path)
        self.assertEqual((data["main_branch"], data["merge_branch"]), ("main", "integration/v2.0"))

    def test_blank_branch_names_are_refused(self):
        for main_branch, merge_branch in (("", None), ("  ", None), ("main", ""), ("main", " ")):
            with self.subTest(main=main_branch, merge=merge_branch):
                with self.assertRaises(run_marker.MarkerError):
                    run_marker.write_marker(self.repo, self.run, main_branch, merge_branch)
                self.assertIsNone(run_marker.marker_path(self.repo).exists() or None)

    def test_write_leaves_no_temporary_file(self):
        path = run_marker.write_marker(self.repo, self.run, "main")
        run_marker.write_marker(self.repo, self.run, "main")
        self.assertEqual([p.name for p in path.parent.glob(".ba-orchestration-run.*")], [])

    def test_first_write_refuses_a_marker_made_meanwhile(self):
        path = run_marker.write_marker(self.repo, self.other_run, "main")
        with self.assertRaises(run_marker.MarkerError):
            run_marker._write_atomic(path, "{}")
        self.assertEqual(run_marker.read_marker(path)["run_folder"], str(self.other_run.resolve()))
        self.assertEqual([p.name for p in path.parent.glob(".ba-orchestration-run.*")], [])

    def test_same_run_cannot_change_branches(self):
        path = run_marker.write_marker(self.repo, self.run, "main", "integration/v2.0")
        for main_branch, merge_branch in (("develop", "integration/v2.0"), ("main", None),
                                          ("main", "main-copy")):
            with self.assertRaises(run_marker.MarkerError):
                run_marker.write_marker(self.repo, self.run, main_branch, merge_branch)
        data = run_marker.read_marker(path)
        self.assertEqual((data["main_branch"], data["merge_branch"]), ("main", "integration/v2.0"))
        self.assertEqual(self.main("--cwd", str(self.repo), "write", "--run-folder", str(self.run),
                                   "--main-branch", "develop"), 1)

    def test_another_run_is_refused(self):
        run_marker.write_marker(self.repo, self.run, "main")
        with self.assertRaises(run_marker.MarkerError) as caught:
            run_marker.write_marker(self.repo, self.other_run, "main")
        self.assertIn(str(self.run), str(caught.exception))
        self.assertIn("Do not clear it yourself", str(caught.exception))

    def test_clear_by_run(self):
        path = run_marker.write_marker(self.repo, self.run, "main")
        with self.assertRaises(run_marker.MarkerError) as caught:
            run_marker.clear_marker(self.repo, self.other_run)
        self.assertIn(str(self.run), str(caught.exception))
        self.assertTrue(path.exists())
        run_marker.clear_marker(self.repo, self.run)
        self.assertFalse(path.exists())

    def test_clear_by_run_keeps_an_unreadable_marker(self):
        path = run_marker.marker_path(self.repo)
        path.write_text("{not json", encoding="utf-8")
        with self.assertRaises(run_marker.MarkerError):
            run_marker.clear_marker(self.repo, self.run)
        self.assertTrue(path.exists())

    def test_unreadable_marker_is_named_as_unreadable(self):
        path = run_marker.marker_path(self.repo)
        path.write_text("{not json", encoding="utf-8")
        for call in (lambda: run_marker.write_marker(self.repo, self.run, "main"),
                     lambda: run_marker.clear_marker(self.repo, self.run)):
            with self.assertRaises(run_marker.MarkerError) as caught:
                call()
            self.assertIn("cannot be read", str(caught.exception))
            self.assertIn(str(path), str(caught.exception))
            self.assertNotIn("another run", str(caught.exception))
        self.assertTrue(path.exists())

    def test_main_branch_as_merge_branch(self):
        with self.assertRaises(run_marker.MarkerError):
            run_marker.write_marker(self.repo, self.run, "main", "main")

    def test_unreadable_markers(self):
        path = run_marker.marker_path(self.repo)
        samples = [
            "{not json",
            "[]",
            json.dumps({"run_folder": "/x"}),
            json.dumps({"run_folder": "/x", "main_branch": "main", "merge_branch": ""}),
            json.dumps({"run_folder": "/x", "main_branch": "main", "merge_branch": "main"}),
        ]
        for text in samples:
            with self.subTest(text=text):
                path.write_text(text, encoding="utf-8")
                with self.assertRaises(run_marker.MarkerError):
                    run_marker.read_marker(path)

    def test_outside_a_repository(self):
        with self.assertRaises(run_marker.MarkerError):
            run_marker.write_marker(self.plain, self.run, "main")
        self.assertIsNone(run_marker.marker_path(self.plain))
        with self.assertRaises(run_marker.MarkerError):
            run_marker.clear_marker(self.plain)

    def test_command_line(self):
        self.assertEqual(self.main("--cwd", str(self.repo), "write", "--run-folder", str(self.run),
                                   "--main-branch", "main"), 0)
        self.assertEqual(self.main("--cwd", str(self.repo), "clear", "--run-folder", str(self.other_run)), 1)
        self.assertEqual(self.main("--cwd", str(self.repo), "clear"), 0)
        self.assertEqual(self.main("--cwd", str(self.plain), "write", "--run-folder", str(self.run),
                                   "--main-branch", "main"), 1)
        self.assertEqual(self.main("--cwd", str(self.plain), "clear"), 1)


if __name__ == "__main__":
    unittest.main()
