import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(ROOT, "plugins", "ba-utils", "skills", "ba-session-end", "scripts", "session_stats.py")
spec = importlib.util.spec_from_file_location("session_stats", PATH)
session_stats = importlib.util.module_from_spec(spec)
spec.loader.exec_module(session_stats)


def assistant(msg_id, tools=(), usage=None):
    return {"type": "assistant", "timestamp": "2026-11-25T10:00:00Z", "message": {
        "id": msg_id, "model": "claude-opus-5-5", "usage": usage,
        "content": [{"type": "tool_use", "name": n, "input": i} for n, i in tools]}}


class SessionStatsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old_home = session_stats.HOME
        session_stats.HOME = self.tmp.name
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("CLAUDE_CONFIG_DIR", None)

    def tearDown(self):
        session_stats.HOME = self.old_home
        self.tmp.cleanup()

    def test_counts_tools_skills_and_cost_once_per_message(self):
        folder = os.path.join(self.tmp.name, ".claude", "projects", "p")
        os.makedirs(folder)
        usage = {"input_tokens": 1_000_000, "output_tokens": 0}
        lines = [
            {"type": "user", "cwd": "/repo", "gitBranch": "main", "message": {"content": "hi"}},
            assistant("m1", [("Skill", {"skill": "pdf-viewer:open"})], usage),
            assistant("m1", [("mcp__exa__web_search_exa", {})], usage),  # same message: no second charge
        ]
        with open(os.path.join(folder, "s1.jsonl"), "w", encoding="utf-8") as f:
            f.write("\n".join(json.dumps(x) for x in lines))

        s = session_stats.claude_stats("s1")

        self.assertEqual(s["user_prompts"], 1)
        self.assertEqual(s["cwd"], "/repo")
        self.assertEqual(s["skills"]["pdf-viewer:open"], 1)
        self.assertEqual(s["mcp_servers"]["exa"], 1)
        self.assertEqual(s["plugins"]["pdf-viewer"], 1)
        row = s["models"]["claude-opus-5-5"]
        self.assertEqual(row["calls"], 1)
        self.assertAlmostEqual(row["cost_usd"], 4.0)

    def test_the_script_writes_a_record_from_a_moved_config_folder(self):
        folder = os.path.join(self.tmp.name, "config", "projects", "p")
        os.makedirs(folder)
        with open(os.path.join(folder, "s2.jsonl"), "w", encoding="utf-8") as f:
            f.write(json.dumps(assistant("m1", usage={"input_tokens": 1_000_000})))
        out = os.path.join(self.tmp.name, "stats.jsonl")
        env = dict(os.environ, HOME=self.tmp.name, AGENT_STATS_FILE="stats.jsonl",
                   CLAUDE_CONFIG_DIR=os.path.join(self.tmp.name, "config"))
        subprocess.run([sys.executable, PATH, "--agent", "claude", "--session-id", "s2", "--name", "n"],
                       env=env, cwd=self.tmp.name, check=True, capture_output=True)
        with open(out, encoding="utf-8") as f:
            record = json.loads(f.read())
        self.assertEqual((record["name"], record["cost_usd"]), ("n", 4.0))

    def test_lines_without_an_id_are_each_counted(self):
        folder = os.path.join(self.tmp.name, ".claude", "projects", "p")
        os.makedirs(folder)
        line = assistant(None, usage={"input_tokens": 1_000_000})
        with open(os.path.join(folder, "s3.jsonl"), "w", encoding="utf-8") as f:
            f.write("\n".join(json.dumps(x) for x in (line, line, dict(line, requestId="r"), dict(line, requestId="r"))))
        self.assertEqual(session_stats.claude_stats("s3")["models"]["claude-opus-5-5"]["calls"], 3)

    def test_unknown_model_has_no_price(self):
        self.assertIsNone(session_stats.price_for("gpt-9"))


if __name__ == "__main__":
    unittest.main()
