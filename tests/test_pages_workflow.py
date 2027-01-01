"""pages.yml: who may publish, where the key of the F-Droid repository is visible, and the page with and without a repository.
The shell of the workflow runs here with stand-ins for gh and fdroid_repo.py."""
import base64
import contextlib
import functools
import glob
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

from tests import ROOT
from tools import fdroid_repo, site_build

SECRETS = ["FDROID_KEYSTORE_BASE64", "FDROID_KEYSTORE_PASSWORD", "FDROID_KEY_ALIAS", "FDROID_KEY_PASSWORD"]
PRINT = "AB" * 32
LOAD, SIGN = "Load the last three published releases", "Build and sign the F-Droid repository"
FAKE_GH = '''#!/usr/bin/env python3
import os, sys
if sys.argv[1:3] == ["release", "list"]:
    sys.exit("no connection") if os.environ["TAGS"] == "fail" else print(os.environ["TAGS"])
else:
    folder = sys.argv[sys.argv.index("--dir") + 1]
    os.makedirs(folder)
    for n, word in enumerate(sys.argv):
        if word == "--pattern":
            open(os.path.join(folder, sys.argv[n + 1]), "w").close()
'''
FAKE_BUILD = '''
import os, sys
if "FDROID_KEYSTORE_BASE64" in os.environ or open(os.environ["FDROID_KEYSTORE_FILE"]).read() != "invented key":
    sys.exit("key")
if os.environ["FDROID_KEY_PASSWORD"] == "wrong":
    sys.exit("No repository: refused")
print("Certificate of the repository (SHA-256): %s\\nLink: https://example.com/fdroid/repo?fingerprint=%s" % (("AB" * 32,) * 2))
'''


@functools.cache
def workflow(name):
    """Read by the YAML parser that Playwright, which the app needs anyway, brings along."""
    import playwright
    driver = os.path.join(os.path.dirname(playwright.__file__), "driver")
    node = next(p for p in glob.glob(os.path.join(driver, "node*")) if os.path.isfile(p))
    script = ("const y = require(process.argv[1]).yaml;"
              "process.stdout.write(JSON.stringify(y.parse(require('fs').readFileSync(process.argv[2], 'utf8'))))")
    result = subprocess.run([node, "-e", script, os.path.join(driver, "package", "lib", "utilsBundle.js"),
                             os.path.join(ROOT, ".github", "workflows", name)], capture_output=True, text=True, encoding="utf-8", check=True)
    return json.loads(result.stdout)


def steps(job):
    return workflow("pages.yml")["jobs"][job]["steps"]


class Rules(unittest.TestCase):
    def test_trigger_rights_and_environments(self):
        flow = workflow("pages.yml")
        self.assertEqual({"workflow_dispatch": None}, flow["on"])
        self.assertEqual({"contents": "read"}, flow["permissions"])
        self.assertEqual({"build", "deploy"}, set(flow["jobs"]))
        build, deploy = flow["jobs"]["build"], flow["jobs"]["deploy"]
        self.assertNotIn("permissions", build)
        self.assertEqual("fdroid", build["environment"])
        self.assertEqual({"pages": "write", "id-token": "write"}, deploy["permissions"])
        self.assertEqual(("github-pages", "build"), (deploy["environment"]["name"], deploy["needs"]))
        # the job with the rights runs nothing but GitHub's own action
        self.assertEqual([["id", "uses"]], [sorted(step) for step in deploy["steps"]])
        self.assertTrue(deploy["steps"][0]["uses"].startswith("actions/deploy-pages@"))

    def test_only_the_signing_step_sees_the_key(self):
        with open(os.path.join(ROOT, ".github", "workflows", "pages.yml"), encoding="utf-8") as f:
            text = f.read()
        sign = next(step for step in steps("build") if step.get("name") == SIGN)
        self.assertEqual({name: "${{ secrets.%s }}" % name for name in SECRETS}, sign["env"])
        self.assertEqual(len(SECRETS), len(re.findall(r"\bsecrets\b", text)))
        self.assertNotIn("set -x", text)
        for step in steps("build"):
            self.assertNotIn("${{", step.get("run", ""))
            self.assertFalse({"continue-on-error", "if"} & set(step))

    def test_actions_as_in_the_release(self):
        others = {step["uses"] for name in ("ci.yml", "release.yml") for job in workflow(name)["jobs"].values()
                  for step in job.get("steps", ()) if "uses" in step}
        for step in steps("build"):
            if "uses" in step and "pages" not in step["uses"]:
                self.assertIn(step["uses"], others)
            if step.get("uses", "").startswith("actions/checkout@"):
                self.assertIs(step["with"]["persist-credentials"], False)


