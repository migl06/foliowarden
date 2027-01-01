"""The service files are made from the templates for whatever folder the project lies in."""
from tests import linux_module

linux_module("install.py sets up systemd, foliowarden.sh needs bash")

import contextlib
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from unittest import mock

import appinfo
import i18n
import install
from tests import ROOT

real_run = subprocess.run      # the tests replace it, to keep systemd out
quoted = lambda path: f'"{path}"' if " " in path else path      # the project may lie in such a folder


class InstallTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.config = tmp.name
        self.target = os.path.join(tmp.name, "systemd", "user")
        self.share = os.path.join(tmp.name, "share")
        env = mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": tmp.name, "XDG_DATA_HOME": self.share,
                                           "XDG_STATE_HOME": os.path.join(tmp.name, "state"),
                                           "XDG_RUNTIME_DIR": os.path.join(tmp.name, "run")})
        env.start()
        self.addCleanup(env.stop)
        for key in ("DEPOTLIVE_PORT", "DEPOTLIVE_HOME"):
            os.environ.pop(key, None)       # patch.dict brings them back
        for name, value in (("setup_steps", []), ("missing_programs", ([], []))):    # this machine is not under test
            patch = mock.patch.object(install, name, return_value=value)
            patch.start()
            self.addCleanup(patch.stop)

    def run_install(self, *args, answer=""):
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch("builtins.input", return_value=answer), \
             mock.patch.object(install.subprocess, "run", return_value=mock.Mock(returncode=0)) as systemctl:
            code = install.main(list(args))
        return code, out.getvalue(), systemctl

    def test_units_point_into_this_folder(self):
        files, _ = install.units()
        self.assertIn(f"WorkingDirectory={ROOT}/backend\n", files["foliowarden.service"])
        self.assertIn(f"ExecStart={quoted(ROOT + '/.venv/bin/python')} {quoted(ROOT + '/backend/sim_agent.py')}\n", files["foliowarden-sim.service"])
        self.assertFalse([n for n, text in files.items() if "@" in text])

    def test_spaces_and_special_characters_are_quoted(self):
        text = install.render("[Service]\nWorkingDirectory=@ROOT@\nExecStart=@PYTHON@ @ROOT@/x.py\n", "/a b/$c%d", home="/h h")
        self.assertEqual(text, '[Service]\nEnvironment="DEPOTLIVE_HOME=/h h"\nWorkingDirectory=/a b/$c%%d\n'
                               'ExecStart="/a b/$$c%%d/.venv/bin/python" "/a b/$$c%%d/x.py"\n')

    def test_dry_run_and_no_write_nothing(self):
        for args, answer in ((("--dry-run",), "j"), ((), "n"), ((), "")):
            _, out, systemctl = self.run_install(*args, answer=answer)
            self.assertIn("foliowarden.service", out)
            self.assertFalse(os.path.exists(self.target))
            systemctl.assert_not_called()

    def read(self, path):
        with open(path, encoding="utf-8") as f:
            return f.read()

    def test_menu_entry_and_icon(self):
        self.assertEqual(self.run_install("--yes")[0], 0)
        entry = self.read(os.path.join(self.share, "applications", "foliowarden.desktop"))
        self.assertIn(f"Name={appinfo.NAME}\n", entry)
        self.assertIn(f"Exec={quoted(ROOT + '/foliowarden.sh')} open\n", entry)
        self.assertTrue(os.path.exists(install.icon_path()))
        if shutil.which("desktop-file-validate"):
            res = real_run(["desktop-file-validate", install.desktop_path()], capture_output=True, text=True)
            self.assertEqual((res.returncode, res.stdout), (0, ""))

    def test_uninstall_takes_back_exactly_what_was_written(self):
        os.makedirs(os.path.dirname(install.desktop_path()))
        with open(install.desktop_path(), "w", encoding="utf-8") as f:
            f.write("von Hand\n")
        other = os.path.join(os.path.dirname(install.desktop_path()), "fremd.desktop")
        with open(other, "w", encoding="utf-8") as f:
            f.write("fremd\n")
        self.run_install("--yes")
        self.run_install("--yes")       # a second run keeps the first state
        _, out, systemctl = self.run_install("uninstall", "--dry-run")
        systemctl.assert_not_called()
        self.assertTrue(os.path.exists(install.icon_path()))
        code, _, systemctl = self.run_install("uninstall", "--yes")
        self.assertEqual(code, 0)
        self.assertEqual(self.read(install.desktop_path()), "von Hand\n")
        self.assertEqual(self.read(other), "fremd\n")
        self.assertFalse(os.path.exists(install.icon_path()))
        self.assertEqual(os.listdir(self.target), [])
        disabled = systemctl.call_args_list[0].args[0]
        self.assertEqual(disabled[:4], ["systemctl", "--user", "disable", "--now"])
        self.assertIn("foliowarden.service", disabled)

    def test_uninstall_keeps_what_was_edited_since(self):
        self.run_install("--yes")
        with open(install.desktop_path(), "a", encoding="utf-8") as f:
            f.write("# meins\n")
        _, out, _ = self.run_install("uninstall", "--yes")
        self.assertIn("von Hand geändert", out)
        self.assertTrue(os.path.exists(install.desktop_path()))

    def test_exec_line_quotes_paths(self):
        self.assertEqual(install._exec_word("/a/b"), "/a/b")
        self.assertEqual(install._exec_word("/a b/c%d"), '"/a b/c%%d"')
        self.assertEqual(install._exec_word("/a$b"), '"/a\\\\$b"')

    def test_menu_entry_takes_port_and_data_folder_along(self):
        with mock.patch.dict(os.environ, {"DEPOTLIVE_PORT": "9000", "DEPOTLIVE_HOME": "/h h"}):
            self.assertIn(f'Exec=env DEPOTLIVE_PORT=9000 "DEPOTLIVE_HOME=/h h" {quoted(ROOT + "/foliowarden.sh")} open\n', install.desktop_entry())

    def test_missing_programs_are_named(self):
        mock.patch.stopall()
        with mock.patch.object(install.shutil, "which", return_value=None):
            missing, _ = install.missing_programs([("bauen", ["npm", "run", "build"], ROOT, True)])
        self.assertIn("sudo pacman -S nodejs", " ".join(missing))

    def test_a_node_that_is_too_old_is_named_before_anything_runs(self):
        mock.patch.stopall()
        build = [("bauen", ["npm", "run", "build"], ROOT, True)]
        too_old = {"v18.19.1\n": "18.19.1", "v22.12.0\n": "22.12.0", "v22.13.0\n": None, "v100.0.0\n": None, "": None, "kaputt": None}
        for said, found in too_old.items():
            with self.subTest(said), mock.patch.object(install.subprocess, "run", return_value=mock.Mock(stdout=said, returncode=0)), \
                 mock.patch.object(install.shutil, "which", return_value="/usr/bin/x"):
                self.assertEqual(install.old_node(), found)
                named = " ".join(install.missing_programs(build)[0])
                self.assertEqual("zu alt" in named and "Node" in named, bool(found))
                self.assertNotIn("Node", " ".join(install.missing_programs([])[0]))      # nothing to build, no need
        for error in (OSError(), subprocess.TimeoutExpired("node", 20)):
            with mock.patch.object(install.subprocess, "run", side_effect=error):
                self.assertIsNone(install.old_node())

    def test_writes_once_and_never_through_a_symlink(self):
        os.makedirs(self.target)
        old = os.path.join(self.config, "old.service")
        with open(old, "w", encoding="utf-8") as f:
            f.write("alt\n")
        os.symlink(old, os.path.join(self.target, "foliowarden.service"))
        code, _, systemctl = self.run_install("--yes")
        self.assertEqual(code, 0)
        systemctl.assert_called_once_with(["systemctl", "--user", "daemon-reload"])
        self.assertFalse(os.path.islink(os.path.join(self.target, "foliowarden.service")))
        with open(old, encoding="utf-8") as f:
            self.assertEqual(f.read(), "alt\n")
        _, out, systemctl = self.run_install("--yes")
        self.assertIn("Alles ist schon eingerichtet.", out)
        systemctl.assert_not_called()


