"""Regions (frontend/src/regions.json): interface, server and widgets write the same, and who used the app before sees what they saw."""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from datetime import date, datetime
from unittest import mock

from . import ROOT
import currency
import database
import i18n

NODE, JAVAC = shutil.which("node"), shutil.which("javac")
JAVA = os.path.join(ROOT, "android", "app", "src", "main", "java", "io", "github", "migl06", "foliowarden", "Forms.java")
# no halves: the server rounds those of euros and percents to even, it always did
VALUES = [0, 0.004, 1, -2.26, 999.994, 1000, 1234.56, -12345.6, 123456, 1234567.89, -98765432.1, 1e15, -3e15]
TIMES = ["2026-03-05T00:05", "2026-03-05T09:08", "2026-11-25T12:00", "2026-12-31T23:59"]
KINDS = ("date", "short", "time", "full", "moment")

SCRIPT = """
import { setChoice, number, money, percent, date, moneyFormat, widgetForms } from './frontend/src/i18n.js';
import { readFileSync } from 'node:fs';
const { shown, values, currencies, times, kinds } = JSON.parse(readFileSync(0, 'utf8'));
console.log(JSON.stringify(shown.map(([lang, place]) => {
  setChoice(lang, place);
  return { numbers: [0, 2, 4].map((d) => values.map((v) => number(v, d))), percents: values.map((v) => percent(v, 1)),
    money: currencies.map((c) => values.map((v) => money(v, c, 2, true))), dates: times.map((x) => kinds.map((f) => date(new Date(x), f))),
    forms: widgetForms(), patterns: currencies.map((c) => moneyFormat(c)) };
})));"""

RUNNER = """
package io.github.migl06.foliowarden;
import java.util.*;
public class Runner {
    public static void main(String[] args) {
        Scanner in = new Scanner(System.in, "UTF-8").useDelimiter("\\n");
        Map<String, String> region = new HashMap<>();
        Forms f = new Forms((name) -> region.getOrDefault(name, ""));
        StringBuilder out = new StringBuilder();
        while (in.hasNext()) {
            String[] c = in.next().split("\\t", -1);
            if (c[0].equals("region")) { region.clear(); continue; }
            if (c[0].equals("set")) { region.put(c[1], c[2]); continue; }
            if (c[0].equals("number")) out.append(f.number(Double.parseDouble(c[1]), Integer.parseInt(c[2]), false));
            if (c[0].equals("percent")) out.append(Forms.filled(region.get("percent"), f.number(Double.parseDouble(c[1]), 1, false), false));
            if (c[0].equals("money")) out.append(f.money(c[3], f.amount(Double.parseDouble(c[1]), Integer.parseInt(c[2]), true)));
            if (c[0].equals("moment")) {
                Calendar at = new GregorianCalendar(Integer.parseInt(c[1]), Integer.parseInt(c[2]) - 1, Integer.parseInt(c[3]), Integer.parseInt(c[4]), Integer.parseInt(c[5]));
                out.append(f.day(at)).append('|').append(f.time(at));
            }
            out.append('\\n');
        }
        System.out.write(out.toString().getBytes(java.nio.charset.StandardCharsets.UTF_8), 0, out.toString().getBytes(java.nio.charset.StandardCharsets.UTF_8).length);
        System.out.flush();
    }
}
"""


def soft(x):
    return json.loads(json.dumps(x, ensure_ascii=False).replace("\u00a0", " ").replace("\u202f", " "))


