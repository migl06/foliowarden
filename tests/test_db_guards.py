import sqlite3

import database
import main
from tests.support import TempDb


def pos(isin, name, shares=1.0, broker="x"):
    return {"isin": isin, "symbol": isin, "name": name, "shares": shares, "buy_price": 10.0, "current_price": 11.0}


class ReplacePositionsTests(TempDb):
    def test_replaces_only_the_given_broker(self):
        database.replace_positions("Beispielbank", [pos("A", "A")])
        database.replace_positions("Musterbroker", [pos("B", "B")])
        database.replace_positions("Beispielbank", [pos("C", "C"), pos("D", "D")])
        got = {(p["broker"], p["isin"]) for p in database.get_positions()}
        self.assertEqual(got, {("Beispielbank", "C"), ("Beispielbank", "D"), ("Musterbroker", "B")})

    def test_failure_in_the_middle_keeps_the_old_positions(self):
        database.replace_positions("Beispielbank", [pos("A", "A"), pos("B", "B")])
        broken = pos("Z", None)           # name NOT NULL -> fails on the second row, after the delete
        with self.assertRaises(sqlite3.Error):
            database.replace_positions("Beispielbank", [pos("C", "C"), broken])
        self.assertEqual({p["isin"] for p in database.get_positions()}, {"A", "B"})

    def test_empty_answer_never_wipes_the_depot(self):
        database.replace_positions("Beispielbank", [pos("A", "A")])
        with self.assertRaises(ValueError):
            database.replace_positions("Beispielbank", [])
        self.assertEqual(len(database.get_positions()), 1)

    def test_values_the_sync_does_not_deliver_are_kept(self):
        database.replace_positions("Beispielbank", [{**pos("A", "A"), "current_price": 50.0}])
        database.replace_positions("Beispielbank", [{**pos("A", "A"), "current_price": None}])
        self.assertEqual(database.get_positions()[0]["current_price"], 50.0)

    def test_clear_all_needs_explicit_confirmation(self):
        self.seed_depot()
        with self.assertRaises(PermissionError):
            database.clear_all_positions()
        self.assertTrue(database.get_positions())


class JsonSafetyTests(TempDb):
    def test_nan_becomes_null_instead_of_an_error(self):
        out = main.SafeJSONResponse({"a": float("nan"), "b": [1.5, float("inf")], "c": {"d": float("-inf")}}).body
        self.assertEqual(out, b'{"a":null,"b":[1.5,null],"c":{"d":null}}')

    def test_endpoint_with_nan_answers_200(self):
        from fastapi.testclient import TestClient
        main.app.add_api_route("/api/_nan_probe", lambda: {"points": [{"value": float("nan"), "ok": 1}]}, methods=["GET"])
        main.app.router.routes.insert(0, main.app.router.routes.pop())   # in front of the catch-all page route
        r = TestClient(main.app, base_url="http://localhost").get("/api/_nan_probe")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"points": [{"value": None, "ok": 1}]})

    def test_health_endpoint(self):
        from fastapi.testclient import TestClient
        self.seed_depot()
        r = TestClient(main.app, base_url="http://localhost").get("/api/health")
        self.assertEqual(r.status_code, 200)
        self.assertIn("problems", r.json())
