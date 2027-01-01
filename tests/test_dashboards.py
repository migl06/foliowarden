"""Dashboards per depot: the move from the one shared layout, what may be stored, and the phone."""
import json
import re
import shutil
import subprocess
import unittest

from tests import ROOT, support

import comparisons
import dashboards
import database
import main
import phone_state
from tests.test_comparisons import BOOKED


def w(id_, type_, span=2, **opts):
    return {"id": id_, "type": type_, "span": span, "opts": opts}


def ki_card(id_, **kw):
    return {"id": id_, "title": "x", "kind": "bar", "source": "positions", "label": "name", "fields": ["profit"], "aggregate": "none",
            "bucket": "none", "period": "all", "filters": [], "sort_by": "", "order": "desc", "limit": 0, "width": 1.5, "height": 240, **kw}


LAYOUT = {"version": 2, "seen": list(dashboards.SEEN), "active": "trading", "views": [
    {"id": "overview", "name": "Meins", "widgets": [w("k", "kpis", 4, layout="compact"),
                                                    w("v", "value_chart", 3, mode="twr", benchmarks=["dax", "msci_world"], showCost=False)]},
    {"id": "trading", "name": "Handel", "widgets": [w("m", "movers", 1, metric="day"), w("s", "signals", 4, filter="all")]},
    {"id": "empty", "name": "Leer", "widgets": []}]}
KI = {"dashboards": [{"id": "main", "name": "Gewinne", "groups": [{"id": "g1", "title": "Depot", "color": "violet"}],
                      "cards": [ki_card("a", group="g1"), ki_card("b")]},
                     {"id": "b2", "name": "Leer", "cards": []}]}
# layouts from older versions, which the app changed while reading them
OLDER = [{"version": 2, "views": [{"id": "overview", "name": "A", "widgets": [w("k", "kpis", 4), w("v", "value_chart", 4),
                                                                             w("a", "allocation", 2), w("s", "stock_pnl", 2)]},
                                  {"id": "x", "name": "B", "widgets": [w("r", "risk", 2)]}]},
         {"version": 2, "seen": ["compare", "order2"], "views": [{"id": "o", "name": "A", "widgets": [w("c", "compare", 4),
                                                                                                  w("d", "depot_compare", 1)]}]}]


def shape(board):
    """Without the random ids of cards that are new."""
    return json.loads(re.sub(r'-[0-9a-z]{8}"', '"', json.dumps(board, ensure_ascii=False)))


