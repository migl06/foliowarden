"""The AI dashboard shows only what the data really contain: unknown fields, senseless sums and empty results are refused."""
import re
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest import mock

import dashboards
import ki_dashboard as ki
from tests.support import TempDb

POS = [{"name": "Ahorn AG (Muster)", "sector": "Technologie", "value": 110.0, "cost": 100.0, "profit": 10.0, "profit_pct": 10.0, "price": 11.0},
       {"name": "Mango Corp.", "sector": "Technologie", "value": 450.0, "cost": 500.0, "profit": -50.0, "profit_pct": -10.0, "price": 45.0},
       {"name": "Veilchen Inc.", "sector": "Finanzen", "value": 240.0, "cost": 200.0, "profit": 40.0, "profit_pct": 20.0, "price": 24.0}]
HISTORY = [{"date": "2025-12-30", "value": 100.0, "profit": 10.0, "twr": 10.0, "ki_twr": None},
           {"date": "2026-01-02", "value": 120.0, "profit": 15.0, "twr": 21.0, "ki_twr": None},
           {"date": "2026-01-05", "value": 130.0, "profit": 30.0, "twr": 32.0, "ki_twr": 0.0},
           {"date": "2026-01-06", "value": 140.0, "profit": 40.0, "twr": 45.2, "ki_twr": 5.0}]
MONTHS = [{"month": "2026-01", "twr": 10.0, "gain": 5.0}, {"month": "2026-02", "twr": 10.0, "gain": 7.0}]
DATA = {"positions": POS, "history": HISTORY, "months": MONTHS}


def card(**kw):
    return {"title": "x", "kind": "bar", "source": "positions", "label": "name", "fields": ["profit"], "aggregate": "none", "bucket": "none", "period": "all",
            "filters": [], "sort_by": "", "order": "desc", "limit": 0, "width": 2, **kw}


def stored(ident, group=None, **kw):
    """A card as a dashboard stores it."""
    return {**({"group": group} if group else {}), "id": ident, "type": "ki", "span": 2, "height": 0, "ki": card(**kw)}


def rows(**kw):
    return ki.calculate(ki.check(card(**kw)), DATA.__getitem__, date(2026, 2, 10))["rows"]


def number(**kw):
    return rows(kind="number", label="", **kw)[0]["value"]


class Calculate(unittest.TestCase):
    def test_groups_and_weighted_percentages(self):
        got = {r["sector"]: r["profit"] for r in rows(label="sector", aggregate="sum")}
        self.assertEqual(got, {"Finanzen": 40.0, "Technologie": -40.0})
        got = {r["sector"]: round(r["profit_pct"], 2) for r in rows(label="sector", fields=["profit_pct"], aggregate="avg")}
        self.assertEqual(got["Technologie"], -6.67)   # -40 on 600, not the mean of +10 and -10

    def test_filter_sort_limit(self):
        self.assertEqual([r["name"] for r in rows(limit=1)], ["Veilchen Inc."])
        self.assertEqual(number(filters=[{"field": "name", "op": "contains", "value": "muster"}]), 10.0)
        self.assertEqual(len(rows(filters=[{"field": "profit", "op": "<", "value": "0"}])), 1)

    def test_period_starts_at_zero(self):
        self.assertEqual(number(source="history", period="ytd"), 30.0)
        self.assertAlmostEqual(number(source="history", fields=["twr"], period="ytd"), 32.0)
        self.assertEqual(number(source="history"), 40.0)

    def test_lines_start_on_the_first_common_day(self):
        got = rows(kind="line", source="history", label="date", fields=["twr", "ki_twr"])
        self.assertEqual([r["date"] for r in got], ["2026-01-05", "2026-01-06"])
        self.assertEqual((got[0]["twr"], got[0]["ki_twr"]), (0.0, 0.0))
        self.assertAlmostEqual(got[1]["twr"], 10.0)

    def test_months_are_compounded(self):
        self.assertAlmostEqual(number(source="months", fields=["twr"], aggregate="sum"), 21.0)

    def test_count_and_ring_with_a_loss(self):
        self.assertEqual(number(fields=[], aggregate="count"), 3)
        out = ki.calculate(ki.check(card(kind="donut")), DATA.__getitem__)
        self.assertEqual(out["kind"], "bar")


