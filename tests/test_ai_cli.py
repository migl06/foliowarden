"""Other command line programs for questions and the AI dashboard, against imitated programs. The real ones are never started."""
import json
import os
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest import mock

from fastapi.testclient import TestClient

import ai_cli
import ai_provider
import ki_chat
import ki_dashboard
import main
import paths
from tests import ON_WINDOWS
from .support import TempDb

SCHEMA = {"type": "object", "additionalProperties": False, "required": ["wert"], "properties": {"wert": {"type": "string"}}}

# Notes how it was started, then does what the test wants. With "tool" it asks the MCP server like the real programs.
# Started through sh, as a #! line cannot name a Python in a folder with a space.
FAKE = r'''#!/bin/sh
"exec" %r "$0" "$@"
import json, os, subprocess, sys, time, tomllib
base = %r
want = json.load(open(base + "/want.json"))
seen = {"argv": sys.argv, "env": dict(os.environ), "cwd": os.getcwd(), "files": os.listdir("."), "stdin": sys.stdin.read()}
server, env = None, os.environ
if os.path.exists(".gemini/settings.json"):
    seen["settings"] = json.load(open(".gemini/settings.json"))
    server = seen["settings"]["mcpServers"].get("depot")
for i, a in enumerate(sys.argv):
    if a == "--mcp":
        seen["mode"] = os.stat(sys.argv[i + 1]).st_mode & 0o777
        server = json.load(open(sys.argv[i + 1]))["mcpServers"].get("depot")
    if a == "--policy":
        seen["policy"] = tomllib.load(open(sys.argv[i + 1], "rb"))["rule"]
    if a == "--output-schema":
        seen["schema"] = json.load(open(sys.argv[i + 1]))
config = tomllib.loads("\n".join(b for a, b in zip(sys.argv, sys.argv[1:]) if a == "-c"))
seen["config"] = config
if "mcp_servers" in config:
    server = config["mcp_servers"]["depot"]
    server["env"] = {k: os.environ[k] for k in server["env_vars"]}
json.dump(seen, open(base + "/seen.json", "w"))
if want.get("child"):
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    open(base + "/child", "w").write(str(child.pid))
    time.sleep(60)
out = want.get("out", "")
if want.get("tool"):
    p = subprocess.Popen([server["command"], *server["args"]], env={**os.environ, **server["env"]}, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
    def say(**m):
        p.stdin.write(json.dumps({"jsonrpc": "2.0", **m}) + "\n"); p.stdin.flush()
    def hear(n):
        while True:
            m = json.loads(p.stdout.readline())
            if m.get("id") == n: return m
    say(id=1, method="initialize", params={"protocolVersion": "2024-11-05", "capabilities": {}, "clientInfo": {"name": "fake", "version": "1"}})
    hear(1)
    say(method="notifications/initialized")
    say(id=2, method="tools/call", params={"name": "ueberblick", "arguments": {"depot": "echtgeld"}})
    got = json.loads(hear(2)["result"]["content"][0]["text"])
    p.stdin.close(); p.wait()
    out = json.dumps({"antwort": "Wert " + str(got["wert"]), "belege": [], "zeig": "", "hin": False})
sys.stderr.write(want.get("err", ""))
print(out)
sys.exit(want.get("code", 0))
'''