class NodeVersion(unittest.TestCase):
    """The version named for installing is enough for every package of the interface."""

    @staticmethod
    def allows(engines, version):
        for part in engines.split("||"):
            sign, *low = re.match(r"\s*(\^|>=)\s*(\d+)(?:\.(\d+))?(?:\.(\d+))?", part).groups()
            low = tuple(int(n or 0) for n in low)
            if version >= low and (sign == ">=" or version[0] == low[0]):
                return True
        return False

    def test_interface_builds_with_the_named_version(self):
        what = i18n.t(install.PACKAGES["node"][0], "de", version=install.NODE_VERSION)
        named = re.search(r"ab Version (\d+)\.(\d+)", what).groups()
        version = (int(named[0]), int(named[1]), 0)
        with open(os.path.join(ROOT, "frontend", "package-lock.json"), encoding="utf-8") as f:
            packages = json.load(f)["packages"]
        needs = {name: p["engines"]["node"] for name, p in packages.items()
                 if "node" in p.get("engines", {}) and re.match(r"\s*(\^|>=)", p["engines"]["node"])}
        self.assertIn("node_modules/vite", needs)
        self.assertFalse({n: e for n, e in needs.items() if not self.allows(e, version)})
        for page in ("README.md", "site/index.html"):
            with open(os.path.join(ROOT, page), encoding="utf-8") as f:
                self.assertRegex(f.read(), rf"Node (ab )?{named[0]}\.{named[1]}\b", page)


if __name__ == "__main__":
    unittest.main()