class Migration(support.TempDb):
    def old_user(self, layout=LAYOUT, ki=KI):
        database.add_transaction(dict(BOOKED))
        for key, value in (("ui_config", layout), ("ki_dashboards", ki)):
            if value is not None:
                database.set_setting(key, value if isinstance(value, str) else json.dumps(value))

    def depots(self):
        return dashboards.view()["depots"]

    def test_the_layout_goes_to_the_real_depot_as_it_is(self):
        self.old_user()
        old = database.get_setting("ui_config"), database.get_setting("ki_dashboards")
        self.assertTrue(dashboards.migrate())
        home, gains = self.depots()["real"]   # the empty AI dashboard is not taken along
        self.assertEqual((home["id"], home["name"]), ("overview", "Meins"))
        self.assertEqual([g["title"] for g in home["groups"]], ["Handel", "Leer"])
        self.assertEqual([(c["id"], c["span"], c.get("group")) for c in home["cards"]],
                         [("k", 4, None), ("v", 3, None), ("m", 1, "trading"), ("s", 4, "trading")])
        self.assertEqual(home["cards"][1]["opts"], LAYOUT["views"][0]["widgets"][1]["opts"])
        self.assertEqual((gains["name"], gains["groups"]), ("Gewinne", KI["dashboards"][0]["groups"]))
        self.assertEqual([(c["type"], c["span"], c["height"], c.get("group")) for c in gains["cards"]],
                         [("ki", 1.5, 240, "g1"), ("ki", 1.5, 240, None)])
        self.assertEqual(gains["cards"][0]["ki"]["fields"], ["profit"])
        for depot in ("sim", "regel", "live"):
            self.assertEqual(self.depots()[depot], [dashboards.standard(depot)])   # the standard, not a copy
        self.assertEqual((database.get_setting("ui_config"), database.get_setting("ki_dashboards")), old)

    def test_twice_changes_nothing(self):
        self.old_user()
        dashboards.migrate()
        stored = database.get_setting("dashboards")
        database.set_setting("ui_config", json.dumps({"version": 2, "views": []}))
        self.assertFalse(dashboards.migrate())
        self.assertEqual(database.get_setting("dashboards"), stored)

    def test_never_saved(self):
        self.old_user(None, None)
        dashboards.migrate()
        self.assertEqual(self.depots()["real"], [dashboards.standard("real", True)])
        self.assertEqual([(c["type"], c["span"]) for c in self.depots()["real"][0]["cards"]],
                         [(c["type"], c["span"]) for c in comparisons.DATA["classic_layout"]["views"][0]["widgets"]])

    def test_a_new_user_starts_small(self):
        dashboards.migrate()
        self.assertEqual(self.depots()["real"], [dashboards.standard("real", False)])
        self.assertEqual([c["type"] for c in self.depots()["real"][0]["cards"]], [r[0] for r in dashboards.DATA["start"]])
        self.assertEqual(self.depots()["sim"], [dashboards.standard("sim")])

    def test_broken_entries_lead_to_the_standard_and_stay(self):
        for broken in ("{not json", "[1, 2]", '{"version": 2, "views": [{"id": "a", "widgets": [7, {"type": ["x"]}]}, 3]}',
                       '{"version": 2, "views": "x", "dashboards": 5}'):
            database.set_setting("ui_config", broken)
            database.set_setting("ki_dashboards", broken)
            database.set_setting("dashboards", "")
            conn = database.get_connection()
            conn.execute("DELETE FROM settings WHERE key = 'dashboards'")
            conn.commit()
            conn.close()
            self.assertTrue(dashboards.migrate())
            self.assertTrue(self.depots()["real"])
            self.assertEqual((database.get_setting("ui_config"), database.get_setting("ki_dashboards")), (broken, broken))

    def test_older_layouts_get_the_changes_the_app_made(self):
        first = dashboards.from_layout(OLDER[0])
        self.assertEqual([c["type"] for c in first["cards"] if not c.get("group")],
                         ["kpis", "value_chart", "depot_compare", "upcoming", "positions_glance", "latest", "allocation",
                          "position_compare", "movers", "stock_pnl"])   # risk sits in the other section and stays there
        self.assertEqual([c["type"] for c in dashboards.from_layout(OLDER[1])["cards"]][2], "depot_compare")


