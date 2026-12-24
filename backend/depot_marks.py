"""How each depot is marked for the reader, "Simulation" or "real": settings['depot_marks'] = {updated_at, marks:{depot: kind}}.

Display only. No order, lock or warning depends on it, and no AI (simulation, dashboard, questions, MCP) gets it.
Keep frontend/src/depots.js and frontend/src/local/depotMarks.js in step."""
import json
from datetime import datetime, timezone

from database import get_setting, set_setting

KEY = "depot_marks"
DEPOTS = ("real", "ki", "regel", "live")
KINDS = ("sim", "real")


def _marks(raw):
    return {d: k for d, k in raw.items() if d in DEPOTS and k in KINDS} if isinstance(raw, dict) else {}


def _stored():
    try:
        data = json.loads(get_setting(KEY, "") or "{}")
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}


def view():
    """Only what the user chose; the app fills in the default of each kind of depot."""
    data = _stored()
    return {"updated_at": data.get("updated_at") or "", "marks": _marks(data.get("marks"))}


def _write(updated_at, marks):
    set_setting(KEY, json.dumps({"updated_at": updated_at, "marks": _marks(marks)}))


def save(marks):
    _write(datetime.now(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"), marks)
    return view()


def merge(theirs):
    """From a paired phone: the newer choice wins."""
    if isinstance(theirs, dict) and (theirs.get("updated_at") or "") > view()["updated_at"]:
        _write(theirs["updated_at"], theirs.get("marks"))
