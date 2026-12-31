import io
import json
import logging
import math
import os
import re
import threading
import unicodedata
from datetime import datetime
import pypdf

import paths
import plugins
import sealed
from i18n import t
from database import _tx_date_key, add_transaction, correct_transaction, get_connection

logger = logging.getLogger(__name__)
_storing = threading.Lock()      # uploads run in threads: looking for the old booking and storing belong together

RULES_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "frontend", "src", "local", "pdfRules.json")
with open(RULES_FILE, encoding="utf-8") as _f:
    RULES = json.load(_f)      # the phone reads the same patterns (frontend/src/local/pdf.js)


class StatementError(ValueError):
    """Why a statement is refused: key of the text for the user."""

    def __init__(self, key):
        super().__init__(key)
        self.key = key


def _regex(pattern, flags=re.IGNORECASE):
    while re.search(r"<[a-z_]+>", pattern):
        pattern = re.sub(r"<([a-z_]+)>", lambda m: RULES["parts"][m[1]], pattern)
    return re.compile(pattern, flags)


def parse_german_number(text):
    """1.234,56 and 1.234 are thousands, 0.123 and 12.5 decimals. None: not a number written the German way."""
    text, rules = str(text or "").strip(), RULES["numbers"]
    if re.search(rules["comma"], text):
        text = text.replace(".", "").replace(",", ".")
    elif re.search(rules["thousands"], text):
        text = text.replace(".", "")
    elif not re.search(rules["point"], text):
        return None
    value = float(text)
    return value if value <= 1e12 else None


def extract_text_from_pdf(pdf_source):
    """
    Extracts all text lines from a PDF file path or bytes buffer.
    """
    if isinstance(pdf_source, (bytes, bytearray)):
        stream = io.BytesIO(pdf_source)
    elif isinstance(pdf_source, str) and os.path.exists(pdf_source):
        stream = open(pdf_source, "rb")
    elif hasattr(pdf_source, "read"):
        stream = pdf_source
    else:
        raise ValueError("Invalid PDF source provided.")

    try:
        reader = pypdf.PdfReader(stream)
        pages_text = []
        for page in reader.pages:
            t = page.extract_text()
            if t:
                pages_text.append(t)
        return "\n".join(pages_text)
    finally:
        if isinstance(pdf_source, str) and hasattr(stream, "close"):
            stream.close()

OTHERS = {"trade republic": "Trade Republic", "scalable": "Scalable Capital", "comdirect": "comdirect", "consorsbank": "Consorsbank",
          "flatex": "Flatex"}


def _broker_of(text_lower):
    for m in plugins.installed():
        if any(word in text_lower for word in m.get("statements") or []):
            return m["name"]
    return next((name for word, name in OTHERS.items() if word in text_lower), "Depot")  # i18n-ok: stored as the broker


def _rounded(value, digits):
    return math.floor(value * 10 ** digits + 0.5) / 10 ** digits       # like the phone, round() differs at .5


def _clean(text):
    text = re.sub(r"[\u00ad\ufeff\u200b]", "", unicodedata.normalize("NFC", text or ""))
    text = re.sub(r"[^\S\n]", " ", re.sub(r"\r\n?", "\n", text))
    return re.sub(r" *\n[ \n]*", "\n", re.sub(r" {3,}", "  ", text)).strip()


def _kinds(text):
    found = [kind for kind, pattern in RULES["kinds"].items() if _regex(pattern).search(text)]
    return found or (["BUY"] if _regex(RULES["plan"]).search(text) else [])


def _is_title(line):
    """Nothing but words of a title: "Wertpapierabrechnung Kauf", not a sentence that mentions a sale."""
    rest = _regex(RULES["plan"]).sub(" ", line)
    for pattern in RULES["kinds"].values():
        rest = _regex(pattern).sub(" ", rest)
    return bool(_kinds(line)) and all(w.lower() in RULES["title_words"] for w in _regex("<letter>+").findall(rest))


def _type_of(text, isin_at, name):
    """BUY, SELL or DIVIDEND from the title or the head, never from the small print."""
    end = _regex(RULES["head_end"]).search(text)
    head = text[:min(isin_at, end.start() if end else isin_at)]
    if _regex(RULES["cancelled"]).search(head):
        raise StatementError("pdf.cancelled")
    titles = lambda part: _kinds("\n".join(line for line in part.split("\n") if _is_title(line)))
    kinds = titles(head) or _kinds(head.replace(name, " ")) or titles(text)
    if len(kinds) != 1:
        raise StatementError("pdf.kind")
    return kinds[0]