class Programs(TempDb):
    def setUp(self):
        super().setUp()
        self.bin = os.path.join(self._dir, "bin")
        os.mkdir(self.bin)
        # only the imitated programs can be found, never a real one that is installed here
        p = mock.patch.dict(os.environ, {"PATH": self.bin, "HOME": self._dir, "DEPOTLIVE_ERFUNDEN": "x"})
        p.start()
        self.addCleanup(p.stop)
        self.client = TestClient(main.app, base_url="http://localhost")

    def install(self, name, **want):
        if ON_WINDOWS:
            self.skipTest("the imitated program is a #! script, which needs Linux")
        path = os.path.join(self.bin, name)
        with open(path, "w", encoding="utf-8") as f:
            f.write(FAKE % (sys.executable, self._dir))
        os.chmod(path, 0o700)
        self.want(**want)
        return path

    def want(self, **want):
        with open(os.path.join(self._dir, "want.json"), "w", encoding="utf-8") as f:
            json.dump(want, f)

    def seen(self):
        with open(os.path.join(self._dir, "seen.json"), encoding="utf-8") as f:
            return json.load(f)

    def write_command(self, command, mode=0o600):
        path = paths.ai_command_path(os.path.join(self._dir, "depot.db"))
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"command": command}, f)
        os.chmod(path, mode)
        return path

    def on(self, program, **more):
        return self.client.post("/api/ai-models/program", json={"program": program, **more})

    def complete(self, **more):
        return ai_cli.complete("chat", "SYSTEM", "Frage äöü €", SCHEMA, 20, **more)

    server = {"command": "/bin/erfunden", "args": ["a b.py"], "env": {"KICHAT_URL": "http://127.0.0.1:1/x", "KICHAT_TOKEN": "geheimnis"}}