class Benchmarks(unittest.TestCase):
    def test_another_index_never_stands_in(self):
        points = [{"date": "2026-01-01", "close": 100.0}, {"date": "2026-01-02", "close": 110.0}]
        load = {"history": lambda: {"points": [{"date": "2026-01-02", "value": 1.0, "profit": 0.0, "twr": 0.0}]}, "sim": lambda b: {},
                "benchmark": lambda n: {"id": n if n == "msci_world" else "sp500", "points": points}}
        with mock.patch.dict(ki.LOADERS, load):
            row = ki._history()[0]
        self.assertAlmostEqual(row["msci"], 10.0)
        self.assertIsNone(row["dax"])


class Markets(unittest.TestCase):
    def test_christmas_eve(self):
        got = {r["name"]: r for r in ki._markets(datetime(2026, 12, 24, 16, 0, tzinfo=ki.mcal.BERLIN))}
        self.assertEqual((got["Xetra"]["status"], got["Xetra"]["open"], got["Xetra"]["hint"]), ("geschlossen", None, "Heiligabend"))
        us = got["NYSE/Nasdaq"]   # half day: closes 13:00 in New York
        self.assertEqual((us["status"], us["open"], us["close"], us["hint"]), ("offen", "15:30", "19:00", "Halber Handelstag"))
        self.assertEqual(got["Xetra"]["next_day"], "2026-12-28")

    def test_card(self):
        out = ki.calculate(ki.check(ki._block_card("boersenzeiten")), lambda s: ki._markets(datetime(2026, 12, 23, 12, 0, tzinfo=ki.mcal.BERLIN)))
        self.assertEqual([r["name"] for r in out["rows"]], ["Tradegate", "Xetra", "Euronext", "SIX Zürich", "NYSE/Nasdaq"])


class FurtherSources(TempDb):
    """Everything beyond the everyday data: listed in one line each, fields only on request."""
    def test_index_without_fields(self):
        prompt = ki.system_prompt()
        self.assertIn("tax_years: Steuern je Jahr", prompt)
        self.assertNotIn("Verlustvortrag Anfang", prompt)
        self.assertIn("Verlustvortrag Anfang", ki._catalog_text(["tax_years"]))

    def test_every_source_has_a_reader(self):
        self.assertEqual(set(ki.CATALOG), set(ki.READERS))

    def test_readers_shape_the_app_data(self):
        year = {"year": "2026", "gains": 100.0, "losses": -40.0, "net": 60.0, "brokers": {"Testbroker": {"gains": 100.0, "losses": -40.0, "net": 60.0, "trades": 2}}}
        account = {"sim": {"summary": None, "rounds": [{"actions": [{"kind": "SELL", "ts": "2026-01-05T10:00:00", "name": "Veilchen Inc.", "reason": "x", "profit": 5.0}]}]}}
        load = {"tax": lambda: {"years": [year]}, "book": lambda b: account if b == "ki" else {}}
        with mock.patch.dict(ki.LOADERS, load):
            self.assertEqual(ki.READERS["tax_brokers"]()[0]["broker"], "Testbroker")
            self.assertEqual(ki.READERS["ki_journal"]()[0], {"date": "2026-01-05", "action": "Verkauf", "name": "Veilchen Inc.", "reason": "x", "profit": 5.0})
            self.assertEqual((ki.READERS["ki_account"](), ki.READERS["live_positions"](), ki.READERS["regel_trades"]()), ([], [], []))

    def test_fields_are_fetched_before_the_cards(self):
        asked = []
        answers = [{"need": ["tax_years"]}, {"add": [card(source="tax_years", kind="column", label="year", fields=["net"])]}]
        def model(prompt):
            asked.append(prompt)
            return answers[len(asked) - 1]
        with mock.patch.object(ki, "_run_model", model), mock.patch.object(ki, "_read", lambda s: [{"year": "2026", "net": 60.0}]):
            out = ki.ask("Saldo je Jahr", [])
        self.assertNotIn("Verlustvortrag Anfang", asked[0])
        self.assertIn("Verlustvortrag Anfang", asked[1])
        self.assertEqual((out["status"], len(out["cards"])), ("done", 1))


