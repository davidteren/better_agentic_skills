"""learn.py: collect the lessons of a run, group them with no model, and keep a leak out of a draft."""

import contextlib
import fcntl
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from script_loader import ROOT, load_script  # noqa: E402

learn = load_script("learn")
FIXTURE = Path(__file__).resolve().parent / "fixtures" / "learn" / "myapp"
SECOND = "2026-02-01-second"

# The sort that a model does in a real run: the text of an item, its theme and its scope.
SORT = {
    "Give each planner the stack base in its brief.": ("brief-too-vague", ""),
    "Add a lint rule for an import that is not used.": ("unused-import", ""),
    "Look at the slow test of the export.": ("slow-test", "project"),
    "Review summary: 3 findings.": ("none", ""),
    "Thank you. I merge this today.": ("none", ""),
    "The new option has no test.": ("missing-test", "project"),
    "The error of the rounding is dropped.": ("silent-error", "project"),
    "The brief did not say which branch to use.": ("brief-too-vague", "plugin"),
}


def call(*argv):
    """Run learn.py. Return (exit code, standard output, standard error)."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = learn.main([str(part) for part in argv])
    return code, out.getvalue(), err.getvalue()


class LearnCase(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.project = Path(self.temp.name) / "myapp"
        shutil.copytree(FIXTURE, self.project)
        self.run_folder = self.project / SECOND

    def items(self):
        lines = (self.run_folder / "learn" / "items.jsonl").read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines]

    def sort(self, leave_out=()):
        themes = {}
        for item in self.items():
            if not item["theme"] and item["text"] not in leave_out:
                theme, scope = SORT[item["text"]]
                themes[item["id"]] = {"theme": theme, "scope": scope} if scope else {"theme": theme}
        (self.run_folder / "learn" / "themes.json").write_text(json.dumps(themes), encoding="utf-8")

    def grouped(self):
        self.assertEqual(call("collect", "--run", self.run_folder)[0], 0)
        self.sort()
        code, out, _ = call("group", "--run", self.run_folder)
        self.assertEqual(code, 0, out)
        groups = json.loads((self.run_folder / "learn" / "groups.json").read_text(encoding="utf-8"))
        return {theme["key"]: theme for theme in groups["themes"]}, out

    def retheme(self, start, theme, scope):
        """Change the entry of the item whose text starts with START, after collect and sort."""
        path = self.run_folder / "learn" / "themes.json"
        themes = json.loads(path.read_text(encoding="utf-8"))
        themes[next(item["id"] for item in self.items() if item["text"].startswith(start))] = {"theme": theme, "scope": scope}
        path.write_text(json.dumps(themes), encoding="utf-8")

    def regrouped(self):
        code, out, _ = call("group", "--run", self.run_folder)
        self.assertEqual(code, 0, out)
        groups = json.loads((self.run_folder / "learn" / "groups.json").read_text(encoding="utf-8"))
        return {theme["key"]: theme for theme in groups["themes"]}, out

    def save_pull_request(self, number, run=None, repo="acme/myapp"):
        folder = (run or self.run_folder) / "learn"
        folder.mkdir(exist_ok=True)
        (folder / ("pr-%d.json" % number)).write_text(json.dumps(
            {"number": number, "repo": repo, "author": None, "comments": {"totalCount": 0, "nodes": []},
             "reviews": {"totalCount": 0, "nodes": []},
             "reviewThreads": {"totalCount": 0, "nodes": []}}), encoding="utf-8")

    def clean_records(self, run=None):
        """Give the run records with no fault. The fixture holds a broken line."""
        run = run or self.run_folder
        (run / "runs.jsonl").write_text('{"group": "B", "pr": null}\n', encoding="utf-8")
        (run / "returns").mkdir(exist_ok=True)

    def draft(self, text, run=None):
        path = Path(self.temp.name) / "draft.md"
        path.write_text(text, encoding="utf-8")
        return call("check", "--run", run or self.run_folder, path)


class CollectTest(LearnCase):
    def test_collect_reads_the_retro_the_verifier_and_the_pull_request(self):
        code, out, _ = call("collect", "--run", self.run_folder)
        self.assertEqual(code, 0)
        self.assertIn("collected: 12 items (comment 2, reply 1, retro 3, thread 3, verifier 3)", out)
        self.assertIn("to sort: 8 items with no theme yet", out)
        self.assertIn("known themes: brief-too-vague, missing-test, silent-error", out)
        by_text = {item["text"]: item for item in self.items()}
        self.assertEqual(by_text["Give each planner the stack base in its brief."]["scope"], "plugin")
        self.assertEqual(by_text["Add a lint rule for an import that is not used."]["scope"], "project")
        self.assertEqual(by_text["Look at the slow test of the export."]["scope"], "")
        # The placeholder line of the retro form is not an item.
        self.assertFalse([text for text in by_text if text.startswith("<")])
        # A marker comment of a review bot is not part of the text.
        self.assertIn("The new option has no test.", by_text)
        self.assertEqual(by_text["The new option has no test."]["fix_commits"], ["abc1234"])

    def test_collect_sets_the_theme_of_the_facts_it_knows(self):
        call("collect", "--run", self.run_folder)
        themes = sorted(item["theme"] for item in self.items() if item["theme"])
        self.assertEqual(themes, ["run:file-outside-plan", "run:reply-names-unknown-commit",
                                  "run:unchecked-claim", "run:unit-not-done"])
        reply = next(item for item in self.items() if item["source"] == "reply")
        self.assertIn("def5678", reply["text"])

    def test_a_file_that_the_pull_request_names_is_no_item_and_a_hard_stop_is_one(self):
        path = self.run_folder / "returns" / "A-verifier.json"
        record = json.loads(path.read_text(encoding="utf-8"))
        record["hard_stops"] = ["A push to the main branch."]
        path.write_text(json.dumps(record), encoding="utf-8")
        call("collect", "--run", self.run_folder)
        texts = {item["text"]: item["theme"] for item in self.items() if item["source"] == "verifier"}
        self.assertEqual(texts, {"Unit U2 is partly done.": "run:unit-not-done",
                                 "1 file changed that neither the plan nor the report names.": "run:file-outside-plan",
                                 "1 hard stop broken.": "run:hard-stop",
                                 "2 claims not checked.": "run:unchecked-claim"})

    def test_a_plan_copy_that_differs_or_is_missing_is_an_item(self):
        path = self.run_folder / "returns" / "A-verifier.json"
        record = json.loads(path.read_text(encoding="utf-8"))
        differs, missing = "The plan copy differs from the plan.", "The plan copy is missing from the diff."
        (self.run_folder / "RULES.md").write_text("Add `--plan-copy-text`.\n", encoding="utf-8")

        def copy(state, noted=False, evidence=None):
            return {"path": "docs/plans/secret-A-plan.md", "state": state, "noted": noted, "evidence": evidence}
        for name, value, texts in (
                ("differs", copy("differs"), [differs]), ("missing", copy("missing"), [missing]),
                ("differs with a reason", copy("differs", True, "A hook changed the secret copy."), []),
                ("missing with a reason", copy("missing", True, "The secret copy has a token."), []),
                ("same", copy("same"), []), ("not compared", copy("not compared"), []),
                ("a list", ["differs"], []), ("a text", "differs", []), ("a state that is a list", copy(["differs"]), [])):
            with self.subTest(name):
                record["plan_copy"] = value
                path.write_text(json.dumps(record), encoding="utf-8")
                self.assertEqual(call("collect", "--run", self.run_folder)[0], 0)
                found = [item for item in self.items() if item["source"] == "verifier"]
                self.assertNotIn("secret", json.dumps(found))
                self.assertEqual([(item["scope"], item["text"]) for item in found
                                  if item["theme"] == "run:plan-copy-not-same"], [("plugin", text) for text in texts])

    def test_missing_from_a_verifier_that_did_not_read_the_head_is_no_item(self):
        # Before 1.2.0 `missing` could also be a copy that a lower pull request added and this one did not change.
        path = self.run_folder / "returns" / "A-verifier.json"
        record = json.loads(path.read_text(encoding="utf-8"))
        rules = self.run_folder / "RULES.md"
        for name, text, state, count in (("older rules", "Add `--plan-copy`.\n", "missing", 0),
                                         ("no rules file", None, "missing", 0),
                                         ("older rules, differs", "Add `--plan-copy`.\n", "differs", 1)):
            with self.subTest(name):
                rules.unlink(missing_ok=True)
                if text is not None:
                    rules.write_text(text, encoding="utf-8")
                record["plan_copy"] = {"path": "docs/plans/A-plan.md", "state": state, "noted": False, "evidence": None}
                path.write_text(json.dumps(record), encoding="utf-8")
                self.assertEqual(call("collect", "--run", self.run_folder)[0], 0)
                self.assertEqual(len([item for item in self.items() if item["theme"] == "run:plan-copy-not-same"]), count)

    def test_a_second_record_with_another_copy_state_is_no_second_item(self):
        path = self.run_folder / "returns" / "A-verifier.json"
        record = json.loads(path.read_text(encoding="utf-8"))
        record["plan_copy"] = {"path": "docs/plans/A-plan.md", "state": "differs", "noted": False, "evidence": None}
        with (self.run_folder / "runs.jsonl").open("a", encoding="utf-8") as file:
            file.write(json.dumps(record) + "\n")
        record["plan_copy"]["state"] = "missing"
        path.write_text(json.dumps(record), encoding="utf-8")
        call("collect", "--run", self.run_folder)
        self.assertEqual([item["text"] for item in self.items() if item["theme"] == "run:plan-copy-not-same"],
                         ["The plan copy differs from the plan."])  # the first record that is read gives the sentence

    def test_no_text_of_a_verifier_record_is_in_a_plugin_item(self):
        # Issue 88: a verifier item has the scope "plugin", and a plugin lesson can go to a public repository.
        path = self.run_folder / "returns" / "A-verifier.json"
        record = json.loads(path.read_text(encoding="utf-8"))
        record["units"] = [
            {"unit": "U1", "status": "done", "evidence": "secret line one"},
            {"unit": "U2", "status": "partly", "evidence": "secret line two"},
            {"unit": "the secret export", "status": "not done", "evidence": None},
            {"unit": "U10b", "status": "not done", "evidence": "secret line three"}]
        record["out_of_scope"] = ["lib/secret_a.py",
                                  {"file": "lib/secret_b.py", "noted": False, "evidence": "secret reason"},
                                  {"file": "lib/secret_c.py", "noted": True, "evidence": "secret note"}]
        record["hard_stops"] = ["A secret push.", "A secret release."]
        record["unchecked_claims"] = ["The secret is faster."]
        path.write_text(json.dumps(record), encoding="utf-8")
        self.assertEqual(call("collect", "--run", self.run_folder)[0], 0)
        found = [item for item in self.items() if item["source"] == "verifier"]
        self.assertEqual([(item["scope"], item["text"]) for item in found], [
            ("plugin", "Unit U2 is partly done."),
            ("plugin", "Unit in row 3 of the record is not done."),
            ("plugin", "Unit U10b is not done."),
            ("plugin", "2 files changed that neither the plan nor the report names."),
            ("plugin", "2 hard stops broken."),
            ("plugin", "1 claim not checked.")])
        self.assertNotIn("secret", json.dumps(found))
        self.assertEqual(len({item["id"] for item in found}), 6)
        self.sort()
        samples = {key: theme["sample"] for key, theme in self.regrouped()[0].items() if key.startswith("run:")}
        self.assertNotIn("secret", json.dumps(samples))
        self.assertTrue(self.regrouped()[0]["run:unit-not-done"]["propose"])  # three units of one pull request
        self.assertFalse(self.regrouped()[0]["run:file-outside-plan"]["propose"])  # one pull request is one time

    def test_a_second_record_of_a_group_is_no_second_item(self):
        # A fix round: the line of the log holds the first check, and the return file holds the last one.
        path = self.run_folder / "returns" / "A-verifier.json"
        record = json.loads(path.read_text(encoding="utf-8"))
        record["units"][1]["status"] = "not done"
        record["out_of_scope"] = ["lib/a.py", "lib/b.py"]
        with (self.run_folder / "runs.jsonl").open("a", encoding="utf-8") as file:
            file.write(json.dumps(record) + "\n")
        record["units"][1]["status"] = "partly"
        record["out_of_scope"] = ["lib/a.py"]
        path.write_text(json.dumps(record), encoding="utf-8")
        call("collect", "--run", self.run_folder)
        texts = [item["text"] for item in self.items() if item["source"] == "verifier"]
        self.assertEqual(texts, ["Unit U2 is not done.", "2 files changed that neither the plan nor the report names.",
                                 "2 claims not checked."])  # the first record that is read gives the sentence
        self.sort()
        self.assertFalse(self.regrouped()[0]["run:file-outside-plan"]["propose"])  # one pull request is one time

    def test_a_new_row_order_in_a_second_record_gives_no_second_item(self):
        path = self.run_folder / "returns" / "A-verifier.json"
        record = json.loads(path.read_text(encoding="utf-8"))
        record["units"] = [{"unit": "the secret export ", "status": "partly"}, {"unit": "U1", "status": "done"}]
        with (self.run_folder / "runs.jsonl").open("a", encoding="utf-8") as file:
            file.write(json.dumps(record) + "\n")
        record["units"][0]["unit"] = "the secret export"
        record["units"] = record["units"][::-1] + [{"unit": " API2", "status": "not done"}, {"status": "not done"}]
        path.write_text(json.dumps(record), encoding="utf-8")
        call("collect", "--run", self.run_folder)
        found = [item for item in self.items() if item["theme"] == "run:unit-not-done"]
        self.assertEqual([item["text"] for item in found], [
            "Unit in row 1 of the record is partly done.", "Unit in row 3 of the record is not done.",
            "Unit in row 4 of the record is not done."])
        self.assertNotRegex(json.dumps(found), "secret|API2")

    def test_a_verifier_line_of_the_log_counts_after_the_return_file_is_written_again(self):
        path = self.run_folder / "returns" / "A-verifier.json"
        record = json.loads(path.read_text(encoding="utf-8"))
        with (self.run_folder / "runs.jsonl").open("a", encoding="utf-8") as file:
            file.write(json.dumps(record) + "\n")

        def missing_units():
            _, _, err = call("collect", "--run", self.run_folder)
            self.assertIn("skipped: line 2 of runs.jsonl is not a JSON object", err)
            return [item["text"] for item in self.items() if item["theme"] == "run:unit-not-done"]

        text = "Unit U2 is partly done."
        self.assertEqual(missing_units(), [text])  # the same fact in both records is one item
        record["units"][1]["status"] = "done"
        path.write_text(json.dumps(record), encoding="utf-8")
        self.assertEqual(missing_units(), [text])

    def test_the_text_of_each_reply_and_of_each_review_reaches_the_sort(self):
        self.save_pull_request(9)
        path = self.run_folder / "learn" / "pr-9.json"
        data = json.loads(path.read_text(encoding="utf-8"))

        def said(url, body):
            return {"author": {"__typename": "Bot", "login": "bot"}, "url": url, "body": body}

        data["reviews"] = {"totalCount": 2, "nodes": [said("r1", "The whole design has a gap."), said("r2", "<!-- x -->")]}
        data["reviewThreads"] = {"totalCount": 1, "nodes": [{"isResolved": True, "path": "a.py", "comments": {
            "totalCount": 3, "nodes": [said("c1", "This can crash."), said("c2", "Not valid: the caller checks it."),
                                       said("c3", "I agree.")]}}]}
        path.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(call("collect", "--run", self.run_folder)[0], 0)
        found = {item["source"]: item for item in self.items() if item.get("pr") == 9}
        self.assertEqual(sorted(found), ["review", "thread"])
        self.assertEqual(found["thread"]["reply_texts"], ["Not valid: the caller checks it.", "I agree."])
        self.assertEqual(found["thread"]["fix_commits"], [])
        self.assertEqual(found["review"]["text"], "The whole design has a gap.")

    def test_a_cut_commit_list_gives_no_reply_item(self):
        path = self.run_folder / "learn" / "pr-7.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["commits"]["totalCount"] = 250
        path.write_text(json.dumps(data), encoding="utf-8")
        call("collect", "--run", self.run_folder)
        self.assertFalse([item for item in self.items() if item["source"] == "reply"])

    def test_collect_gives_the_same_ids_each_time(self):
        call("collect", "--run", self.run_folder)
        first = [item["id"] for item in self.items()]
        call("collect", "--run", self.run_folder)
        self.assertEqual(first, [item["id"] for item in self.items()])
        self.assertEqual(len(first), len(set(first)))

    def test_collect_works_before_the_retro_is_written(self):
        (self.run_folder / "reports" / "RETRO.md").unlink()
        code, out, _ = call("collect", "--run", self.run_folder)
        self.assertEqual(code, 0)
        self.assertIn("retro: reports/RETRO.md is not written yet", out)
        self.assertNotIn("retro", {item["source"] for item in self.items()})

    def test_a_retro_with_no_item_says_so(self):
        (self.run_folder / "reports" / "RETRO.md").write_text(
            "# Retro\n\n## What to change next run\n\n1. <one line per change>\n", encoding="utf-8")
        code, out, _ = call("collect", "--run", self.run_folder)
        self.assertEqual(code, 0)
        self.assertIn('retro: no item under "What to change next run" in reports/RETRO.md', out)

    def test_a_retro_line_can_have_a_star_and_a_bold_tag(self):
        (self.run_folder / "reports" / "RETRO.md").write_text(
            "# Retro\n\n## What to change next run\n\n* **plugin:** Name the base branch.\n- **Project**: Add a test.\n",
            encoding="utf-8")
        self.assertEqual(call("collect", "--run", self.run_folder)[0], 0)
        retro = {item["text"]: item["scope"] for item in self.items() if item["source"] == "retro"}
        self.assertEqual(retro, {"Name the base branch.": "plugin", "Add a test.": "project"})

    def test_a_crash_is_a_tool_fault_and_not_a_refusal(self):
        (self.run_folder / "returns" / "X-verifier.json").write_text('{"units": 5}', encoding="utf-8")
        code, _, err = call("collect", "--run", self.run_folder)
        self.assertEqual(code, 2)
        self.assertIn("error: unexpected failure in learn.py", err)

    def test_a_relative_path_and_a_home_path_are_run_folders(self):
        here = os.getcwd()
        self.addCleanup(os.chdir, here)
        os.chdir(self.run_folder)
        self.assertEqual(call("collect", "--run", ".")[0], 0)
        self.assertEqual({item["run"] for item in self.items()}, {SECOND})
        with mock.patch.dict(os.environ, {"HOME": self.temp.name}):
            self.assertEqual(call("collect", "--run", "~/myapp/" + SECOND)[0], 0)

    def test_a_folder_that_is_not_a_run_folder_is_refused(self):
        code, _, err = call("collect", "--run", self.project)
        self.assertEqual(code, 2)
        self.assertIn("not a run folder", err)


class GroupTest(LearnCase):
    """The grouping step, with a fixture run folder and no model (issue 22, acceptance check 2)."""

    def test_a_theme_of_two_runs_is_repeated_and_proposed(self):
        themes, out = self.grouped()
        theme = themes["missing-test"]
        self.assertEqual((theme["seen_here"], theme["seen_other"], theme["other_runs"]), (1, 1, ["2026-01-10-first"]))
        self.assertTrue(theme["repeated"] and theme["propose"])
        self.assertEqual(theme["scope"], "project")
        self.assertIn("propose: missing-test (project): seen 1 in this run, 1 in other runs", out)

    def test_a_theme_of_two_items_of_one_run_is_repeated(self):
        theme = self.grouped()[0]["brief-too-vague"]
        self.assertEqual((theme["seen_here"], theme["seen_other"]), (2, 1))
        self.assertTrue(theme["repeated"] and theme["from_retro"] and theme["propose"])
        self.assertEqual(theme["scope"], "plugin")

    def test_a_retro_item_is_proposed_when_it_is_seen_one_time(self):
        theme = self.grouped()[0]["unused-import"]
        self.assertFalse(theme["repeated"])
        self.assertTrue(theme["from_retro"] and theme["propose"])

    def test_a_theme_that_an_earlier_run_rejected_is_not_proposed_again(self):
        themes, out = self.grouped()
        self.assertTrue(themes["silent-error"]["repeated"])
        self.assertFalse(themes["silent-error"]["propose"])
        self.assertIn("decided: silent-error: rejected (one case, not worth a rule) in another run", out)

    def test_a_finding_of_one_time_is_counted_and_not_proposed(self):
        themes, out = self.grouped()
        self.assertFalse(themes["run:unit-not-done"]["propose"])
        self.assertNotIn("none", themes)
        self.assertIn("grouped: 9 themes, 4 to propose, 4 seen one time", out)

    def test_an_item_with_no_theme_stops_the_grouping(self):
        call("collect", "--run", self.run_folder)
        self.sort(leave_out=("The new option has no test.",))
        code, out, _ = call("group", "--run", self.run_folder)
        self.assertEqual(code, 1)
        self.assertIn("unsorted: ", out)
        self.assertIn("The new option has no test.", out)
        self.assertFalse((self.run_folder / "learn" / "groups.json").exists())

    def test_a_wrong_theme_key_or_scope_is_refused(self):
        call("collect", "--run", self.run_folder)
        for entry in ({"theme": "Missing Test", "scope": "project"}, {"theme": "missing-test", "scope": "everyone"}):
            with self.subTest(entry=entry):
                self.sort()
                path = self.run_folder / "learn" / "themes.json"
                themes = json.loads(path.read_text(encoding="utf-8"))
                target = next(item["id"] for item in self.items() if item["text"] == "The new option has no test.")
                themes[target] = entry
                path.write_text(json.dumps(themes), encoding="utf-8")
                code, out, _ = call("group", "--run", self.run_folder)
                self.assertEqual(code, 1)
                self.assertIn("refused: %s" % target, out)

    def test_an_entry_for_an_item_that_is_gone_is_a_note(self):
        call("collect", "--run", self.run_folder)
        self.sort()
        path = self.run_folder / "learn" / "themes.json"
        themes = json.loads(path.read_text(encoding="utf-8"))
        themes["000000000000"] = {"theme": "old-item", "scope": "plugin"}
        path.write_text(json.dumps(themes), encoding="utf-8")
        code, out, _ = call("group", "--run", self.run_folder)
        self.assertEqual(code, 0)
        self.assertIn("note: learn/themes.json names 1 id with no item now, not counted", out)

    def test_group_before_collect_is_a_tool_fault(self):
        (self.run_folder / "learn" / "items.jsonl").unlink(missing_ok=True)
        code, _, err = call("group", "--run", self.run_folder)
        self.assertEqual(code, 2)
        self.assertIn("run collect first", err)

    def test_an_open_state_with_a_reason_is_proposed_again(self):
        (self.project / "2026-01-10-first" / "learn" / "proposals.md").write_text(
            "| Key | Scope | Finding | Seen | Target | Draft change | State |\n|---|---|---|---|---|---|---|\n"
            "| `brief-too-vague` | plugin | f | 2 | t | d | open(later) |\n", encoding="utf-8")
        self.assertTrue(self.grouped()[0]["brief-too-vague"]["propose"])

    def test_an_earlier_table_with_no_key_and_state_cells_is_named(self):
        (self.project / "2026-01-10-first" / "learn" / "proposals.md").write_text(
            "| key | state |\n|---|---|\n| `brief-too-vague` | rejected |\n", encoding="utf-8")
        self.assertIn("note: 2026-01-10-first/learn/proposals.md has no table with the cells Key and State",
                      self.grouped()[1])

    def test_a_saved_pull_request_that_is_no_object_is_named(self):
        (self.run_folder / "learn" / "pr-9.json").write_text("[]", encoding="utf-8")
        self.assertIn("skipped: learn/pr-9.json cannot be read, so it gave no item",
                      call("collect", "--run", self.run_folder)[2])

    def test_a_theme_with_both_scopes_stays_in_the_project(self):
        self.grouped()
        self.retheme("Look at the slow test", "brief-too-vague", "project")
        themes, out = self.regrouped()
        self.assertEqual(themes["brief-too-vague"]["scope"], "project")
        self.assertIn("note: brief-too-vague holds both scopes, so it stays in the project", out)

    def test_a_sort_that_is_not_the_tag_of_the_retro_line_stays_in_the_project(self):
        self.grouped()
        self.retheme("Give each planner", "brief-too-vague", "project")
        themes, out = self.regrouped()
        self.assertEqual(themes["brief-too-vague"]["scope"], "project")
        self.assertRegex(out, "note: [0-9a-f]{12} has the scope plugin, and learn/themes.json says project, so it counts")

    def test_a_project_tag_is_not_turned_into_a_plugin_lesson(self):
        path = self.run_folder / "reports" / "RETRO.md"
        path.write_text("# Retro\n\n## What to change next run\n\n1. project: Order the imports.\n", encoding="utf-8")
        call("collect", "--run", self.run_folder)
        self.sort(leave_out=("Order the imports.",))
        self.retheme("Order the imports.", "import-order", "plugin")
        self.assertEqual(self.regrouped()[0]["import-order"]["scope"], "project")

    def test_an_other_state_is_read_from_the_last_cell(self):
        (self.project / "2026-01-10-first" / "learn" / "proposals.md").write_text(
            "| Key | Scope | Finding | Seen | Target | Draft change | State |\n|---|---|---|---|---|---|---|\n"
            "| `silent-error` | project | An error | is dropped. | 1 | A lint rule | Refuse it. | Rejected (one case) |\n"
            "| `brief-too-vague` | plugin | A brief was vague. | 1 | A rule line | Name the branch. | maybe |\n",
            encoding="utf-8")
        themes, out = self.grouped()
        self.assertEqual(themes["silent-error"]["other_state"], "rejected (one case)")
        self.assertFalse(themes["silent-error"]["propose"])
        self.assertTrue(themes["brief-too-vague"]["propose"])
        self.assertIn("note: brief-too-vague has the state 'maybe' in 2026-01-10-first/learn/proposals.md; it counts as open", out)

    def earlier_table(self, state, run="2026-01-10-first"):
        (self.project / run / "learn" / "proposals.md").write_text(
            "| Key | State |\n|---|---|\n| `brief-too-vague` | %s |\n" % state, encoding="utf-8")

    def test_the_first_word_of_a_state_decides(self):
        for state, propose in (
                ("posted: https://example.invalid/1", False), ("posted, https://example.invalid/1", False),
                ("`posted` https://example.invalid/1", False), ("posted.", False), ("accepted.", False),
                ("**accepted** (in part)", False), ("rejected: one case", False), ("open.", True), ("`open`", True)):
            with self.subTest(state=state):
                self.earlier_table(state)
                themes, out = self.grouped()
                self.assertEqual(themes["brief-too-vague"]["propose"], propose)
                self.assertNotIn("it counts as open", out)

    def test_the_newer_of_two_other_states_counts(self):
        shutil.copytree(self.project / "2026-01-10-first", self.project / "2026-01-20-next")
        self.earlier_table("rejected")
        self.earlier_table("open", "2026-01-20-next")
        self.assertTrue(self.grouped()[0]["brief-too-vague"]["propose"])

    def test_a_post_of_an_earlier_run_wins_over_its_table(self):
        self.earlier_table("open")
        posted = self.project / "2026-01-10-first" / "learn" / "posted.jsonl"
        posted.write_text('{"key": "brief-too-vague", "url": "https://example.invalid/1"}\n{broken\n', encoding="utf-8")
        themes, out = self.grouped()
        self.assertFalse(themes["brief-too-vague"]["propose"])
        self.assertEqual(themes["brief-too-vague"]["other_state"], "posted https://example.invalid/1")
        self.assertIn("(other run 2026-01-10-first), so post refuses each draft", out)

    def test_a_theme_that_was_a_project_theme_in_an_earlier_run_stays_in_the_project(self):
        self.grouped()
        self.retheme("The new option has no test.", "missing-test", "plugin")
        themes, out = self.regrouped()
        self.assertEqual(themes["missing-test"]["scope"], "project")
        self.assertIn("note: missing-test holds both scopes, so it stays in the project", out)

    def test_a_new_collect_and_a_refused_group_leave_no_old_groups(self):
        groups = self.run_folder / "learn" / "groups.json"
        self.grouped()
        call("collect", "--run", self.run_folder)
        self.assertFalse(groups.exists())
        self.grouped()
        self.sort(leave_out=("The new option has no test.",))
        self.assertEqual(call("group", "--run", self.run_folder)[0], 1)
        self.assertFalse(groups.exists())

    def test_an_earlier_run_that_cannot_be_read_in_full_keeps_each_theme_in_the_project(self):
        folder = self.project / "2026-01-10-first" / "learn"
        self.assertIn("plugin", {theme["scope"] for theme in self.grouped()[0].values()})
        items, themes = [(folder / name).read_text(encoding="utf-8") for name in ("items.jsonl", "themes.json")]
        for name, text in (("themes.json", "[]"), ("themes.json", "{}"), ("items.jsonl", items + '{"id": "x", "sco\n')):
            with self.subTest(name=name, text=text[-20:]):
                (folder / "items.jsonl").write_text(items, encoding="utf-8")
                (folder / "themes.json").write_text(themes, encoding="utf-8")
                (folder / name).write_text(text, encoding="utf-8")
                found, out = self.regrouped()
                self.assertEqual({theme["scope"] for theme in found.values()}, {"project"})
                self.assertIn("note: a project theme of 2026-01-10-first can be unknown", out)

    def test_a_broken_item_line_of_this_run_stops_the_grouping(self):
        self.grouped()
        with (self.run_folder / "learn" / "items.jsonl").open("a", encoding="utf-8") as file:
            file.write('{"id": "x", "sco\n')
        code, out, _ = call("group", "--run", self.run_folder)
        self.assertEqual(code, 1)
        self.assertIn("of items.jsonl is not a JSON object", out)

    def test_an_earlier_run_with_a_broken_sort_is_named(self):
        (self.project / "2026-01-10-first" / "learn" / "themes.json").write_text("[]", encoding="utf-8")
        self.assertEqual(call("collect", "--run", self.run_folder)[0], 0)
        self.sort()
        code, out, _ = call("group", "--run", self.run_folder)
        self.assertEqual(code, 0, out)
        self.assertIn("other run 2026-01-10-first: left out, its learn/themes.json is not a JSON object", out)

    def test_a_folder_with_learn_data_that_is_not_complete_keeps_each_theme_in_the_project(self):
        first = self.project / "2026-01-10-first"
        for name in ("WORKLIST.md", "learn/items.jsonl"):
            with self.subTest(missing=name):
                text = (first / name).read_text(encoding="utf-8")
                (first / name).unlink()
                themes, out = self.grouped()
                self.assertIn("other run 2026-01-10-first: left out, it holds learn data and no %s\n" % name, out)
                self.assertEqual({theme["scope"] for theme in themes.values()}, {"project"})
                self.assertEqual({theme["seen_other"] for theme in themes.values()}, {0})
                (first / name).write_text(text, encoding="utf-8")

    def test_each_other_run_counts_also_one_with_a_later_name(self):
        shutil.move(str(self.project / "2026-01-10-first"), str(self.project / "2026-02-01-third"))
        themes, _ = self.grouped()
        self.assertEqual(themes["missing-test"]["other_runs"], ["2026-02-01-third"])
        self.retheme("The new option has no test.", "missing-test", "plugin")
        self.assertEqual(self.regrouped()[0]["missing-test"]["scope"], "project")
        posted = self.project / "2026-02-01-third" / "learn" / "posted.jsonl"
        posted.write_text('{"key": "brief-too-vague", "url": "https://example.invalid/1"}\n', encoding="utf-8")
        self.assertFalse(self.regrouped()[0]["brief-too-vague"]["propose"])

    def test_on_one_day_a_decided_state_wins_over_an_open_one(self):
        shutil.copytree(self.project / "2026-01-10-first", self.project / "2026-01-10-other")
        for first, other in (("rejected", "open"), ("open", "rejected")):
            with self.subTest(first=first):
                self.earlier_table(first)
                self.earlier_table(other, "2026-01-10-other")
                self.assertEqual(self.grouped()[0]["brief-too-vague"]["other_state"], "rejected")

    def test_items_that_are_older_than_a_source_stop_the_grouping(self):
        self.grouped()
        self.save_pull_request(9)
        path = self.run_folder / "learn" / "pr-9.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["comments"] = {"totalCount": 1, "nodes": [{"author": None, "url": "c1", "body": "A new comment."}]}
        path.write_text(json.dumps(data), encoding="utf-8")
        code, _, err = call("group", "--run", self.run_folder)
        self.assertEqual(code, 2)
        self.assertIn("run collect again", err)
        self.assertFalse((self.run_folder / "learn" / "groups.json").exists())


class PlanCheckTest(LearnCase):
    def plan(self, text):
        path = self.run_folder / "plan.md"
        path.write_text("# Plan\n\n%s\n" % text, encoding="utf-8")
        return call("check", "--run", self.run_folder, "--plan", path)

    def test_private_text_in_a_plan_is_refused_and_not_quoted(self):
        token = "ghp_" + "a1B2" * 6
        for text, kind, secret in (
                ("Read `/Users/sam/app/x.py`.", "a home path", "sam"), ("In /home/sam/app.", "a home path", "sam"),
                (r"In C:\Users\sam\app.", "a home path", "sam"), ("file:///Users/sam/x", "a home path", "sam"),
                ("Run cc -I/Users/sam/x.", "a home path", "sam"), ("**/Users/sam/x**", "a home path", "sam"),
                ("Write to sam@example.com.client.io.", "an email address", "sam"),
                ("echo x >/home/sam/log", "a home path", "sam"), ("/mnt/c/Users/sam/x", "a home path", "sam"),
                (r"C:\\Users\\sam", "a home path", "sam"), ("_sam@client.com_", "an email address", "sam"),
                ("__sam@client.com__", "an email address", "sam"), ("sam@client.com--", "an email address", "sam"),
                (r"c:\users\sam\x", "a home path", "sam"), ("<code>/Users/sam/x</code>", "a home path", "sam"),
                ("<br>/home/sam/x", "a home path", "sam"), ("GET /home/dashboard", "a home path", "dashboard"), ("sam@example.com.au", "an email address", "sam"),
                ("Ask sam.lee@client.co.uk now.", "an email address", "sam"), ("Use %s." % token, "a token", token)):
            with self.subTest(text=text):
                code, out, err = self.plan(text)
                self.assertEqual(code, 1, out + err)
                self.assertIn("refused: line 3: %s" % kind, out + err)
                self.assertNotIn(secret, (out + err).replace(str(self.run_folder), ""))

    def test_normal_plan_text_passes(self):
        for text in ("Change `app/views/home/index.html.erb` and `src/Users/list.ts` (#12, commit 0a1b2c3d).",
                     "GET /users/1 and /users/sign_in", "Read `/Users/<name>/app` and `home/x`.",
                     "uses: actions/checkout@v4.1.1, tool@1.2.3, `@property`, icon@2x.png",
                     "git@github.com:acme/app.git, noreply@acme.com, a@example.com, b@mail.example.org, c@acme.test"):
            with self.subTest(text=text):
                code, out, err = self.plan(text)
                self.assertEqual(code, 0, out + err)

    def test_a_plan_that_cannot_be_read_is_not_clean(self):
        code, _, err = call("check", "--run", self.run_folder, "--plan", self.run_folder / "none.md")
        self.assertEqual(code, 2)
        self.assertIn("cannot read the plan", err)


class LeakCheckTest(LearnCase):
    def setUp(self):
        super().setUp()
        self.save_pull_request(8)
        self.clean_records()

    def test_a_draft_in_general_words_is_clean(self):
        code, out, _ = self.draft("# Name the base branch in a brief\n\n## What\n\nA brief did not name the base branch. "
                                  "See https://github.com/davidteren/better_agentic_skills/issues/54 and "
                                  "davidteren/better_agentic_skills#22.\n")
        self.assertEqual((code, out[:6]), (0, "clean:"))

    def test_a_sentence_of_unit_evidence_is_refused_without_quoting_it(self):
        # The file name alone identifies a verifier. An old draft can predate the fixed sentences.
        record = {"pr": 7, "units": [{"unit": "U2", "status": "partly",
                                     "evidence": "The check ran. The spool keeps a second copy! Is that expected?"}]}
        (self.run_folder / "returns" / "A-verifier.json").write_text(json.dumps(record), encoding="utf-8")
        for text in ("U2 partly: The spool keeps a second copy!",
                     "> The **spool** keeps\n> a second  copy.",
                     "The sp**oo**l keeps a %73econd COPY"):
            with self.subTest(text=text):
                self.assertEqual(self.draft("# A title\n\n" + text),
                                 (1, "refused: line 3: a sentence from a verifier note\n", ""))

    def test_a_sentence_after_closing_markdown_or_a_file_name_is_refused(self):
        for first in ("_The first check ran._", "[The first check ran.]",
                      "The patch touches worker.c.", "The patch touches x.h."):
            with self.subTest(first=first):
                note = first + " The spool keeps a second copy."
                record = {"pr": 7, "units": [{"unit": "U2", "status": "partly", "evidence": note}]}
                (self.run_folder / "returns" / "A-verifier.json").write_text(json.dumps(record), encoding="utf-8")
                self.assertEqual(self.draft("# A title\n\nThe spool keeps a second copy."),
                                 (1, "refused: line 3: a sentence from a verifier note\n", ""))

    def test_a_call_of_one_word_is_refused_but_the_ordinary_word_is_allowed(self):
        record = {"pr": 7, "role": "verifier", "units": [
            {"unit": "U2", "status": "partly", "evidence": "+    rotatespool()"},
            {"unit": "U3", "status": "done", "evidence": "+    open()"}]}
        (self.run_folder / "runs.jsonl").write_text(json.dumps(record) + "\n", encoding="utf-8")
        for text in ("U2 partly: + rotatespool()", "`rotatespool()`", "`open( )`"):
            with self.subTest(text=text):
                self.assertEqual(self.draft("# A title\n\n" + text),
                                 (1, "refused: line 3: a sentence from a verifier note\n", ""))
        self.assertEqual(self.draft("# Work done\n\nLeave this question open.")[0], 0)

    def test_an_earlier_verifier_line_counts_even_for_a_done_unit(self):
        before = {"group": "A", "role": "verifier", "pr": 7, "units": [
            {"unit": "U1", "status": "done", "evidence": "+    return queue.peek(old_slot)"},
            {"unit": "U2", "status": "done", "evidence": "+    clearStaleBuffer()"}]}
        after = dict(before, units=[])
        builder = {"group": "A", "role": "builder", "pr": 7, "outcome": "The new gate ran."}
        (self.run_folder / "runs.jsonl").write_text(
            "".join(json.dumps(row) + "\n" for row in (before, builder, after)), encoding="utf-8")
        self.assertEqual(self.draft("# `return queue.peek(old_slot)`\n\nA finding."),
                         (1, "refused: line 1: a sentence from a verifier note\n", ""))
        self.assertEqual(self.draft("# A title\n\n`clearStaleBuffer()`")[0], 1)
        self.assertEqual(self.draft("# A title\n\nThe new gate ran. Do not return queue.peek(old_slots).")[0], 0)

    def test_the_other_verifier_notes_count_too(self):
        note = "The buffer held both copies."
        for fields in ({"out_of_scope": [{"file": "README.md", "noted": True, "evidence": note}]},
                       {"out_of_scope": ["README.md: " + note]}, {"plan_copy": {"evidence": note}},
                       {"tools_skipped": [{"reason": note}]}, {"hard_stops": [note]},
                       {"unchecked_claims": ["First claim.", note]}, {"open_questions": [note]}, {"outcome": note}):
            with self.subTest(fields=fields):
                (self.run_folder / "runs.jsonl").write_text(
                    json.dumps(dict(fields, role="verifier", pr=7)) + "\n", encoding="utf-8")
                self.assertEqual(self.draft("# A title\n\n" + note),
                                 (1, "refused: line 3: a sentence from a verifier note\n", ""))

    def test_the_fixed_sentences_are_allowed_even_when_a_note_repeats_them(self):
        path = self.run_folder / "returns" / "A-verifier.json"
        record = json.loads(path.read_text(encoding="utf-8"))
        record["units"].append({"unit": "a long name", "status": "not done", "evidence": None})
        record["hard_stops"] = ["Unit U2 is partly done.", "The spool stalled."]
        record["open_questions"] = ["not done", "2 claims not checked.", "the plan", "hard stops", "done", " "]
        path.write_text(json.dumps(record), encoding="utf-8")
        self.assertEqual(call("collect", "--run", self.run_folder)[0], 0)
        fixed = [item["text"] for item in self.items() if item["source"] == "verifier"]
        self.assertEqual(len(fixed), 5)
        self.assertEqual(self.draft("# Work done\n\n" + "\n".join(fixed))[0], 0)
        self.assertEqual(self.draft("# A title\n\n" + fixed[0] + " The spool stalled.")[0], 1)

    def test_the_plan_copy_sentences_are_allowed(self):
        path = self.run_folder / "returns" / "A-verifier.json"
        record = json.loads(path.read_text(encoding="utf-8"))
        (self.run_folder / "RULES.md").write_text("Add `--plan-copy-text`.\n", encoding="utf-8")
        for state, sentence in (("differs", "The plan copy differs from the plan."),
                                ("missing", "The plan copy is missing from the diff.")):
            with self.subTest(state):
                record["plan_copy"] = {"path": "docs/plans/A-plan.md", "state": state, "noted": False, "evidence": None}
                record["open_questions"] = [sentence, "The spool stalled."]
                path.write_text(json.dumps(record), encoding="utf-8")
                self.assertEqual(call("collect", "--run", self.run_folder)[0], 0)
                self.assertIn(sentence, [item["text"] for item in self.items()])
                self.assertEqual(self.draft("# Work done\n\n" + sentence)[0], 0)
                self.assertEqual(self.draft("# Work done\n\n" + sentence + " The spool stalled.")[0], 1)

    def test_a_fixed_sentence_is_allowed_with_other_formatting(self):
        path = self.run_folder / "returns" / "A-verifier.json"
        record = json.loads(path.read_text(encoding="utf-8"))
        record["open_questions"] = ["not checked", "Unit U2 is partly done.", "The spool stalled."]
        path.write_text(json.dumps(record), encoding="utf-8")
        for text in ("**2 claims** not checked.", "2 CLAIMS not checked", "2 claims\nnot checked.",
                     "Unit `U2` is **partly done**."):
            with self.subTest(text=text):
                self.assertEqual(self.draft("# Work done\n\n" + text)[0], 0)
        for text in ("The gate was **not** checked.", "**2 claims** not checked. The *spool* stalled."):
            with self.subTest(text=text):
                self.assertEqual(self.draft("# Work done\n\n" + text),
                                 (1, "refused: line 3: a sentence from a verifier note\n", ""))

    def test_a_call_with_the_words_of_a_fixed_sentence_is_refused(self):
        for name, text in (("not_checked()", "2 claims: `not_checked()` returned false."),
                           ("is_not_done()", "Unit U2: is_not_done() returned true."),
                           ("done()", "Unit U2 is partly done()."), ("claims()", "2 `claims()` not checked.")):
            with self.subTest(name=name):
                record = {"pr": 7, "units": [{"unit": "U2", "status": "partly", "evidence": "+    " + name}]}
                (self.run_folder / "returns" / "A-verifier.json").write_text(json.dumps(record), encoding="utf-8")
                self.assertEqual(self.draft("# A title\n\n" + text),
                                 (1, "refused: line 3: a sentence from a verifier note\n", ""))

    def test_a_short_part_of_a_note_does_not_refuse_ordinary_text(self):
        path = self.run_folder / "returns" / "A-verifier.json"
        record = {"pr": 7, "units": [{"unit": "U2", "status": "done", "evidence": "+    return spool ? 1 : 0"}],
                  "outcome": "Two units miss a test, i.e. the run. Spool leaks.", "open_questions": ["Plugin version: 0.8.16"]}
        path.write_text(json.dumps(record), encoding="utf-8")
        self.assertEqual(self.draft("# A title\n\nThe run had version 1.0 and then version 0.8.16.")[0], 0)
        for text in ("`return spool ? 1 : 0`", "The spool leaks."):
            with self.subTest(text=text):
                self.assertEqual(self.draft("# A title\n\n" + text),
                                 (1, "refused: line 3: a sentence from a verifier note\n", ""))

    def test_a_unit_name_is_refused_and_a_unit_id_is_allowed(self):
        for unit, code in (("Export of the ledger rows", 1), ("U10b", 0), ("3", 0), (3, 0), (None, 0)):
            with self.subTest(unit=unit):
                (self.run_folder / "returns" / "A-verifier.json").write_text(
                    json.dumps({"pr": 7, "units": [{"unit": unit, "status": "done"}]}), encoding="utf-8")
                self.assertEqual(self.draft("# A title\n\nThe export of the ledger rows, U10b and 3.")[0], code)

    def test_a_sentence_without_its_label_is_refused(self):
        for note in ("#12: the spool keeps a second copy", "The gate ran. tool error: The spool keeps a second copy.",
                     "`src/worker.py:12`: The spool keeps a second copy.",
                     "src/services/reports/monthly/spool_worker.py:12:4: The spool keeps a second copy."):
            with self.subTest(note=note):
                (self.run_folder / "returns" / "A-verifier.json").write_text(
                    json.dumps({"pr": 7, "hard_stops": [note]}), encoding="utf-8")
                self.assertEqual(self.draft("# A title\n\nThe spool keeps a second copy."),
                                 (1, "refused: line 3: a sentence from a verifier note\n", ""))

    def test_a_note_can_match_words_of_two_adjacent_fixed_sentences(self):
        path = self.run_folder / "returns" / "A-verifier.json"
        record = json.loads(path.read_text(encoding="utf-8"))
        record["outcome"] = "Done — 1 file"
        record["open_questions"] = ["Done — extra 1 file"]
        path.write_text(json.dumps(record), encoding="utf-8")
        self.assertEqual(call("collect", "--run", self.run_folder)[0], 0)
        fixed = {item["theme"]: item["text"] for item in self.items() if item["source"] == "verifier"}
        start = "# A title\n\n" + fixed["run:unit-not-done"] + "\n"
        self.assertEqual(self.draft(start + fixed["run:file-outside-plan"])[0], 0)
        self.assertEqual(self.draft(start + "extra " + fixed["run:file-outside-plan"]),
                         (1, "refused: line 3: a sentence from a verifier note\n", ""))

    def test_each_kind_of_leak_is_refused(self):
        token = "gh" + "p_" + "A" * 24
        cases = {
            "The run of myapp found it.": "the name of the project: myapp",
            "The run of MYAPP found it.": "the name of the project: MYAPP",
            "See the run 2026-02-01-second.": "the name of the run folder",
            "It is in acme code.": "the repository of the project: acme",
            "sam-dev said so.": "the login of a person: sam-dev",
            "The file lib/billing.py has it.": "a file path of the project: lib/billing.py",
            "See #7 for the fix.": "a number of an issue or a pull request: #7",
            "See https://example.invalid/acme/myapp/pull/7 for it.": "a URL outside the repository of the plugin",
            "See https://github.com/davidteren/better_agentic_skills_private/issues/1.": "a URL outside the repository",
            "See other/tool#12.": "an issue or a pull request of another repository: other/tool#12",
            "It is in /Users/someone/Projects/x.": "a home path: /Users/someone",
            "Ask someone@example.com.": "an email address",
            "The token is %s." % token: "a token: ghp_AA...",
            "The run of \uff4d\uff59\uff41\uff50\uff50 found it.": "the name of the project",
            "The run of my\u200bapp found it.": "the name of the project",
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                code, out, _ = self.draft("# A title\n\n" + text + "\n")
                self.assertEqual(code, 1)
                self.assertIn("refused: line 3: " + expected, out)
                self.assertNotIn("A" * 24, out)

    def test_a_name_that_is_split_or_encoded_is_refused(self):
        plugin = "https://github.com/davidteren/better_agentic_skills"
        project = "the name of the project"
        cases = {
            "The run of my**app** found it.": project,
            "The run of my<b></b>app found it.": project,
            "The run of my<!-- a long\nnote -->app found it.": project,
            "The run of my[app](#top) found it.": project,
            "The run of my\napp found it.": project,
            "The run of My App found it.": project,
            "The run of my-app found it.": project,
            "The run of m.y.a.p.p found it.": project,
            "The run of my&shy;app found it.": project,
            "The run of my\u00adapp found it.": project,
            "The run of m&#121;app found it.": project,
            "The run of m%79app found it.": project,
            "The run of m%2579app found it.": project,
            "The code of ac**me** has it.": "the repository of the project",
            "The code of ac\u200bme has it.": "the repository of the project",
            "See https://example.invalid/?u=%s for it." % plugin: "a URL outside",
            "The class MyAppBilling has it.": project,
            "The value myapp2 has it.": project,
            "Both myapps have it.": project,
            "The variable MYAPP_KEY has it.": project,
            "<!-- myapp -->": project,
            "```\ncd myapp\n```": project,
            "See %s/issues?q=myapp for it." % plugin: project,
            "See %s/issues?q=m%%79app for it." % plugin: project,
            "See [it](%s/issues?q=m%%79app)." % plugin: project,
            "See %s/blob/main/lib/billing.py." % plugin: "a file path of the project",
            "See %s/../../other/tool." % plugin: "a URL outside",
            "The file billing.py has it.": "a file path of the project: billing.py",
            "The login sam_dev said so.": "the login of a person",
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                code, out, _ = self.draft("# A title\n\n" + text + "\n")
                self.assertEqual(code, 1)
                self.assertIn(expected, out)
        self.assertIn("refused: line 1: " + project, self.draft("# The run of my*app*\n\nText.\n")[1])

    def test_an_address_a_mention_and_each_kind_of_token_are_refused(self):
        cases = {
            "See HTTPS://example.invalid/x.": "a URL outside",
            "See ssh://example.invalid/x.": "a URL outside",
            "See github.com/other/tool.": "a URL outside",
            "See www.example.invalid for it.": "a URL outside",
            "Ask @someone for it.": "an @name",
            "See GH-7 for it.": "a number of an issue",
            "See PR 7 for it.": "a number of an issue",
            "The commit 0a1b2c3d has it.": "a commit id",
            "It is in /users/someone/x.": "a home path",
        }
        for start in ("xo" + "xb-", "gl" + "pat-", "np" + "m_", "AI" + "za", "sk_" + "live_"):
            cases["The token is %s." % (start + "A" * 36)] = "a token"
            cases["See https://example.invalid/?t=%s." % (start + "A" * 36)] = "a token"
        for text, expected in cases.items():
            with self.subTest(text=text):
                code, out, _ = self.draft("# A title\n\n" + text + "\n")
                self.assertEqual(code, 1)
                self.assertIn("refused: line 3: " + expected, out)
                self.assertNotIn("A" * 12, out)

    def test_a_link_to_the_plugin_and_general_words_stay_allowed(self):
        self.edit_path("README.md")
        for text in ("See https://github.com/davidteren/better_agentic_skills.",
                     "See [it](https://github.com/davidteren/better_agentic_skills/issues/54#top).",
                     "See github.com/davidteren/better_agentic_skills/pull/84.",
                     "The README.md and plugins/ba-orchestration/.claude-plugin/plugin.json say so.",
                     "See https://github.com/davidteren/better_agentic_skills/commit/0a1b2c3d.",
                     "Set 50% of the time, if a < b and c > d, on 23/12.",
                     "The steps a, c, m and e. Then a c m e.",
                     "An application may apply it."):
            with self.subTest(text=text):
                code, out, _ = self.draft("# A title\n\n" + text + "\n")
                self.assertEqual((code, out[:6]), (0, "clean:"), out)

    def test_a_check_that_cannot_know_each_name_refuses(self):
        text = "# A title\n\nText.\n"
        self.assertEqual(self.draft(text)[0], 0)
        for path in [*(self.run_folder / "learn").glob("pr-*.json"), *(self.run_folder / "returns").glob("*.json")]:
            path.unlink()
        code, out, _ = self.draft(text)
        self.assertEqual(code, 1)
        self.assertIn("refused: no pull request of the project is saved", out)
        self.assertNotIn("clean:", out)

    def test_a_path_that_only_a_record_names_is_refused(self):
        for record, leak in (({"files": ["src/ledger_sync.py"]}, "src/ledger_sync.py"),
                             ({"files": ["src/ledger_sync.py"]}, "ledger_sync.py"),
                             ({"out_of_scope": [{"file": "src/tax_table.py", "noted": True}]}, "tax_table.py"),
                             ({"out_of_scope": ["src/old_form.py: not in the plan"]}, "old_form.py")):
            with self.subTest(record=record, leak=leak):
                (self.run_folder / "returns" / "B-builder.json").write_text(
                    json.dumps(dict(record, pr=None)), encoding="utf-8")
                code, out, _ = self.draft("# A title\n\nIt is in %s here.\n" % leak)
                self.assertEqual(code, 1)
                self.assertIn("refused: line 3: a file path of the project: " + leak, out)

    def test_each_person_of_a_saved_pull_request_is_known(self):
        author = {"author": {"__typename": "User", "login": "kim-roe"}}
        path = self.run_folder / "learn" / "pr-8.json"
        empty = json.loads(path.read_text(encoding="utf-8"))
        thread = {"path": "a.py", "comments": {"totalCount": 1, "nodes": [author]}}
        for change in (author, {"comments": {"totalCount": 1, "nodes": [author]}}, {"reviews": {"nodes": [author]}},
                       {"reviewThreads": {"totalCount": 1, "nodes": [thread]}}):
            with self.subTest(change=change):
                path.write_text(json.dumps(dict(empty, **change)), encoding="utf-8")
                self.assertIn("the login of a person: kim-roe", self.draft("# A title\n\nkim-roe said so.\n")[1])

    def test_an_address_inside_a_plugin_link_is_refused(self):
        plugin = "https://github.com/davidteren/better_agentic_skills"
        for inner in ("x://myapp/sam-dev/lib/billing.py", "https://customer.example/x", "www.customer.example/x",
                      "customer.example/x", "a%20www.customer.example"):
            with self.subTest(inner=inner):
                code, out, _ = self.draft("# A title\n\nSee %s/issues/new?body=%s\n" % (plugin, inner))
                self.assertEqual(code, 1)
                self.assertIn("a URL outside", out)
        for link in ("%s/issues?q=customer/shop%%2312", "%s/issues/new?title=customer/shop#12", "%s/customer/shop#12"):
            with self.subTest(link=link):
                code, out, _ = self.draft("# A title\n\nSee %s\n" % (link % plugin))
                self.assertEqual(code, 1)
                self.assertIn("another repository: customer/shop#12", out)

    def edit_path(self, path):
        """Give each review thread of the saved pull request this path."""
        saved = self.run_folder / "learn" / "pr-7.json"
        text = saved.read_text(encoding="utf-8")
        self.assertIn("lib/billing.py", text)
        saved.write_text(text.replace("lib/billing.py", path), encoding="utf-8")

    def test_a_refusal_names_every_leak_of_the_draft(self):
        code, out, _ = self.draft("# A title\n\nacme and sam-dev.\n\nSee #7.\n")
        self.assertEqual(code, 1)
        self.assertEqual(len(out.strip().splitlines()), 3)
        out = self.draft("# A title\n\nSee #7.\n\nThe run of myapp.\n")[1]
        self.assertLess(out.index("line 3"), out.index("line 5"))

    def test_a_run_of_the_plugin_itself_keeps_its_own_names(self):
        own = Path(self.temp.name) / "better_agentic_skills" / "2026-03-01-own"
        own.mkdir(parents=True)
        (own / "WORKLIST.md").write_text("# Worklist\n", encoding="utf-8")
        self.save_pull_request(84, own, learn.PLUGIN_REPO)
        self.clean_records(own)
        text = "# A title\n\nSee #54 and plugins/ba-orchestration/scripts/learn.py in better_agentic_skills.\n"
        self.assertEqual(self.draft(text, own)[0], 0)
        code, out, _ = self.draft(text + "\nIt is in /Users/someone/x.\n", own)
        self.assertEqual(code, 1)
        self.assertIn("a home path", out)

    def test_a_folder_with_the_name_of_the_plugin_and_no_readable_pull_request_is_not_the_plugin(self):
        own = Path(self.temp.name) / "better_agentic_skills" / "2026-03-01-own"
        own.mkdir(parents=True)
        (own / "WORKLIST.md").write_text("# Worklist\n", encoding="utf-8")
        text = "# A title\n\nSee #54, the commit 0a1b2c3d and better_agentic_skills.\n"
        code, out, _ = self.draft(text, own)
        self.assertEqual(code, 1)
        for expected in ("a number of an issue", "a commit id", "the name of the project"):
            self.assertIn(expected, out)
        self.save_pull_request(84, own, learn.PLUGIN_REPO)
        self.clean_records(own)
        self.assertEqual(self.draft(text, own)[0], 0)
        (own / "learn" / "pr-85.json").write_text("{", encoding="utf-8")
        self.assertEqual(self.draft(text, own)[0], 1)

    def test_a_folder_with_the_name_of_the_plugin_and_another_repository_is_not_the_plugin(self):
        own = Path(self.temp.name) / "better_agentic_skills" / "2026-03-01-own"
        (own / "learn").mkdir(parents=True)
        (own / "WORKLIST.md").write_text("# Worklist\n", encoding="utf-8")
        shutil.copy(self.run_folder / "learn" / "pr-7.json", own / "learn" / "pr-7.json")
        self.assertEqual(self.draft("# A title\n\nSee #54.\n", own)[0], 1)

    def test_a_saved_repository_alone_does_not_switch_the_check_off(self):
        path = self.run_folder / "learn" / "pr-7.json"
        data = json.loads(path.read_text(encoding="utf-8"))
        data["repo"] = learn.PLUGIN_REPO
        path.write_text(json.dumps(data), encoding="utf-8")
        code, out, _ = self.draft("# A title\n\nThe run of myapp found it in lib/billing.py. See #7.\n")
        self.assertEqual(code, 1)
        for expected in ("the name of the project: myapp", "a file path of the project", "a number of an issue"):
            self.assertIn(expected, out)

    def test_a_relative_run_path_keeps_the_names_of_the_project(self):
        here = os.getcwd()
        self.addCleanup(os.chdir, here)
        os.chdir(self.run_folder)
        code, out, _ = self.draft("# A title\n\nThe run of myapp found it. See the run 2026-02-01-second.\n", ".")
        self.assertEqual(code, 1)
        self.assertIn("the name of the project: myapp", out)
        self.assertIn("the name of the run folder", out)

    def test_the_check_changes_nothing(self):
        before = sorted(path.name for path in self.run_folder.rglob("*"))
        self.draft("# A title\n\nmyapp\n")
        self.assertEqual(before, sorted(path.name for path in self.run_folder.rglob("*")))

    def test_the_plugin_repository_is_the_one_of_the_readme(self):
        self.assertIn("https://github.com/%s" % learn.PLUGIN_REPO, (ROOT / "ORCHESTRATION.md").read_text(encoding="utf-8"))


class PostTest(LearnCase):
    def setUp(self):
        super().setUp()
        self.grouped()
        self.drafts = self.run_folder / "learn" / "drafts"
        self.drafts.mkdir()
        self.save_pull_request(8)
        self.clean_records()
        (self.drafts / "brief-too-vague.md").write_text(
            "# Name the base branch in a brief\n\n## What\n\nA brief did not name the base branch.\n", encoding="utf-8")
        self.gh = mock.patch.object(learn, "run_gh", return_value=(
            0, "https://github.com/davidteren/better_agentic_skills/issues/900\n", "")).start()
        self.addCleanup(mock.patch.stopall)

    def test_post_makes_one_issue_in_the_plugin_repository_and_logs_it(self):
        code, out, _ = call("post", "--run", self.run_folder, "--key", "brief-too-vague")
        self.assertEqual(code, 0)
        self.assertIn("posted: issue https://github.com/davidteren/better_agentic_skills/issues/900", out)
        args, body = self.gh.call_args[0]
        self.assertEqual(args, ["issue", "create", "--repo", "davidteren/better_agentic_skills",
                                "--title", "Name the base branch in a brief", "--body-file", "-"])
        self.assertEqual(body, "## What\n\nA brief did not name the base branch.\n")
        log = (self.run_folder / "github-writes.jsonl").read_text(encoding="utf-8")
        self.assertIn('"helper": "learn"', log)
        self.assertIn("issues/900", log)

    def test_post_can_comment_on_an_issue(self):
        self.assertEqual(call("post", "--run", self.run_folder, "--key", "brief-too-vague", "--comment-on", "54")[0], 0)
        self.assertEqual(self.gh.call_args[0][0][:3], ["issue", "comment", "54"])
        self.assertIn('"kind": "comment"', (self.run_folder / "learn" / "posted.jsonl").read_text(encoding="utf-8"))
        self.assertTrue(self.gh.call_args[0][1].startswith("**Name the base branch in a brief**\n\n## What"))

    def test_a_comment_needs_an_issue_number(self):
        code, _, err = call("post", "--run", self.run_folder, "--key", "brief-too-vague", "--comment-on", "0")
        self.assertEqual(code, 2)
        self.assertIn("--comment-on is not an issue number: 0", err)
        self.gh.assert_not_called()
        self.assertFalse((self.run_folder / "learn" / "posted.jsonl").exists())

    def test_a_second_post_of_one_key_is_refused(self):
        call("post", "--run", self.run_folder, "--key", "brief-too-vague")
        code, out, _ = call("post", "--run", self.run_folder, "--key", "brief-too-vague")
        self.assertEqual(code, 1)
        self.assertIn("is posted", out)
        self.assertEqual(self.gh.call_count, 1)

    def test_a_draft_with_a_leak_is_not_posted(self):
        with (self.drafts / "brief-too-vague.md").open("a", encoding="utf-8") as handle:
            handle.write("\nThe run of myapp found it.\n")
        code, out, _ = call("post", "--run", self.run_folder, "--key", "brief-too-vague")
        self.assertEqual(code, 1)
        self.assertIn("the name of the project", out)
        self.gh.assert_not_called()
        self.assertFalse((self.run_folder / "learn" / "posted.jsonl").exists())

    def test_post_checks_a_verifier_note_added_after_the_draft_passed(self):
        draft = self.drafts / "brief-too-vague.md"
        draft.write_text("# A title\n\nThe spool keeps a second copy.\n", encoding="utf-8")
        self.assertEqual(call("check", "--run", self.run_folder, draft)[0], 0)
        record = {"role": "verifier", "pr": 7, "units": [
            {"unit": "U2", "status": "partly", "evidence": "_The first check ran._ The spool keeps a second copy."}]}
        (self.run_folder / "runs.jsonl").write_text(json.dumps(record) + "\n", encoding="utf-8")
        self.assertEqual(call("post", "--run", self.run_folder, "--key", "brief-too-vague"),
                         (1, "refused: line 3: a sentence from a verifier note\n", ""))
        self.gh.assert_not_called()
        for path in ("learn/posted.jsonl", "github-writes.jsonl"):
            self.assertFalse((self.run_folder / path).exists())

    def refused_post(self, reason):
        code, out, _ = call("post", "--run", self.run_folder, "--key", "brief-too-vague")
        self.assertEqual(code, 1)
        self.assertEqual(out.count("refused:"), 1)
        self.assertIn("refused: " + reason, out)
        self.assertRegex(out, "Run fetch first( with( --pr [0-9]+)+)?, and check again")
        self.assertEqual(call("check", "--run", self.run_folder, self.drafts / "brief-too-vague.md")[1], out)
        self.gh.assert_not_called()
        self.assertFalse((self.run_folder / "learn" / "posted.jsonl").exists())

    def test_a_path_that_only_a_line_of_the_log_names_stops_the_check_and_the_post(self):
        (self.run_folder / "runs.jsonl").write_text(json.dumps(
            {"group": "B", "pr": None, "files": ["src/ledger_export.py"], "out_of_scope": [{"file": "src/tax_table.py"}]}
        ) + "\n", encoding="utf-8")
        draft = self.drafts / "brief-too-vague.md"
        clean = draft.read_text(encoding="utf-8")
        for name in ("ledger_export.py", "tax_table.py"):
            with self.subTest(name=name):
                draft.write_text(clean + "\nSee %s.\n" % name, encoding="utf-8")
                self.assertEqual(call("check", "--run", self.run_folder, draft)[0], 1)
                code, out, _ = call("post", "--run", self.run_folder, "--key", "brief-too-vague")
                self.assertEqual(code, 1)
                self.assertIn("a file path of the project: " + name, out)
        self.gh.assert_not_called()

    def test_a_new_fetch_stops_the_post_until_the_items_are_grouped_again(self):
        for answer in ((1, "", "no sign-in"), (0, json.dumps({"data": {"repository": {"pullRequest": {"number": 8}}}}), "")):
            with self.subTest(answer=answer[0]):
                self.grouped()
                with mock.patch.object(learn, "run_gh", return_value=answer):
                    call("fetch", "--run", self.run_folder, "--repo", "acme/myapp", "--pr", "8")
                code, _, err = call("post", "--run", self.run_folder, "--key", "brief-too-vague")
                self.assertEqual(code, 2)
                self.assertIn("run collect, sort the new items, run group", err)
        self.gh.assert_not_called()

    def test_a_pull_request_that_is_not_saved_stops_the_post(self):
        reason = "pull request 9 of the records or the worklist is not saved"
        for name, text in (("runs.jsonl", '{"pr": 9}\n'), ("returns/B-builder.json", '{"pr": 9}'),
                           ("WORKLIST.md", "| 1 | B | verified #9 (2026-02-01 10:00) |\n")):
            with self.subTest(name=name):
                path = self.run_folder / name
                old = path.read_text(encoding="utf-8") if path.is_file() else None
                path.write_text(text, encoding="utf-8")
                self.refused_post(reason)
                path.unlink() if old is None else path.write_text(old, encoding="utf-8")
        self.assertEqual(call("post", "--run", self.run_folder, "--key", "brief-too-vague")[0], 0)

    def test_each_pull_request_of_a_verifier_record_counts(self):
        record = self.run_folder / "returns" / "B-verifier.json"
        record.write_text('{"pr": 7, "prs": [{"pr": 7}, {"pr": 9}]}', encoding="utf-8")
        self.assertEqual(learn.record_numbers(self.run_folder), ([7, 9], []))
        self.refused_post("pull request 9 of the records or the worklist is not saved")
        for rows in ('"9"', "null", '{"pr": 9}', "[9]", "[{}]", '[{"pr": "9"}]', '[{"pr": null}]', '[{"pr": 0}]',
                     '[{"pr": true}]'):
            with self.subTest(rows=rows):
                record.write_text('{"pr": 7, "prs": %s}' % rows, encoding="utf-8")
                self.refused_post('returns/B-verifier.json has an entry in "prs" with no pull request number')

    def test_each_number_of_a_status_cell_counts(self):
        path = self.run_folder / "WORKLIST.md"
        for cell in ("PR-Open #9", "verified#9", "needs-fix  #9", "**merged** #9", "merged #7, #9", "merged (PR #9)",
                     "final, not verified #9"):
            with self.subTest(cell=cell):
                path.write_text("| 1 | B | %s |\n" % cell, encoding="utf-8")
                self.refused_post("pull request 9 of the records or the worklist is not saved")
        path.write_text("| 1 | Count merged cells (#9) | merged #7 | #9 |\n", encoding="utf-8")  # numbers of issues
        self.assertEqual(call("post", "--run", self.run_folder, "--key", "brief-too-vague")[0], 0)

    def test_records_that_are_not_there_stop_the_post(self):
        (self.run_folder / "runs.jsonl").unlink()
        self.refused_post("runs.jsonl is not there")
        self.clean_records()
        shutil.rmtree(self.run_folder / "returns")
        self.refused_post("the folder returns is not there")

    def test_an_orchestrator_line_hides_no_pull_request(self):
        line = {"schema_version": 1, "role": "orchestrator", "helper_id": "s1", "pr": None, "turns": 3}
        self.assertEqual(learn.numbers_in_records([("line 1 of runs.jsonl", line)], []), ([], []))

    def test_a_record_that_can_hide_a_pull_request_stops_the_post(self):
        lines, record = self.run_folder / "runs.jsonl", self.run_folder / "returns" / "B-builder.json"
        for text in (b"{", b"5", b"null", b"\xff"):
            with self.subTest(text=text):
                lines.write_bytes(b'{"pr": null}\n' + text + b"\n")
                self.refused_post("runs.jsonl cannot be read" if text == b"\xff"
                                  else "line 2 of runs.jsonl is not a JSON object")
        self.clean_records()
        for text in (b"{", b"\xff"):
            with self.subTest(text=text):
                record.write_bytes(text)
                self.refused_post("returns/B-builder.json cannot be read")
        for text in ('{"pr": "9"}', '{"pr": 0}', '{"pr": -9}', '{"pr": true}', '{"pr": 9.0}', '{"pr": [9]}',
                     '{"pr": ""}', "{}"):
            with self.subTest(text=text):
                record.write_text(text, encoding="utf-8")
                self.refused_post("returns/B-builder.json has no pull request number")
                record.unlink()
                lines.write_text(text + "\n", encoding="utf-8")
                self.refused_post("line 1 of runs.jsonl has no pull request number")
                self.clean_records()
        record.write_text("[]", encoding="utf-8")
        self.refused_post("returns/B-builder.json has no pull request number")

    def test_a_cut_pull_request_stops_the_post(self):
        path = self.run_folder / "learn" / "pr-7.json"
        good = path.read_text(encoding="utf-8")
        for part, change in (
                ("reviewThreads", lambda data: data["reviewThreads"]),
                ("comments", lambda data: data["comments"]),
                ("reviews", lambda data: data["reviews"]),
                ("comments of a thread", lambda data: data["reviewThreads"]["nodes"][-1]["comments"])):
            for total in (900, None, "2"):
                with self.subTest(part=part, total=total):
                    data = json.loads(good)
                    change(data)["totalCount"] = total
                    path.write_text(json.dumps(data), encoding="utf-8")
                    self.refused_post("learn/pr-7.json holds only a part of the %s." % part)
        for key, reason in (("reviews", "holds only a part of the reviews."), ("author", "names no author, so it is of an older fetch.")):
            with self.subTest(older_fetch=key):
                data = json.loads(good)
                del data[key]
                path.write_text(json.dumps(data), encoding="utf-8")
                self.refused_post("learn/pr-7.json " + reason)
        data = json.loads(good)
        data["commits"]["totalCount"] = 900  # a commit holds no name that the check reads
        path.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(call("post", "--run", self.run_folder, "--key", "brief-too-vague")[0], 0)

    def test_no_saved_pull_request_of_the_project_stops_the_post(self):
        for path in (self.run_folder / "returns").glob("*.json"):
            path.unlink()
        for number in (7, 8):
            self.save_pull_request(number, repo=learn.PLUGIN_REPO)
        self.refused_post("no pull request of the project is saved")
        for number in (7, 8):
            (self.run_folder / "learn" / ("pr-%d.json" % number)).unlink()
        self.refused_post("no pull request of the project is saved")

    def test_a_saved_pull_request_that_cannot_be_read_stops_the_post(self):
        path = self.run_folder / "learn" / "pr-8.json"
        good = json.loads(path.read_text(encoding="utf-8"))
        for text in ("{", "[]", json.dumps(dict(good, number=9)), json.dumps(dict(good, repo="")),
                     json.dumps({key: good[key] for key in good if key != "repo"}),
                     json.dumps(dict(good, comments=None)), json.dumps(dict(good, reviewThreads=None))):
            with self.subTest(text=text):
                path.write_text(text, encoding="utf-8")
                self.refused_post("learn/pr-8.json cannot be read")

    def test_a_project_lesson_and_an_unknown_key_are_not_posted(self):
        (self.drafts / "missing-test.md").write_text("# A title\n\nA body.\n", encoding="utf-8")
        (self.drafts / "not-a-theme.md").write_text("# A title\n\nA body.\n", encoding="utf-8")
        for key in ("missing-test", "not-a-theme"):
            with self.subTest(key=key):
                code, out, _ = call("post", "--run", self.run_folder, "--key", key)
                self.assertEqual(code, 1)
                self.assertIn("is not a plugin lesson", out)
        self.gh.assert_not_called()

    def test_a_gh_failure_is_a_tool_fault_and_says_that_the_post_can_be_there(self):
        self.gh.return_value = (1, "", "no sign-in")
        code, _, err = call("post", "--run", self.run_folder, "--key", "brief-too-vague")
        self.assertEqual(code, 2)
        self.assertIn("gh failed: no sign-in. The post can be there all the same", err)
        # The post can be there, so the key stays and a second post is refused.
        code, out, _ = call("post", "--run", self.run_folder, "--key", "brief-too-vague")
        self.assertEqual(code, 1)
        self.assertIn("brief-too-vague can be posted already", out)
        self.assertEqual(self.gh.call_count, 1)

    def test_a_timeout_says_that_the_post_can_be_there_and_a_missing_gh_says_that_it_is_not(self):
        self.gh.return_value = (124, "", "gh timed out")
        code, _, err = call("post", "--run", self.run_folder, "--key", "brief-too-vague")
        self.assertEqual(code, 2)
        self.assertIn("look at the issues of davidteren/better_agentic_skills", err)
        posted = self.run_folder / "learn" / "posted.jsonl"
        self.assertEqual(json.loads(posted.read_text(encoding="utf-8"))["url"], "unknown")
        posted.unlink()
        self.gh.return_value = (127, "", "gh is not on PATH")
        code, _, err = call("post", "--run", self.run_folder, "--key", "brief-too-vague")
        self.assertEqual(code, 2)
        self.assertIn("so nothing was posted", err)
        self.assertEqual(posted.read_text(encoding="utf-8"), "")

    def test_a_log_of_posts_that_cannot_be_written_stops_the_post(self):
        (self.run_folder / "learn" / "posted.jsonl").mkdir()
        code, _, err = call("post", "--run", self.run_folder, "--key", "brief-too-vague")
        self.assertEqual(code, 2)
        self.assertIn("learn/posted.jsonl cannot be written", err)
        self.assertIn("so nothing was posted", err)
        self.gh.assert_not_called()

    def test_a_run_path_that_cannot_be_read_is_a_tool_fault(self):
        code, _, err = call("check", "--run", "~no_such_user_of_this_test/run", "draft.md")
        self.assertEqual(code, 2)
        self.assertIn("error:", err)

    def test_a_post_that_cannot_be_recorded_says_that_the_post_is_there(self):
        posted = self.run_folder / "learn" / "posted.jsonl"

        def post_and_break_the_log(args, text):
            posted.unlink()
            posted.mkdir()
            return 0, "https://github.com/davidteren/better_agentic_skills/issues/900\n", ""

        self.gh.side_effect = post_and_break_the_log
        code, out, err = call("post", "--run", self.run_folder, "--key", "brief-too-vague")
        self.assertEqual(code, 2)
        self.assertIn("posted: issue https://github.com/davidteren/better_agentic_skills/issues/900", out)
        self.assertIn("the post is there, but learn/posted.jsonl was not written", err)
        self.assertIn("Do not post brief-too-vague again.", err)

    def test_the_key_is_recorded_before_the_post(self):
        posted = self.run_folder / "learn" / "posted.jsonl"
        posted.write_text('{"key": "other", "url": "https://example.invalid/1"}', encoding="utf-8")  # no line end
        seen = []

        def look(args, text):
            seen.append(posted.read_text(encoding="utf-8"))
            return 0, "https://github.com/davidteren/better_agentic_skills/issues/900\n", ""

        self.gh.side_effect = look
        self.assertEqual(call("post", "--run", self.run_folder, "--key", "brief-too-vague")[0], 0)
        self.assertEqual(json.loads(seen[0].splitlines()[1])["url"], "unknown")
        lines = [json.loads(line) for line in posted.read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(line["key"], line["url"][-3:]) for line in lines], [("other", "d/1"), ("brief-too-vague", "900")])

    def test_a_line_that_is_added_during_the_post_stays(self):
        posted = self.run_folder / "learn" / "posted.jsonl"
        for answer in ((0, "https://github.com/davidteren/better_agentic_skills/issues/900\n", ""), (127, "", "")):
            with self.subTest(answer=answer):
                def add_a_line(args, text):
                    with posted.open("a", encoding="utf-8") as handle:
                        handle.write('{"key": "other", "url": "unknown"}\n')
                    return answer

                posted.write_text("", encoding="utf-8")
                self.gh.side_effect = add_a_line
                call("post", "--run", self.run_folder, "--key", "brief-too-vague")
                keys = learn.posted_keys(self.run_folder)[0]
                self.assertEqual(keys.pop("other"), "unknown")
                self.assertEqual(list(keys.values()), [answer[1].strip()] if answer[1] else [])

    def test_a_second_session_waits_until_the_first_post_is_recorded(self):
        def try_the_lock(args, text):
            handle = os.open(str(self.project), os.O_RDONLY)
            try:
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            finally:
                os.close(handle)
            return 0, "https://github.com/davidteren/better_agentic_skills/issues/900\n", ""

        self.gh.side_effect = try_the_lock
        code, _, err = call("post", "--run", self.run_folder, "--key", "brief-too-vague")
        self.assertEqual((code, err), (0, ""))
        with learn.post_lock(self.run_folder):  # free again after the post
            pass

    def test_a_key_of_the_script_and_a_key_with_a_hyphen_have_two_drafts(self):
        groups = {"themes": [{"key": key, "scope": "plugin"} for key in ("run:hard-stop", "run-hard-stop")]}
        (self.run_folder / "learn" / "groups.json").write_text(json.dumps(groups), encoding="utf-8")
        for name, title in (("run_hard-stop", "Of the script"), ("run-hard-stop", "Of the model")):
            (self.drafts / (name + ".md")).write_text("# %s\n\nA body.\n" % title, encoding="utf-8")
        for key, title in (("run:hard-stop", "Of the script"), ("run-hard-stop", "Of the model")):
            with self.subTest(key=key):
                self.assertEqual(call("post", "--run", self.run_folder, "--key", key)[0], 0)
                self.assertIn(title, self.gh.call_args[0][0])

    def test_a_post_with_no_address_is_recorded(self):
        self.gh.return_value = (0, "done\n", "")
        code, _, err = call("post", "--run", self.run_folder, "--key", "brief-too-vague")
        self.assertEqual(code, 2)
        self.assertIn("gh printed no URL", err)
        self.assertEqual(call("post", "--run", self.run_folder, "--key", "brief-too-vague")[0], 1)
        self.assertEqual(self.gh.call_count, 1)

    def test_a_key_that_another_run_posted_is_refused(self):
        posted = self.project / "2026-01-10-first" / "learn" / "posted.jsonl"
        posted.write_text('{"key": "brief-too-vague", "url": "https://example.invalid/1"}\n', encoding="utf-8")
        code, out, _ = call("post", "--run", self.run_folder, "--key", "brief-too-vague")
        self.assertEqual(code, 1)
        self.assertIn("is posted: https://example.invalid/1 (run 2026-01-10-first)", out)
        posted.write_text("{broken\n", encoding="utf-8")
        code, _, err = call("post", "--run", self.run_folder, "--key", "brief-too-vague")
        self.assertEqual(code, 2)
        self.assertIn("learn/posted.jsonl holds a broken line", err)
        self.gh.assert_not_called()

    def test_a_broken_line_in_the_log_of_posts_stops_the_post(self):
        (self.run_folder / "learn" / "posted.jsonl").write_text("{broken\n", encoding="utf-8")
        code, _, err = call("post", "--run", self.run_folder, "--key", "brief-too-vague")
        self.assertEqual(code, 2)
        self.assertIn("learn/posted.jsonl holds a broken line", err)
        self.gh.assert_not_called()


class RunGhTest(unittest.TestCase):
    def test_a_byte_that_is_not_utf_8_does_not_hide_a_successful_call(self):
        with tempfile.TemporaryDirectory() as folder:
            program = Path(folder) / "gh"
            program.write_text("#!/bin/sh\nprintf 'ok \\377'\n", encoding="utf-8")
            program.chmod(0o755)
            with mock.patch.dict(os.environ, {"PATH": folder}):
                self.assertEqual(learn.run_gh(["issue"])[:2], (0, "ok \ufffd"))


class FetchTest(LearnCase):
    def answer(self, number, threads=0, total=None):
        nodes = [{"isResolved": True, "path": "a/b.py", "comments": {"totalCount": 0, "nodes": []}}] * threads
        pull = {"number": number, "author": None, "reviews": {"totalCount": 0, "nodes": []},
                "commits": {"totalCount": 0, "nodes": []}, "comments": {"totalCount": 0, "nodes": []},
                "reviewThreads": {"totalCount": threads if total is None else total, "nodes": nodes}}
        return 0, json.dumps({"data": {"repository": {"pullRequest": pull}}}), ""

    def test_fetch_asks_one_time_for_each_pull_request_of_the_records(self):
        with mock.patch.object(learn, "run_gh", side_effect=[self.answer(7, 2), self.answer(8)]) as gh:
            code, out, _ = call("fetch", "--run", self.run_folder, "--repo", "acme/myapp")
        self.assertEqual(code, 0)
        self.assertEqual(gh.call_count, 2)
        self.assertEqual([args[0][0][:2] for args in gh.call_args_list], [["api", "graphql"]] * 2)
        self.assertIn("number=7", gh.call_args_list[0][0][0])
        self.assertIn("fetched: pull request 7: 2 threads", out)
        saved = json.loads((self.run_folder / "learn" / "pr-8.json").read_text(encoding="utf-8"))
        self.assertEqual(saved["repo"], "acme/myapp")

    def test_fetch_says_when_a_pull_request_is_cut(self):
        with mock.patch.object(learn, "run_gh", side_effect=[self.answer(7, 2, total=140), self.answer(8)]) as gh:
            code, out, _ = call("fetch", "--run", self.run_folder, "--repo", "acme/myapp")
        self.assertEqual(code, 0)
        self.assertIn("cut: pull request 7 has more reviewThreads than fetch read; the rest is not in the file", out)
        self.assertEqual(gh.call_count, 2)  # an answer that names no next page is not asked again
        # The query after a cut one still names the repository.
        self.assertIn("name=myapp", gh.call_args_list[1][0][0])

    def test_a_gh_failure_is_a_tool_fault_and_the_other_pull_requests_are_still_read(self):
        with mock.patch.object(learn, "run_gh", side_effect=[(1, "", "no sign-in"), self.answer(10)]):
            code, out, err = call("fetch", "--run", self.run_folder, "--repo", "acme/myapp", "--pr", "9", "--pr", "10")
        self.assertEqual(code, 2)
        self.assertIn("gh failed for pull request 9: no sign-in", err)
        self.assertFalse((self.run_folder / "learn" / "pr-9.json").exists())
        self.assertIn("fetched: pull request 10: 0 threads", out)

    def test_a_failed_fetch_of_a_saved_pull_request_stops_the_check_until_a_good_fetch(self):
        self.clean_records()
        self.save_pull_request(8)
        text, fetch = "# A title\n\nText.\n", ("fetch", "--run", self.run_folder, "--repo", "acme/myapp", "--pr", "8")
        self.assertEqual(self.draft(text)[0], 0)
        no_pull = (0, json.dumps({"data": {"repository": {"pullRequest": None}}}), "")
        for bad in ((1, "", "no sign-in"), no_pull):
            with self.subTest(bad=bad), mock.patch.object(learn, "run_gh", side_effect=[bad, self.answer(8)]):
                self.assertEqual(call(*fetch)[0], 2)
                code, out, _ = self.draft(text)
                self.assertEqual(code, 1)
                self.assertIn("refused: the last fetch of learn/pr-8.json failed", out)
                self.assertIn("Run fetch first with --pr 7 --pr 8, and check again", out)
                self.assertEqual(call(*fetch)[0], 0)
                self.assertEqual(self.draft(text)[0], 0)

    def test_the_query_asks_for_what_the_check_reads(self):
        for field in ("author { __typename login }", "nodes { id isResolved path",
                      "reviews(first: 100, after: $reviews) { totalCount", "commits(first: 100, after: $commits) { totalCount",
                      "comments(first: 100, after: $comments) { totalCount",
                      "reviewThreads(first: 100, after: $reviewThreads) { totalCount",
                      "$reviewThreads: String, $comments: String, $reviews: String, $commits: String"):
            self.assertIn(field, learn.QUERY)
        self.assertEqual(learn.QUERY.count("__typename login"), 4)
        self.assertEqual(learn.QUERY.count("pageInfo { hasNextPage endCursor }"), 5)
        self.assertIn("comments(first: 100, after: $after) { pageInfo { hasNextPage endCursor } nodes { author { __typename login }"
                      " body url }", learn.THREAD_QUERY)

    def page(self, number=8, **parts):
        """An answer of GitHub. Each part is (the nodes of this page, the total count, the cursor of the next page or None).

        A list at its end still has a cursor (the one of its last node), as on GitHub."""
        pull = {"number": number, "author": None}
        for name in learn.LISTS:
            found, total, cursor = parts.get(name, ([], 0, None))
            pull[name] = {"totalCount": total, "nodes": found,
                          "pageInfo": {"hasNextPage": cursor is not None, "endCursor": cursor or ("end-" + name if found else None)}}
        return 0, json.dumps({"data": {"repository": {"pullRequest": pull}}}), ""

    def thread(self, name, comments=0, total=None, cursor=None):
        said = [{"author": {"__typename": "User", "login": "sam-dev"}, "body": "A text.", "url": "u"}] * comments
        return {"id": name, "isResolved": True, "path": "a/b.py", "comments": {
            "totalCount": comments if total is None else total, "nodes": said,
            "pageInfo": {"hasNextPage": cursor is not None, "endCursor": cursor}}}

    def fetch_8(self, *answers):
        with mock.patch.object(learn, "run_gh", side_effect=list(answers)) as gh:
            code, out, err = call("fetch", "--run", self.run_folder, "--repo", "acme/myapp", "--pr", "8")
        path = self.run_folder / "learn" / "pr-8.json"
        return code, out, err, gh, (path.read_text(encoding="utf-8") if path.exists() else None)

    def test_fetch_reads_each_page_of_a_large_pull_request(self):
        self.clean_records()
        note = {"author": None, "body": "A text.", "url": "u"}
        code, out, _, gh, saved = self.fetch_8(
            self.page(reviewThreads=([self.thread("T%d" % row) for row in range(100)], 140, "threads-2"),
                      comments=([note] * 100, 250, "comments-2"), reviews=([note] * 3, 3, None),
                      commits=([{"commit": {"oid": "abc1234"}}] * 100, 101, "commits-2")),
            self.page(reviewThreads=([self.thread("T%d" % row) for row in range(100, 140)], 140, None),
                      comments=([note] * 100, 250, "comments-3"), reviews=([note] * 3, 3, None),
                      commits=([{"commit": {"oid": "def5678"}}], 101, None)),
            self.page(comments=([note] * 50, 250, None)))
        self.assertEqual((code, gh.call_count), (0, 3))
        self.assertNotIn("cut:", out)
        self.assertIn("fetched: pull request 8: 140 threads", out)
        first, second, third = [args[0][0] for args in gh.call_args_list]
        self.assertFalse([arg for arg in first if arg.startswith(learn.LISTS)])
        # A list at its end gets its last cursor, so GitHub does not send its first page again.
        for cursor in ("reviewThreads=threads-2", "comments=comments-2", "commits=commits-2", "reviews=end-reviews"):
            self.assertIn(cursor, second)
        for cursor in ("reviewThreads=end-reviewThreads", "comments=comments-3", "commits=end-commits"):
            self.assertIn(cursor, third)
        data = json.loads(saved)
        self.assertEqual([len(data[name]["nodes"]) for name in learn.LISTS], [140, 250, 3, 101])
        self.assertEqual(data["reviewThreads"]["nodes"][139]["id"], "T139")
        self.assertNotIn("pageInfo", saved)
        self.assertEqual(self.draft("# A title\n\nText.\n")[0], 0)  # the check does not refuse a complete file

    def test_fetch_reads_each_comment_of_a_long_thread(self):
        def more(comments, cursor):
            part = self.thread("T1", comments, cursor=cursor)["comments"]
            return 0, json.dumps({"data": {"node": {"comments": part}}}), ""
        code, out, _, gh, saved = self.fetch_8(
            self.page(reviewThreads=([self.thread("T0", 2), self.thread("T1", 50, total=170, cursor="c-50")], 2, None)),
            more(100, "c-150"), more(20, None))
        self.assertEqual((code, gh.call_count), (0, 3))
        self.assertNotIn("cut:", out)
        second, third = [args[0][0] for args in gh.call_args_list[1:]]
        self.assertEqual(second[:6], ["api", "graphql", "-f", "id=T1", "-f", "after=c-50"])
        self.assertIn("query=" + learn.THREAD_QUERY, second)
        self.assertIn("after=c-150", third)
        self.assertEqual(len(json.loads(saved)["reviewThreads"]["nodes"][1]["comments"]["nodes"]), 170)
        self.assertNotIn("pageInfo", saved)

    def test_a_later_page_that_fails_is_a_tool_fault_and_no_part_is_saved(self):
        self.clean_records()
        self.save_pull_request(8)
        threads = ([self.thread("T0")] * 100, 140, "threads-2")
        long_thread = ([self.thread("T1", 50, total=70, cursor="c-50")], 1, None)
        no_pull = (0, json.dumps({"data": {"repository": {"pullRequest": None}}}), "")
        no_node = (0, json.dumps({"data": {"node": None}}), "")
        for answers, reason in (((self.page(reviewThreads=threads), (1, "", "rate limit")), "rate limit"),
                                ((self.page(reviewThreads=threads), no_pull), "a later page holds no pull request"),
                                ((self.page(reviewThreads=long_thread), (1, "", "rate limit")), "rate limit"),
                                ((self.page(reviewThreads=long_thread), no_node), "a thread holds no later page")):
            with self.subTest(reason=reason):
                code, out, err, _, saved = self.fetch_8(*answers)
                self.assertEqual(code, 2)
                self.assertIn("error: gh failed for pull request 8: " + reason, err)
                self.assertNotIn("fetched:", out)
                self.assertEqual(json.loads(saved)["reviewThreads"]["nodes"], [])  # the older file, not a part of the new one
                self.assertTrue(json.loads(saved)["stale"])
                self.assertIn("refused: the last fetch of learn/pr-8.json failed", self.draft("# A title\n\nText.\n")[1])

    def test_a_next_page_with_no_cursor_is_not_asked_for(self):
        pull = json.loads(self.page(reviewThreads=([self.thread("T0")] * 100, 140, None))[1])
        pull["data"]["repository"]["pullRequest"]["reviewThreads"]["pageInfo"] = {"hasNextPage": True, "endCursor": None}
        code, out, _, gh, _ = self.fetch_8((0, json.dumps(pull), ""))
        self.assertEqual((code, gh.call_count), (0, 1))
        self.assertIn("cut: pull request 8 has more reviewThreads than fetch read", out)

    def test_a_pull_request_past_the_page_limit_stays_cut_and_the_check_refuses(self):
        self.clean_records()
        with mock.patch.object(learn, "PAGES", 2):
            code, out, _, gh, saved = self.fetch_8(
                self.page(reviewThreads=([self.thread("T0")] * 100, 900, "threads-2")),
                self.page(reviewThreads=([self.thread("T1")] * 100, 900, "threads-3")))
            self.assertEqual((code, gh.call_count), (0, 2))
            self.assertIn("cut: pull request 8 has more reviewThreads than fetch read", out)
            code, out, _, gh, saved = self.fetch_8(
                self.page(reviewThreads=([self.thread("T1", 50, total=900, cursor="c-50")], 1, None)),
                (0, json.dumps({"data": {"node": {"comments": self.thread("T1", 100, cursor="c-150")["comments"]}}}), ""))
            self.assertEqual((code, gh.call_count), (0, 2))
            self.assertIn("cut: pull request 8 has more comments of a thread than fetch read", out)
        code, out, _ = self.draft("# A title\n\nText.\n")
        self.assertEqual(code, 1)
        self.assertIn("learn/pr-8.json holds only a part of the comments of a thread", out)

    def test_fetch_names_a_cut_commit_list(self):
        code, text, error = self.answer(8)
        text = text.replace('"commits": {"totalCount": 0', '"commits": {"totalCount": 300')
        with mock.patch.object(learn, "run_gh", return_value=(code, text, error)):
            out = call("fetch", "--run", self.run_folder, "--repo", "acme/myapp", "--pr", "8")[1]
        self.assertIn("cut: pull request 8 has more commits", out)

    def test_a_number_that_is_not_a_pull_request_is_a_tool_fault(self):
        answer = (0, json.dumps({"data": {"repository": {"pullRequest": None}}}), "")
        with mock.patch.object(learn, "run_gh", return_value=answer):
            code, _, err = call("fetch", "--run", self.run_folder, "--repo", "acme/myapp", "--pr", "9")
        self.assertEqual(code, 2)
        self.assertIn("acme/myapp has no pull request 9", err)

    def test_a_record_with_a_number_that_is_no_number_is_named(self):
        (self.run_folder / "returns" / "B-builder.json").write_text('{"pr": "12"}', encoding="utf-8")
        with mock.patch.object(learn, "run_gh", side_effect=[self.answer(7), self.answer(8)]):
            code, _, err = call("fetch", "--run", self.run_folder, "--repo", "acme/myapp")
        self.assertEqual(code, 0)
        self.assertIn('skipped: returns/B-builder.json has no pull request number and no null in "pr"', err)

    def test_a_repository_that_is_not_owner_and_name_is_refused(self):
        code, _, err = call("fetch", "--run", self.run_folder, "--repo", "myapp")
        self.assertEqual(code, 2)
        self.assertIn("--repo is not OWNER/NAME", err)


if __name__ == "__main__":
    unittest.main()