class Templates(Programs):
    def test_codex(self):
        self.install("codex", out='{"wert": "7"}')
        self.assertEqual(self.on("codex", models={"chat": "gpt-erfunden"}, efforts={"chat": "high"}).status_code, 200)
        self.assertEqual(self.complete(server=self.server), {"wert": "7"})
        seen = self.seen()
        argv = seen["argv"][1:]
        self.assertEqual((argv[0], argv[-1]), ("exec", "-"))
        for pair in (("--disable", "shell_tool"), ("--disable", "unified_exec"), ("--disable", "view_image"),
                     ("--web-search", "disabled"), ("--model", "gpt-erfunden"), ("--effort", "high")):
            self.assertIn(pair, list(zip(argv, argv[1:])))
        for flag in ("--ignore-user-config", "--ephemeral", "--skip-git-repo-check"):
            self.assertIn(flag, argv)
        self.assertEqual((seen["config"]["approval_policy"], seen["config"]["features"]["apps"]), ("never", False))
        self.assertFalse({"--sandbox", "-s", "--full-auto"} & set(argv), "that would replace the profile and allow reading the whole disk")
        self.assertNotIn("sandbox_mode", seen["config"])
        profile = seen["config"]["permissions"][seen["config"]["default_permissions"]]
        self.assertEqual(profile, {"filesystem": {":minimal": "read"}}, "nothing else may be read, nothing written, no network")
        self.assertFalse(seen["config"]["skills"]["include_instructions"])
        self.assertEqual(seen["config"]["mcp_servers"]["depot"]["args"], ["a b.py"])
        self.assertEqual(seen["schema"], SCHEMA)
        self.assertNotIn("geheimnis", " ".join(argv), "other users can read a command line")
        self.assertEqual(seen["env"]["KICHAT_TOKEN"], "geheimnis")
        for part in ("SYSTEM", "Frage äöü €", '"wert"'):
            self.assertIn(part, seen["stdin"])

    def test_gemini(self):
        self.install("gemini", out='Hier:\n```json\n{"wert": "7"}\n```')
        self.assertEqual(self.on("gemini", efforts={"chat": "high"}).status_code, 200)
        self.assertEqual(self.complete(server=self.server), {"wert": "7"})
        seen = self.seen()
        self.assertNotIn("--model", seen["argv"])
        self.assertNotIn("high", seen["argv"], "it has no such option")
        settings = seen["settings"]
        self.assertEqual(settings["tools"]["core"], [])
        self.assertLessEqual({"run_shell_command", "read_file", "write_file", "web_fetch"}, set(settings["tools"]["exclude"]))
        self.assertEqual(settings["mcpServers"]["depot"]["command"], "/bin/erfunden")
        self.assertEqual((settings["tools"]["discoveryCommand"], settings["mcp"]["serverCommand"], settings["skills"]["enabled"]), ("", "", False),
                         "the user's own settings may name programs that bring more tools")
        self.assertNotIn("GEMINI_CLI_SYSTEM_SETTINGS_PATH", seen["env"], "Gemini skips such a file if it does not belong to root")
        self.assertEqual(seen["env"]["GEMINI_CLI_TRUST_WORKSPACE"], "true", "without it the settings of the folder do not count")
        deny = {"toolName": "*", "decision": "deny", "priority": 998}
        self.assertEqual(seen["policy"], [{"mcpName": "depot", "toolName": "*", "decision": "allow", "priority": 999}, deny])
        self.complete()
        self.assertEqual(self.seen()["policy"], [deny])
        self.assertEqual((self.seen()["settings"]["mcpServers"], self.seen()["settings"]["mcp"]), ({}, {"allowed": ["none"], "serverCommand": ""}))

    def test_gemini_puts_no_file_into_the_request(self):
        # what Gemini CLI 0.74.1 takes for a file (atCommandProcessor.ts)
        at_path = re.compile(r'''(?<!\\)@(?:(?:"[^"\n\r]*")|(?:\\.|[^ \t\n\r,;!?()\[\]{}."\'`]|\.(?!$|[ \t\n\r]))+)''')
        wish = 'a@b.example @/etc/passwd @"/etc/pass wd" @@x \\@y @\\ z @~/x @'
        self.assertTrue(at_path.search(wish))
        for name in ("gemini", "codex"):
            self.install(name, out='{"wert": "7"}')
            self.on(name)
            ai_cli.complete("chat", "SYSTEM @/etc/passwd", wish, SCHEMA, 20)
            stdin = self.seen()["stdin"]
            if name == "gemini":
                self.assertIsNone(at_path.search(stdin))
                self.assertIn("a@ b.example @ /etc/passwd", stdin)
            else:
                self.assertIn(wish, stdin)

    def test_empty_folder_that_is_gone_afterwards(self):
        for name in ("codex", "gemini"):
            self.install(name, out='{"wert": "7"}')
            self.on(name)
            self.complete()
            seen = self.seen()
            self.assertEqual(seen["files"], [".gemini"] if name == "gemini" else [], "only the settings of this call")
            self.assertFalse(os.path.exists(os.path.dirname(seen["cwd"])))
            self.assertNotIn("DEPOTLIVE_ERFUNDEN", seen["env"])

    def test_what_goes_wrong_is_said(self):
        self.assertEqual(self.on("codex").json()["detail"], ai_provider.t("cli.missing", program="Codex CLI"))
        self.install("codex", code=1, err="viel\nnicht angemeldet geheimnis\n")
        self.on("codex")
        with self.assertRaises(ai_cli.AskError) as e:
            self.complete(server=self.server)
        self.assertEqual(str(e.exception), ai_provider.t("cli.failed", program="Codex CLI", detail="nicht angemeldet …"))
        for out in ("kein JSON", '{"falsch": 1}', ""):
            self.want(out=out)
            with self.assertRaises(ai_cli.AskError) as e:
                self.complete()
            self.assertEqual(str(e.exception), ai_provider.t("cli.bad_answer", program="Codex CLI"))
        os.remove(os.path.join(self.bin, "codex"))
        with self.assertRaises(ai_cli.AskError):
            self.complete()

    def wait_for_child(self):
        path = os.path.join(self._dir, "child")
        for _ in range(200):
            if os.path.exists(path) and os.path.getsize(path):
                with open(path, encoding="utf-8") as f:
                    return int(f.read())
            time.sleep(0.05)
        self.fail("not started")

    def assert_gone(self, pid):
        for _ in range(100):
            try:
                with open(f"/proc/{pid}/stat", encoding="utf-8") as f:
                    if f.read().rsplit(")", 1)[1].split()[0] == "Z":
                        return
            except (FileNotFoundError, ProcessLookupError):
                return
            time.sleep(0.05)
        self.fail("still running")

    def test_cancel_and_timeout_end_the_children_too(self):
        self.install("codex", child=True)
        self.on("codex")
        run, box = ai_cli.Run(), []

        def ask():
            try:
                self.complete(run=run)
            except ai_cli.AskError as e:
                box.append(str(e))

        thread = threading.Thread(target=ask)
        thread.start()
        pid = self.wait_for_child()
        run.kill()
        thread.join(10)
        self.assertEqual(box, [ai_provider.t("kid.cancelled")])
        self.assert_gone(pid)
        with self.assertRaises(ai_cli.AskError):
            self.complete(run=run)

        os.remove(os.path.join(self._dir, "child"))
        with self.assertRaises(ai_cli.AskError) as e:
            ai_cli.complete("chat", "", "", SCHEMA, 4)
        self.assertEqual(str(e.exception), ai_provider.t("ai.answer_timeout"))
        self.assert_gone(self.wait_for_child())


