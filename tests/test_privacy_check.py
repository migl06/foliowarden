"""tools/privacy_check.py with invented data. Everything that looks private is put together at runtime, so this file passes
the check itself."""
import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

from tests import ROOT

sys.path.insert(0, os.path.join(ROOT, "tools"))
import privacy_check as check  # noqa: E402

AT = "@"
MAIL = "erika.muster" + AT + "posteo.de"
NOREPLY = "12345+erika" + AT + "users.noreply.github.com"
IBAN = "DE89" + " 3704 0044 0532 0130 00"          # the number banks use in their examples
PHONE = "+49 " + "171 9876543"
HOME = "/home/" + "erika/depot"
TOKEN = "ghp_" + "a1B2" * 9
NOTE = "Co-Authored-" + "By: Claude <noreply" + AT + "anthropic.com>"

LIST = """# Privat
## PFADE: diese Dateien sind in jeder Fassung ganz privat
secret/strategy.md

## WERTE: Name = Wert
run.max_frobnication_pct = 47.0
run.fee_eur = 0.0
run.partial_sells = false

## AKTIENLISTE: Symbol | Name | ISIN
%s

## TEXTE des Profils
# Die geheime Strategie
Kaufe nur an Tagen mit ungerader Quersumme und verkaufe bei Vollmond.
""" % "\n".join(f"AAA{i} | Firma {i} | XX00000000{i:02d}" for i in range(24))


def private():
    p = check.Private()
    p.add_words("# meine Wörter\nMusterfrau\nXY\n", "privat_woerter")
    p.add_list(LIST, "suchliste")
    return p


def kinds(line, message=False):
    return [kind for _, kind, _ in check.scan(line, private(), message)]


from tests.support import writable

class GeneralPatterns(unittest.TestCase):
    def test_each_kind_is_found(self):
        for text, kind in ((MAIL, "E-Mail-Adresse"), (IBAN, "IBAN"), (IBAN.replace(" ", "") + " EUR", "IBAN"), (PHONE, "Telefonnummer"),
                           ("0171" + " 9876543", "Telefonnummer"), (HOME, "Heimordner-Pfad"), ("C:\\Users\\" + "erika", "Heimordner-Pfad"),
                           ("-home-" + "erika-depot", "Heimordner-Pfad"), (TOKEN, "Schlüssel oder Token"),
                           ('api_key = "' + "q7Rk2mZ9" * 3 + '"', "Schlüssel oder Token"),
                           ("-----BEGIN OPENSSH " + "PRIVATE KEY-----", "privater Schlüssel")):
            self.assertEqual(kinds(f"x {text} y"), [kind], text)

    def test_no_false_alarm(self):
        for text in (NOREPLY, "noreply" + AT + "anthropic.com", "kunde" + AT + "example.org", "git" + AT + "github.com:a/b.git",
                     "icon" + AT + "2x.png", "npm i oxlint" + AT + "1.81.0", "DE89 3704 0044 0532 0130 01",     # wrong check digits
                     "US0378331005", "DE000BASF111", "0.0171987654321", "1766500000000", "rgb(0, 171, 9876543)",
                     "M10 20 l+1.5 -0.3", "z. B. 0170" + "1234567", "/home/alice/depot", "/home/<name>/depot", "~/projects",
                     'token = "<dein-token-hier-einsetzen>"', 'password = "Bitte ein Passwort wählen"',
                     "sha256-" + "a1B2" * 12, "task-" + "a" * 40):
            self.assertEqual(kinds(text), [], text)

    def test_marker_exempts_a_line_from_general_patterns_only(self):
        self.assertEqual(kinds(f"{MAIL} Musterfrau  # privacy-ok"), ["privates Wort"])

    def test_ai_notes_only_in_commit_texts(self):
        self.assertEqual(kinds(NOTE, message=True), ["KI-Vermerk"])
        self.assertEqual(kinds(NOTE), [])
        self.assertEqual(kinds("Generated with [Claude " + "Code]", message=True), ["KI-Vermerk"])
        for harmless in ("Co-Authored-By: Erika <" + NOREPLY + ">", "Let Claude and Gemini read the depot"):
            self.assertEqual(kinds(harmless, message=True), [], harmless)


