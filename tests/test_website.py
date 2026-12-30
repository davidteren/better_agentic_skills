"""Check that the website shows every plugin and skill, and that a page has the words of its silent films."""

import html
import json
import re
import unittest

from script_loader import ROOT

DOCS = ROOT / "docs"
PLUGINS = [entry["name"] for entry in json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))["plugins"]]
SILENT = {"setup": "orchestration.html", "folder": "orchestration.html", "work": "blueprint.html"}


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

    def test_a_page_has_the_words_of_its_silent_films(self):
        for film, name in SILENT.items():
            with self.subTest(film=film):
                source = (ROOT / "tools" / "film" / (film + ".lines.js")).read_text(encoding="utf-8")
                lines = re.findall(r"^  \[([\d.]+), '(.*)'\],$", source, re.MULTILINE)
                self.assertEqual(len(lines), len(re.findall(r"^  \[", source, re.MULTILINE)))
                seconds = [float(second) for second, _ in lines]
                self.assertEqual(seconds, sorted(seconds))
                self.assertLess(seconds[-1], float(re.search(r"^window\.LENGTH = ([\d.]+);", source, re.MULTILINE).group(1)))
                figure = (DOCS / name).read_text(encoding="utf-8").split('id="film-%s"' % film)[1].split("</details>")[0]
                self.assertEqual([html.unescape(text) for text in re.findall(r"<p>(.*?)</p>", figure)], [text for _, text in lines])
                self.assertTrue((DOCS / (film + ".mp4")).is_file())


if __name__ == "__main__":
    unittest.main()
