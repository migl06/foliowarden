"""The user's own AI provider: where the key goes and where it never goes, and what happens with models that answer badly.
A small server on this computer plays the provider."""
import json
import logging
import os
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

from fastapi.testclient import TestClient

import advisor
import ai_provider
import database
import ki_chat
import ki_dashboard
import main
import sim_agent
from tests import assert_private
from .support import TempDb

SECRET = "sk-or-erfunden-0123456789"   # privacy-ok: invented
MODELS = {"dashboard": "firma/karten", "chat": "firma/fragen"}
FORM = {"type": "object", "additionalProperties": False, "required": ["wert"], "properties": {"wert": {"type": "integer"}}}
ANSWER = {"antwort": "Alles gut.", "belege": [], "zeig": "", "hin": False}


def says(content=None, **more):
    return 200, {"choices": [{"message": {"role": "assistant", "content": content, **more}}]}


def uses(name, args):
    return says(tool_calls=[{"id": "c1", "type": "function", "function": {"name": name, "arguments": args}}], function_call=None)


class Provider(TempDb):
    def setUp(self):
        super().setUp()
        advisor.init_alerts_table()
        self.seen, self.replies = [], []
        case = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                case.seen.append((self.path, dict(self.headers), body))
                reply = case.replies.pop(0) if len(case.replies) > 1 else case.replies[0]
                status, data = reply(body) if callable(reply) else reply
                raw = json.dumps(data).encode()
                self.send_response(status)
                if status == 302:
                    self.send_header("Location", "/woanders")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                try:
                    self.wfile.write(raw)
                except OSError:
                    pass       # given up meanwhile

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}/v1"
        self.client = TestClient(main.app, base_url="http://localhost")

    def on(self, *replies):
        self.replies[:] = replies
        ai_provider.save(self.url, MODELS, SECRET)

    def ask(self, **more):
        return ai_provider.complete("chat", "System", "Frage", FORM, **{"timeout": 10, **more})

    def fails(self, key, **more):
        with self.assertRaises(ai_provider.AskError) as e:
            self.ask(**more)
        self.assertEqual(str(e.exception), ai_provider.t(key))


class Key(Provider):
    def post(self, **body):
        return self.client.post("/api/ai-models/provider", json={"active": True, "url": self.url, "models": MODELS, **body})

    def test_claude_until_one_is_stored(self):
        view = self.client.get("/api/ai-models").json()["provider"]
        self.assertEqual(view, {"active": False, "url": ai_provider.DEFAULT_URL, "has_key": False, "models": {"dashboard": "", "chat": ""},
                                "efforts": {"dashboard": "", "chat": ""}, "effort_choices": list(ai_provider.EFFORTS)})
        self.assertFalse(os.path.exists(ai_provider._path()), "looking creates nothing")

    def test_is_never_handed_out_again(self):
        res = self.post(key=SECRET)
        self.assertTrue(res.json()["provider"]["has_key"])
        for text in (res.text, self.client.get("/api/ai-models").text, self.client.get("/api/settings").text, self.client.get("/api/backup/export").text):
            self.assertNotIn(SECRET, text)
        assert_private(self, ai_provider._path())
        with open(database.DB_PATH, "rb") as f:
            self.assertNotIn(SECRET.encode(), f.read())

    def test_stays_with_its_server(self):
        self.post(key=SECRET)
        self.post(url=self.url + "/anders")
        self.assertEqual(ai_provider._load()["key"], SECRET)
        res = self.post(url="https://example.com/v1")
        self.assertEqual((res.status_code, res.json()["detail"]), (400, ai_provider.t("provider.no_key")))
        self.assertEqual(ai_provider._load()["url"], self.url + "/anders", "nothing is stored then")
        self.post(url="http://localhost:1/v1")
        self.assertEqual(ai_provider._load()["key"], "", "another port is another server")

    def test_addresses(self):
        for bad in ("", "openrouter.ai", "ftp://example.com", "http://example.com/v1", "http://192.168.1.5/v1", "http://localhost.example.com/v1",
                    "https://name:pass@example.com/v1", "https://example.com/v1?x=1", "https://example.com:x/v1", "https://exa mple.com"):
            with self.subTest(bad):
                self.assertEqual(self.post(url=bad, key=SECRET).status_code, 400)
        self.assertEqual(ai_provider._address(" https://example.com/v1/chat/completions/ "), "https://example.com/v1")
        self.assertEqual(ai_provider._address("http://[::1]:11434/v1"), "http://[::1]:11434/v1")

    def test_unusable_key_or_model(self):
        self.assertEqual(self.post(key="a\nX-Header: b").status_code, 400)
        self.assertEqual(self.post(key=SECRET, models={"chat": "a b", "dashboard": "x"}).status_code, 400)
        self.assertEqual(self.post(key=SECRET, models={"chat": "x"}).status_code, 400)
        self.assertFalse(ai_provider.active())

    def test_delete_and_switch_back(self):
        self.post(key=SECRET)
        self.client.post("/api/ai-models/provider", json={"active": False})
        self.assertEqual((ai_provider.active(), ai_provider._load()["key"]), (False, SECRET))
        ai_provider.save("https://example.com/v1", MODELS, SECRET)
        view = self.client.delete("/api/ai-models/provider/key").json()["provider"]
        self.assertEqual((view["active"], view["has_key"]), (False, False))
        with open(ai_provider._path(), encoding="utf-8") as f:
            self.assertNotIn(SECRET, f.read())

    def test_other_websites_cannot_change_it(self):
        res = self.client.post("/api/ai-models/provider", json={"active": False}, headers={"Origin": "https://example.com"})
        self.assertEqual(res.status_code, 403)

    def test_a_broken_file_means_claude(self):
        for text in ("{kaputt", "[]", '{"active": "ja", "models": 3}'):
            with open(ai_provider._path(), "w", encoding="utf-8") as f:
                f.write(text)
            self.assertFalse(ai_provider.view()["active"])


