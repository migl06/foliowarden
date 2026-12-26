"""The AI dashboard reads values only with the user's consent, and the server is what enforces it."""
import json
import os
from unittest import mock

import ai_cli
import ai_provider
import ai_values
import ki_chat
import ki_dashboard as ki
import ki_sql
from i18n import t
from tests import test_ai_cli, test_ai_provider
from tests.support import TempDb
from tests.test_ai_provider import MODELS, SECRET, says, uses

NAMES = ("Mango Corp.", "Veilchen Inc.")
CLOSED = [{"name": n, "buy_date": "05.10.2026", "sell_date": "05.11.2026", "cost_basis": 1000.0, "proceeds": 1000.0 + p, "realized_profit": p,
           "realized_profit_percent": p / 10, "holding_days": 31, "broker": "Musterbroker"} for n, p in zip(NAMES, (-431.17, 87.65))]
SECRETS = (*NAMES, "431.17", "87.65", "Musterbroker")
EMPTY = {k: "" if v == ki._TEXT else [] for k, v in ki.SCHEMA["properties"].items()}
OFF = {**EMPTY, "needs_values": False}
TOOLS = {"daten", "ueberblick", "anweisungen", "abfrage"}


def card(**more):
    return {"title": "Verkäufe", "kind": "bar", "source": "closed", "label": "name", "fields": ["profit"], "aggregate": "none", "bucket": "none", "period": "all",
            "filters": [], "sort_by": "", "order": "desc", "limit": 0, "width": 2, **more}


ONLY_MANGO = [{"field": "name", "op": "contains", "value": "Mango"}]


def seen_card(**more):
    return {"id": "k1", "type": "ki", "span": 2, "height": 0, "ki": card(title="Schwach: Mango", filters=ONLY_MANGO, seen=True, **more)}


class Depot:
    def setUp(self):
        super().setUp()
        ki._cache.clear()
        self.addCleanup(ki._cache.clear)
        p = mock.patch.dict(ki.LOADERS, {"closed": lambda: {"closed_trades": CLOSED}})
        p.start()
        self.addCleanup(p.stop)

    def allow(self):
        got = self.client.post("/api/ai-models/values", json={"on": True, "recipient": ai_values.recipient()["id"]})
        self.assertEqual(got.status_code, 200, got.text)
        return got.json()["values"]


