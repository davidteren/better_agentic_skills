"""Check that the models of the config reach the run folder, each helper start and the docs."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from script_loader import SCRIPTS  # noqa: E402

sys.path.insert(0, str(SCRIPTS))
import ba_config  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / "plugins" / "ba-orchestration"
SKILLS = PLUGIN / "skills"
TEMPLATES = SKILLS / "ba-orchestration-prepare" / "references" / "templates"
PREPARE = SKILLS / "ba-orchestration-prepare" / "SKILL.md"
TABLE_HEADER = ("| Order | Group | Items | Plan file (in `plans/`) | Plan: model and effort | Build: model and effort "
                "| Plan fallback | Status |")


def read(path):
    """Return the text of a file on one line: the skill files wrap their sentences."""
    return " ".join(path.read_text(encoding="utf-8").split())


class PrepareTextTest(unittest.TestCase):
    def test_the_prepare_skill_applies_the_config(self):
        text = read(PREPARE)
        for words in ("wins over the tier rules of this step", "Verifier model and effort",
                      "does not change the terminal line", "not a version name",
                      'do not add the note "verify on the strongest model" to any group'):
            self.assertIn(words, text)

    def test_the_prepare_skill_names_each_key(self):
        text = read(PREPARE)
        for key in ba_config.MODEL_KEYS:
            self.assertIn("`%s`" % key, text)

    def test_the_worklist_names_the_verifier_model(self):
        text = read(TEMPLATES / "WORKLIST.md")
        self.assertIn("Verifier model and effort: <verifier model>, `medium`.", text)
        self.assertIn("They also win over the config.", text)
        # Scripts read this table, so the verifier model is a line and not a column.
        self.assertIn(TABLE_HEADER, (TEMPLATES / "WORKLIST.md").read_text(encoding="utf-8").splitlines())

    def test_the_verifier_brief_names_the_verifier_model(self):
        self.assertIn("Model and effort for this helper: <verifier model>, `medium`.",
                      read(TEMPLATES / "BRIEF.verifier.md"))


if __name__ == "__main__":
    unittest.main()