def _name_of(text, isin):
    for pattern in RULES["names"]:
        m = _regex(pattern).search(text)
        name = m[1].strip().split("  ")[0].strip() if m else ""
        if len(name) > 2:
            return name
    lines = text.split("\n")
    at = next(i for i, line in enumerate(lines) if isin in line)
    before = lines[at - 1].strip() if at else ""
    return before if len(before) > 3 and not any(w in before.lower() for w in RULES["not_a_name"]) else isin


def _date_of(text):
    for pattern in RULES["dates"]:
        for m in _regex(pattern).finditer(text):
            try:
                datetime.strptime(m[1], "%d.%m.%Y")
                return m[1]
            except ValueError:
                continue
    raise StatementError("pdf.no_date")


def _amounts(text, pattern):
    """[(value or None if unreadable, True: euro, False: another currency, None: not said)] of every match."""
    out = []
    for m in _regex(pattern).finditer(text):
        before, number, *after = m.groups()
        if re.search(RULES["numbers"]["date"], number):
            continue
        value, currency = parse_german_number(number), before or next((c for c in after if c), None)
        euro = None if not currency else currency.upper() in ("EUR", "€")
        if euro is False:       # "USD 110,00 EUR 100,00"
            also = _regex(RULES["euro"]).search(text[m.end(2):].split("\n")[0])
            if also:
                value, euro = parse_german_number(also[1] or also[2]), True
        out.append((value, euro))
    return out


def _first(found, only_euro):
    """The first usable amount, 0 if there is none. One that cannot be read is no reason to guess."""
    usable = [value for value, euro in found if euro or (euro is None and not only_euro)]
    value = next((v for v in usable if v), 0.0)
    if not value and None in usable:
        raise StatementError("pdf.number")
    return value


def _is_foreign(text, found):
    if any(euro is False for _, euro in found) or _regex(RULES["exchange_rate"]).search(text):
        return True
    return any(m[1].upper() not in ("EUR", "€") for p in RULES["foreign"] for m in _regex(p).finditer(text))


def _taxes_of(text, foreign, explains):
    """Capital gains tax, solidarity surcharge and church tax added up; the same tax with the same amount counts once. If another way
    to count explains the final amount (explains), that one is right: only the first of each, as a sum of the year may follow, or
    each one, as two owners pay the same. Below zero: the bank paid tax back."""
    def of(pattern):
        found = _amounts(text, pattern)
        _first(found, foreign)
        return [value for value, euro in found if value and (euro or (euro is None and not foreign))]

    rules = RULES["taxes"]
    (capital, *others), flat, whole = [of(p) for p in rules["parts"]], of(rules["flat"]), of(rules["sum"])
    ways = [(count(capital) or count(flat)) + sum(map(count, others)) or count(whole)
            for count in (lambda v: sum(dict.fromkeys(v)), lambda v: sum(v[:1]), sum)]
    return next((x for x in (*ways, *(-w for w in ways)) if x and explains(x)), ways[0])


def _written_with_point(text, value):
    """Whether the text has this number as 1.234, which may also be a little more than one."""
    return 1000 <= value < 1e6 and value % 1 == 0 and bool(
        re.search(rf"(?<![0-9.,]){int(value) // 1000}\.{int(value) % 1000:03d}(?![0-9]|[.,][0-9])", text))


def _in_scale(text, shares, price, value):
    """(shares, price). 1.234 means thousands, unless only the decimal reading comes near the amount paid."""
    near = lambda s, p: 0.5 < s * p / value < 2
    if shares and price and value and not near(shares, price):
        if _written_with_point(text, shares) and near(shares / 1000, price):
            return shares / 1000, price
        if _written_with_point(text, price) and near(shares, price / 1000):
            return shares, price / 1000
    return shares, price


def _order_no_of(text):
    for pattern in RULES["order"]:
        m = _regex(pattern).search(text)
        # a real order/statement number contains digits ("Kauf" from "Abrechnung Kauf" is not one)
        if m and len(m[1]) >= 4 and re.search("[0-9]", m[1]):
            return m[1]
    return None