class Off(Depot, test_ai_provider.Provider):
    def test_no_tool_and_no_value_reaches_the_provider(self):
        self.on(says(json.dumps({**OFF, "add": [card()], "message": "Da."})))
        self.assertFalse(self.client.get("/api/ai-models").json()["values"]["on"], "off by default")
        with mock.patch.object(ki_chat, "Session", side_effect=AssertionError("no session")):
            got = self.client.post("/api/ki/ask", json={"text": "Verkäufe", "cards": []}).json()
        self.assertEqual((got["status"], got["needs_values"]), ("done", False))
        self.assertIn("Mango", json.dumps(got["data"]), "the app still calculates the card")
        body = self.seen[0][2]
        self.assertNotIn("tools", body)
        for secret in SECRETS:
            self.assertNotIn(secret, json.dumps(body, ensure_ascii=False))

    def test_claude_code_gets_no_tool_either(self):
        out = mock.Mock(returncode=0, communicate=lambda *a, **k: (json.dumps({"structured_output": OFF}), ""))
        with mock.patch.object(ki.subprocess, "Popen", return_value=out) as start:
            ki.ask("Verkäufe", [])
            cmd = start.call_args[0][0]
            self.assertEqual(cmd[cmd.index("--tools") + 1], "")
            self.assertFalse({"--mcp-config", "--allowedTools"} & set(cmd))
            self.assertNotIn("mcp__", " ".join(cmd))
            self.allow()
            ki.ask("Verkäufe", [], port=4711)
            cmd = start.call_args[0][0]
        server = json.loads(cmd[cmd.index("--mcp-config") + 1])["mcpServers"]["depot"]
        self.assertIn(":4711/", server["env"]["KICHAT_URL"])
        self.assertEqual(set(cmd[cmd.index("--allowedTools") + 1].split(",")), {f"mcp__depot__{n}" for n in TOOLS})
        self.assertEqual(cmd[cmd.index("--tools") + 1], "", "nothing of its own")

    def test_a_wish_that_needs_values_says_where_to_allow_it(self):
        self.on(says(json.dumps({**OFF, "needs_values": True})))
        got = ki.ask("Zeig, was schlecht läuft", [])
        self.assertEqual((got["status"], got["cannot"], got["needs_values"]), ("impossible", t("values.needed"), True))

    def test_what_a_reading_ai_wrote_is_hidden_again(self):
        """Titles, filters and groups of cards made with values tell something about the depot."""
        groups = [{"id": "gv12345678", "title": "Sorgenkind Mango"}, {"id": "g2", "title": "Eigene"}]
        self.on(says(json.dumps({**OFF, "replace": [{"id": "k1", "card": card(title=ki.HIDDEN, filters=[{**ONLY_MANGO[0], "value": ki.HIDDEN}], period="7d")}]})),
                says(json.dumps({**OFF, "replace": [{"id": "k1", "card": card(title=ki.HIDDEN, kind="table", filters=[{**ONLY_MANGO[0], "value": ki.HIDDEN}])}],
                                 "groups": [{"title": f"{ki.HIDDEN} 1", "cards": ["k1"]}]})))
        got = ki.ask("als Tabelle", [seen_card()], groups=groups)
        self.assertEqual(len(self.seen), 2, "the first try found nothing, the model was told")
        for _, _, body in self.seen:
            self.assertNotIn("Mango", json.dumps(body, ensure_ascii=False))
        [new] = got["cards"]
        self.assertEqual((new["ki"]["title"], new["ki"]["kind"], new["ki"]["filters"], new["ki"]["seen"], new["group"]),
                         ("Schwach: Mango", "table", ONLY_MANGO, True, "gv12345678"))

    def test_a_query_card_of_a_reading_ai_is_hidden_again(self):
        view = {"name": "", "sql": f"SELECT name FROM closed WHERE name = '{NAMES[0]}'", "columns": [{"label": NAMES[0], "type": "text"}]}
        seen = {"id": "q", "type": "ki", "span": 2, "height": 0,
                "ki": {"title": f"Schwach: {NAMES[0]}", "kind": "table", "source": "sql", "views": [view], "tables": ["closed"], "seen": True}}
        self.assertNotIn(NAMES[0], json.dumps(ki._for_model(seen), ensure_ascii=False))
        self.assertIn(NAMES[0], json.dumps(ki._for_model(seen, values=True), ensure_ascii=False))
        plain = {**view, "sql": "SELECT name FROM closed", "columns": [{"label": "Name", "type": "text"}]}
        answer = {"custom": [{"id": "q", "title": ki.HIDDEN, "kind": "table", "width": 2, "views": [plain]}]}
        new = ki._apply(answer, [seen], lambda name: [{"name": "x"}])[0][0]["ki"]
        self.assertEqual((new["seen"], new["title"]), (True, f"Schwach: {NAMES[0]}"))
        marked = ki._mark_seen({"custom": [{"title": "Alle", "views": [{**view, "name": "12 %"}]}]}, "alle")["custom"][0]
        self.assertEqual((marked["seen"], marked["views"][0]["name"]), (True, ""))

    def test_the_tools_do_not_open_without_consent(self):
        self.assertEqual(self.client.post("/api/ki/chat/tool", json={"token": "geraten", "tool": "daten"}).status_code, 400)
        self.on(says(json.dumps(OFF)))
        self.allow()
        call = {"tool": "daten", "args": {"depot": "echtgeld", "tabelle": "verkaeufe"}}
        consent = ai_values.allowed()
        with ki_chat.reading(lambda: ai_values.allowed() == consent) as token:
            self.assertEqual(self.client.post("/api/ki/chat/tool", json={**call, "token": token}).json()["treffer"], 2)
            self.client.post("/api/ai-models/values", json={"on": False})
            self.assertEqual(self.client.post("/api/ki/chat/tool", json={**call, "token": token}).status_code, 400, "switched off while it runs")
        self.assertEqual(ki_chat._sessions, {})