class PrivateWords(unittest.TestCase):
    def test_words_are_whole_words_in_any_case(self):
        self.assertEqual(kinds("Frau MUSTERFRAU, hallo"), ["privates Wort"])
        self.assertEqual(kinds("Musterfrauen XY"), [])

    def test_rule_value_only_right_behind_its_name(self):
        for text in ("max_frobnication_pct = 47", '"max_frobnication_pct": 47.0,', 'get("max_frobnication_pct") or 47',
                     "MAX_FROBNICATION_PCT: 47,0"):
            self.assertEqual(kinds(text), ["Regelwert"], text)
        for text in ("max_frobnication_pct = 470", "max_frobnication_pct = 4.7", "max_frobnication_pct(value)  # 47",
                     "47 Aktien", "fee_eur = 0.0", "partial_sells = false"):
            self.assertEqual(kinds(text), [], text)

    def test_text_lines(self):
        line = "Kaufe nur an Tagen mit ungerader Quersumme und verkaufe bei Vollmond."
        self.assertEqual(kinds(f"   {line}  "), ["Regeltext"])
        self.assertEqual(kinds(f'PROMPT = "{line}"'), ["Regeltext"])
        self.assertEqual(kinds("# Die geheime Strategie"), ["Regeltext"])
        self.assertEqual(kinds("Kaufe nur an Tagen"), [])

    def test_stock_list_counts_only_as_a_list(self):
        self.assertEqual(kinds("\n".join(f'"AAA{i}",' for i in range(11))), [])
        self.assertEqual(kinds("\n".join(f'"AAA{i}",' for i in range(12))), ["Aktienliste"])

    def test_private_paths_and_data_files(self):
        self.assertEqual([k for _, k, _ in check.scan_path("secret/strategy.md", private())], ["privater Pfad"])
        self.assertEqual([k for _, k, _ in check.scan_path("a/depot.db", private())], ["Daten- oder Schlüsseldatei"])
        self.assertEqual(check.scan_path("secret/strategy.md.txt", private()) + check.scan_path(".env.example", private()), [])