@unittest.skipIf(os.name == "nt", "the workflow runs on Linux")
class Shell(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = folder.name
        for name, text in (("bin/gh", FAKE_GH), ("tools/fdroid_repo.py", FAKE_BUILD)):
            path = os.path.join(self.dir, name)
            os.makedirs(os.path.dirname(path))
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
            os.chmod(path, 0o755)
        os.makedirs(os.path.join(self.dir, "temp", "fdroid", "bin"))
        os.symlink(sys.executable, os.path.join(self.dir, "temp", "fdroid", "bin", "python"))

    def run_step(self, name, **env):
        """Exit code, what it printed and what it set as output."""
        script = next(step["run"] for step in steps("build") if step.get("name") == name)
        output = os.path.join(self.dir, "output")
        open(output, "w", encoding="utf-8").close()
        result = subprocess.run([shutil.which("bash"), "-e", "-c", script], cwd=self.dir, capture_output=True, text=True, env={
            "PATH": os.path.join(self.dir, "bin") + os.pathsep + os.environ["PATH"], "RUNNER_TEMP": os.path.join(self.dir, "temp"),
            "GITHUB_OUTPUT": output, "GITHUB_STEP_SUMMARY": os.path.join(self.dir, "summary"), **env})
        with open(output, encoding="utf-8") as f:
            return result.returncode, result.stdout + result.stderr, f.read()

    def key(self, **changed):
        return {**dict.fromkeys(SECRETS, "invented"), SECRETS[0]: base64.b64encode(b"invented key").decode(), **changed}

    def test_no_key_means_no_repository(self):
        code, text, output = self.run_step(SIGN, **dict.fromkeys(SECRETS, ""))
        self.assertEqual((0, ""), (code, output))
        self.assertIn("::warning title=No F-Droid repository::", text)

    def test_half_a_key_or_a_refused_build_stops(self):
        for changed, reason in [({name: ""}, name + " is missing") for name in SECRETS] + [
                ({"FDROID_KEY_PASSWORD": "wrong"}, "refused"), ({SECRETS[0]: "%%%"}, "base64")]:
            with self.subTest(changed=changed):
                code, text, output = self.run_step(SIGN, **self.key(**changed))
                self.assertNotEqual(0, code)
                self.assertIn(reason, text)
                self.assertEqual("", output)
                self.assertFalse(os.path.exists(os.path.join(self.dir, "temp", "fdroid.keystore")))

    def test_the_fingerprint_is_handed_on(self):
        code, text, output = self.run_step(SIGN, **self.key())
        self.assertEqual((0, f"fingerprint={PRINT}\n"), (code, output), text)
        self.assertFalse(os.path.exists(os.path.join(self.dir, "temp", "fdroid.keystore")))

    def test_loading_the_releases(self):
        releases = os.path.join(self.dir, "releases")
        for tags, good, found in (("v0.2.0 2027-01-31T10:00:00Z\nv0.1.0 2026-12-29T21:37:37Z", True, ["v0.1.0", "v0.2.0"]),
                                  ("", True, []), ("fail", False, []), ("../v1 2027-01-31T10:00:00Z", False, [])):
            with self.subTest(tags=tags):
                code, text, _ = self.run_step(LOAD, TAGS=tags)
                self.assertEqual(good, code == 0, text)
                self.assertEqual(found, sorted(os.listdir(releases)))
                if found:
                    self.assertEqual(1798580257, os.path.getmtime(os.path.join(releases, "v0.1.0", "foliowarden-0.1.0.apk")))
                shutil.rmtree(releases)


class Page(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.out = os.path.join(folder.name, "_site")

    def repository(self, *names):
        os.makedirs(os.path.join(self.out, "fdroid", "repo"), exist_ok=True)
        for name in names:
            open(os.path.join(self.out, "fdroid", "repo", name), "w", encoding="utf-8").close()

    def page(self):
        with open(os.path.join(self.out, "index.html"), encoding="utf-8") as f:
            return f.read()

    def refused(self, reason, fingerprint):
        with self.assertRaisesRegex(SystemExit, reason), contextlib.redirect_stderr(io.StringIO()):
            site_build.build(self.out, fingerprint)
        self.assertFalse(os.path.exists(os.path.join(self.out, "index.html")))

    def test_without_a_repository(self):
        site_build.build(self.out)
        page = self.page()
        for word in ("F-Droid", "fdroid", "<!--"):
            self.assertNotIn(word, page)
        self.assertIn('href="obtainium://add/https://github.com/migl06/foliowarden"', page)
        self.assertTrue(os.path.isfile(os.path.join(self.out, "img", "preview.png")))

    def test_with_a_repository(self):
        self.repository("entry.jar", "index.png")
        site_build.build(self.out, PRINT)
        page = self.page()
        self.assertIn('href="fdroidrepos://%s?fingerprint=%s"' % (fdroid_repo.URL.removeprefix("https://"), PRINT), page)
        self.assertIn(f"<code>{fdroid_repo.URL}?fingerprint={PRINT}</code>", page)
        self.assertNotIn("<!--", page)
        for target in re.findall(r'<img [^>]*src="([^"]+)"', page):
            self.assertTrue(os.path.isfile(os.path.join(self.out, target)), target)

    def test_fingerprint_and_repository_belong_together(self):
        self.refused("no entry.jar", PRINT)
        self.repository("entry.jar")
        self.refused("no index.png", PRINT)
        self.refused("no fingerprint", "")
        for wrong in (PRINT.lower(), PRINT[:-1], PRINT + "\n", '"><script>'):
            self.refused("not a SHA-256", wrong)


if __name__ == "__main__":
    unittest.main()
