"""What the imitated banks share: a server on 127.0.0.1 that notes every request and can answer one of them wrongly."""
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlsplit


class FakeBank:
    root = ""                    # start of every path
    tls = None                   # an ssl.SSLContext, if the bank is spoken to encrypted

    def __init__(self):
        self.requests = []           # (method, path, body or query, headers)
        self.next_answers = []       # [(method, start of the path, answer)]: a dict/str/bytes with its status, "cut" or "cut after"
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def serve(self):
                url = urlsplit(self.path)
                query = {k: v[0] for k, v in parse_qs(url.query).items()}
                raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
                path = unquote(url.path).removeprefix(outer.root)
                outer.requests.append((self.command, path, json.loads(raw) if raw else query, dict(self.headers)))
                special = next((a for a in outer.next_answers if a[0] == self.command and path.startswith(a[1])), None)
                if special:
                    outer.next_answers.remove(special)
                    if special[2] == "cut":
                        self.close_connection = True
                        return self.connection.close()
                if special and special[2] != "cut after":
                    status, data, *headers = special[2]
                    return self.reply(status, data, dict(*headers))
                if not outer.allowed(self.headers):
                    return self.reply(401, "")
                status, data = outer.answer(self.command, path, query, json.loads(raw) if raw else {})
                if special:
                    self.close_connection = True
                    return self.connection.close()
                self.reply(status, data)

            def reply(self, status, data, headers=None):
                blob = data.encode() if isinstance(data, str) else json.dumps(data).encode()
                self.send_response(status)
                for name, value in (headers or {}).items():
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(blob)))
                self.end_headers()
                self.wfile.write(blob)

            do_GET = do_POST = do_PATCH = do_DELETE = serve

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        if self.tls:
            noisy = self.server.handle_error         # a client that does not like the certificate just leaves
            self.server.handle_error = lambda *args: None if isinstance(sys.exception(), OSError) else noisy(*args)
            self.server.socket = self.tls.wrap_socket(self.server.socket, server_side=True)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def allowed(self, headers):
        raise NotImplementedError

    def answer(self, method, path, query, body):
        """(status, data)"""
        raise NotImplementedError
