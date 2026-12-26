"""Which servers the browser of a plugin may talk to, and the proxy that enforces it (the phone's side: PageHosts.java, BrokerActivity.java).

All traffic of that browser runs through Proxy, also what Playwright does not show: redirects, workers, WebSockets, preconnects.
It passes encrypted connections on untouched and opens none to a host the manifest does not name."""
import asyncio
import os
import re
from urllib.parse import urlsplit

import plugins

# Names are looked up by the proxy only (a name can carry data too), and WebRTC gets no way around it
BROWSER_ARGS = ["--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1", "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
                "--webrtc-ip-handling-policy=disable_non_proxied_udp"]
HEAD_BYTES = 65536
TIMEOUT_S = 20


def allowed(url, hosts):
    """https (or wss) to a host of the manifest or below it. Unencrypted only to this computer, and only while trying out a local source."""
    try:
        u = urlsplit(url)
        host, port = (u.hostname or "").lower(), u.port
    except ValueError:
        return False
    if u.username or u.password:
        return False
    named = any(host == h or host.endswith("." + h) for h in hosts)
    if plugins.local_source() and os.environ.get("DEPOTLIVE_PLUGIN_TEST") == "1" and (host == "127.0.0.1" or named and host.endswith(".localhost")):
        return u.scheme in ("http", "ws")
    return u.scheme in ("https", "wss") and port in (None, 443) and named


class Proxy:
    """An HTTP proxy on this computer for one browser."""

    def __init__(self, hosts):
        self.hosts, self.server, self.open = hosts, None, set()

    async def start(self):
        self.server = await asyncio.start_server(self._serve, "127.0.0.1", 0, limit=HEAD_BYTES)
        return "http://127.0.0.1:%d" % self.server.sockets[0].getsockname()[1]

    def stop(self):
        if self.server:
            self.server.close()
        for w in list(self.open):
            w.close()

    async def _serve(self, reader, writer):
        self.open.add(writer)
        out = None
        try:
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), TIMEOUT_S)
            method, target, _ = head.split(b"\r\n", 1)[0].decode("ascii").split(" ")
            tunnel = method == "CONNECT"
            if tunnel and not re.fullmatch(r"[\w.-]+:\d+", target):
                raise ValueError("target")
            # what is inside a tunnel cannot be seen; port 443 is the only one that passes outside of a test
            urls = [f"https://{target}", f"http://{target}"] if tunnel else [target]
            if not any(allowed(url, self.hosts) for url in urls):
                if tunnel:      # without one the page would take this answer for the other server's, so there it gets none
                    writer.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                    await writer.drain()
                return
            u = urlsplit(urls[0])
            try:
                back, out = await asyncio.wait_for(asyncio.open_connection(u.hostname, u.port or 80), TIMEOUT_S)
            except (OSError, asyncio.TimeoutError):
                writer.write(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
                await writer.drain()
                return
            self.open.add(out)
            if tunnel:
                writer.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
            else:       # one request per connection: the next one may be for another host
                lines = [x for x in head.split(b"\r\n")[1:-2] if not x.lower().startswith((b"connection:", b"proxy-"))]
                path = (u.path or "/") + (f"?{u.query}" if u.query else "")
                out.write(b"\r\n".join([f"{method} {path} HTTP/1.1".encode(), *lines, b"Connection: close", b"", b""]))
            up = asyncio.ensure_future(_pipe(reader, out))
            await _pipe(back, writer)
            up.cancel()
        except (OSError, ValueError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, asyncio.TimeoutError):
            pass
        finally:
            for w in (writer, out):
                if w:
                    self.open.discard(w)
                    w.close()


async def _pipe(reader, writer):
    try:
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
        if writer.can_write_eof():
            writer.write_eof()
    except OSError:
        pass
