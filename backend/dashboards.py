"""The dashboards of each depot, in settings['dashboards'] (format: docs/daten.md):

    {"version": 1, "updated_at": …, "depots": {"real": [dashboard, …], "sim": [], "regel": [], "live": []}}

The old settings ui_config (one layout for all depots) and ki_dashboards are read once by migrate() and stay as they are.
A depot without a usable entry shows its standard; reading never writes. Keep frontend/src/dashboards.js and
frontend/src/local/dashboards.js in sync with the rules here."""
import json
import math
import os
import threading
import uuid
from datetime import datetime

import comparisons
import ki_dashboard as ki
from database import get_setting, set_setting
from i18n import t

KEY, BROKEN_KEY = "dashboards", "dashboards_broken"
DEPOTS = ("real", "sim", "regel", "live")
MAX_DASHBOARDS, MAX_CARDS, MAX_GROUPS = 30, 100, 50
SEEN = ("compare", "order2", "depot_compare", "depot_cmp_top", "glance")   # one-time changes of the old layout
_lock = threading.RLock()

with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "frontend", "src", "dashboards.json"),
          encoding="utf-8") as _f:
    DATA = json.load(_f)
TYPES = DATA["types"]
CLASSIC = comparisons.DATA["classic_layout"]


def _text(value, limit):
    return str(value if value is not None else "").strip()[:limit]


def _list(value):
    return value if isinstance(value, list) else []


def _dicts(value):
    return [x for x in _list(value) if isinstance(x, dict)]


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _scalar(value):
    if isinstance(value, str):
        return value[:200]
    return value if isinstance(value, bool) or _number(value) else None


def _opts(raw):
    """The settings of a card: a few plain values or lists of them."""
    out = {}
    for key, value in list(raw.items() if isinstance(raw, dict) else [])[:20]:
        value = [v for v in (_scalar(x) for x in value[:50]) if v is not None] if isinstance(value, list) else _scalar(value)
        if value is not None:
            out[str(key)[:40]] = value
    return out


def _span(value, type_):
    return min(max(int(value), 1), 4) if _number(value) else TYPES[type_]


def _ki_card(flat):
    """A card of the AI dashboard (id, width, height, group and the definition in one) -> stored form."""
    spec = {k: v for k, v in flat.items() if k not in ("id", "type", "width", "height", "group", "span", "ki")}
    return {**({"group": flat["group"]} if flat.get("group") else {}), "id": flat.get("id"), "type": "ki",
            "span": flat.get("width") or 2, "height": flat.get("height") or 0, "ki": spec}


def _ki_flat(card):
    return {**({"group": card["group"]} if card.get("group") else {}), **card["ki"], "id": card["id"],
            "width": card["span"], "height": card["height"]}


def _clean_card(raw, check_ki):
    """One card, or None. check_ki runs the definition through ki_dashboard.check, as on every save."""
    group = raw.get("group") if isinstance(raw.get("group"), str) else None
    if raw.get("type") == "ki":
        if not isinstance(raw.get("ki"), dict):
            return None
        flat = {**raw["ki"], "id": raw.get("id"), "group": group, "width": raw.get("span"), "height": raw.get("height")}
        if check_ki:
            try:
                # the check shortens group ids, the group itself is checked with the dashboard
                return _ki_card({**ki.check(flat), "group": group})
            except (ki.AskError, AttributeError, KeyError, TypeError, ValueError, OverflowError):
                return None
        span, height = flat["width"], flat["height"]
        return _ki_card({**flat, "width": min(max(span, 0.7), 4) if _number(span) else 2,
                         "height": int(height) if _number(height) else 0})
    type_ = raw.get("type")
    if not isinstance(type_, str) or type_ not in TYPES:
        return None
    return {**({"group": group} if group else {}), "id": raw.get("id"), "type": type_,
            "span": _span(raw.get("span"), type_), "opts": _opts(raw.get("opts"))}


def _unique(wanted, taken):
    wanted = _text(wanted, 60)
    while not wanted or wanted in taken:
        wanted = uuid.uuid4().hex[:8]
    taken.add(wanted)
    return wanted


