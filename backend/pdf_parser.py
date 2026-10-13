import re
import os
import io
import logging
from datetime import datetime
import pypdf

from database import add_transaction, get_connection

logger = logging.getLogger(__name__)

def parse_german_float(val_str):
    if not val_str:
        return 0.0
    val_str = str(val_str).strip()
    if '.' in val_str and ',' in val_str:
        return float(val_str.replace('.', '').replace(',', '.'))
    if ',' in val_str:
        return float(val_str.replace(',', '.'))
    try:
        return float(val_str)
    except Exception:
        return 0.0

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

def parse_broker_document(text, filename=""):
    """
    Parses German broker trade confirmations, ETF savings plans, and dividend PDFs.
    Primary focus: Beispielbank-DiBa Wertpapierabrechnungen & Sparplan-Ausführungen.
    Also supports: Baader Bank (musterbroker / Scalable), Trade Republic, comdirect.
    """
    if not text or not text.strip():
        return []

    # 1. Detect Broker
    broker = "Beispielbank"
    text_lower = text.lower()
    if "baader bank" in text_lower or "musterbroker" in text_lower:
        broker = "musterbroker"
    elif "trade republic" in text_lower:
        broker = "Trade Republic"
    elif "scalable" in text_lower:
        broker = "Scalable Capital"
    elif "comdirect" in text_lower:
        broker = "comdirect"
    elif "consorsbank" in text_lower:
        broker = "Consorsbank"
    elif "flatex" in text_lower:
        broker = "Flatex"
    elif "bank" in text_lower or "beispielbank" in text_lower or "direkt-depot" in text_lower:
        broker = "Beispielbank"

    # 2. Detect Transaction Type
    tx_type = "BUY"
    if any(k in text_lower for k in ["ertragsgutschrift", "dividendengutschrift", "ausschüttung", "dividende"]):
        tx_type = "DIVIDEND"
    elif any(k in text_lower for k in ["wertpapierverkauf", "verkauf", "sale"]):
        tx_type = "SELL"
    elif any(k in text_lower for k in ["wertpapierkauf", "kauf", "sparplan", "ausführung", "order"]):
        tx_type = "BUY"

    # 3. Detect ISIN & WKN
    isin = None
    isin_match = re.search(r'\b([A-Z]{2}[A-Z0-9]{9}[0-9])\b', text)
    if isin_match:
        isin = isin_match.group(1).upper()

    if not isin:
        logger.warning(f"Could not find ISIN in document {filename}")
        return []

    wkn = ""
    wkn_match = re.search(r'(?:WKN|Wertpapier-Kenn-Nr\.?)\s*:?\s*([A-Z0-9]{6})\b', text, re.IGNORECASE)
    if wkn_match:
        wkn = wkn_match.group(1).upper()

    # 4. Detect Instrument Name
    name = isin
    name_patterns = [
        r'Wertpapierbezeichnung\s*:?\s*([^\n\r]+)',
        r'Bezeichnung\s*:?\s*([^\n\r]+)',
        r'Gattungsbezeichnung\s*:?\s*([^\n\r]+)'
    ]
    for pat in name_patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            clean_name = m.group(1).strip()
            # Stop at next header or metadata if any
            clean_name = clean_name.split("  ")[0].strip()
            if len(clean_name) > 2:
                name = clean_name
                break

    if name == isin:
        # Fallback: search lines near ISIN
        lines = text.splitlines()
        for idx, line in enumerate(lines):
            if isin in line and idx > 0:
                prev_line = lines[idx - 1].strip()
                if len(prev_line) > 3 and not any(kw in prev_line.lower() for kw in ["depot", "abrechnung", "iban", "bic", "bank"]):
                    name = prev_line
                    break

    # 5. Detect Execution Date
    date_str = datetime.now().strftime("%d.%m.%Y")
    date_patterns = [
        r'(?:Ausführungstag|Schlusstag|Handelstag|Ausführungsdatum|Schlussnoten-Datum|Schlusstag/-zeit)\s*:?\s*(\d{2}\.\d{2}\.\d{4})',
        r'(?:Zahltag|Valuta|Handelstag am)\s*:?\s*(\d{2}\.\d{2}\.\d{4})',
        r'(?:Datum|am)\s*:?\s*(\d{2}\.\d{2}\.\d{4})'
    ]
    for pat in date_patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            date_str = m.group(1)
            break

    # 6. Detect Shares (Stück) & Price (Kurs)
    shares = 0.0
    price = 0.0

    # Specific Beispielbank pattern: "Ausgeführt: 1,23456 Stk. zu 123,45678 EUR"
    exec_match = re.search(r'Ausgeführt:\s*([0-9]+(?:,[0-9]+)?)\s*Stk\.?\s*zu\s*([0-9]+(?:,[0-9]+)?)\s*(?:EUR)?', text, re.IGNORECASE)
    if exec_match:
        shares = parse_german_float(exec_match.group(1))
        price = parse_german_float(exec_match.group(2))

    if shares <= 0:
        shares_patterns = [
            r'(?:Nominale\s*/\s*Stück|Nominale\s*Stück|Nominale|Stück|STK|Stk\.)\s*:?\s*([0-9]+(?:[.,][0-9]+)?)',
            r'([0-9]+(?:[.,][0-9]+)?)\s*(?:Stück|STK|Stk\.)'
        ]
        for pat in shares_patterns:
            m = re.search(pat, text, re.IGNORECASE)
            if m:
                shares = parse_german_float(m.group(1))
                if shares > 0:
                    break

    if price <= 0:
        price_patterns = [
            r'(?:Ausführungskurs|Kurs|Ausführungspreis)\s*:?\s*(?:EUR|USD)?\s*([0-9]+(?:[.,][0-9]+)?)',
            r'(?:zu\s*(?:EUR|USD)?\s*([0-9]+(?:[.,][0-9]+)?)\s*(?:je|pro|Stk|EUR|USD))'
        ]
        for pat in price_patterns:
            m = re.search(pat, text, re.IGNORECASE)
            if m:
                price = parse_german_float(m.group(1))
                if price > 0:
                    break

    # 7. Detect Total Amount (Endbetrag)
    total_amount = 0.0
    total_patterns = [
        r'(?:Endbetrag zu Ihren Lasten|Zu Ihren Lasten|Ausmachender Betrag|Abrechnungsbetrag|Endbetrag zu Ihren Gunsten|Zu Ihren Gunsten|Endbetrag|Nettobetrag|Kurswert)\s*:?\s*(?:EUR|USD)?\s*([0-9]+(?:[.,][0-9]+)?)',
        r'(?:EUR|USD)\s*([0-9]+(?:[.,][0-9]+)?)\s*(?:zu Ihren Lasten|zu Ihren Gunsten|Lastschrift)'
    ]
    for pat in total_patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            total_amount = parse_german_float(m.group(1))
            if total_amount > 0:
                break

    # 8. Fees & Taxes
    fees = 0.0
    fees_match = re.search(r'(?:Provision\s*/\s*Entgelt|Provision|Handelsplatzentgelt|Entgelt|Spesen|Transaktionsentgelt)\s*:?\s*(?:EUR|USD)?\s*([0-9]+(?:[.,][0-9]+)?)', text, re.IGNORECASE)
    if fees_match:
        fees = parse_german_float(fees_match.group(1))

    taxes = 0.0
    tax_match = re.search(r'(?:Kapitalertragsteuer|Abgeltungsteuer|Solidaritätszuschlag|Kirchensteuer|Einbehaltene Steuern)\s*:?\s*(?:EUR|USD)?\s*([0-9]+(?:[.,][0-9]+)?)', text, re.IGNORECASE)
    if tax_match:
        taxes = parse_german_float(tax_match.group(1))

    # 9. Consistency / Fallbacks
    if shares > 0 and price > 0 and total_amount <= 0:
        total_amount = round(shares * price + fees + taxes, 2)
    elif shares > 0 and total_amount > 0 and price <= 0:
        price = round(total_amount / shares, 4)
    elif price > 0 and total_amount > 0 and shares <= 0:
        shares = round(total_amount / price, 4)

    if shares <= 0 and total_amount <= 0:
        logger.warning(f"Could not determine valid shares or amount for {isin} in {filename}")
        return []

    # 10. Order / Abrechnungs-Nr.
    order_no = None
    order_patterns = [
        r'(?:Abrechnung(?:s)?-Nr\.|Abrechnung\s+Nr\.|Auftragsnummer|Auftrags-Nr\.|Geschäfts-Nr\.|Order-Nr\.|Referenz-Nr\.)\s*:?\s*([A-Za-z0-9\-\/\.\_]+)',
        r'(?:Auftragsnummer|Abrechnung)\s+([A-Za-z0-9\-\/]+)'
    ]
    for pat in order_patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            clean_ord = m.group(1).strip()
            # a real order/statement number contains digits ("Kauf" from "Abrechnung Kauf" is not one)
            if len(clean_ord) >= 4 and re.search(r'\d', clean_ord) and not clean_ord.lower().startswith("ausführung"):
                order_no = f"{broker}-{clean_ord}"
                break

    if not order_no:
        clean_d = date_str.replace(".", "")
        order_no = f"{broker}-{isin}-{clean_d}-{int(shares * 1000)}"

    tx_record = {
        "broker": broker,
        "isin": isin,
        "name": name,
        "type": tx_type,
        "shares": round(shares, 5),
        "price": round(price, 4),
        "total_amount": round(total_amount, 2),
        "fees": round(fees, 2),
        "taxes": round(taxes, 2),
        "order_no": order_no,
        "date": date_str,
        "source_file": os.path.basename(filename) if filename else f"{broker} PDF-Abrechnung"
    }

    return [tx_record]