def parse_broker_document(text, filename="", broker=None):
    """
    Parses German broker trade confirmations, ETF savings plans, and dividend PDFs. Raises StatementError with the reason
    when something needed is missing or not clear: nothing is guessed.
    broker: whose statement it is. Without it the words of the installed plugins decide ("statements" in their manifest).
    """
    text = _clean(text)
    broker = broker or _broker_of(text.lower())
    isin_match = _regex(RULES["isin"], 0).search(text)
    if not isin_match:
        raise StatementError("pdf.unknown")
    isin = isin_match[1]
    name = _name_of(text, isin)
    tx_type = _type_of(text, isin_match.start(), name)
    date_str = _date_of(text)

    found = {k: [_amounts(text, p) for p in RULES[k]] for k in ("price", "total", "market_value")}
    foreign = _is_foreign(text, [x for lists in found.values() for one in lists for x in one])
    price, total, market_value = (next((v for v in (_first(one, foreign) for one in found[k]) if v), 0.0) for k in found)
    shares = 0.0
    for pattern in RULES["shares"]:
        numbers = [m[1] for m in _regex(pattern).finditer(text) if not re.search(RULES["numbers"]["date"], m[1])]
        shares = shares or _first([(parse_german_number(n), None) for n in numbers], False)

    shares, price = _in_scale(text, shares, price, market_value or total)

    bare = text
    for pattern in RULES["rates"]:
        bare = _regex(pattern).sub("", bare)
    fees = _first(_amounts(bare, RULES["fees"][0]), foreign)
    gross, sign = market_value or shares * price, 1 if tx_type == "BUY" else -1
    taxes = _taxes_of(bare, foreign, lambda x: gross and total and abs(gross + sign * (fees + x) - total) < 0.02)

    # What is missing follows from the rest: a purchase costs fees and taxes on top, everything else is paid out without them
    costs = fees + taxes if tx_type == "BUY" else -fees - taxes
    if not total and not market_value:
        if foreign:
            raise StatementError("pdf.no_euro")
        total = max(shares * price + costs, 0.0)
    value = market_value or (total - costs if total > costs else total)
    total = total or market_value
    if not price and shares:
        price = value / shares
    elif not shares and price and tx_type != "DIVIDEND":
        shares = _rounded(value / price, 4)
    if total <= 0 or (tx_type != "DIVIDEND" and _rounded(shares, 5) <= 0):
        raise StatementError("pdf.no_amount")

    number = _order_no_of(text) or f"{isin}-{date_str.replace('.', '')}-{int(shares * 1000)}"
    return [{
        "broker": broker,
        "isin": isin,
        "name": name,
        "type": tx_type,
        "shares": _rounded(shares, 5),
        "price": _rounded(price, 4),
        "total_amount": _rounded(total, 2),
        "fees": _rounded(fees, 2),
        "taxes": _rounded(taxes, 2),
        "order_no": f"{broker}-{number}",
        "date": date_str,
        "source_file": os.path.basename(filename) if filename else f"{broker} PDF-Abrechnung"
    }]


def earlier_reading(text):
    """(type, shares) as earlier versions read this statement. What they stored has these, right or wrong."""
    text, rules = _clean(text), RULES["earlier"]
    number = lambda s: float(s.replace(".", "").replace(",", ".") if "." in s and "," in s else s.replace(",", "."))
    first = lambda kind: next((v for v in (number(m[1]) for m in (_regex(p).search(text) for p in rules[kind]) if m) if v > 0), 0.0)
    low, both = text.lower(), _regex(rules["in_one"]).search(text)
    tx_type = "DIVIDEND" if any(w in low for w in rules["dividend"]) else "SELL" if any(w in low for w in rules["sale"]) else "BUY"
    shares, price = (number(both[1]), number(both[2])) if both else (0.0, 0.0)
    shares, price = shares or first("shares"), price or first("price")
    return tx_type, round(shares or (first("total") / price if price else 0.0), 4 if not shares else 5)


