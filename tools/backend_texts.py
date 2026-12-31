"""German texts still written into the backend instead of frontend/src/locales (docs/translating.md).

    python tools/backend_texts.py            {file: count} as JSON, for tests/test_i18n.py
    python tools/backend_texts.py list <file>

Not counted: docstrings, log and print lines, data (dict keys, comparisons), lines with "# i18n-ok" and the files of the frozen
simulation and of the AI tools: what an AI reads there stays as it is.
"""
import ast
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BACKEND = os.path.join(ROOT, "backend")
# read or written by the simulation's AI, or by the tools of shared AI access
FROZEN = {"simulation.py", "sim_agent.py", "sim_bot.py", "sim_watch.py", "sim_wake.py", "rulebook.py", "market_calendar.py",
          "mcp_server.py", "universe.py", "demo.py"}
GERMAN = re.compile(r"[äöüÄÖÜß„“]|\b(?:der|die|das|und|oder|nicht|kein|keine|ist|sind|mit|von|auf|noch|bitte|wird|wurde|fehlt|fehlgeschlagen"
                    r"|Fehler|Lade|Daten|Kurs|Depot|unbekannt|ung.ltig|abgebrochen|Sonstige|Bereit|Aktie|Kauf|Verkauf|Halten|heute|Tage)\b", re.I)
LOGS = {"debug", "info", "warning", "error", "exception", "critical", "print", "log", "log_sync"}


def _skipped(tree):
    """Nodes whose texts nobody sees or that are identifiers."""
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body:
            first = node.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant):
                out.add(first.value)
        elif isinstance(node, ast.Call):
            name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
            if name in LOGS or name in ("compile", "add_argument", "get_setting", "execute", "getLogger", "locator", "evaluate") or name in ("search", "match", "fullmatch", "sub", "findall"):
                out.update(ast.walk(node))
        elif isinstance(node, (ast.Compare, ast.Subscript)):
            out.update(ast.walk(node))
        elif isinstance(node, ast.Dict):
            for k in node.keys:
                if k is not None:
                    out.update(ast.walk(k))
    return out


def texts(path):
    with open(path, encoding="utf-8") as f:
        source = f.read()
    lines, tree = source.splitlines(), ast.parse(source)
    skip, found = _skipped(tree), []
    inside = {id(c) for n in ast.walk(tree) if isinstance(n, ast.JoinedStr) for c in ast.walk(n) if c is not n}
    for node in ast.walk(tree):
        if node in skip or id(node) in inside:
            continue
        if isinstance(node, ast.JoinedStr):
            text = "".join(p.value if isinstance(p, ast.Constant) else "{}" for p in node.values)
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            text = node.value
        else:
            continue
        if GERMAN.search(text) and "i18n-ok" not in " ".join(lines[node.lineno - 1:node.end_lineno]):
            found.append((node.lineno, " ".join(text.split())))
    return sorted(found)


def count():
    out = {}
    for folder, _, files in os.walk(BACKEND):
        for name in files:
            rel = os.path.relpath(os.path.join(folder, name), BACKEND).replace(os.sep, "/")
            if name.endswith(".py") and name not in FROZEN and (n := len(texts(os.path.join(folder, name)))):
                out[rel] = n
    return dict(sorted(out.items()))


if __name__ == "__main__":
    if sys.argv[1:2] == ["list"]:
        for line, text in texts(sys.argv[2]):
            print(f"{line}: {text}")
    else:
        print(json.dumps(count(), indent=1, ensure_ascii=False))
