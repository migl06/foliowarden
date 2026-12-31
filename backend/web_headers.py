"""Security headers: on every answer of the server, whoever wrote it, and the content policy of the app's page."""
from starlette.datastructures import MutableHeaders

FRAMES = "frame-ancestors 'self'"      # the app shows PDFs in a frame of its own

# The only inline script: the frame a plugin runs in (frontend/src/plugins/sandbox.js) takes over the policy of the page.
# tests/test_web_headers.py names the new value when that script changes.
PLUGIN_FRAME = "sha256-jcftQb7ct1F+nBbY0XoAuar4KY21OZGT5C7sasPKbio="

PAGE = "; ".join((
    "default-src 'self'",
    f"script-src 'self' '{PLUGIN_FRAME}'",
    "worker-src 'self' blob:",         # plugins
    "style-src 'self'",
    "img-src 'self' data: blob: https://assets.parqet.com",
    "connect-src 'self' https://data-api.ecb.europa.eu https://ec.europa.eu",      # comparisons (frontend/src/local/compare.js)
    "frame-src 'self' https://www.tradingview-widget.com",
    "object-src 'none'",
    "base-uri 'none'",
    "form-action 'self'",
    FRAMES,
))

ALWAYS = {
    "Content-Security-Policy": FRAMES,      # serve_spa sends PAGE instead
    "X-Frame-Options": "SAMEORIGIN",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
}


class SecurityHeaders:
    """Mixin for the app itself. A middleware would miss the answer to an unexpected error, which is sent outside of all of them."""

    async def __call__(self, scope, receive, send):
        async def with_headers(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in ALWAYS.items():
                    headers.setdefault(name, value)
            await send(message)

        await super().__call__(scope, receive, with_headers if scope["type"] == "http" else send)
