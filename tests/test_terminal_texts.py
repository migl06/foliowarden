"""What the terminal says at install, start, check and demo comes in the language of the app or else of the system."""
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from tests import ROOT, linux_module

linux_module("install.py sets up the Linux services")

import i18n  # noqa: E402
import install  # noqa: E402
from tests import test_install           # the module, not the class: its tests would run twice

GERMAN = re.compile(r"[äöüÄÖÜß]|\b(?:und|nicht|nichts|ist|sind|wird|Hinweis|FEHLT|Probelauf|unverändert)\b")


class Language(unittest.TestCase):
    """The command lines, each in a process of its own with an empty throw-away home."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = tmp.name
        self.db = os.path.join(self.home, "data", "depot.db")

    def run_backend(self, script, *args, **env):
        base = {k: v for k, v in os.environ.items() if not k.startswith(("LC_", "LANG", "XDG_", "DEPOTLIVE_"))}
        env = {**base, "HOME": self.home, "DEPOTLIVE_HOME": os.path.dirname(self.db), "DEPOTLIVE_PLAINTEXT": "1", "DEPOTLIVE_PORT": "1", **env}
        return subprocess.run([sys.executable, "-W", "ignore", *([os.path.join(ROOT, "backend", script)] if script.endswith(".py") else ["-c", script]), *args],
                              cwd=os.path.join(ROOT, "backend"), env=env, capture_output=True, text=True, timeout=120)

    def said(self, **env):
        res = self.run_backend("i18n.py", "run.ctrl_c", **env)
        self.assertEqual(res.returncode, 0, res.stderr)
        return res.stdout.strip()

    def settings(self, **values):
        os.makedirs(os.path.dirname(self.db), exist_ok=True)
        conn = sqlite3.connect(self.db)
        conn.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)")
        conn.executemany("INSERT OR REPLACE INTO settings VALUES (?, ?)", values.items())
        conn.commit()
        conn.close()

    def test_system_language_without_creating_a_depot(self):
        for env, lang in (({"LANG": "fr_FR.UTF-8"}, "fr"), ({"LANG": "fr_FR", "LC_ALL": "es_ES"}, "es"), ({"LANG": "ja_JP"}, "en"), ({}, "en")):
            self.assertEqual(self.said(**env), i18n.t("run.ctrl_c", lang), env)
        self.assertFalse(os.path.exists(os.path.dirname(self.db)))

    def test_the_language_of_the_app_comes_first(self):
        self.settings(language="auto", language_seen="fr")
        self.assertEqual(self.said(LANG="de_DE"), i18n.t("run.ctrl_c", "fr"))
        self.settings(format_region="auto", format_region_seen="CH")
        res = self.run_backend("import i18n; print(i18n.euro(1234.5))", LANG="de_DE")
        self.assertEqual(res.stdout.strip(), "1’234.50 €", res.stderr)
        self.settings(language="es")
        self.assertEqual(self.said(LANG="de_DE"), i18n.t("run.ctrl_c", "es"))
        conn = sqlite3.connect(self.db)
        self.assertEqual(conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall(), [("settings",)], "only read")
        conn.close()

    def test_unusable_settings_fall_back_to_the_system(self):
        self.settings(language="xx")
        self.assertEqual(self.said(LANG="de_DE"), i18n.t("run.ctrl_c", "de"))
        for content in (b"", b"no database " * 100):
            with open(self.db, "wb") as f:
                f.write(content)
            self.assertEqual(self.said(LANG="es_ES"), i18n.t("run.ctrl_c", "es"))
            with open(self.db, "rb") as f:
                self.assertEqual(f.read(), content)

    def test_values_are_filled_in(self):
        res = self.run_backend("i18n.py", "run.no_start", "unit=a=b.service", LANG="en_US")
        self.assertIn("--user -u a=b.service", res.stdout)

    def test_demo_refuses_in_the_language_without_opening_a_depot(self):
        with open(os.path.join(self.home, "note"), "w") as f:
            f.write("mine")
        res = self.run_backend("demo.py", "--home", self.home, LANG="fr_FR")
        self.assertEqual((res.returncode, res.stderr.strip()), (1, i18n.t("demo.not_empty", "fr", folder=self.home)))
        self.assertFalse(os.path.exists(os.path.dirname(self.db)))

    def test_check_without_data(self):
        res = self.run_backend("safety.py", "check", LANG="en_GB")
        self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
        self.assertNotRegex(res.stdout.split("{")[0], GERMAN)

    def test_every_text_of_the_shell_scripts_exists_with_its_values(self):
        for name in ("foliowarden.sh", "start.sh"):
            with open(os.path.join(ROOT, name), encoding="utf-8") as f:
                calls = re.findall(r"\bsay (\w+\.\w+)((?: \w+=\S+?)*)(?=[);\s>|])", f.read())
            self.assertTrue(calls, name)
            for key, args in calls:
                for lang in i18n.LOCALES:
                    text = i18n.t(key, lang, **{a: "x" for a in re.findall(r"(\w+)=", args)})
                    self.assertTrue(text and "{" not in text, (name, key, lang, text))


class Install(unittest.TestCase):
    setUp, run_install = test_install.InstallTests.setUp, test_install.InstallTests.run_install

    def printed(self, lang, *args, **kwargs):
        with mock.patch.object(i18n, "_fixed", lang):
            code, out, _ = self.run_install(*args, **kwargs)
        return code, "\n".join(line for line in out.splitlines() if not line.startswith("    "))      # not the content of files

    def test_nothing_german_is_left_without_a_profile(self):
        with mock.patch.object(install.rulebook, "problem", return_value="rules.json fehlt und ist nötig"), \
             mock.patch.object(install.paths, "profile_dir", return_value=os.path.join(self.config, "none")), \
             mock.patch.object(install.paths, "ROOT", ROOT):
            for lang in ("en", "fr", "es"):
                for args in (("--dry-run",), (), ("uninstall", "--dry-run")):
                    out = self.printed(lang, *args)[1]
                    self.assertNotRegex(out.replace(ROOT, "").replace(self.config, ""), GERMAN, (lang, args))

    def test_each_language_has_its_own_yes(self):
        for lang, yes in (("de", "j"), ("en", "y"), ("fr", "O"), ("es", "sí")):
            self.assertEqual(self.printed(lang, answer=yes)[0], 0)
            self.assertTrue(os.path.exists(install.icon_path()), lang)
            self.printed(lang, "uninstall", "--yes")
            self.assertFalse(os.path.exists(install.icon_path()), lang)
