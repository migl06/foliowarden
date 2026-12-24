"""Which Claude model does what, one name per purpose, and how a model ID is shown."""
import re

SIM = "claude-opus-5-6"           # the simulation's AI agent: pinned, part of its evaluation
DASHBOARD = "claude-sonnet-5-6"   # builds dashboards from a wish
CHAT = "claude-sonnet-5-6"        # answers questions about the own depots
HELPER_FAMILY = "claude-haiku-"   # reads web pages for another model, never leads a round

# what the user may pick in the settings; the simulation's agent is not among the tasks
CHOICES = ("claude-haiku-5-5", "claude-sonnet-5-6", "claude-opus-5-6")
TASKS = {"dashboard": DASHBOARD, "chat": CHAT}


def chosen(task):
    """The model set for a task, else its default."""
    import database
    model = database.get_setting(f"model_{task}")
    return model if model in CHOICES else TASKS[task]


def choose(task, model):
    """False if there is no such task or model."""
    import database
    if task not in TASKS or model not in CHOICES:
        return False
    database.set_setting(f"model_{task}", model)
    return True


def view():
    return {"choices": [{"id": m, "name": model_label(m)} for m in CHOICES], "tasks": {task: chosen(task) for task in TASKS}}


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
