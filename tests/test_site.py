"""The project page (site/): both languages, what search engines read, nothing from foreign servers."""
import json
import os
import re
import unittest
import xml.etree.ElementTree as ET

from . import ROOT
import appinfo

SITE = os.path.join(ROOT, "site")
BASE = f"https://migl06.github.io/{appinfo.SLUG}/"


def read(*path):
    with open(os.path.join(SITE, *path), encoding="utf-8") as f:
        return f.read()


class Pages(unittest.TestCase):
    def test_each_language_has_its_head(self):
        heads = []
        for lang, path in (("en", ""), ("de", "de/")):
            page = read(path, "index.html")
            with self.subTest(lang=lang):
                self.assertIn(f'<html lang="{lang}">', page)
                self.assertIn(f'<link rel="canonical" href="{BASE}{path}">', page)
                for code, url in (("en", BASE), ("de", BASE + "de/"), ("x-default", BASE)):
                    self.assertIn(f'<link rel="alternate" hreflang="{code}" href="{url}">', page)
                data = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', page).group(1))
                self.assertEqual((data["@type"], data["name"], data["url"]), ("SoftwareApplication", appinfo.NAME, BASE + path))
                self.assertFalse({"aggregateRating", "review"} & set(data))
                heads.append((re.search(r"<title>(.*)</title>", page).group(1), re.search(r'name="description" content="([^"]*)"', page).group(1)))
        self.assertTrue(all(a != b for a, b in zip(*heads)), "title and description per language")

    def test_nothing_is_loaded_from_elsewhere_and_local_files_exist(self):
        for path in ("", "de/"):
            page = read(path, "index.html")
            loaded = re.findall(r'<img [^>]*src="([^"]+)"', page) + re.findall(r'<link rel="(?:stylesheet|icon)" href="([^"]+)"', page)
            for target in loaded:
                self.assertNotIn("//", target)
                self.assertTrue(os.path.isfile(os.path.normpath(os.path.join(SITE, path, target))), target)
            for tag in re.findall(r"<img [^>]*>", page):
                self.assertIn(' alt="', tag)
            self.assertEqual(re.findall(r"<script(?! type=\"application/ld\+json\")", page), [])
        self.assertNotIn("url(", read("styles.css"))

    def test_sitemap_and_robots(self):
        ns = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
        self.assertEqual([e.text for e in ET.parse(os.path.join(SITE, "sitemap.xml")).iter(ns + "loc")], [BASE, BASE + "de/"])
        self.assertIn(f"Sitemap: {BASE}sitemap.xml", read("robots.txt"))

    def test_the_registry_draft(self):
        with open(os.path.join(ROOT, "server.json"), encoding="utf-8") as f:
            entry = json.load(f)
        self.assertEqual(entry["name"], f"io.github.migl06/{appinfo.SLUG}")
        self.assertLessEqual(len(entry["description"]), 100)


if __name__ == "__main__":
    unittest.main()
