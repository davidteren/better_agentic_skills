"""The plugin names no person: scripts read fixed words, and templates hold the slot <owner name>.

Known limits: the guard reads whole words only, so a login or a URL that holds the name passes. The files under
tests/ that end in .py are not read, because the tests of the older words hold them.
"""

import re
import unittest

from script_loader import ROOT, load_script

PLUGIN = ROOT / "plugins" / "ba-orchestration"
REFERENCES = PLUGIN / "skills" / "ba-orchestration-prepare" / "references"
T = REFERENCES / "templates"
QUEUE = REFERENCES / "QUEUE-template.md"
SLOT = "<owner name>"
ORCHESTRATORS = ("ORCHESTRATOR.main-branch.md", "ORCHESTRATOR.integration-branch.md")
SLOT_FILES = {"README.md", "RULES.md", "DECISIONS.md", *ORCHESTRATORS}
SUFFIXES = {".md", ".py", ".json", ".jsonl", ".yml", ".ts", ".tsx", ".diff", ".html", ""}
NAME = re.compile(r"\b" + "da" + "vid" + r"\b", re.IGNORECASE)
LEGACY_FILES = {PLUGIN / "scripts" / "run_snapshot.py", PLUGIN / "scripts" / "handback.py"}


def text_files():
    yield from (ROOT / "ORCHESTRATION.md", ROOT / "UTILITIES.md")
    for folder in (ROOT / "plugins", ROOT / "evals", ROOT / "tests" / "fixtures"):
        for path in sorted(folder.rglob("*")):
            if path.is_file() and path.suffix in SUFFIXES and "__pycache__" not in path.parts:
                yield path
    yield from (ROOT / "README.md", ROOT / "AGENTS.md", *sorted((ROOT / "docs").glob("*.html")))


def read(path):
    return path.read_text(encoding="utf-8")


def fixed_places(text):
    """Yield each heading, table header row and back-ticked span of a Markdown text."""
    lines = text.splitlines()
    for number, line in enumerate(lines):
        if line.startswith("#"):
            yield line
        if line.startswith("|") and number + 1 < len(lines) and re.match(r"\|[\s:|-]+\|\s*$", lines[number + 1]):
            yield line
        yield from re.findall(r"`[^`]*`", line)


class OwnerNameTest(unittest.TestCase):
    def test_the_name_is_gone(self):
        hits = []
        for path in text_files():
            if path.name == "LICENSE":  # the copyright line
                continue
            for number, line in enumerate(read(path).splitlines(), 1):
                if NAME.search(line) and not (path in LEGACY_FILES and line.startswith("LEGACY_")):
                    hits.append("%s:%d" % (path.relative_to(ROOT), number))
        self.assertEqual(hits, [])

    def test_fixed_words_hold_no_slot(self):
        for path in [*sorted(T.rglob("*.md")), QUEUE]:
            for place in fixed_places(read(path)):
                self.assertNotIn(SLOT, place, path.name)

    def test_only_slot_files_hold_the_slot(self):
        holders = {path.name for path in [*T.rglob("*"), QUEUE] if path.is_file() and SLOT in read(path)}
        self.assertEqual(holders, SLOT_FILES)

    def test_templates_write_the_words_the_scripts_read(self):
        snapshot, handback = load_script("run_snapshot"), load_script("handback")
        decisions = read(T / "DECISIONS.md").splitlines()
        self.assertIn("## " + snapshot.OPEN_HEADINGS[0], decisions)
        parked = decisions[decisions.index("## " + snapshot.PARKED_HEADINGS[0]) + 1:]
        header = next(line for line in parked if line.startswith("|"))
        self.assertIn("| Owner's answer |", header)
        self.assertIn(snapshot.ANSWER_COLUMNS[0], header.lower())
        for name in ("RULES.md", *ORCHESTRATORS):
            self.assertIn('"%s"' % handback.DECISIONS_HEADING, read(T / name), name)
        for path in (QUEUE, *(T / name for name in ORCHESTRATORS)):
            self.assertIn("`" + snapshot.NEEDS_OWNER, read(path), path.name)

    def test_prepare_skill_fills_the_slot(self):
        skill = read(PLUGIN / "skills" / "ba-orchestration-prepare" / "SKILL.md")
        self.assertIn("Replace every `%s`" % SLOT, skill)
        self.assertIn("`owner_name:`", skill)


if __name__ == "__main__":
    unittest.main()