class InARepo(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="privacy-")
        self.addCleanup(shutil.rmtree, self.tmp, onexc=writable)
        self.repo = os.path.join(self.tmp, "repo")
        self.words = os.path.join(self.tmp, "words.txt")
        with open(self.words, "w", encoding="utf-8") as f:
            f.write("Musterfrau\n")
        # no settings of this machine
        env = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "erika", "GIT_AUTHOR_EMAIL": NOREPLY,
               "GIT_COMMITTER_NAME": "erika", "GIT_COMMITTER_EMAIL": NOREPLY}
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)
        os.mkdir(self.repo)
        self.git("init", "-q", "-b", "main")

    def git(self, *args, ok=True):
        res = subprocess.run(["git", "-C", self.repo, *args], capture_output=True, text=True)
        if ok:
            self.assertEqual(res.returncode, 0, res.stderr)
        return res

    def write(self, name, text):
        path = os.path.join(self.repo, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)

    def commit(self, message="add"):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def run_check(self, *args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = check.main(["--repo", self.repo, "--words", self.words, *args])
        for secret in (MAIL, IBAN, PHONE, HOME, TOKEN, "Musterfrau"):
            self.assertNotIn(secret, out.getvalue() + err.getvalue())
        return code, out.getvalue().splitlines()

    def test_staged_reports_added_lines_only(self):
        self.write("a.txt", f"{MAIL}\n")
        self.commit()
        self.write("a.txt", f"{MAIL}\nharmlos\n")
        self.git("add", "-A")
        self.assertEqual(self.run_check(), (0, []))
        self.write("a.txt", f"{MAIL}\nharmlos\n{IBAN}\n")
        self.write("[b] ü.txt", HOME)
        self.git("add", "-A")
        self.write("a.txt", "not staged: " + TOKEN)
        self.assertEqual(self.run_check("--staged"), (1, ["[b] ü.txt:1: Heimordner-Pfad", "a.txt:3: IBAN"]))

    def test_staged_refuses_a_real_author_address(self):
        with mock.patch.dict(os.environ, {"GIT_AUTHOR_EMAIL": MAIL}):
            self.assertEqual(self.run_check(), (1, ["Autor dieses Commits: Autor-Adresse"]))

    def test_all_files_and_redacted_path(self):
        self.write("notes/Musterfrau.txt", "Gruß, Musterfrau\n")
        self.write(".gitignore", "ignored.txt\n")
        self.write("ignored.txt", TOKEN)
        code, out = self.run_check("--all")
        self.assertEqual(code, 1)
        self.assertEqual(out, ["notes/***.txt: privates Wort im Dateinamen  [words:1]", "notes/***.txt:1: privates Wort  [words:1]"])

    def test_history_sees_removed_content_messages_authors_and_tags(self):
        self.write("a.txt", f"{PHONE}\n")
        self.commit()
        first = self.git("rev-parse", "HEAD").stdout[:10]
        os.remove(os.path.join(self.repo, "a.txt"))
        self.write("b.txt", "harmlos\n")
        with mock.patch.dict(os.environ, {"GIT_AUTHOR_EMAIL": MAIL}):
            self.commit(f"drop\n\n{NOTE}")
        second = self.git("rev-parse", "HEAD").stdout[:10]
        self.git("tag", "-a", "v1", "-m", f"for {HOME}")
        self.assertEqual(self.run_check("--all"), (0, []))
        code, out = self.run_check("--history")
        self.assertEqual(code, 1)
        self.assertEqual(sorted(out), sorted([f"a.txt:1: Telefonnummer  (Stand {first})", f"Commit {second}: Autor-Adresse",
                                              f"Commit {second}:3: KI-Vermerk", "Ref v1:1: Heimordner-Pfad"]))
        code, out = self.run_check("--history", f"{second}..HEAD")
        self.assertEqual((code, out), (0, []))

    def test_report_keeps_the_list_out_of_the_output(self):
        self.write("a.txt", f"{MAIL}\n")
        self.commit()
        self.write("a.txt", f"neu\n{MAIL}\n")
        self.commit()
        report = os.path.join(self.tmp, "funde.txt")
        code, out = self.run_check("--history", "--report", report)
        self.assertEqual(code, 1)
        self.assertIn("1 verschiedene Treffer", out)          # the same line in two versions counts once
        self.assertIn("  a.txt: 1 E-Mail-Adresse", out)
        with open(report, encoding="utf-8") as f:
            text = f.read()
        self.assertIn("a.txt:2: E-Mail-Adresse", text)
        self.assertNotIn(MAIL, text)

    def test_private_files_come_from_the_data_folder(self):
        home = os.path.join(self.tmp, "home")
        os.makedirs(os.path.join(home, "profil"))
        with mock.patch.dict(os.environ, {"DEPOTLIVE_HOME": home}):
            self.assertEqual(check.load_private(None)[1], [])
            shutil.copy(self.words, os.path.join(home, "privat_woerter.txt"))
            with open(os.path.join(home, "profil", "suchliste.txt"), "w", encoding="utf-8") as f:
                f.write(LIST)
            found, files = check.load_private(None)
        self.assertEqual((len(files), len(found.words), len(found.stocks)), (2, 1, 24))

    def test_cannot_check_is_not_clean(self):
        self.assertEqual(self.run_check("--history", "nirgends..HEAD")[0], 2)

    def test_the_hooks_stop_a_commit(self):
        shutil.copytree(os.path.join(ROOT, ".githooks"), os.path.join(self.repo, ".githooks"))
        for name in ("tools/privacy_check.py", "tools/ai_notes.py", "backend/paths.py", "backend/system.py"):
            self.write(name, "")
            shutil.copy(os.path.join(ROOT, name), os.path.join(self.repo, name))
        self.git("config", "core.hooksPath", ".githooks")
        self.commit("add the check")          # passes its own check
        self.write("a.txt", f"{MAIL}\n")
        self.git("add", "-A")
        res = self.git("commit", "-m", "leak", ok=False)
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("a.txt:1: E-Mail-Adresse", res.stdout + res.stderr)
        self.write("a.txt", "harmlos\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", f"fix\n\n{NOTE}")       # the hook takes the note out
        self.assertEqual(self.git("log", "-1", "--format=%B").stdout.strip(), "fix")


class OwnRepo(unittest.TestCase):
    def test_the_public_files_pass_the_general_patterns(self):
        """What GitHub runs, so a finding shows up before the upload."""
        if not os.path.exists(os.path.join(ROOT, ".git")):
            self.skipTest("not a git checkout")
        found = check.check_all(check.Repo(ROOT), check.Private())
        self.assertEqual([check.place(f) for f in found], [])


if __name__ == "__main__":
    unittest.main()
