"""Stand-in for the package bleach, written for this app. It contains no code of the original.

fints imports bleach for one thing: bleach.clean() on the TAN question of a bank. The original is discontinued and has a
known flaw that will not be fixed (CPU load in linkify). This has the same name, so pip takes it for fints, and only clean().
It escapes everything, the allowed tags too: the app shows the question as text and never uses the HTML.

Remove it, and its line in requirements.txt, as soon as fints does not need bleach any more.
"""
import html

# control characters except tab and line breaks become "?", as in the original
_INVISIBLE = {c: "?" for c in range(32) if chr(c) not in "\t\n\r"}


def clean(text, tags=(), attributes=None):
    """`text` with all markup escaped. `tags` and `attributes` are only there because fints passes them."""
    if not isinstance(text, str):
        raise TypeError(f"clean() needs text, not {type(text).__name__}")
    return html.escape(text.translate(_INVISIBLE))