class Blocks(unittest.TestCase):
    def test_all_are_valid(self):
        got = ki.blocks()
        ids = {b["id"] for b in got["blocks"]}
        self.assertFalse([b for b in got["blocks"] if "group" in b["card"]])
        self.assertEqual(len(ids), len(ki.BLOCKS))
        self.assertFalse([i for t in got["templates"] for i in t["blocks"] if i not in ids])


class Refuse(unittest.TestCase):
    def refused(self, **kw):
        with self.assertRaises(ki.AskError):
            ki.check(card(**kw))

    def test_unknown_or_senseless(self):
        self.refused(fields=["kgv"])
        self.refused(source="wetter")
        self.refused(kind="line")
        self.refused(fields=["price"], aggregate="sum")
        self.refused(kind="line", source="history", label="date", fields=["profit", "twr"])
        self.refused(period="ytd")
        self.refused(fields=["profit", "value"])   # the second value would be missing without a word
        self.refused(filters=[{"field": "name", "op": ">", "value": "5"}])

    def test_several_prices_are_not_one_number(self):
        with self.assertRaises(ki.AskError):
            number(fields=["price"])


class Ask(TempDb):
    def setUp(self):
        super().setUp()
        for p in (mock.patch.object(ki, "_reader", lambda: DATA.__getitem__), mock.patch.object(ki, "_run_model")):
            m = p.start()
            self.addCleanup(p.stop)
        self.model = m

    def answer(self, *answers):
        self.model.side_effect = [{"add": [], "replace": [], "remove": [], "message": "", "cannot": "", **a} for a in answers]

    def test_groups_are_part_of_the_proposal(self):
        self.answer({"blocks": ["gewinn_je_aktie"], "add": [card()], "groups": [{"title": "Gewinne", "cards": ["gewinn_je_aktie", "neu1", "alt"]}]})
        out = ki.ask("gewinne", [stored("alt")])
        [group] = out["groups"]
        self.assertEqual([c.get("group") for c in out["cards"]], [group["id"]] * 3)

    def test_sorting_old_cards_into_a_group_of_the_dashboard(self):
        cards = [stored("a", "g1"), stored("b"), stored("c")]
        self.answer({"groups": [{"title": "depot", "cards": ["a", "b"]}, {"title": "Neu", "cards": ["c"]}]})
        out = ki.ask("ordne", cards, groups=[{"id": "g1", "title": "Depot"}])
        self.assertEqual((out["status"], out["groups"]), ("done", []))
        self.assertEqual([c.get("group") for c in out["cards"]], ["g1", "g1", None])

    def test_impossible_leaves_the_dashboard_alone(self):
        self.answer({"cannot": "Wetterdaten fehlen."})
        out = ki.ask("wetter", [])
        self.assertEqual((out["status"], out["cards"], out["cannot"]), ("impossible", [], "Wetterdaten fehlen."))

    def test_partly(self):
        self.answer({"add": [card()], "message": "Gewinne je Aktie.", "cannot": "Wetterdaten fehlen."})
        out = ki.ask("gewinne und wetter", [])
        self.assertEqual((out["status"], len(out["cards"])), ("partly", 1))

    def test_ready_made_blocks(self):
        self.answer({"blocks": ["gewinn_je_aktie", "verteilung_branchen", "gibt_es_nicht"], "message": "Da."})
        out = ki.ask("gewinne", [])
        self.assertEqual([c["ki"]["title"] for c in out["cards"]], ["Gewinn je Aktie", "Verteilung nach Branche"])
        self.assertEqual(set(out["data"]), {c["id"] for c in out["cards"]})   # the values come along, no second request

    def test_nothing_found_makes_no_card(self):
        tesla = card(filters=[{"field": "name", "op": "contains", "value": "Tesla"}])
        self.answer({"add": [tesla], "message": "Tesla."}, {"add": [tesla], "message": "Tesla."})
        out = ki.ask("tesla", [])
        self.assertEqual((out["status"], out["cards"], out["message"]), ("impossible", [], ""))

    def test_second_try_after_a_wrong_field(self):
        self.answer({"add": [card(fields=["gewinn"])]}, {"add": [card()], "message": "Da."})
        self.assertEqual(ki.ask("gewinne", [])["status"], "done")
        self.assertEqual(self.model.call_count, 2)

    def test_change_and_remove_only_what_is_meant(self):
        have = [stored("a"), stored("b")]
        self.answer({"replace": [{"id": "a", "card": card(kind="table")}], "remove": ["b", "zzz"]})
        out = ki.ask("a als tabelle, b weg", have)
        self.assertEqual([(c["id"], c["ki"]["kind"]) for c in out["cards"]], [("a", "table")])

    def test_amounts_in_the_text_are_dropped(self):
        self.answer({"add": [card()], "message": "Dein Gewinn ist 500 €."})
        self.assertEqual(ki.ask("gewinn", [])["message"], "Erledigt.")

    def test_prompt_carries_no_values_or_holdings(self):
        self.answer({"cannot": "x"})
        ki.ask("etwas", [stored("a")])
        sent = self.model.call_args[0][0] + ki.system_prompt()
        self.assertFalse([p["name"] for p in POS if p["name"] in sent])

    def test_store(self):
        broken = {"id": "b", "type": "ki", "ki": {"kind": "kaputt"}}
        dashboards.save("real", [{"id": "m", "name": "Meins", "cards": [stored("a"), broken]}])
        self.assertEqual([len(b["cards"]) for b in dashboards.view()["depots"]["real"]], [1])