class OwnCommand(Programs):
    def test_placeholders_without_a_shell(self):
        exe = self.install("meine-ki", out='{"wert": "7"}')
        self.write_command([exe, "-m", "{model}", "--e={effort}", "--mcp", "{mcp_config}", "$(touch x); `id` > y"])
        self.assertEqual(self.on("own").status_code, 400, "it names a model, so one is needed")
        self.assertEqual(self.on("own", models={"chat": "a", "dashboard": "b"}, efforts={"chat": "max", "dashboard": "low"}).status_code, 200)
        self.assertEqual(self.complete(server=self.server), {"wert": "7"})
        seen = self.seen()
        self.assertEqual(seen["argv"][1:5], ["-m", "a", "--e=max", "--mcp"])
        self.assertEqual(seen["argv"][6], "$(touch x); `id` > y")
        self.assertEqual(seen["mode"], 0o600)

    def test_only_a_private_file_counts(self):
        exe = self.install("meine-ki")
        self.assertEqual(self.on("own").status_code, 400)
        path = self.write_command([exe], mode=0o644)
        self.assertEqual(self.on("own").json()["detail"], ai_provider.t("cli.file_open", file=path))
        os.chmod(path, 0o600)
        self.assertEqual(self.on("own").status_code, 200)
        os.chmod(path, 0o622)
        with self.assertRaises(ai_cli.AskError):
            self.complete()
        for bad in ([], "sh -c x", [""], [1], None):
            self.write_command(bad)
            self.assertEqual(self.on("own").json()["detail"], ai_provider.t("cli.file_bad", file=path))

    def test_the_web_api_cannot_set_it(self):
        exe = self.install("meine-ki")
        path = self.write_command([exe, "eins"])
        with open(path, "rb") as f:
            before = f.read()
        res = self.on("own", command=["/bin/sh", "-c", "x"], file="/tmp/x", path="/bin/sh")
        self.assertEqual(res.status_code, 200)
        with open(path, "rb") as f:
            self.assertEqual(f.read(), before)
        self.assertEqual(ai_cli.own_command(), [exe, "eins"])
        self.assertNotIn("eins", res.text, "nor does it show what is in it")
        self.assertEqual(set(main.Program.model_fields), {"program", "models", "efforts"})
        for bad in ("/bin/sh", "sh", "../x", "claude", ""):
            self.assertEqual(self.on(bad).status_code, 400)
        with open(ai_cli.__file__, encoding="utf-8") as f:
            code = f.read()
        self.assertNotIn("shell=True", code)
        self.assertEqual(code.count("_path()"), 1 + code.count("file=_path()") + code.count("open(_path(),") + code.count('"file": _path()'))

    def test_without_the_tools_no_questions(self):
        exe = self.install("meine-ki", out='{"wert": "7"}')
        self.write_command([exe])
        self.on("own")
        self.assertEqual(self.complete(), {"wert": "7"})
        with self.assertRaises(ai_cli.AskError) as e:
            self.complete(server=self.server)
        self.assertEqual(str(e.exception), ai_provider.t("cli.no_mcp"))


