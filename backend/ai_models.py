"""Which Claude model does what, one name per purpose, and how a model ID is shown."""
import re

SIM = "claude-opus-5-6"           # the simulation's AI agent: pinned, part of its evaluation
DASHBOARD = "claude-sonnet-5-6"   # builds dashboards from a wish
CHAT = "claude-sonnet-5-6"        # answers questions about the own depots
HELPER_FAMILY = "claude-haiku-"   # reads web pages for another model, never leads a round

# what the user may pick in the settings; the simulation's agent is not among the tasks
CHOICES = ("claude-haiku-5-5", "claude-sonnet-5-6", "claude-opus-5-6")
TASKS = {"dashboard": DASHBOARD, "chat": CHAT}
MODEL_ID = re.compile(r"[\w.:/@+~-]{1,160}", re.ASCII)
OWN = "own:"   # marks a stored ID the user typed in; an unmarked one that is no longer in the list falls back to the default

EFFORTS = ("low", "medium", "high", "xhigh", "max")   # the levels of Claude Code
EFFORT = "low"
PATIENCE = {"high": 2, "xhigh": 3, "max": 3}   # more thinking takes longer: times the usual time limit


def _own_id(model):
    """It becomes an argument of the command line, so it must not look like an option."""
    return bool(MODEL_ID.fullmatch(model)) and not model.startswith("-")


def chosen(task):
    """The model set for a task, else its default."""
    import database
    model = str(database.get_setting(f"model_{task}") or "")
    own = model.removeprefix(OWN)
    return own if model in CHOICES or (own != model and _own_id(own)) else TASKS[task]


def effort(task):
    """The effort set for a task, else the default."""
    import database
    level = database.get_setting(f"effort_{task}")
    return level if level in EFFORTS else EFFORT


def choose(task, model=None, effort=None):
    """Sets the model, the effort or both. False, and nothing is stored, if there is no such task or a value is not allowed."""
    import database
    if task not in TASKS or (model is None and effort is None):
        return False
    if (model is not None and model not in CHOICES and not _own_id(model)) or (effort is not None and effort not in EFFORTS):
        return False
    if model is not None:
        database.set_setting(f"model_{task}", model if model in CHOICES else OWN + model)
    if effort is not None:
        database.set_setting(f"effort_{task}", effort)
    return True


def claude_args(task):
    return ["--model", chosen(task), "--effort", effort(task)]


def patience(level):
    return PATIENCE.get(level, 1)


def view():
    return {"choices": [{"id": m, "name": model_label(m)} for m in CHOICES], "tasks": {task: chosen(task) for task in TASKS},
            "effort_choices": EFFORTS, "efforts": {task: effort(task) for task in TASKS}}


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