class Groups(TempDb):
    def test_saved_with_the_board_and_unknown_ones_dropped(self):
        board = {"id": "main", "name": "A", "groups": [{"id": "g1", "title": "Depot", "color": "violet"}], "cards": [stored("a", "g1"), stored("b", "weg")]}
        dashboards.save("real", [board])
        got = dashboards.view()["depots"]["real"][0]
        self.assertEqual(got["groups"], [{"id": "g1", "title": "Depot", "color": "violet"}])
        self.assertEqual([c.get("group") for c in got["cards"]], ["g1", None])

    def test_a_change_by_words_keeps_the_group(self):
        cards = ki._apply({"replace": [{"id": "a", "card": card(kind="table")}]}, [stored("a", "g1")], DATA.__getitem__)[0]
        self.assertEqual(cards[0]["group"], "g1")


def widget(type_, ident=None, span=2, **more):
    return {"id": ident or f"{type_}-1", "type": type_, "span": span, "opts": {}, **more}


def add(type_, width=0, height=0, **options):
    return {"type": type_, "width": width, "height": height, "options": [{"key": k, "value": v} for k, v in options.items()]}


def change(ident, width=0, height=0, **options):
    return {"id": ident, "width": width, "height": height, "options": [{"key": k, "value": v} for k, v in options.items()]}


