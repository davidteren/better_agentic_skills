"""Check the content of docs/blueprint.html against the plugin, so the map does not go out of date without a sign."""

import json
import re
import unittest

from script_loader import ROOT

PLUGIN = ROOT / "plugins" / "ba-orchestration"
PAGE = (ROOT / "docs" / "blueprint.html").read_text(encoding="utf-8")
DATA = json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>', PAGE, re.DOTALL).group(1))
STAGES = {stage["id"]: stage for stage in DATA["stages"]}
TOUR = DATA["tour"]
FILES_MD = (PLUGIN / "docs" / "FILES.md").read_text(encoding="utf-8")
STATUSES = set(re.findall(r"^\| `([^`]+)` \|", FILES_MD.split("Status values:")[1].split("###")[0], re.MULTILINE))


class BlueprintTest(unittest.TestCase):
    def test_each_line_and_each_worker_has_a_target(self):
        for edge in DATA["edges"]:
            self.assertIn(edge["from"], STAGES)
            self.assertIn(edge["to"], STAGES)
        for stage in STAGES.values():
            self.assertLessEqual(set(stage["who"]), set(DATA["workers"]))

    def test_the_page_names_every_skill_and_no_other(self):
        skills = {path.name for path in (PLUGIN / "skills").iterdir() if path.is_dir()}
        self.assertEqual(set(re.findall(r"ba-orchestration-[a-z]+", json.dumps(DATA))), skills)

    def test_the_statuses_are_the_ones_of_the_worklist(self):
        shown = {status for stage in STAGES.values() for status in stage.get("status", [])}
        self.assertEqual(shown, STATUSES - {"waiting"})  # a group can wait at more than one stage

    def test_the_turn_caps_are_the_ones_of_the_agent_files(self):
        for worker, agent in (("planner", "ba-planner"), ("builder", "ba-builder"), ("verifier", "ba-run-verifier")):
            text = (PLUGIN / "agents" / (agent + ".md")).read_text(encoding="utf-8")
            self.assertEqual(DATA["workers"][worker]["turns"], int(re.search(r"^maxTurns: (\d+)", text, re.M).group(1)))

    def test_the_tour_obeys_the_run_rules(self):
        self.assertLessEqual(set(TOUR["columns"]) - {"list"}, set(STAGES))
        for number, frame in enumerate(TOUR["frames"], 1):
            with self.subTest(step=number):
                self.assertEqual(len(frame["at"]), len(TOUR["jobs"]))
                self.assertLessEqual({stage for stage, _, _ in frame["at"]}, set(TOUR["columns"]))
                self.assertLessEqual({state for _, state, _ in frame["at"]}, {"wait", "live", "you", "done"})
                at_work = [stage for stage, state, _ in frame["at"] if state == "live"]
                self.assertLessEqual(at_work.count("plan"), 2)
                self.assertLessEqual(at_work.count("build"), 2)

    def test_the_page_has_the_dialogue_of_the_film(self):
        page = (ROOT / "docs" / "blueprint.html").read_text(encoding="utf-8")
        source = (ROOT / "tools" / "film" / "inside.lines.js").read_text(encoding="utf-8")
        lines = re.findall(r"^  \['\w+', '(you|guide)', '(.*)'\],$", source, re.MULTILINE)
        self.assertTrue(lines)
        shown = re.findall(r"<p><strong>(You|Guide):</strong> (.*?)</p>", page)
        self.assertEqual(shown, [(who.capitalize(), text) for who, text in lines])

    def test_the_film_has_a_time_for_each_line(self):
        film = ROOT / "tools" / "film"
        keys = re.findall(r"^  \['(\w+)', '(?:you|guide)'", (film / "inside.lines.js").read_text(encoding="utf-8"), re.MULTILINE)
        times = re.findall(r"^  (\w+): \[([\d.]+), ([\d.]+)\],$", (film / "inside.times.js").read_text(encoding="utf-8"), re.MULTILINE)
        self.assertEqual([key for key, _, _ in times], keys)
        moments = [float(moment) for _, start, end in times for moment in (start, end)]
        self.assertEqual(moments, sorted(moments))

    def test_the_captions_are_the_words_of_the_promo(self):
        source = (ROOT / "tools" / "film" / "run.lines.js").read_text(encoding="utf-8")
        lines = re.findall(r"^  \['\w+', '(you|guide)', '(.*)', ([\d.]+)\],$", source, re.MULTILINE)
        self.assertEqual(len(lines), len(re.findall(r"^  \[", source, re.MULTILINE)))
        cues = re.findall(r"^00:(\d\d):([\d.]+) --> .*\n<v (You|Guide)>(.*)$", (ROOT / "docs" / "run.vtt").read_text(encoding="utf-8"), re.MULTILINE)
        self.assertEqual([(who, text, int(minute) * 60 + float(second)) for minute, second, who, text in cues],
                         [(who.capitalize(), text, float(second)) for who, text, second in lines])
        self.assertLess(float(lines[-1][2]), float(re.search(r"^window\.LENGTH = ([\d.]+);", source, re.MULTILINE).group(1)))


if __name__ == "__main__":
    unittest.main()
