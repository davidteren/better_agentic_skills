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
RUN = SKILLS / "ba-orchestration-run" / "SKILL.md"
ORCHESTRATORS = ("ORCHESTRATOR.main-branch.md", "ORCHESTRATOR.integration-branch.md")
TABLE_HEADER = ("| Order | Group | Items | Plan file (in `plans/`) | Plan: model and effort | Build: model and effort "
                "| Plan fallback | Status |")


def read(path):
    """Return the text of a file on one line: the skill files wrap their sentences."""
    return " ".join(path.read_text(encoding="utf-8").split())


def section(path, heading):
    """Return the text of one "## " section of a file, on one line."""
    lines = path.read_text(encoding="utf-8").splitlines()
    start = lines.index("## " + heading) + 1
    end = next((n for n in range(start, len(lines)) if lines[n].startswith("## ")), len(lines))
    return " ".join(" ".join(lines[start:end]).split())


class PrepareTextTest(unittest.TestCase):
    def test_the_prepare_skill_applies_the_config(self):
        text = read(PREPARE)
        for words in ("wins over the tier rules of this step", "Verifier model and effort",
                      "does not change the terminal line", "not a version name", "or a stronger one, write `wait`",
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
        # The verify step reads the group's notes, so each file names that place for the verifier note.
        self.assertIn('by hand to the entry of the group under "Notes for each group"', text)
        self.assertIn('that note in the entry of the group under "Notes for each group"', read(PREPARE))
        # Scripts read this table, so the verifier model is a line and not a column.
        self.assertIn(TABLE_HEADER, (TEMPLATES / "WORKLIST.md").read_text(encoding="utf-8").splitlines())

    def test_the_verifier_brief_names_the_verifier_model(self):
        self.assertIn("Model and effort for this helper: <verifier model>, `medium`.",
                      read(TEMPLATES / "BRIEF.verifier.md"))


class OrchestratorTextTest(unittest.TestCase):
    def assert_section(self, heading, present, absent=()):
        for name in ORCHESTRATORS:
            text = section(TEMPLATES / name, heading)
            for words in present:
                with self.subTest(file=name, words=words):
                    self.assertIn(words, text)
            for words in absent:
                with self.subTest(file=name, absent=words):
                    self.assertNotIn(words, text)

    def test_planners_take_the_model_of_the_worklist(self):
        self.assert_section("Phase 1: plan", ['Each planner runs on the model and effort in its "Plan" column'],
                            absent=["Every planner runs on"])
        self.assert_section("The no-questions rule", ["unless `WORKLIST.md` names another model."])

    def test_each_start_uses_the_worklist_and_a_refused_model_blocks(self):
        self.assert_section("How helpers run", [
            "starts take another model, also from `WORKLIST.md`",
            'Make the line "Model and effort for this helper" of the brief say the model in the words of `WORKLIST.md`',
            "For a cell that holds a model name, pass the alias of its family.",
            'change the "<cell>" cell of this row, set the status to <status>, then start the run again',
            'For <cell>, write "Plan", "Build" or "Plan fallback"',
            'If the refused model came from the line: "change the line "Verifier model and effort", then',
            'remove the note "verify on the strongest model" from the notes of this group',
            "Never start a helper on another model without a sign",
            "model <model> refused: <group> <role>: <message>",
            "the one status that the row had before you started the helper",
            "(not verified: model <model> refused)",
            "This state is not final",
            "A usage limit is not a refusal"])

    def test_the_merge_order_planner_takes_a_model_of_the_worklist(self):
        path = TEMPLATES / "ORCHESTRATOR.integration-branch.md"
        self.assertIn('This planner has no row. Start it on the model and effort of the "Plan" cell of the first group',
                      section(path, "Phase 1: plan"))
        self.assertIn('its fallback is the "Plan fallback" cell of the same group', section(path, "Phase 1: plan"))
        self.assertIn('When no "Plan" cell names a model, take the value of `model_planner`', section(path, "Phase 1: plan"))
        text = section(path, "How helpers run")
        for words in ("the planner for the merge order, which has no row",
                      "Only a refused planner for the merge order stops the whole run",
                      "This planner has no row: put the note in the row of the group",
                      "When no cell named it, set no group to `blocked`",
                      "(`waiting`, with its condition, when the row said `waiting`)"):
            self.assertIn(words, text)

    def test_the_verifier_takes_the_model_of_the_worklist(self):
        self.assert_section("Verify step", [
            'on the model and effort of the line "Verifier model and effort" in `WORKLIST.md`',
            "If the file has no such line, use the middle tier at `medium`",
            "verify on the strongest model"], absent=["agent: the middle tier at `medium`"])

    def test_a_refused_verifier_model_needs_the_owner_at_the_close(self):
        for name in ORCHESTRATORS:
            text = read(TEMPLATES / name)
            for words in ("needs owner (<v> verifier model refused: do what the note in its row",
                          "For a group blocked by a refused model, the action is the one in the row note",
                          "give the way back of the row note",
                          "`blocked: review-loop` or `pr-open #N (not verified: model <model> refused)`,"):
                with self.subTest(file=name, words=words):
                    self.assertIn(words, text)
        self.assertIn('"not verified: model <model> refused" needs the user at any time',
                      read(SKILLS / "ba-orchestration-status" / "SKILL.md"))

    def test_the_default_tier_stays(self):
        for name in ORCHESTRATORS:
            self.assertIn("strongest model at `high`", read(TEMPLATES / name), name)

    def test_the_run_skill_names_the_three_roles(self):
        text = read(RUN)
        for words in ("planners, builders and verifiers get the model and effort that `WORKLIST.md` names",
                      "verifying on <model> at <effort>", "model <model> refused for the <role>",
                      "no helper starts on another model",
                      "A group whose verifier model was refused has its own text, and `<m>` does not count it",
                      'change the sentence "Model for the orchestrator session" in `ORCHESTRATOR.md`'):
            self.assertIn(words, text)


class GateModelTest(unittest.TestCase):
    """The judging reviews and the terminal start take the gate model, not the strongest one (#128)."""

    def test_no_file_puts_the_reviews_or_the_terminal_start_on_the_strongest_model(self):
        files = [RUN, PREPARE, ROOT / "ORCHESTRATION.md", PLUGIN / "agents" / "ba-builder.md", PLUGIN / "README.md", PLUGIN / "docs" / "README.md",
                 PLUGIN / "docs" / "FILES.md"]
        files += [TEMPLATES / name for name in ORCHESTRATORS + ("RULES.md", "BRIEF.md", "HANDOFF.md", "WORKLIST.md")]
        for path in files:
            text = read(path)
            for words in ("run on the strongest model at `high`. Do not lower", "switches to the strongest model",
                          "switch this session to the strongest", "Switch this session to the strongest",
                          "review gate needs the strongest", "<strongest alias>", "alias of the strongest model",
                          "runs those two on the strongest", "two reviews on the strongest", "keeps the strongest model",
                          "stays on the strongest model", "starts on the strongest model",
                          "pushed head on the strongest model"):
                with self.subTest(file=path.name, words=words):
                    self.assertNotIn(words, text)

    def test_the_run_folder_names_the_gate_model(self):
        self.assertIn("Gate model and effort: <gate model>, `high`.", read(TEMPLATES / "WORKLIST.md"))
        self.assertIn('Write the line "Gate model and effort" below the verifier line', read(PREPARE))
        for path in [TEMPLATES / name for name in ORCHESTRATORS + ("RULES.md", "HANDOFF.md")] + [RUN]:
            self.assertIn('the line "Gate model and effort" in `WORKLIST.md`'.lower(), read(path).lower(), path.name)

    def test_the_terminal_line_starts_on_the_gate_model(self):
        for name in ORCHESTRATORS:
            self.assertIn('claude --model <gate model alias> --effort high "/ba-orchestration-run', read(TEMPLATES / name))

    def test_an_older_run_folder_takes_the_gate_model_of_the_config(self):
        text = read(RUN)
        self.assertIn("If `WORKLIST.md` has no such line, an older version prepared the run", text)
        self.assertIn('This wins over "the strongest model at `high`" for the two reviews', text)


    def test_the_judging_call_follows_the_switch_to_the_gate_model(self):
        for path in [TEMPLATES / name for name in ORCHESTRATORS] + [RUN]:
            text = " ".join(read(path).split()).replace("Switch this session", "switch this session")
            start = text.index("switch this session to the gate model and effort")
            with self.subTest(file=path.name):
                self.assertIn("run those reviews", text[start:start + 300])
                self.assertIn("with the judging call of `/ba-orchestration-gate`", text[start:start + 400])

    def test_a_session_that_cannot_switch_needs_the_model_and_the_effort(self):
        for path in [TEMPLATES / name for name in ORCHESTRATORS] + [RUN]:
            text = " ".join(read(path).split())
            for words in ("refuse the switch to the gate model or the gate effort, judge here only when this session is on the "
                          "gate model and the gate effort already", '`echo "$CLAUDE_EFFORT"` prints the effort',
                          "On another model or effort, do not judge here"):
                with self.subTest(file=path.name, words=words):
                    self.assertIn(words, text)

    def test_a_half_done_switch_is_undone(self):
        for name in ORCHESTRATORS:
            with self.subTest(file=name):
                self.assertIn('switch back a model or an effort that did change to what "Start command" names',
                              read(TEMPLATES / name))
        self.assertIn("When one of the two switches went through before the other was refused, switch it back to what "
                      "check 3 set.", " ".join(read(RUN).split()))

    def test_a_refused_switch_back_keeps_the_reviews(self):
        for path in [TEMPLATES / name for name in ORCHESTRATORS] + [RUN]:
            with self.subTest(file=path.name):
                self.assertIn("When only this switch back is refused, the reviews and the pull request stand",
                              " ".join(read(path).split()))

    def test_an_own_session_builder_that_cannot_judge_hands_back_with_no_pull_request(self):
        text = read(PLUGIN / "agents" / "ba-builder.md")
        self.assertIn("push and return as a subagent does, with `pr: none`", text)
        self.assertIn("its own session and ran the reviews returns the pull request number", text)

    def test_a_terminal_line_takes_the_gate_effort(self):
        for path in (ROOT / "ORCHESTRATION.md", PLUGIN / "docs" / "FILES.md"):
            with self.subTest(file=path.name):
                self.assertIn("--model <gate model alias> --effort <gate effort>", read(path))
                self.assertNotIn("--effort high", read(path))

    def test_a_changed_gate_line_also_changes_the_handoff(self):
        for name in ORCHESTRATORS + ("WORKLIST.md",):
            with self.subTest(file=name):
                self.assertIn("in `HANDOFF.md` when the run folder has that file", read(TEMPLATES / name))

    def test_the_terminal_start_checks_the_gate_model_and_not_the_saved_line(self):
        text = " ".join(read(RUN).split())
        self.assertIn('If the model and the effort are the gate model and effort ("The gate model"):** continue', text)
        self.assertIn("when this session is on the model and effort of that run's own terminal line", text)

    def test_a_changed_gate_line_also_changes_the_terminal_line(self):
        for name in ORCHESTRATORS:
            self.assertIn('After a change to the line "Gate model and effort", change the terminal line',
                          read(TEMPLATES / name), name)


class DocsTextTest(unittest.TestCase):
    def test_the_docs_name_each_key(self):
        for path in (SKILLS / "ba-orchestration-setup" / "SKILL.md", PLUGIN / "README.md",
                     PLUGIN / "docs" / "FILES.md", ROOT / "CHANGELOG.md"):
            text = read(path)
            for key in ba_config.MODEL_KEYS:
                with self.subTest(file=path.name, key=key):
                    self.assertIn("`%s`" % key, text)

    def test_the_docs_name_the_limits_and_the_way_back(self):
        self.assertIn("Or a helper start refused its model.", read(PLUGIN / "docs" / "FILES.md"))
        text = read(PLUGIN / "README.md")
        for words in ("the orchestrator does not pick another model itself",
                      'adds the note "verify on the strongest model" to no group. You can still add it by hand.',
                      'the "Plan", "Plan fallback" and "Build" cells',
                      "The `model_` keys in a real run."):
            self.assertIn(words, text)
        self.assertIn("The `model_` keys in the config set a model for each role", read(ROOT / "ORCHESTRATION.md"))


if __name__ == "__main__":
    unittest.main()