def clean(dashboards, check_ki=False):
    """What may be stored and shown: known parts only, limited, with unique ids."""
    out, ids = [], set()
    for board in _dicts(dashboards)[:MAX_DASHBOARDS]:
        groups = {}
        for g in _dicts(board.get("groups"))[:MAX_GROUPS]:
            gid = _text(g.get("id"), 60)
            if gid and gid not in groups:
                color = g.get("color")
                groups[gid] = {"id": gid, "title": _text(g.get("title"), 80), **({"color": color} if color in ki.GROUP_COLORS else {})}
        cards, card_ids, counts = [], set(), [0, 0]
        for raw in _dicts(board.get("cards")):
            is_ki = raw.get("type") == "ki"
            if counts[is_ki] >= (ki.MAX_CARDS if is_ki else MAX_CARDS):
                continue
            card = _clean_card(raw, check_ki)
            if not card:
                continue
            counts[is_ki] += 1
            card["id"] = _unique(card["id"], card_ids)
            if card.get("group") not in groups:
                card.pop("group", None)
            cards.append(card)
        out.append({"id": _unique(board.get("id"), ids), "name": _text(board.get("name"), 80) or "Dashboard",   # i18n-ok: preset
                    "cards": cards, **({"groups": list(groups.values())} if groups else {})})
    return out


def _board(rows):
    cards = [{"id": f"{r[0]}-std", "type": r[0], "span": r[1], "opts": dict(r[2]) if len(r) > 2 else {}} for r in rows]
    return {"id": "overview", "name": "Überblick", "cards": cards}   # i18n-ok: preset, translated on screen


def standard(depot, classic=True):
    """The dashboard a depot starts with. A new user's own depot starts small."""
    if depot == "real":
        if not classic:
            return _board(DATA["start"])
        view = CLASSIC["views"][0]
        return {"id": view["id"], "name": view["name"], "cards": [dict(w, opts=dict(w["opts"])) for w in view["widgets"]]}
    rows = DATA["standard"][depot]
    return _board(DATA["standard"][rows] if isinstance(rows, str) else rows)


# ---------------------------------------------------------------- the move from the old settings, once

def _new(type_, span=None, opts=None):
    return {"id": f"{type_}-{uuid.uuid4().hex[:8]}", "type": type_, "span": span or TYPES[type_], "opts": opts or {}}


def _find(widgets, type_):
    return next((w for w in widgets if w["type"] == type_), None)


def _index(widgets, type_):
    return next((i for i, w in enumerate(widgets) if w["type"] == type_), -1)


def _upgrade(views, seen):
    """The one-time changes the app used to apply to an older layout while reading it."""
    anywhere = lambda type_: any(_find(v["widgets"], type_) for v in views)   # noqa: E731
    if "compare" not in seen and not anywhere("compare"):
        w = views[0]["widgets"]
        w.insert(_index(w, "value_chart") + 1, _new("compare"))
    if "order2" not in seen:
        w = views[0]["widgets"]
        cmp = _find(w, "compare") or _new("compare")
        positions = _find(w, "position_compare") or _new("position_compare")
        rest = [x for x in w if x is not cmp and x is not positions]
        at = max([0, _index(rest, "value_chart") + 1] + [i + 1 for i, x in enumerate(rest) if x["type"] in ("allocation", "movers")])
        views[0]["widgets"] = rest[:at] + [cmp, positions] + rest[at:]
    if "depot_compare" not in seen and not anywhere("depot_compare"):
        w = views[0]["widgets"]
        w.insert(max(0, _index(w, "compare")), _new("depot_compare"))
    if "depot_cmp_top" not in seen:
        for v in views:
            w = v["widgets"]
            depot, cmp = _index(w, "depot_compare"), _index(w, "compare")
            if depot != -1 and cmp != -1 and depot > cmp:
                card = w.pop(depot)
                w.insert(_index(w, "compare"), card)
    if "glance" not in seen:
        glance = [(w["type"], w["span"]) for w in CLASSIC["views"][0]["widgets"]]
        old = views[0]["widgets"]
        known = {type_ for type_, _ in glance} | {"compare"}
        elsewhere = {w["type"] for v in views[1:] for w in v["widgets"]}
        views[0]["widgets"] = [dict(_find(old, type_) or _new(type_), span=span) for type_, span in glance
                               if type_ not in elsewhere or _find(old, type_)] + [w for w in old if w["type"] not in known]


def from_layout(config):
    """The old layout (ui_config) as one dashboard, or None if the app showed its default instead. The first section
    becomes the dashboard itself, every further one a group."""
    if not isinstance(config, dict) or config.get("version") != CLASSIC["version"]:
        return None
    views = [{"id": _text(v["id"], 60), "name": _text(v.get("name"), 80),
              "widgets": [dict(w, span=_span(w.get("span"), w["type"]), opts=_opts(w.get("opts")))
                          for w in _dicts(v.get("widgets")) if isinstance(w.get("type"), str) and w["type"] in TYPES]}
             for v in _dicts(config.get("views")) if v.get("id")]
    if not views:
        return None
    _upgrade(views, [s for s in _list(config.get("seen")) if s in SEEN])
    taken = set()
    for v in views:
        v["id"] = _unique(v["id"], taken)
    first, rest = views[0], views[1:]
    cards = [{k: w.get(k) for k in ("id", "type", "span", "opts")} for w in first["widgets"]]
    cards += [{**{k: w.get(k) for k in ("id", "type", "span", "opts")}, "group": v["id"]} for v in rest for w in v["widgets"]]
    board = {"id": first["id"], "name": first["name"], "cards": cards}
    if rest:
        board["groups"] = [{"id": v["id"], "title": v["name"]} for v in rest]
    return board


