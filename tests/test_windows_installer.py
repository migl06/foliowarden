"""What tools/windows_installer.py puts into the Windows installer, with invented packages and without a network. The installer itself is
tried by .github/workflows/windows-installer.yml."""
import hashlib
import io
import os
import re
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

from . import ROOT

sys.path.insert(0, os.path.join(ROOT, "tools"))
import licenses  # noqa: E402
import windows_installer as installer  # noqa: E402


def program(*libraries):
    """A Windows program with nothing in it but the names of the libraries it asks for."""
    names, table = b"", b""
    at = 0x1000 + 20 * (len(libraries) + 1)
    for name in libraries:
        table += bytes(12) + (at + len(names)).to_bytes(4, "little") + bytes(4)
        names += name.encode() + b"\0"
    content = table + bytes(20) + names
    optional = (b"\x0b\x02" + bytes(118) + (0x1000).to_bytes(4, "little")).ljust(240, b"\0")
    head = b"PE\0\0" + bytes(2) + b"\1\0" + bytes(12) + len(optional).to_bytes(2, "little") + bytes(2) + optional
    section = bytes(8) + b"".join(n.to_bytes(4, "little") for n in (len(content), 0x1000, len(content), 0x400)) + bytes(16)
    return (b"MZ".ljust(0x3C, b"\0") + (0x40).to_bytes(4, "little") + head + section).ljust(0x400, b"\0") + content