class Requests(Provider):
    def test_key_and_model_go_to_the_provider(self):
        self.on(says('```json\n{"wert": 7}\n```'))
        self.assertEqual(self.ask(), {"wert": 7})
        path, headers, body = self.seen[0]
        self.assertEqual((path, headers["Authorization"], body["model"]), ("/v1/chat/completions", f"Bearer {SECRET}", "firma/fragen"))
        self.assertEqual(body["response_format"]["json_schema"]["schema"], FORM)

    def test_no_redirect_is_followed(self):
        self.on((302, {}))
        with self.assertRaises(ai_provider.AskError):
            self.ask()
        self.assertEqual(len(self.seen), 1)

    def test_one_second_chance_for_a_wrong_form(self):
        self.on(says("Sieben!"), says('{"wert": 7}'))
        self.assertEqual(self.ask(), {"wert": 7})
        self.on(says('{"wert": "sieben"}'))
        self.seen.clear()
        self.fails("provider.bad_answer")
        self.assertEqual(len(self.seen), 2)

    def test_errors_in_plain_words(self):
        for status, key in ((401, "key_refused"), (403, "key_refused"), (402, "no_credit"), (429, "limit")):
            self.on((status, {"error": {"message": "x"}}))
            self.fails(f"provider.{key}")
        for odd in ((200, {}), (200, []), (200, {"choices": []}), (200, {"choices": [{"message": None}]})):
            self.on(odd)
            self.fails("provider.not_openai")
        ai_provider.save("http://127.0.0.1:1/v1", MODELS)
        self.fails("provider.offline")

    def test_effort_only_if_chosen(self):
        self.on(says('{"wert": 7}'))
        self.ask()
        self.assertNotIn("reasoning_effort", self.seen[0][2])
        res = self.client.post("/api/ai-models/provider", json={"active": True, "url": self.url, "models": MODELS, "efforts": {"chat": "high"}})
        self.assertEqual(res.json()["provider"]["efforts"], {"dashboard": "", "chat": "high"})
        self.ask()
        self.assertEqual(self.seen[1][2]["reasoning_effort"], "high")
        with self.assertRaises(ValueError):
            ai_provider.save(self.url, MODELS, SECRET, {"chat": "sehr"})
        self.assertEqual(ai_provider.view()["efforts"]["chat"], "high")

    def test_a_refused_effort_is_named(self):
        def message(status, text, effort="xhigh", model="firma/fragen"):
            self.on((status, {"error": {"message": text}}))
            ai_provider.save(self.url, {**MODELS, "chat": model}, SECRET, {"chat": effort})
            with self.assertRaises(ai_provider.AskError) as e:
                self.ask()
            return str(e.exception)
        said = "Unsupported value: reasoning_effort"
        for status in (200, 400, 422):
            self.assertEqual(message(status, said), ai_provider.t("provider.effort_refused", effort="xhigh", detail=said))
        self.assertEqual(message(400, "Bad request"), ai_provider.t("provider.effort_maybe", effort="xhigh", detail="Bad request"))
        self.assertEqual(message(400, said, effort=""), ai_provider.t("provider.refused", detail=f"400 {said}"))
        unknown = "No model firma/x-thinking"
        self.assertEqual(message(404, unknown, model="firma/x-thinking"), ai_provider.t("provider.not_found", detail=unknown))
        self.assertEqual(message(401, said), ai_provider.t("provider.key_refused"))

    def test_key_in_an_error_is_removed(self):
        logging.disable(logging.NOTSET)
        for status in (200, 400, 404, 500):
            self.on((status, {"error": {"message": f"Bad key {SECRET} or sk-or-erf***6789 for this"}}))
            with self.assertRaises(ai_provider.AskError) as e, self.assertLogs("ai_provider") as logs:
                ai_provider.log.warning("one line at least")
                self.ask()
            for text in (str(e.exception), *logs.output):
                self.assertNotIn("sk-or", text)
            self.assertIn("for this", str(e.exception))

    def test_time_limit_and_cancel(self):
        def slow(body):
            time.sleep(1)
            return says('{"wert": 7}')
        self.on(slow)
        self.fails("ai.answer_timeout", timeout=0.1)
        cancel = ai_provider.Cancel()
        threading.Timer(0.1, cancel.kill).start()
        start = time.monotonic()
        self.fails("kid.cancelled", cancel=cancel)
        self.assertLess(time.monotonic() - start, 0.8)

    def test_tools_end(self):
        self.on(uses("x", "{}"))
        self.fails("provider.bad_answer", tools=[{"name": "x", "description": "", "parameters": {}}], call=lambda n, a: {})
        self.assertEqual(len(self.seen), ai_provider.MAX_ROUNDS)


