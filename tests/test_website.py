"""Check that the website shows every plugin and skill, and that each film has sound, captions and its dialogue on the page."""

import html
import json
import re
import unittest

from script_loader import ROOT

DOCS = ROOT / "docs"
PLUGINS = [entry["name"] for entry in json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))["plugins"]]
FILMS = {"setup": "orchestration.html", "folder": "orchestration.html", "work": "blueprint.html"}


def dialogue(film):
    """The lines of a film whose lines have fixed seconds: speaker, text, second."""
    source = (ROOT / "tools" / "film" / (film + ".lines.js")).read_text(encoding="utf-8")
    return [(who, text, float(second)) for who, text, second in re.findall(r"^  \['\w+', '(you|guide)', '(.*)', ([\d.]+)\],$", source, re.MULTILINE)]


class WebsiteTest(unittest.TestCase):
    def test_the_main_page_names_every_plugin_and_skill(self):
        page = (DOCS / "index.html").read_text(encoding="utf-8")
        for plugin in PLUGINS:
            self.assertIn("claude plugin install %s@better-agentic-skills" % plugin, page)
            for skill in sorted((ROOT / "plugins" / plugin / "skills").iterdir()):
                with self.subTest(skill=skill.name):
                    self.assertRegex(page, r"<code>/(?:%s:)?%s</code>" % (plugin, skill.name))

    def test_each_link_inside_the_site_has_a_target(self):
        ids = {path.name: set(re.findall(r'\bid="([^"]+)"', path.read_text(encoding="utf-8"))) for path in DOCS.glob("*.html")}
        for name in ids:
            for link in re.findall(r'<a\b[^>]*href="([^"]+)"', (DOCS / name).read_text(encoding="utf-8")):
                if link.startswith("http"):
                    continue
                page, _, target = link.partition("#")
                with self.subTest(page=name, link=link):
                    self.assertIn(page or name, ids)
                    if target:
                        self.assertIn(target, ids[page or name])

    def test_a_page_has_the_dialogue_of_its_films(self):
        for film, name in FILMS.items():
            with self.subTest(film=film):
                figure = (DOCS / name).read_text(encoding="utf-8").split('id="film-%s"' % film)[1].split("</details>")[0]
                shown = [(who.lower(), html.unescape(text)) for who, text in re.findall(r"<p><strong>(You|Guide):</strong> (.*?)</p>", figure)]
                self.assertEqual(shown, [(who, text) for who, text, _ in dialogue(film)])
                self.assertIn("<p>On the screen: ", figure)

    def test_the_captions_are_the_dialogue(self):
        for film in ["run", *FILMS]:
            with self.subTest(film=film):
                lines = dialogue(film)
                source = (ROOT / "tools" / "film" / (film + ".lines.js")).read_text(encoding="utf-8")
                self.assertEqual(len(lines), len(re.findall(r"^  \[", source, re.MULTILINE)))
                cues = re.findall(r"^00:(\d\d):([\d.]+) --> .*\n<v (You|Guide)>(.*)$", (DOCS / (film + ".vtt")).read_text(encoding="utf-8"), re.MULTILINE)
                self.assertEqual([(who.lower(), text, int(minute) * 60 + float(second)) for minute, second, who, text in cues], lines)
                self.assertLess(lines[-1][2], float(re.search(r"^window\.LENGTH = ([\d.]+);", source, re.MULTILINE).group(1)))

    def test_every_film_has_sound(self):
        for film in DOCS.glob("*.mp4"):
            with self.subTest(film=film.name):
                self.assertTrue(b"mp4a" in film.read_bytes(), film.name + " has no sound track")


if __name__ == "__main__":
    unittest.main()
