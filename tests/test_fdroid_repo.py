"""tools/fdroid_repo.py takes only the APKs of real releases and lets nothing of the repository key out. fdroid and the Android tools are stand-ins."""
import contextlib
import hashlib
import io
import json
import os
import tempfile
import unittest
from unittest import mock

from tests import ROOT
from tools import fdroid_repo

FAKE_TOOL = r'''#!/usr/bin/env python3
import json, os, sys
name, args = os.path.basename(sys.argv[0]), sys.argv[1:]
with open(os.environ["FAKE_LOG"], "a") as f:
    f.write(json.dumps([name, args, sorted(k for k in os.environ if k.startswith("FDROID_"))]) + "\n")
if name != "fdroid":
    with open(args[-1]) as f:
        apk = json.load(f)
if name == "apksigner":
    if not apk["certs"]:
        sys.exit("DOES NOT VERIFY")
    for n, cert in enumerate(apk["certs"], 1):
        print(f"Signer #{n} certificate SHA-256 digest: {cert}")
elif name == "aapt2":
    print(f"package: name='{apk['package']}' versionCode='{apk['code']}' versionName='{apk['name']}' compileSdkVersion='37'")
    print(apk.get("extra", ""))
else:
    import hashlib
    with open("config.yml") as f:
        text = f.read()
    config = json.loads(text)
    secrets = [os.environ[config[k]["env"]] for k in ("keystorepass", "keypass")]
    assert not any(s in text for s in secrets) and os.path.isfile(config["keystore"])
    print("log", *secrets)
    print("error", *secrets, os.path.realpath(config["keystore"]), file=sys.stderr)
    mode = os.environ.get("FAKE_MODE")
    if mode == "fail":
        sys.exit(1)
    with open("metadata/io.github.migl06.foliowarden.yml") as f:
        metadata = json.load(f)
    versions = {}
    for file in sorted(os.listdir("repo"))[1 if mode == "drop" else 0:]:
        with open(os.path.join("repo", file), "rb") as f:
            data = f.read()
        apk, digest = json.loads(data), hashlib.sha256(data).hexdigest()
        versions[digest] = {"manifest": {"versionName": apk["name"], "versionCode": apk["code"]}, "file": {"sha256": digest},
                            "antiFeatures": metadata["AntiFeatures"]}
    os.makedirs("repo/status")
    os.makedirs("tmp")
    for file, value in (("index-v2.json", {"packages": {"io.github.migl06.foliowarden": {"metadata": metadata, "versions": versions}}}),
                        ("entry.jar", {"certs": [metadata["AllowedAPKSigningKeys"][0] if mode == "app key" else "ab" * 32]}),
                        ("status/running.json", secrets), ("left-over.txt", secrets), ("../tmp/cache", secrets)):
        with open(os.path.join("repo", file), "w") as f:
            json.dump(value, f)
'''
KEY = {"FDROID_KEYSTORE_PASSWORD": "invented store word", "FDROID_KEY_ALIAS": "invented-alias", "FDROID_KEY_PASSWORD": "invented key word"}