class Tasks(Provider):
    def test_question_with_tools(self):
        def result(body):
            row = json.loads(body["messages"][-1]["content"])["zeilen"][0]
            return says(json.dumps({**ANSWER, "belege": [row["id"], "z99"]}))
        self.on(uses("daten", '{"depot": "echtgeld", "tabelle": "umsaetze"}'), result)
        trades = [{"date": "05.11.2026", "name": "Aktie A", "type": "BUY", "shares": 1, "price": 10.0, "total_amount": 10.0}]
        with mock.patch.dict(ki_dashboard.LOADERS, {"trades": lambda: trades}), mock.patch.object(ki_chat.subprocess, "run", side_effect=AssertionError("Claude")):
            got = ki_chat.ask("Was habe ich gekauft?")
        self.assertEqual((got["answer"], [e["row"]["name"] for e in got["evidence"]]), ("Alles gut.", ["Aktie A"]))
        self.assertEqual({f["function"]["name"] for f in self.seen[0][2]["tools"]}, {"daten", "ueberblick", "anweisungen", "abfrage"})
        self.assertNotIn("function_call", self.seen[1][2]["messages"][-2], "empty fields are not sent back")

    def test_wrong_tool_calls_are_told_to_the_model(self):
        self.on(uses("loeschen", "{}"), uses("daten", "kaputt"), uses("daten", '{"quatsch": 1}'), says(json.dumps(ANSWER)))
        self.assertEqual(ki_chat.ask("Hallo")["answer"], "Alles gut.")
        for _, _, body in self.seen[1:]:
            self.assertIn("fehler", json.loads(body["messages"][-1]["content"]))

    def test_dashboard(self):
        empty = {k: "" if v == ki_dashboard._TEXT else [] for k, v in ki_dashboard.SCHEMA["properties"].items()} | {"needs_values": False}
        self.on(says(json.dumps({**empty, "cannot": "Das geht nicht."})))
        with mock.patch.object(ki_dashboard.subprocess, "Popen", side_effect=AssertionError("Claude")):
            self.assertEqual(ki_dashboard.ask("Wetter", [])["cannot"], "Das geht nicht.")
        self.assertEqual(self.seen[0][2]["model"], "firma/karten")

    def test_the_test_button(self):
        empty = {k: "" if v == ki_dashboard._TEXT else [] for k, v in ki_dashboard.SCHEMA["properties"].items()} | {"needs_values": False}

        def good(body):
            if body["model"] == "firma/karten":
                return says(json.dumps(empty))
            if body["messages"][-1]["role"] == "tool":
                return says(json.dumps({**ANSWER, "antwort": str(json.loads(body["messages"][-1]["content"])["wert"])}))
            return uses("testwert", "{}")
        self.assertEqual(self.client.post("/api/ai-models/provider/test").status_code, 400)
        self.on(good)
        with mock.patch.dict(ki_dashboard.LOADERS, clear=True):      # would fail if it touched the depot
            self.assertEqual(self.client.post("/api/ai-models/provider/test").json(), {"dashboard": None, "chat": None})
        self.on(lambda body: good(body) if body["model"] == "firma/karten" else says(json.dumps(ANSWER)))
        self.assertEqual(self.client.post("/api/ai-models/provider/test").json(), {"dashboard": None, "chat": ai_provider.t("provider.no_tools")})

    def test_the_simulation_knows_nothing_of_it(self):
        with open(sim_agent.__file__, encoding="utf-8") as f:
            self.assertNotIn("ai_provider", f.read())


if __name__ == "__main__":
    unittest.main()