class On(Depot, test_ai_provider.Provider):
    def test_values_come_only_through_the_tools(self):
        self.on(uses("daten", '{"depot": "echtgeld", "tabelle": "verkaeufe", "sortiere": "gewinn", "absteigend": false, "limit": 1}'),
                uses("abfrage", '{"sql": "SELECT name, profit FROM closed WHERE profit > 0"}'),
                says(json.dumps({**EMPTY, "add": [card(title="Minus 431 €", filters=ONLY_MANGO)], "message": "Mango lief schlecht.",
                                 "groups": []})))
        self.allow()
        got = ki.ask("Zeig, was schlecht läuft", [])
        first, second, third = (json.dumps(b["messages"], ensure_ascii=False) for _, _, b in self.seen)
        self.assertEqual({f["function"]["name"] for f in self.seen[0][2]["tools"]}, TOOLS)
        for secret in SECRETS:
            self.assertNotIn(secret, first, "nothing up front")
        self.assertIn("431.17", second)
        self.assertNotIn("Veilchen", second, "only what was asked for")
        self.assertIn("87.65", third)
        [new] = got["cards"]
        self.assertEqual((new["ki"]["seen"], new["ki"]["title"]), (True, ki.CATALOG["closed"]["label"]), "no figure of the AI in a title")
        self.assertEqual(got["data"][new["id"]]["rows"][0]["profit"], -431.17)
        self.assertEqual(ki_chat._sessions, {})

    def test_a_change_during_the_wish_stops_it(self):
        def leave(body):
            ai_provider.save("https://anders.example/v1", MODELS, SECRET)
            return says(json.dumps({**EMPTY, "need": ["tax_years"]}))
        self.on(leave)
        self.allow()
        with self.assertRaises(ki.AskError) as e:
            ki.ask("Steuern", [])
        self.assertEqual((str(e.exception), len(self.seen)), (t("values.changed"), 1))

    def test_figures_the_user_named_may_stand_in_a_title(self):
        self.assertEqual(ki._title("Über 500 €", "alles über 500 euro"), "Über 500 €")
        self.assertEqual(ki._title("Über 512 €", "alles über 500 euro"), "")


class Consent(Depot, test_ai_cli.Programs):
    def values(self):
        return self.client.get("/api/ai-models").json()["values"]

    def provider(self, url="https://ki.example/v1", model="firma/karten", active=True):
        return self.client.post("/api/ai-models/provider", json={"active": active, "url": url, "models": {**MODELS, "dashboard": model}, "key": SECRET}).json()["values"]

    def test_every_other_recipient_ends_it(self):
        self.install("codex")
        self.install("gemini")
        self.assertEqual(self.values()["name"], "Anthropic (Claude Code)")
        steps = [lambda: self.provider(), lambda: self.provider(model="andere/karten"), lambda: self.provider(url="https://ki.example/v2"),
                 lambda: self.on("codex").json()["values"], lambda: self.on("gemini").json()["values"], lambda: self.provider(active=False)]
        names = []
        for step in steps:
            self.assertTrue(self.allow()["on"])
            now = step()
            self.assertFalse(now["on"])
            names.append(now["name"])
        self.assertEqual(names, ["ki.example (firma)", "ki.example (andere)", "ki.example (firma)", "OpenAI (Codex CLI)", "Google (Gemini CLI)", "Anthropic (Claude Code)"])

    def test_coming_back_does_not_bring_it_back(self):
        self.allow()
        self.provider()
        self.assertFalse(self.provider(active=False)["on"])

    def test_other_changes_keep_it(self):
        self.provider()
        self.allow()
        self.assertTrue(self.provider(model="firma/anderes")["on"])
        self.client.post("/api/ai-models", json={"task": "dashboard", "effort": "high"})
        self.assertTrue(self.values()["on"])
        self.assertFalse(self.client.delete("/api/ai-models/provider/key").json()["values"]["on"], "without its key Claude answers")

    def test_only_for_the_recipient_that_was_shown(self):
        shown = self.values()["recipient"]
        self.provider()
        self.assertEqual(self.client.post("/api/ai-models/values", json={"on": True, "recipient": shown}).status_code, 400)
        self.assertEqual(self.client.post("/api/ai-models/values", json={"on": True}).status_code, 400)
        self.assertFalse(self.values()["on"])

    def test_own_command(self):
        exe = self.install("meine-ki")
        self.write_command([exe])
        self.on("own")
        self.assertEqual(self.values()["problem"], t("cli.no_mcp"))
        with self.assertRaises(ValueError):
            ai_values.choose(True, self.values()["recipient"])
        self.write_command([exe, "--mcp", "{mcp_config}"])
        self.assertTrue(self.allow()["on"])
        self.write_command([exe, "--woanders", "--mcp", "{mcp_config}"])
        self.assertIsNone(ai_values.allowed(), "edited by hand")

    def test_program_gets_the_server_only_with_consent(self):
        self.install("gemini", out=json.dumps(OFF))
        self.on("gemini")
        ki.ask("Verkäufe", [])
        self.assertEqual(self.seen()["settings"]["mcpServers"], {})
        self.allow()
        self.want(out=json.dumps(EMPTY))
        ki.ask("Verkäufe", [])
        seen = self.seen()
        self.assertIn("KICHAT_TOKEN", seen["settings"]["mcpServers"]["depot"]["env"])
        for secret in SECRETS:
            self.assertNotIn(secret, seen["stdin"])