def from_ki(stored):
    """The AI dashboards that have cards, as dashboards. A card that no longer passes the check is kept as it is."""
    out = []
    for board in _dicts(stored.get("dashboards") if isinstance(stored, dict) else None):
        cards = []
        for raw in _dicts(board.get("cards")):
            try:
                cards.append(_ki_card(ki.check(raw)))
            except (ki.AskError, AttributeError, KeyError, TypeError, ValueError, OverflowError):
                cards.append(_ki_card(raw))
        if cards and board.get("id"):
            groups = _dicts(board.get("groups"))
            out.append({"id": board["id"], "name": board.get("name"), "cards": cards, **({"groups": groups} if groups else {})})
    return out


def _setting_json(key):
    try:
        return json.loads(get_setting(key, "") or "null")
    except (ValueError, RecursionError):
        return None


def _write(store):
    set_setting(KEY, json.dumps(store, ensure_ascii=False))


def migrate():
    """First start with this format: the user's layout and AI dashboards go to the real depot. The other depots get no
    entry, so they show their standard."""
    with _lock:
        if get_setting(KEY) is not None:
            return False
        comparisons.migrate()   # it decides whether this is a user from before, and writes down the layout they saw
        classic = comparisons.config()["classic"]
        home = from_layout(_setting_json("ui_config")) or standard("real", classic)
        real = clean([home, *from_ki(_setting_json(ki.STORE_KEY))])
        _write({"version": 1, "updated_at": "", "depots": {"real": real}})
        return True


# ---------------------------------------------------------------- reading and saving

def _store():
    d = _setting_json(KEY)
    return d if isinstance(d, dict) and isinstance(d.get("depots"), dict) else None


def _depot(store, depot):
    boards = clean(((store or {}).get("depots") or {}).get(depot))
    return boards or [standard(depot, depot != "real" or comparisons.config()["classic"])]


def view():
    migrate()
    store = _store()
    return {"depots": {depot: _depot(store, depot) for depot in DEPOTS}}


def save(depot, dashboards=None, first=None):
    """Replaces the list of one depot, or only its first dashboard (the one on the dashboard tab)."""
    if depot not in DEPOTS:
        raise ValueError(depot)
    with _lock:
        migrate()
        store = _store()
        if first is not None:
            boards = clean([first], check_ki=True) + _depot(store, depot)[1:]
        else:
            boards = clean(dashboards, check_ki=True)
        if not boards:
            raise ValueError(t("kid.keep_one"))
        # what can't be read is put aside before something takes its place
        if not store or (depot in store["depots"] and not clean(store["depots"][depot])):
            set_setting(BROKEN_KEY, get_setting(KEY, ""))
        store = store or {"version": 1, "depots": {}}
        store["depots"][depot] = boards
        store["updated_at"] = datetime.now().isoformat()
        _write(store)
        return boards


# ---------------------------------------------------------------- the AI dashboard tab: the real depot's further ones

def ki_load():
    boards = [{"id": b["id"], "name": b["name"], "cards": [_ki_flat(c) for c in b["cards"] if c["type"] == "ki"],
               **({"groups": b["groups"]} if b.get("groups") else {})} for b in view()["depots"]["real"][1:]]
    return {"dashboards": boards or [{"id": "main", "name": "Mein Dashboard", "cards": []}]}   # i18n-ok: preset, translated on screen


def ki_save(body):
    with _lock:
        real = view()["depots"]["real"]
        home, old = real[0], {b["id"]: b for b in real[1:]}
        boards, taken = [], {home["id"]}
        for b in _dicts(body.get("dashboards"))[:20]:
            bid = _unique(_text(b.get("id"), 20), taken)
            cards = [_ki_card(c) for c in _dicts(b.get("cards"))]
            cards += [c for c in old.get(bid, {}).get("cards", []) if c["type"] != "ki"]   # the tab doesn't see them
            boards.append({"id": bid, "name": _text(b.get("name"), 40), "cards": cards,
                           "groups": [{**g, "title": _text(g.get("title"), 40) or "Gruppe"} for g in _dicts(b.get("groups"))[:ki.MAX_CARDS]]})   # i18n-ok: preset
        if not boards:
            raise ki.AskError(t("kid.keep_one"))
        save("real", [home, *boards])
        return ki_load()