@unittest.skipIf(os.name == "nt", "the repository is built on Linux; the stand-ins are scripts with a first line for it")
class Repository(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = folder.name
        self.releases, self.output, self.log = (os.path.join(self.dir, n) for n in ("releases", "site/repo", "log"))
        tools = os.path.join(self.dir, "sdk", "build-tools", "36.0.0")
        os.makedirs(tools)
        os.mkdir(self.releases)
        for name in ("apksigner", "aapt2", "fdroid"):
            with open(os.path.join(tools, name), "w", encoding="utf-8") as f:
                f.write(FAKE_TOOL)
            os.chmod(f.name, 0o755)
        self.keystore = os.path.join(self.dir, "invented.p12")
        with open(self.keystore, "w", encoding="utf-8") as f:
            f.write("invented key")
        for patch in (mock.patch.dict(os.environ, {**KEY, "FDROID_KEYSTORE_FILE": self.keystore, "FAKE_LOG": self.log,
                                                   "ANDROID_HOME": os.path.join(self.dir, "sdk")}),
                      mock.patch.object(fdroid_repo, "find_fdroid", lambda: os.path.join(tools, "fdroid"))):
            patch.start()
            self.addCleanup(patch.stop)

    def release(self, version="1.0.0", code=6, sums=None, **apk):
        folder = os.path.join(self.releases, "v" + version)
        os.makedirs(folder, exist_ok=True)
        data = json.dumps({"certs": [fdroid_repo.APP_CERTIFICATE], "package": fdroid_repo.PACKAGE, "code": code, "name": version, **apk})
        with open(os.path.join(folder, f"foliowarden-{version}.apk"), "w", encoding="utf-8") as f:
            f.write(data)
        with open(os.path.join(folder, "SHA256SUMS"), "w", encoding="utf-8") as f:
            f.write(f"{hashlib.sha256(data.encode()).hexdigest()}  foliowarden-{version}.apk\n" if sums is None else sums)
        return folder

    def run_main(self):
        """What the command prints, or the reason it ends with."""
        out = io.StringIO()
        with mock.patch("sys.argv", ["fdroid_repo.py", self.releases, self.output]), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(out):
            try:
                fdroid_repo.main()
            except SystemExit as stop:
                return out.getvalue() + str(stop.code)
        return out.getvalue()

    def refused(self, reason):
        text = self.run_main()
        self.assertIn("No repository: ", text)
        self.assertIn(reason, text)
        self.assertEqual([], os.listdir(self.output) if os.path.isdir(self.output) else [])
        for secret in (*KEY.values(), self.keystore):
            self.assertNotIn(secret, text)

    def metadata(self):
        with open(os.path.join(self.output, "index-v2.json"), encoding="utf-8") as f:
            package = json.load(f)["packages"][fdroid_repo.PACKAGE]
        return package["metadata"], sorted(v["manifest"]["versionName"] for v in package["versions"].values())

    def test_nothing_of_the_key_gets_out(self):
        self.release()
        text = self.run_main()
        self.assertIn(f"{fdroid_repo.URL}?fingerprint={'AB' * 32}\n", text)
        self.assertEqual({"entry.jar", "index-v2.json", "foliowarden-1.0.0.apk"}, set(os.listdir(self.output)))
        with open(self.log, encoding="utf-8") as f:
            calls = f.read()
        for folder, _, files in os.walk(self.output):
            for name in files:
                with open(os.path.join(folder, name), encoding="utf-8") as f:
                    text += name + f.read()
        for secret in (*KEY.values(), self.keystore, "invented key"):
            self.assertNotIn(secret, text + calls)
        for name, _, variables in map(json.loads, calls.splitlines()):
            self.assertEqual(name == "fdroid", bool(variables), name)

    def test_the_last_three_of_four_releases(self):
        for version, code in (("0.2.0", 7), ("0.10.0", 9), ("0.9.0", 8), ("0.1.0", 6)):
            self.release(version, code)
        self.assertIn("Link: ", self.run_main())
        metadata, versions = self.metadata()
        self.assertEqual(["0.10.0", "0.2.0", "0.9.0"], versions)
        self.assertEqual(("0.10.0", 9), (metadata["CurrentVersion"], metadata["CurrentVersionCode"]))
        self.assertFalse(os.path.exists(os.path.join(self.output, "foliowarden-0.1.0.apk")))

    def test_refused_apk(self):
        for reason, apk in (("does not match", {"sums": "0" * 64 + "  foliowarden-1.0.0.apk\n"}),
                            ("not signed with the certificate", {"certs": ["cd" * 32]}),
                            ("not signed with the certificate", {"certs": [fdroid_repo.APP_CERTIFICATE, "cd" * 32]}),
                            ("no valid signature", {"certs": []}),
                            ("debug or test", {"extra": "application-debuggable"}),
                            ("debug or test", {"extra": "testOnly='-1'"}),
                            ("another package name", {"package": fdroid_repo.PACKAGE + ".other"}),
                            ("another versionName", {"name": "1.0.1"}),
                            ("cannot read", {"code": ""})):
            with self.subTest(reason=reason, apk=apk):
                self.release(**apk)
                self.refused(reason)

    def test_one_bad_release_stops_all(self):
        self.release("1.1.0", 7)
        self.release("1.0.0", 6, certs=[])
        self.refused("foliowarden-1.0.0.apk has no valid signature")

    def test_refused_sums(self):
        good = "0" * 64 + "  foliowarden-1.0.0.apk\n"
        for sums in ("", good.replace("  ", "  ../"), good.replace("  ", "  /tmp/"), good + "1" * 64 + "  ../../other.apk\n", good * 2, "\0"):
            with self.subTest(sums=sums):
                self.release(sums=sums)
                self.refused("SHA256SUMS")

    def test_refused_folders(self):
        self.refused("no release")
        for name in ("1.0.0", "v1.0", "v1.0.0-beta", "v01.0.0", "v1.0.0\n", "latest"):
            with self.subTest(name=name):
                path = os.path.join(self.releases, name)
                os.mkdir(path)
                self.refused("not the folder of a release")
                os.rmdir(path)
        folder = self.release()
        apk = os.path.join(folder, "foliowarden-1.0.0.apk")
        os.rename(apk, os.path.join(self.dir, "elsewhere.apk"))
        self.refused("the only APK")
        os.symlink(os.path.join(self.dir, "elsewhere.apk"), apk)
        self.refused("the only APK")

    def test_a_newer_version_needs_a_higher_code(self):
        self.release("1.0.0", 7)
        for code in (6, 7):
            self.release("1.1.0", code)
            self.refused("higher versionCode")

    def test_what_fdroid_did_is_checked(self):
        self.release("1.0.0", 6)
        self.release("1.1.0", 7)
        for mode, reason in (("fail", "<FDROID_KEYSTORE_PASSWORD>"), ("drop", "exactly the checked versions"), ("app key", "key of its own")):
            with self.subTest(mode=mode), mock.patch.dict(os.environ, {"FAKE_MODE": mode}):
                self.refused(reason)

    def test_the_key_has_to_be_complete(self):
        self.release()
        for name in fdroid_repo.KEY:
            with self.subTest(name=name), mock.patch.dict(os.environ, {name: ""}):
                self.refused("not set: " + name)
        with mock.patch.dict(os.environ, {"FDROID_KEYSTORE_FILE": self.dir}):
            self.refused("not a file")

    def test_a_filled_output_stays(self):
        self.release()
        os.makedirs(self.output)
        kept = os.path.join(self.output, "kept")
        open(kept, "w", encoding="utf-8").close()
        self.assertIn("not empty", self.run_main())
        self.assertEqual(["kept"], os.listdir(self.output))


class Pinned(unittest.TestCase):
    def test_every_package_is_fixed_and_not_part_of_the_app(self):
        with open(os.path.join(ROOT, "tools", "fdroid-requirements.txt"), encoding="utf-8") as f:
            lines = [line for line in f.read().splitlines() if line and not line.startswith("#")]
        for line in lines:
            self.assertRegex(line, r"^[A-Za-z0-9._-]+==[0-9][0-9.]*$")
        self.assertTrue(any(line.startswith("fdroidserver==") for line in lines))
        with open(os.path.join(ROOT, "requirements.txt"), encoding="utf-8") as f:
            self.assertNotIn("fdroid", f.read())


if __name__ == "__main__":
    unittest.main()
