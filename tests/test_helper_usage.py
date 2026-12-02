"""Check the transcript reader (plugins/ba-orchestration/scripts/helper_usage.py) on synthetic transcripts."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from script_loader import ROOT, SCRIPTS, load_script  # noqa: E402

helper_usage = load_script("helper_usage")

CONFIG = ROOT / "tests" / "fixtures" / "transcripts"
PROJECTS = CONFIG / "projects"
SCRIPT = SCRIPTS / "helper_usage.py"

# aaa111 alone: m1 (last line), m2, m3. Children bbb222 (two requests) and ccc333 (one request).
AAA111 = {"turns": 3, "billed_input_tokens": 126, "billed_cache_read_tokens": 12600,
          "billed_cache_write_tokens": 1260, "billed_output_tokens": 630, "child_agents": 2}


def run(*args):
    return subprocess.run([sys.executable, str(SCRIPT)] + list(args), capture_output=True, text=True,
                          env=dict(os.environ, CLAUDE_CONFIG_DIR=str(CONFIG)))


class HelperUsageTest(unittest.TestCase):
    def test_read_usage_counts_each_request_once_with_its_last_line(self):
        usage = helper_usage.read_usage(PROJECTS / "myapp" / "sess-0001" / "subagents" / "agent-aaa111.jsonl")
        self.assertEqual(usage, {"turns": 3, "billed_input_tokens": 6, "billed_cache_read_tokens": 600,
                                 "billed_cache_write_tokens": 60, "billed_output_tokens": 30})

    def test_subagent_helper_adds_its_children_at_any_depth(self):
        usage, reason = helper_usage.usage_for("aaa111", root=PROJECTS)
        self.assertIsNone(reason)
        self.assertEqual(usage, AAA111)  # ddd444 has no parent, so it is not counted

    def test_session_helper_adds_its_subagents(self):
        usage, reason = helper_usage.usage_for("sess-0002", root=PROJECTS)
        self.assertIsNone(reason)
        self.assertEqual(usage, {"turns": 2, "billed_input_tokens": 3, "billed_cache_read_tokens": 30,
                                 "billed_cache_write_tokens": 3, "billed_output_tokens": 3, "child_agents": 1})

    def test_unknown_id_names_the_id_and_the_folder(self):
        usage, reason = helper_usage.usage_for("zzz999", root=PROJECTS)
        self.assertIsNone(usage)
        self.assertIn("zzz999", reason)
        self.assertIn(str(PROJECTS), reason)

    def test_an_id_found_two_times_gives_no_numbers(self):
        usage, reason = helper_usage.usage_for("dup999", root=PROJECTS)
        self.assertIsNone(usage)
        self.assertIn("more than one", reason)

    def test_unsafe_ids_are_refused(self):
        for helper_id in ("../x", "a*", "abc\n", ""):
            usage, reason = helper_usage.usage_for(helper_id, root=PROJECTS)
            self.assertIsNone(usage, helper_id)
            self.assertIn("not allowed", reason)

    def test_a_transcript_with_no_request_gives_no_numbers(self):
        usage, reason = helper_usage.usage_for("fff000", root=PROJECTS)
        self.assertIsNone(usage)
        self.assertIn("no model request", reason)

    def test_a_meta_file_that_is_not_json_does_not_stop_the_read(self):
        root = Path(tempfile.mkdtemp()) / "projects"
        self.addCleanup(shutil.rmtree, str(root.parent), True)
        shutil.copytree(str(PROJECTS), str(root))
        (root / "myapp" / "sess-0001" / "subagents" / "agent-ddd444.meta.json").write_text("{not json")
        usage, reason = helper_usage.usage_for("aaa111", root=root)
        self.assertIsNone(reason)
        self.assertEqual(usage, AAA111)

    def test_command_line(self):
        done = run("aaa111")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(len(done.stdout.strip().splitlines()), 1)
        self.assertEqual(json.loads(done.stdout), AAA111)
        for helper_id in ("zzz999", "dup999", "a*"):
            done = run(helper_id)
            self.assertEqual(done.returncode, 1, helper_id)
            self.assertTrue(done.stderr.startswith("error: "), helper_id)
        for args in ((), ("aaa111", "bbb222"), ("--help",)):
            done = run(*args)
            self.assertEqual(done.returncode, 2, args)
            self.assertIn("Usage: helper_usage.py <helper id>", done.stderr)

    def test_projects_dir_follows_the_config_variable(self):
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": "/some/config"}):
            self.assertEqual(helper_usage.projects_dir(), Path("/some/config/projects"))
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": ""}):
            self.assertEqual(helper_usage.projects_dir(), Path.home() / ".claude" / "projects")


if __name__ == "__main__":
    unittest.main()