class NormalCards(unittest.TestCase):
    def apply(self, answer, cards=(), depot="real"):
        new, problems, *_ = ki._apply(answer, list(cards), DATA.__getitem__, depot)
        return new, problems

    def test_add_with_size_and_options(self):
        [made], problems = self.apply({"widgets": [add("allocation", 3, 400, groupBy="sector")]})
        self.assertFalse(problems)
        self.assertEqual((made["type"], made["span"], made["height"], made["opts"]), ("allocation", 3, 400, {"groupBy": "sector", "style": "donut"}))

    def test_change_move_and_remove(self):
        cards = [widget("kpis", span=4), widget("movers"), widget("risk"), stored("a")]
        answer = {"change": [change("movers-1", 4, metric="total")], "remove": ["risk-1"], "widgets": [add("upcoming")],
                  "order": ["w1", "movers-1", "kpis-1", "a"]}
        self.model = mock.patch.object(ki, "_run_model", return_value=answer)
        with self.model, mock.patch.object(ki, "_reader", lambda: DATA.__getitem__):
            out = ki.ask("um", cards)
        self.assertEqual([c["type"] for c in out["cards"]], ["upcoming", "movers", "kpis", "ki"])
        self.assertEqual((out["cards"][1]["span"], out["cards"][1]["opts"]), (4, {"metric": "total"}))
        self.assertEqual(out["cards"][3], cards[3])   # untouched cards come back as they were

    def test_nonsense_is_refused(self):
        cards = [widget("movers"), stored("a")]
        for answer in ({"widgets": [add("lottery")]}, {"widgets": [add("movers", metric="week")]}, {"widgets": [add("kpis", colour="red")]},
                       {"widgets": [add("kpis", 9)]}, {"widgets": [add("kpis", 2, 99999)]}, {"widgets": [add("movers")]},
                       {"widgets": [add("goal", target="-5")]}, {"change": [change("movers-1", metric="x")]}, {"change": [change("a", metric="day")]},
                       {"change": [change("zzz", 2)]}, {"replace": [{"id": "movers-1", "card": card()}]}):
            new, problems = self.apply(answer, cards)
            self.assertEqual(new, cards, answer)
            self.assertEqual(len(problems), 1, answer)

    def test_real_money_cards_stay_out_of_the_sim_depots(self):
        new, problems = self.apply({"widgets": [add("dividends"), add("risk")]}, depot="sim")
        self.assertEqual([c["type"] for c in new], ["risk"])
        self.assertEqual(len(problems), 1)

    def test_too_many_cards(self):
        new, problems = self.apply({"widgets": [add("goal", target=str(n)) for n in range(1, 200)], "add": [card() for _ in range(100)]})
        self.assertEqual(sum(c["type"] == "goal" for c in new), ki.MAX_WIDGETS)
        self.assertEqual(sum(c["type"] == "ki" for c in new), ki.MAX_CARDS)
        self.assertEqual(len(problems), 2)

    def test_a_card_the_server_does_not_know_stays(self):
        cards = [{"id": "z", "type": "from_the_future", "span": 2}, {"id": "k", "type": "ki", "ki": {"kind": "kaputt"}}]
        with mock.patch.object(ki, "_run_model", return_value={"widgets": [add("risk")]}), mock.patch.object(ki, "_reader", lambda: DATA.__getitem__):
            out = ki.ask("risiko", cards)
        self.assertEqual(out["cards"][:2], cards)

    def test_the_request_carries_types_titles_and_field_names_only(self):
        cards = [widget("goal", opts={"target": 87654}), widget("value_chart", opts={"range": "CUSTOM", "from": "2019-03-07", "benchmarks": ["secretfund", "dax"]}),
                 widget("compare", opts={"range": "1Y", "lines": ["Veilchen Inc."]}), stored("a")]
        with mock.patch.object(ki, "_run_model", return_value={"cannot": "x"}) as model, mock.patch.object(ki, "_reader", lambda: DATA.__getitem__):
            ki.ask("etwas", cards, depot="real")
        sent = model.call_args[0][0] + ki.system_prompt()
        for secret in ("87654", "2019-03-07", "secretfund", "Veilchen Inc.", *(p["name"] for p in POS), *(str(p["value"]) for p in POS)):
            self.assertNotIn(secret, sent)
        self.assertIn('"benchmarks": ["dax"]', sent)

    def test_the_list_matches_the_app(self):
        self.assertEqual(set(ki.WIDGETS), set(dashboards.TYPES))
        source = (Path(__file__).parent.parent / "frontend" / "src" / "widgets.jsx").read_text(encoding="utf-8")
        cards = source[source.index("\n  kpis: {"):]
        self.assertEqual({type_ for type_ in ki.WIDGETS if re.search(rf"\n  {type_}: {{[^\n]*(\n    [^\n]*)*realOnly: true", cards)}, set(ki.REAL_ONLY))
        for type_, (_, _, options) in ki.WIDGETS.items():
            entry = re.search(rf"\n  {type_}: {{.*?(?=\n  \w+: {{|\n}};)", cards, re.S).group(0)
            for key in options:
                if key != "benchmarks":   # picked in the chart itself, not in the card's settings
                    self.assertRegex(entry, rf"(sel\('{key}'|key: '{key}'|\b{key}:)", f"{type_}.{key}")

    def test_cancel_ends_only_its_own_request(self):
        proc = mock.Mock()
        with mock.patch.dict(ki._running, id="w1", proc=proc, cancelled=False):
            self.assertFalse(ki.cancel("w2"))
            proc.kill.assert_not_called()
            self.assertTrue(ki.cancel("w1"))
            proc.kill.assert_called_once()


if __name__ == "__main__":
    unittest.main()