class Queries(Depot, TempDb):
    def run_sql(self, sql):
        return ki_sql.query(sql, ki_chat.QUERY_TABLES, ki._read)

    def test_reads_the_rows_of_the_cards(self):
        self.assertEqual(self.run_sql("SELECT name, profit FROM closed ORDER BY profit"), (["name", "profit"], [(NAMES[0], -431.17), (NAMES[1], 87.65)]))

    def test_only_reading_and_nothing_else_in_reach(self):
        here = os.path.join(self._dir, "depot.db")
        for sql in ("DELETE FROM trades", "DROP TABLE trades", f"ATTACH DATABASE '{here}' AS y", "PRAGMA database_list", "SELECT value FROM settings",
                    "SELECT 1; SELECT 2", "SELECT load_extension('x')", "UPDATE trades SET name = 'x'", "SELECT zeroblob(100000000)", "", "x" * 5000,
                    f"VACUUM INTO '{self._dir}/kopie'", "CREATE TABLE x (a)"):
            with self.subTest(sql[:60]), mock.patch.object(ki, "_read", lambda name: []), self.assertRaises(ki.AskError):
                self.run_sql(sql)
        self.assertFalse(os.path.exists(f"{self._dir}/kopie"))

    def test_an_endless_query_is_stopped(self):
        with mock.patch.object(ki_sql, "MAX_SECONDS", 0.05), self.assertRaises(ki.AskError):
            self.run_sql("WITH RECURSIVE n(i) AS (SELECT 1 UNION ALL SELECT i + 1 FROM n) SELECT count(*) FROM n")

    def test_an_error_names_the_columns(self):
        got = ki_chat.Session().sql("SELECT gewinn FROM closed")
        self.assertIn("profit", got["tabellen"]["closed"])


class Tables(Depot, TempDb):
    def test_both_read_every_source_the_app_has(self):
        """A new source of the card catalog has to be reachable for the questions as well."""
        own = {"positions", "months", "trades", "closed", "dividends", "watchlist"} | {s for s in ki.CATALOG if s.split("_")[0] in ("sim", "ki", "regel", "live")}
        self.assertEqual({source for source, _, _ in ki_chat.FROM_CATALOG.values()} | own, set(ki.CATALOG))
        self.assertEqual(set(ki_chat.QUERY_TABLES), set(ki.CATALOG))

    def test_catalog_tables_carry_german_columns(self):
        year = {"year": "2026", "gains": 100.0, "losses": -40.0, "net": 60.0, "allowance": 1000.0, "brokers": {}}
        lots = {"positions": [{"name": NAMES[0], "broker": "Musterbroker", "unknown": 1.5, "lots": [{"date": "05.10.2026", "shares": 2.0}]}]}
        with mock.patch.dict(ki.LOADERS, {"tax": lambda: {"years": [year]}, "lots": lambda: lots}):
            s = ki_chat.Session()
            got = s.query("echtgeld", "steuerjahre")
            self.assertEqual((got["zeilen"][0]["Saldo"], got["summen"]["Saldo"]["summe"]), (60.0, 60.0))
            self.assertNotIn("summe", got["summen"]["Freibetrag"])
            self.assertEqual(s.rows["z1"]["target"]["sub"], "tax")
            self.assertEqual([r.get("Kauf") for r in s.query("echtgeld", "kaufposten", von="2026-01-01")["zeilen"]], ["2026-10-05"])
            with self.assertRaises(ki.AskError):
                s.query("ki", "steuerjahre")

    def test_watchlist_with_note_and_market_hours_without_a_place(self):
        lists = {"lists": [{"name": "Ideen", "items": [{"symbol": "MNG", "price": 9.0, "to_target_percent": 11.1, "note": "Zahlen abwarten"}]}]}
        with mock.patch.dict(ki.LOADERS, {"watchlists": lambda: lists}):
            s = ki_chat.Session()
            row = s.query("ki", "watchlist")["zeilen"][0]
            self.assertEqual((row["name"], row["notiz"], row["bis_ziel_pct"]), ("MNG", "Zahlen abwarten", 11.1))
            s.query("ki", "boersenzeiten", limit=1)
            self.assertIsNone(s.rows["z2"]["target"])
            self.assertEqual(s.rows["z2"]["types"]["Status"], "text")