class Settings(Programs):
    def test_off_by_default_and_the_same_warning_everywhere(self):
        self.assertIsNone(ai_cli.view()["active"])
        root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        for name in ("SECURITY.md", "docs/usage.md", *(f"frontend/src/locales/{lang}.json" for lang in ("de", "en", "es", "fr"))):
            with open(os.path.join(root, name), encoding="utf-8") as f:
                text = f.read()
            for version in ("0.180.0", "0.74.1"):
                self.assertIn(version, text, name)

    def test_values_are_checked(self):
        self.install("codex")
        for more in ({"models": {"chat": "--dangerously-bypass-approvals-and-sandbox"}}, {"models": {"chat": "a b"}}, {"efforts": {"chat": "max"}},
                     {"efforts": {"chat": "--x"}}):
            self.assertEqual(self.on("codex", **more).status_code, 400, more)
        self.assertIsNone(ai_cli.active())
        ai_cli.database.set_setting(ai_cli.SETTING, json.dumps({"active": "codex", "models": {"codex": {"chat": "--x"}}, "efforts": 3}))
        self.assertEqual(ai_cli._load()["models"]["codex"]["chat"], "")

    def test_only_one_way_answers(self):
        self.install("codex")
        ai_provider.save("https://ki.example/v1", {"chat": "a", "dashboard": "b"}, "sk-erfunden")
        view = self.on("codex", models={"chat": "m"}).json()
        self.assertEqual((view["programs"]["active"], view["provider"]["active"]), ("codex", False))
        url = "/api/ai-models/provider"
        view = self.client.post(url, json={"active": True, "url": "https://ki.example/v1", "models": {"chat": "a", "dashboard": "b"}}).json()
        self.assertEqual((view["programs"]["active"], view["provider"]["active"]), (None, True))
        self.on("codex", models={"chat": "m"})
        view = self.client.post(url, json={"active": False}).json()
        self.assertEqual((view["programs"]["active"], view["provider"]["active"]), (None, False))
        self.assertEqual(view["programs"]["choices"][0]["models"]["chat"], "m", "kept for the next time")
        self.assertEqual(self.client.post("/api/ai-models/program/test").status_code, 400)


class WholeTasks(Programs):
    def test_dashboard_asks_the_program(self):
        self.install("gemini", out="kaputt")
        self.on("gemini")
        with self.assertRaises(ai_cli.AskError):
            ki_dashboard._run_model("Wunsch")
        seen = self.seen()
        self.assertIn("Wunsch", seen["stdin"])
        self.assertEqual(seen["settings"]["mcpServers"], {}, "it gets no tools and no values")

    def test_question_reads_through_the_mcp_server(self):
        class Forward(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                data = json.dumps(ki_chat.tool(body["token"], body["tool"], body["args"])).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *_):
                pass

        web = HTTPServer(("127.0.0.1", 0), Forward)
        threading.Thread(target=web.serve_forever, daemon=True).start()
        self.addCleanup(web.server_close)
        self.addCleanup(web.shutdown)
        exe = self.install("meine-ki")
        self.write_command([exe, "--mcp", "{mcp_config}"])
        for name in ("codex", "gemini", "own"):
            if name != "own":
                self.install(name)
            self.want(tool=True)
            self.assertEqual(self.on(name).status_code, 200)
            with self.subTest(name):
                ki_chat.test_program(web.server_port)
                with mock.patch.object(ki_chat, "Session", lambda: mock.Mock(rows={}, overview=lambda **_: {"wert": 4321})):
                    self.assertEqual(ki_chat.ask("Wie viel?", port=web.server_port)["answer"], "Wert 4321")
        self.want(out='{"antwort": "geraten", "belege": [], "zeig": "", "hin": false}')
        with self.assertRaises(ai_cli.AskError) as e:
            ki_chat.test_program(web.server_port)
        self.assertEqual(str(e.exception), ai_provider.t("cli.no_tools"))
        self.assertEqual(ki_chat._sessions, {})

    def test_the_simulation_does_not_know_it(self):
        folder = os.path.dirname(ai_cli.__file__)
        for name in ("sim_agent.py", "simulation.py", "mcp_server.py"):
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                self.assertNotIn("ai_cli", f.read(), name)