class Store(support.TempDb):
    def depot(self, name):
        return dashboards.view()["depots"][name]

    def test_each_depot_has_its_own(self):
        before = {d: self.depot(d) for d in dashboards.DEPOTS}
        dashboards.save("sim", [{"id": "a", "name": "Meins", "cards": [w("k", "kpis", 4)]}, {"id": "b", "name": "Zwei", "cards": []}])
        self.assertEqual([b["name"] for b in self.depot("sim")], ["Meins", "Zwei"])
        for other in ("real", "regel", "live"):
            self.assertEqual(self.depot(other), before[other])

    def test_both_kinds_of_cards_on_one_dashboard(self):
        mixed = {"id": "m", "name": "Gemischt", "groups": [{"id": "g", "title": "G"}],
                 "cards": [w("n", "risk"), {"id": "a", "type": "ki", "span": 1.5, "height": 240, "group": "g", "ki": ki_card("a")}]}
        dashboards.save("sim", [mixed])
        self.assertEqual([(c["id"], c["type"], c.get("group")) for c in self.depot("sim")[0]["cards"]],
                         [("n", "risk", None), ("a", "ki", "g")])

    def test_a_card_that_no_longer_passes_the_check_is_not_dropped_by_a_save(self):
        old = {"id": "a", "type": "ki", "span": 2, "height": 0, "ki": {"kind": "bar", "source": "gone"}}
        database.set_setting("dashboards", json.dumps({"version": 1, "depots": {"real": [{"id": "m", "name": "M", "cards": [old]}]}}))
        board = self.depot("real")[0]
        dashboards.save("real", [{**board, "name": "Neu"}, {**board, "id": "copy"}])   # renamed and duplicated
        self.assertEqual([b["cards"] for b in self.depot("real")], [[old], [old]])
        dashboards.save("real", [{**board, "cards": [{**old, "ki": {"kind": "bar", "source": "other"}}]}])
        self.assertEqual(self.depot("real")[0]["cards"], [])   # a new one has to pass

    def test_limits(self):
        many = [w(f"c{i}", "risk") for i in range(150)]
        odd = [w("x", "no_such_card"), dict(w("g", "risk"), group=["x"]), w("c0", "kpis", 9, a="y" * 999, b=float("nan"), c={"d": 1}, e=[1, {}]), {"type": "kpis", "span": "4"}, 5]
        kis = [{"id": f"k{i}", "type": "ki", "span": 9, "ki": ki_card(f"k{i}")} for i in range(30)]
        bad_ki = {"id": "bad", "type": "ki", "ki": {"kind": "bar", "source": "nothing"}}
        dashboards.save("sim", [{"id": "a", "name": "n" * 200, "cards": odd + [bad_ki] + kis + many}] + [{"id": "a", "cards": []}] * 50)
        boards = self.depot("sim")
        self.assertEqual(len(boards), dashboards.MAX_DASHBOARDS)
        self.assertEqual(len({b["id"] for b in boards}), len(boards))
        cards = boards[0]["cards"]
        self.assertEqual(len(boards[0]["name"]), 80)
        self.assertEqual(sum(c["type"] == "ki" for c in cards), 24)
        self.assertEqual(sum(c["type"] != "ki" for c in cards), dashboards.MAX_CARDS)
        self.assertEqual(len({c["id"] for c in cards}), len(cards))
        self.assertNotIn("group", cards[0])
        self.assertEqual((cards[1]["span"], cards[1]["opts"]), (4, {"a": "y" * 200, "e": [1]}))
        self.assertEqual(cards[2]["span"], 4)   # not a number: the card's usual width
        self.assertEqual(next(c for c in cards if c["type"] == "ki")["span"], 4)
        with self.assertRaises(ValueError):
            dashboards.save("sim", [])
        with self.assertRaises(ValueError):
            dashboards.save("other", [dashboards.standard("sim")])

    def test_a_card_keeps_the_height_it_was_given(self):
        heights = [320, 0, -5, "tall", 99999, 240.7, None]
        dashboards.save("sim", [{"id": "a", "name": "A", "cards": [dict(w(f"c{i}", "risk"), height=h) for i, h in enumerate(heights)]}])
        self.assertEqual([c.get("height") for c in self.depot("sim")[0]["cards"]], [320, None, None, None, dashboards.MAX_HEIGHT, 240, None])

    def test_an_unreadable_store_is_put_aside_before_it_is_replaced(self):
        database.set_setting("dashboards", "{broken")
        self.assertEqual(self.depot("real"), [dashboards.standard("real", False)])
        self.assertEqual(database.get_setting("dashboards"), "{broken")
        dashboards.save("sim", [dashboards.standard("sim")])
        self.assertEqual(database.get_setting("dashboards_broken"), "{broken")

    def test_one_broken_depot_leaves_the_others(self):
        database.set_setting("dashboards", json.dumps({"version": 1, "depots": {"sim": "?", "regel": [{"id": "a", "name": "R", "cards": []}]}}))
        stored = database.get_setting("dashboards")
        self.assertEqual(self.depot("sim"), [dashboards.standard("sim")])
        self.assertEqual(self.depot("regel")[0]["name"], "R")
        self.assertEqual(database.get_setting("dashboards"), stored)


