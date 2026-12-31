"""third_party/bleach, the stand-in for the discontinued package that fints imports, and how it reaches an installation."""
import importlib.util
import os
import re
import subprocess
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

import fints.client

import plugin_run
import setup_common
from tests import ROOT

sys.path.insert(0, os.path.join(ROOT, "tools"))
import licenses  # noqa: E402

FOLDER = os.path.join(ROOT, "third_party", "bleach")
spec = importlib.util.spec_from_file_location("own_bleach", os.path.join(FOLDER, "bleach.py"))
own = importlib.util.module_from_spec(spec)
spec.loader.exec_module(own)


def question(text, structured):
    """What fints makes of the bank's TAN question, with the stand-in in place."""
    request = types.SimpleNamespace(challenge=text, challenge_hhduc=None)
    with mock.patch.object(fints.client, "bleach", own):
        return fints.client.NeedTANResponse(None, request, None, structured, False)


class Clean(unittest.TestCase):
    def test_all_markup_is_escaped_the_allowed_tags_too(self):
        self.assertEqual(own.clean("<script>x('1')</script>", tags=[]), "&lt;script&gt;x(&#x27;1&#x27;)&lt;/script&gt;")
        self.assertEqual(own.clean('<b onclick="x">&amp;</b>', tags=["b"], attributes={}),
                         "&lt;b onclick=&quot;x&quot;&gt;&amp;amp;&lt;/b&gt;")
        self.assertEqual(own.clean("a\0\x1b\tä\n<"), "a??\tä\n&lt;")

    def test_empty_text_and_no_text(self):
        self.assertEqual(own.clean(""), "")
        for wrong in (None, b"<b>", 1):
            with self.assertRaises(TypeError):
                own.clean(wrong)

    def test_the_time_grows_with_the_length_only(self):
        def seconds(text):
            runs = []
            for _ in range(3):
                start = time.process_time()
                own.clean(text)
                runs.append(time.process_time() - start)
            return min(runs)
        for piece in ("<", "&", "http://a.b/", "<b x="):
            with self.subTest(piece):
                # ten times the text: 100 times the time if it were quadratic
                self.assertLess(seconds(piece * 1_000_000), 40 * max(seconds(piece * 100_000), 0.001))


class Fints(unittest.TestCase):
    def test_the_tan_question_arrives_as_text(self):
        text = "Bitte TAN für <b>Umsätze</b> & Depot eingeben"
        for structured in (True, False):
            with self.subTest(structured=structured):
                answer, state = question(text, structured), {"cancel": False, "code": "123456"}
                self.assertNotIn("<", answer.challenge_html)
                seen = []
                client = types.SimpleNamespace(send_tan=lambda a, code: seen.append((state["prompt"], code)) or "done")
                self.assertEqual(plugin_run._fints_answer(client, answer, state), "done")
                self.assertEqual(seen, [(text, "123456")])


class Installing(unittest.TestCase):
    def test_nothing_names_the_package_of_pypi(self):
        with open(os.path.join(ROOT, "requirements.txt"), encoding="utf-8") as f:
            lines = f.read().splitlines()
        self.assertIn("./third_party/bleach", lines)
        self.assertEqual([x for x in lines if re.match(r"\s*bleach\b", x, re.I)], [])

    def test_setting_up_replaces_the_package_of_pypi(self):
        for version, current in ((licenses.own_package("./third_party/bleach")[1], True), ("6.4.0", False), (None, False)):
            with self.subTest(version), tempfile.TemporaryDirectory() as folder:
                if version:
                    info = os.path.join(folder, f"bleach-{version}.dist-info")
                    os.mkdir(info)
                    with open(os.path.join(info, "METADATA"), "w", encoding="utf-8") as f:
                        f.write(f"Metadata-Version: 2.1\nName: bleach\nVersion: {version}\n")
                code = f"import sys; sys.path[:] = [p for p in sys.path if 'site-packages' not in p] + [{folder!r}]; "
                done = subprocess.run([sys.executable, "-c", code + setup_common.OWN_BLEACH], stderr=subprocess.DEVNULL)
                self.assertEqual(done.returncode == 0, current)

    def test_an_old_package_alone_makes_setting_up_run_pip(self):
        def steps(current):
            with mock.patch.object(setup_common.os.path, "exists", return_value=True), \
                    mock.patch.object(setup_common, "ok", side_effect=lambda cmd: current or cmd[-1] != setup_common.OWN_BLEACH):
                return [s for s in setup_common.setup_steps(ROOT) if "pip" in s[1]]
        with mock.patch.object(setup_common, "_newest", return_value=0), \
                mock.patch.object(setup_common.os.path, "getmtime", return_value=1):
            self.assertEqual(steps(True), [])
            (_, command, folder, required), = steps(False)
        self.assertEqual((command[-2:], folder, required), (["-r", "requirements.txt"], ROOT, True))


if __name__ == "__main__":
    unittest.main()