class Folder(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name

    def file(self, *parts, data=b""):
        path = os.path.join(self.dir, *parts)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
        return path


class Packages(unittest.TestCase):
    def test_the_list_with_checksums_fits_requirements_txt(self):
        lines = [line for line in licenses.read(installer.LOCK).splitlines() if not line.startswith("#")]
        for line in lines:
            self.assertRegex(line, r"^[\w.-]+==[\w.+!-]+ --hash=sha256:[0-9a-f]{64}$")
        self.assertEqual([line.split()[0] for line in lines],
                         installer.wanted(licenses.read(os.path.join(ROOT, "requirements.txt"))), "run python3 tools/windows_installer.py lock")

    def test_only_what_windows_needs_and_nothing_it_cannot_read(self):
        self.assertEqual(installer.wanted('\n# x\na==1\nb==2; sys_platform == "linux"\nc==3; sys_platform == "win32"  # y\n./d\n'), ["a==1", "c==3"])
        self.assertEqual(installer.wanted(""), [])
        for line in ("a", "a>=1", 'a==1; python_version < "4"', "a==1 --hash=x", "a==1; sys_platform"):
            with self.subTest(line), self.assertRaises(installer.Refused):
                installer.wanted(line)

    def test_what_only_windows_needs_is_missed(self):
        text = ('Name: A\nRequires-Dist: tz-data>=2; sys_platform == "win32"\nRequires-Dist: gone; sys_platform == "linux"\n'
                'Requires-Dist: gone; extra == "x"\nRequires-Dist: Old_One<2\n\nRequires-Dist: body\n')
        self.assertEqual(list(installer.not_listed([text], ["tz_data==3", "old.one==1"])), [])
        found = list(installer.not_listed([text], ["tzdata==3", "old-one==2"]))
        self.assertEqual(len(found), 2)
        self.assertIn("has none", found[0])
        self.assertEqual(list(installer.not_listed(["Name: B\n"], [])), [])

    def test_a_download_with_another_checksum_is_refused(self):
        with mock.patch("urllib.request.urlopen", side_effect=lambda *a, **k: io.BytesIO(b"invented")):
            self.assertEqual(installer.fetch(("https://x", hashlib.sha256(b"invented").hexdigest())), b"invented")
            for wrong in ("", "0" * 64):
                with self.assertRaises(installer.Refused):
                    installer.fetch(("https://x", wrong))


class Content(Folder):
    def package(self, *names):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as z:
            for name in names:
                z.writestr(name, "x")
        return data.getvalue()

    def test_python_without_what_the_app_does_not_need(self):
        target = os.path.join(self.dir, "python")
        installer.unpack_python(self.package("python.nuspec", "tools/python.exe", "tools/Lib/os.py", "tools/Lib/site-packages/pip/x.py",
                                             "tools/include/a.h"), target)
        found = sorted(os.path.relpath(os.path.join(f, n), target).replace(os.sep, "/") for f, _, names in os.walk(target) for n in names)
        self.assertEqual(found, ["Lib/os.py", "Lib/sitecustomize.py", "python.exe"])
        with self.assertRaises(installer.Refused):
            installer.unpack_python(self.package("tools/../../outside.txt"), target)
        self.assertFalse(os.path.exists(os.path.join(os.path.dirname(self.dir), "outside.txt")))

    def test_python_looks_into_its_own_folder_only(self):
        own, other = os.path.join(self.dir, "Python"), os.path.join(self.dir, "Python2")
        path = [own, os.path.join(own, "Lib"), other, os.path.join(self.dir, "user", "site-packages"), ""]
        with mock.patch.object(sys, "prefix", own), mock.patch.object(sys, "path", path), mock.patch("site.ENABLE_USER_SITE", True):
            exec(compile(installer.ONLY_OWN, "sitecustomize.py", "exec"), {})
            self.assertEqual(sys.path, [own, os.path.join(own, "Lib")])
            self.assertIs(sys.modules["site"].ENABLE_USER_SITE, False)

    def test_what_the_app_reads_is_there_and_nothing_private(self):
        for name in ("backend/main.py", "backend/broker_adapters/saxo.py", "frontend/src/locales/de.json", "frontend/src/plugins/source.json",
                     "tax-profiles/index.json", "VERSION", "LICENSE", "foliowarden.ps1", "fastlane/metadata/android/en-US/images/icon.png"):
            self.assertTrue(installer.APP.match(name), name)
        for name in ("tests/profil/rules.json", "data/depot.db", "frontend/src/App.jsx", "docs/VERSION", "VERSION.txt", ".mcp.json", ""):
            self.assertFalse(installer.APP.match(name), name)

    def test_a_library_a_fresh_windows_lacks_is_found(self):
        self.assertEqual(installer.imports(program("KERNEL32.dll", "MSVCP140.dll")), {"kernel32.dll", "msvcp140.dll"})
        self.assertEqual(installer.imports(program()), set())
        self.file("python", "a.pyd", data=program("KERNEL32.dll", "msvcp140-0a1b.dll", "VCRUNTIME140.dll"))
        self.assertEqual(len(list(installer.problems(self.dir))), 1)
        self.file("python", "vcruntime140.dll", data=program("KERNEL32.dll"))
        self.assertEqual(list(installer.problems(self.dir)), [])
        self.file("python", "Lib", "b.PYD", data=program("MSVCP140_1.dll"))
        self.file("python", "x" * 30, "y" * 30)
        with mock.patch.object(installer, "LONGEST", 60):
            self.assertEqual(len(list(installer.problems(self.dir))), 2)

    def test_a_damaged_program_is_refused(self):
        good = program("a.dll")
        for data in (b"", b"MZ", b"x" * 2000, good[:0x40], good.replace((0x1000).to_bytes(4, "little"), b"\xff\xff\xff\x7f", 1)):
            with self.subTest(len(data)), self.assertRaises(installer.Refused):
                installer.imports(data)


class Setup(Folder):
    def test_only_a_plain_version_reaches_the_compiler(self):
        arguments = installer.compiler_arguments("p", "o", "1.20.3")
        self.assertIn("/DAppVersion=1.20.3", arguments)
        self.assertNotIn("/DQuick", arguments)
        for version in ("", "1.2", "1.2.3-beta", '1.2.3" /DX', "1.2.3\n", "123456.0.0"):
            with self.subTest(version), self.assertRaises(installer.Refused):
                installer.compiler_arguments("p", "o", version)
        installer.compiler_arguments("p", "o", licenses.read(os.path.join(ROOT, "VERSION")).strip())

    def test_an_error_is_a_message_and_an_exit_code(self):
        self.file("full", "x")
        with mock.patch("sys.stderr", io.StringIO()) as said:
            self.assertEqual(installer.main(["payload", os.path.join(self.dir, "full")]), 1)
            self.assertEqual(installer.main(["setup", os.path.join(self.dir, "full"), self.dir]), 1)
        self.assertEqual(len(said.getvalue().splitlines()), 2)

    def test_checksums_as_sha256sum_writes_them(self):
        self.file("a.exe", data=b"invented")
        with mock.patch("sys.stdout", io.StringIO()):
            installer.checksums(self.dir)
        self.assertEqual(licenses.read(os.path.join(self.dir, "SHA256SUMS")), hashlib.sha256(b"invented").hexdigest() + "  a.exe\n")

    def test_it_says_beta_everywhere_and_never_deletes_data(self):
        text = licenses.read(installer.ISS)
        self.assertRegex(text, r"(?m)^OutputBaseFilename=.*-beta-untested-setup$")
        self.assertRegex(text, r"(?m)^BeveledLabel=Beta, untested$")
        for name in ("AppName", "UninstallDisplayName"):
            self.assertIn(f"\n{name}={{#Label}}\n", text)
        by_language = {lang: set(re.findall(rf"(?m)^{lang}\.(\w+)=\S", text)) for lang in ("en", "de", "es", "fr")}
        self.assertIn("WelcomeLabel2", by_language["en"])
        for lang, keys in by_language.items():
            self.assertEqual(keys, by_language["en"], lang)
        # only folders of the program, and never the whole one: it may hold a data folder of the user's choice
        gone = re.findall(r'(?m)^Type: \w+; Name: "(.*)"$', text)
        self.assertEqual(len(gone), text.count("\nType:"))
        self.assertLessEqual(set(gone), {"{app}\\" + n for n in ("backend", "python", "frontend", "tax-profiles", "third_party")})


if __name__ == "__main__":
    unittest.main()
