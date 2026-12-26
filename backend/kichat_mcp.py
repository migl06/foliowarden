"""MCP server of the question panel, and of a dashboard wish if the user lets it read values: read-only, it only forwards each call to the running app (ki_chat.tool).

Started for the length of one question or wish. Not the simulation agent's server (mcp_server.py).
"""
import json
import os
import urllib.request

from mcp.server.mcpserver import MCPServer

mcp = MCPServer("depot")


def _call(tool, **args):
    body = json.dumps({"token": os.environ["KICHAT_TOKEN"], "tool": tool, "args": args}).encode()
    req = urllib.request.Request(os.environ["KICHAT_URL"], data=body, headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=90) as res:
        return json.load(res)


@mcp.tool()
def daten(depot: str, tabelle: str, von: str = "", bis: str = "", suche: str = "", sortiere: str = "", absteigend: bool = True,
          limit: int = 20, gruppiere: str = "", lauf: int = 0) -> dict:
    """Zeilen einer Tabelle eines Depots, mit Summen, Minimum, Maximum und Schnitt über alle Treffer.

    von/bis: JJJJ-MM-TT (oder JJJJ-MM). suche: Text, der in der Zeile vorkommen muss. sortiere: Spaltenname.
    gruppiere: "monat", "jahr" oder ein Spaltenname, liefert Summen je Gruppe statt Zeilen. lauf: 0 = aktueller Lauf.
    """
    return _call("daten", depot=depot, tabelle=tabelle, von=von, bis=bis, suche=suche, sortiere=sortiere, absteigend=absteigend,
                 limit=limit, gruppiere=gruppiere, lauf=lauf)


@mcp.tool()
def ueberblick(depot: str, lauf: int = 0) -> dict:
    """Kennzahlen eines Depots; bei ki, regel, live auch Regeln, Statistik, Läufe, Vergleich und letzte Runde."""
    return _call("ueberblick", depot=depot, lauf=lauf)


@mcp.tool()
def anweisungen() -> dict:
    """Die Anweisungen, die der KI-Agent bei jeder Handelsrunde bekommt, im Wortlaut."""
    return _call("anweisungen")


@mcp.tool()
def abfrage(sql: str) -> dict:
    """Eine eigene SELECT-Abfrage (SQLite) über die Tabellen des Datenkatalogs, für Auswertungen, die daten nicht kann.

    Nur lesen, höchstens 100 Zeilen, 2 Sekunden. Bei einem Fehler kommen die Spalten der genannten Tabellen zurück.
    """
    return _call("abfrage", sql=sql)


if __name__ == "__main__":
    mcp.run()