def import_pdf_document(pdf_source, filename=""):
    """
    Parses a PDF document, stores the parsed transaction(s) into database,
    and replaces any FinTS placeholder start-lots for the affected ISIN.
    """
    text = extract_text_from_pdf(pdf_source)
    transactions = parse_broker_document(text, filename=filename)

    if not transactions:
        return {
            "success": False,
            "message": f"Keine Wertpapierabrechnung in '{filename}' erkannt.",
            "transactions": []
        }

    imported = []
    for tx in transactions:
        add_transaction(tx)
        imported.append(tx)

        # If a real PDF transaction is imported for this ISIN, clean up synthetic FinTS startbestand
        try:
            conn = get_connection()
            conn.execute(
                "DELETE FROM transactions WHERE broker = ? AND order_no = ? AND isin = ?",
                (tx["broker"], f"Beispielbank-{tx['isin']}", tx["isin"])
            )
            conn.commit()
            conn.close()
        except Exception as e:
            logger.debug(f"Placeholder cleanup error: {e}")

    return {
        "success": True,
        "message": f"{len(imported)} Buchung(en) aus '{os.path.basename(filename) or 'PDF'}' erfolgreich importiert.",
        "count": len(imported),
        "transactions": imported
    }

def scan_and_import_pdf_directory(directory_path="pdf_uploads"):
    """
    Scans a directory for PDF files and imports all contained broker transactions.
    """
    if not os.path.exists(directory_path):
        os.makedirs(directory_path, exist_ok=True)
        return {"total_files": 0, "imported_count": 0, "results": []}

    results = []
    imported_count = 0
    pdf_files = [f for f in os.listdir(directory_path) if f.lower().endswith(".pdf")]

    for f in pdf_files:
        full_path = os.path.join(directory_path, f)
        try:
            res = import_pdf_document(full_path, filename=f)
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