class Standard(unittest.TestCase):
    def test_every_card_has_a_topic_in_the_picker(self):
        listed = [t for types in dashboards.DATA["topics"].values() for t in types]
        self.assertEqual(sorted(listed), sorted(dashboards.TYPES))

    def test_rows_have_no_holes(self):
        for depot in dashboards.DEPOTS:
            filled, types = 0, []
            for card in dashboards.standard(depot)["cards"]:
                filled += card["span"]
                self.assertLessEqual(filled, 4, depot)
                filled %= 4
                types.append(card["type"])
            self.assertEqual(filled, 0, depot)
            self.assertEqual(len(types), len(set(types)), depot)
        self.assertNotIn("latest", [c["type"] for c in dashboards.standard("regel")["cards"]])   # there are no AI rounds

    def test_the_server_knows_the_cards_of_the_app(self):
        with open(f"{ROOT}/frontend/src/widgets.jsx", encoding="utf-8") as f:
            source = f.read().split("export const WIDGETS = {", 1)[1].split("\n};", 1)[0]
        app = {name: int(span) for name, span in re.findall(r"^  (\w+): \{.*?\bspan: (\d)", source, re.M | re.S)}
        self.assertEqual(app, dashboards.TYPES)

    def test_dividend_rows_name_their_values_on_the_phone(self):
        # the table has no head there, so every column of it needs its word in the cell
        with open(f"{ROOT}/frontend/src/StructureAndDividends.jsx", encoding="utf-8") as f:
            table = f.read().split('<thead className="max-sm:hidden">', 1)[1].split("</table>", 1)[0]
        head, body = table.split("</thead>", 1)
        columns = re.findall(r"t\('structure\.(\w+)'\)", head)[1:]   # the first is the name of the share
        labels = re.findall(r"sm:hidden[^>]*>\{t\('structure\.(\w+)'\)", body)
        self.assertTrue(columns)
        self.assertEqual(labels, columns)


class Phone(support.TempDb):
    def node(self, *args, stdin=None):
        res = subprocess.run(["node", *args], cwd=ROOT, input=stdin, capture_output=True, text=True, timeout=120)
        self.assertEqual(res.returncode, 0, res.stdout[-4000:] + res.stderr[-2000:])
        return res.stdout

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_phone_logic(self):
        self.node("--test", "tests/js/dashboards.test.mjs")

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_editing_order_size_undo_and_cancel(self):
        self.node("--test", "tests/js/dashboard_edit.test.mjs")

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_start_of_the_phone(self):
        self.node("--test", "tests/js/phone_start.test.mjs")

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_card_choices(self):
        self.node("--test", "tests/js/card_choices.test.mjs")

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_what_a_crash_says(self):
        self.node("--test", "tests/js/crash_text.test.mjs")

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_a_save_that_fails(self):
        self.node("--test", "tests/js/saving.test.mjs")

    def test_phone_and_pc_read_the_old_settings_alike(self):
        cases = [{"ui_config": json.dumps(c), "ki_dashboards": json.dumps(KI)} for c in [LAYOUT, *OLDER]] + [{"ui_config": "{broken"}, {}]
        got = json.loads(self.node("tests/js/dashboards.test.mjs", "read", stdin=json.dumps(cases)).splitlines()[0])
        for case, phone in zip(cases, got):
            database.set_setting("ui_config", case.get("ui_config", ""))
            database.set_setting("ki_dashboards", case.get("ki_dashboards", ""))
            database.add_transaction(dict(BOOKED))
            conn = database.get_connection()
            conn.execute("DELETE FROM settings WHERE key = 'dashboards'")
            conn.commit()
            conn.close()
            dashboards.migrate()
            self.assertEqual(shape(phone), shape(dashboards.view()["depots"]), case.get("ui_config", "")[:60])

    def test_a_change_reaches_the_phone_and_an_older_app_overwrites_nothing(self):
        main.advisor.init_alerts_table()
        dashboards.migrate()
        stamp = phone_state.stamp()[0]
        dashboards.save("real", [{"id": "overview", "name": "Neu", "cards": []}])
        self.assertNotEqual(phone_state.stamp()[0], stamp)
        stored = database.get_setting("dashboards")
        data = main._phone_sync({"ui_config": "old", "settings": {"dashboards": "old"}})["data"]
        self.assertEqual(data["settings"]["dashboards"], stored)
        self.assertEqual(database.get_setting("dashboards"), stored)


if __name__ == "__main__":
    unittest.main()