@unittest.skipUnless(NODE, "node is not installed")
class AllSides(unittest.TestCase):
    maxDiff = 2000

    @classmethod
    def setUpClass(cls):
        # every region in its language, as it was without one, and in another language
        cls.shown = [(tag[:2], tag[3:]) for tag in i18n.REGIONS] + [(x, "") for x in i18n.LOCALES] + [("en", "DE"), ("de", "US"), ("es", "CH"), ("fr", "IN")]
        cls.currencies = ["EUR", *currency.CURRENCIES, "XXX"]
        given = {"shown": cls.shown, "values": VALUES, "currencies": cls.currencies, "times": TIMES, "kinds": KINDS}
        res = subprocess.run([NODE, "--input-type=module", "-e", SCRIPT], input=json.dumps(given), capture_output=True, text=True, cwd=ROOT, timeout=60)
        assert not res.returncode, res.stderr[-1500:]
        cls.interface = json.loads(res.stdout)

    def test_the_server(self):
        for (lang, region), there in zip(self.shown, self.interface):
            with self.subTest(lang=lang, region=region), mock.patch.multiple(i18n, _fixed=lang, _fixed_region=region):
                self.assertEqual([[i18n.number(v, d) for v in VALUES] for d in (0, 2, 4)], soft(there["numbers"]))
                self.assertEqual([i18n.percent(v, 1) for v in VALUES], soft(there["percents"]))
                # euro: the interface has always written the plus before an amount that rounds to nothing
                self.assertEqual([[i18n.money(v, c, 2, True) for v in VALUES] for c in self.currencies], soft(there["money"]))
                self.assertEqual([[i18n.day(x, f) for f in KINDS] for x in TIMES], soft(there["dates"]))

    @unittest.skipUnless(JAVAC and shutil.which("java"), "no Java compiler")
    def test_the_widgets(self):
        lines, want = [], []
        for there in self.interface:
            lines += ["region", *(f"set\t{k}\t{str(v).lower() if v is True else v}" for k, v in there["forms"].items())]
            for d, texts in zip((0, 2, 4), there["numbers"]):
                lines += [f"number\t{v}\t{d}" for v in VALUES]
                want += texts
            lines += [f"percent\t{v}" for v in VALUES]
            want += there["percents"]
            for form, texts in zip(there["patterns"], there["money"]):
                lines += [f"money\t{v}\t{form['digits']}\t{form['pattern']}" for v in VALUES if v != 0.004]
                want += [x for v, x in zip(VALUES, texts) if v != 0.004]
            for at, texts in zip(TIMES, there["dates"]):
                t = datetime.fromisoformat(at)
                lines.append(f"moment\t{t.year}\t{t.month}\t{t.day}\t{t.hour}\t{t.minute}")
                want.append(f"{texts[1]}|{texts[2]}")
        with tempfile.TemporaryDirectory() as out:
            source = os.path.join(out, "Runner.java")
            with open(source, "w", encoding="utf-8") as f:
                f.write(RUNNER)
            subprocess.run([JAVAC, "-encoding", "UTF-8", "-d", out, JAVA, source], check=True, capture_output=True, timeout=120)
            res = subprocess.run(["java", "-cp", out, "io.github.migl06.foliowarden.Runner"], input="\n".join(lines).encode(), capture_output=True, check=True, timeout=60)
        self.assertEqual(soft(res.stdout.decode().splitlines()), soft(want))

    def test_the_interface(self):
        for zone in ("Europe/Berlin", "America/New_York", "Africa/Tunis", "America/Santiago"):      # Santiago has no midnight on 6 September 2026
            with self.subTest(zone):
                res = subprocess.run([NODE, "--test", "tests/js/regions.test.mjs"], cwd=ROOT, env={**os.environ, "TZ": zone}, capture_output=True, text=True, timeout=120)
                self.assertEqual(res.returncode, 0, res.stdout[-3000:] + res.stderr[-1000:])


class Choice(unittest.TestCase):
    def setUp(self):
        database.init_db()
        self._forget()
        for p in (mock.patch.object(i18n, "_fixed", None), mock.patch.object(i18n, "_cached", (None, 0.0, ("en", ""))),
                  mock.patch.dict(os.environ, {"LC_ALL": "de_AT.UTF-8"})):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self._forget)

    def _forget(self):
        conn = database.get_connection()
        conn.execute("DELETE FROM settings WHERE key IN ('language', 'language_seen', 'format_region', 'format_region_seen')")
        conn.commit()
        conn.close()

    def test_who_used_the_app_before_sees_no_change(self):
        database.set_setting("language", "auto")      # a language, but from before there were regions
        i18n.migrate()
        i18n.save(seen="de", region_seen="AT")
        self.assertEqual((i18n.settings()["region"], i18n.euro(1234.5)), ("", "1.234,50 €"))
        self._forget()
        i18n.migrate(used_before=True)
        self.assertEqual((i18n.settings()["region"], i18n.euro(1234.5)), ("", "1.234,50 €"))

    def test_new_users_follow_the_device(self):
        i18n.migrate(used_before=False)
        self.assertEqual(i18n.euro(1234.5), "€ 1.234,50")      # nobody opened the app yet: the computer's
        i18n.save(seen="de", region_seen="CH")
        self.assertEqual(i18n.euro(1234.5), "EUR 1’234.50")
        i18n.save(region="US")
        self.assertEqual((i18n.day(date(2026, 11, 5)), i18n.t("common.clock", time={"date": "14:05", "f": "time"})), ("11/05/2026", "2:05 PM"))
        i18n.save(region_seen="SE")      # a country without forms: the language's
        i18n.save(region="auto")
        with mock.patch.dict(os.environ, {"LC_ALL": "C"}):
            i18n._cached = (None, 0.0, ("en", ""))
            self.assertEqual(i18n.euro(1234.5), "1.234,50 €")

    def test_nonsense_changes_nothing(self):
        i18n.save("de", region="AT")
        for wrong in ("XX", "at", "de-AT", 7, ["AT"]):
            with self.assertRaises(ValueError):
                i18n.save("en", region=wrong)
        i18n.save(region_seen={"a": 1})
        self.assertEqual(i18n.settings(), {"choice": "de", "seen": "", "region": "AT", "region_seen": ""})

    def test_it_stays_on_this_device_and_what_is_stored_stays(self):
        import advisor
        import main
        advisor.init_alerts_table()
        i18n.save("de", region="US", region_seen="US")
        self.assertFalse({"format_region", "format_region_seen"} & set(main.backup_export()["settings"]))
        self.assertEqual(i18n.term("country", "Deutschland"), "Deutschland")
        for text in ("Nie", "", "31.02.2026", "99:99"):      # not a date: as it is
            self.assertEqual(i18n.day(text, "time"), text)


if __name__ == "__main__":
    unittest.main()
