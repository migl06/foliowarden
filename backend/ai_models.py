"""Which Claude model does what, one name per purpose, and how a model ID is shown."""
import re

SIM = "claude-opus-5-6"           # the simulation's AI agent: pinned, part of its evaluation
DASHBOARD = "claude-sonnet-5-6"   # builds dashboards from a wish
CHAT = "claude-sonnet-5-6"        # answers questions about the own depots
HELPER_FAMILY = "claude-haiku-"   # reads web pages for another model, never leads a round


def model_label(model_id):
    """claude-opus-5-5 -> Claude Opus 5.5"""
    m = re.match(r"claude-([a-z]+)-(\d+)(?:-(\d{1,2}))?(?!\d)", model_id or "")
    if not m:
        return model_id or ""
    family, major, minor = m.groups()
    return f"Claude {family.capitalize()} {major}" + (f".{minor}" if minor else "")


def lead(models, requested, written=None):
    """The model that led a round, out of those that ran: the requested one, else the one written down, else the first of
    them. The helper may write more text than the leading model, so it only counts if nothing else ran."""
    others = [m for m in models if not m.startswith(HELPER_FAMILY)]
    pinned = next((m for m in others if m.startswith(requested)), None)
    if pinned:
        return pinned
    if written in others:
        return written
    return others[0] if others else written