def stored_row(rows, tx, earlier=None):
    """
    The stored booking this statement belongs to, or None for a new one. The made-up order number holds the number of shares,
    which earlier versions could read wrongly: then the only booking of the same file, stock, broker and day is meant. With
    `earlier` (earlier_reading) only one that says what they read, as banks give different statements the same file name.
    Raises StatementError if a plugin fetched the booking or several could be meant.
    """
    made_up = re.compile(re.escape(f"{tx['broker']}-{tx['isin']}-") + r"[0-9]{8}-[0-9]+(?:-[A-Z]+)?")
    made = lambda r: bool(made_up.fullmatch(r["order_no"] or ""))
    file = tx["source_file"]
    no_name = f"{tx['broker']} PDF-Abrechnung"  # i18n-ok: how it is stored

    def of_plugin(r):       # a plugin stores "<broker> <source>", a statement the name of its file
        source, own = r["source_file"] or "", (r["order_no"] or "").startswith(f"{tx['broker']}-")
        return source.startswith(f"{tx['broker']} ") and not made(r) and not (own and source in (file, no_name))

    def same(r):
        alike = r["type"] == tx["type"] and abs(r["shares"] - tx["shares"]) < 1e-6 and _tx_date_key(r["date"]) == _tx_date_key(tx["date"])
        if r["order_no"] == tx["order_no"]:     # bought and sold as many on one day: the same made-up number twice
            return not made(tx) or r["type"] == tx["type"] or (r["source_file"] == file and (not earlier or r["type"] == earlier[0]))
        return alike and (not r["order_no"] or (made(r) and made(tx)))

    rows = [r for r in rows if r["broker"] == tx["broker"] and r["isin"] == tx["isin"]]
    found = sorted((r for r in rows if same(r)), key=lambda r: (r["order_no"] != tx["order_no"], r["source_file"] != file))
    if not found and made(tx) and file != no_name:
        found = [r for r in rows if made(r) and r["source_file"] == file and _tx_date_key(r["date"]) == _tx_date_key(tx["date"])
                 and (not earlier or (abs(r["shares"] - earlier[1]) < 1e-4 and (r["type"] == earlier[0] or abs(r["shares"] - tx["shares"]) > 1e-6)))]
        if len(found) > 1:
            raise StatementError("pdf.several")
    if found and of_plugin(found[0]):
        raise StatementError("pdf.known")
    return found[0] if found else None


def _store(tx, earlier):
    conn = get_connection()
    try:
        rows = [dict(r) for r in conn.execute("SELECT * FROM transactions WHERE broker = ? AND isin = ? ORDER BY id", (tx["broker"], tx["isin"]))]
    finally:
        conn.close()
    row = stored_row(rows, tx, earlier)
    if row:
        correct_transaction(row["id"], tx)
        return
    if any(r["order_no"] == tx["order_no"] for r in rows):
        tx["order_no"] += f"-{tx['type']}"
    add_transaction(tx)


def import_pdf_document(pdf_source, filename="", broker=None):
    """
    Parses a PDF document, stores the parsed transaction(s) into database,
    and replaces any FinTS placeholder start-lots for the affected ISIN.
    """
    shown = os.path.basename(filename or "") or "PDF"
    text = extract_text_from_pdf(pdf_source)
    try:
        transactions = parse_broker_document(text, filename=filename, broker=broker)
        with _storing:
            for tx in transactions:
                _store(tx, earlier_reading(text))
    except StatementError as e:
        return {"success": False, "filename": shown, "message": t(e.key, name=shown), "transactions": []}

    for tx in transactions:
        # If a real PDF transaction is imported for this ISIN, clean up synthetic FinTS startbestand
        try:
            conn = get_connection()
            conn.execute(
                "DELETE FROM transactions WHERE broker = ? AND order_no = ? AND isin = ?",
                (tx["broker"], f"{tx['broker']}-{tx['isin']}", tx["isin"])
            )
            conn.commit()
            conn.close()
        except Exception as e:
            logger.debug(f"Placeholder cleanup error: {e}")

    return {
        "success": True,
        "message": t("pdf.imported_from", n=len(transactions), name=shown),
        "count": len(transactions),
        "transactions": transactions
    }

def scan_and_import_pdf_directory(directory_path):
    """
    Scans a directory for PDF files and imports all contained broker transactions.
    """
    if not os.path.exists(directory_path):
        paths.ensure_dir(directory_path)
        return {"total_files": 0, "imported_count": 0, "results": []}

    results = []
    imported_count = 0
    pdf_files = [f for f in os.listdir(directory_path) if f.lower().endswith(".pdf")]

    for f in pdf_files:
        full_path = os.path.join(directory_path, f)
        try:
            res = import_pdf_document(sealed.read(full_path, sealed.DOCUMENT), filename=f)
            results.append(res)
            if res.get("success"):
                imported_count += res.get("count", 0)
        except Exception as e:
            logger.error(f"Error processing PDF {f}: {e}")
            results.append({"success": False, "filename": f, "message": str(e)})

    return {
        "total_files": len(pdf_files),
        "imported_count": imported_count,
        "results": results
    }
