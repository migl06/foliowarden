// PDF import on the phone: text extraction with pdf.js + the same parsing rules as backend/pdf_parser.py.

const num = (v) => {
  if (!v) return 0;
  const s = String(v).trim();
  if (s.includes('.') && s.includes(',')) return parseFloat(s.replace(/\./g, '').replace(',', '.')) || 0;
  if (s.includes(',')) return parseFloat(s.replace(',', '.')) || 0;
  return parseFloat(s) || 0;
};

export async function extractText(arrayBuffer) {
  const pdfjs = await import('pdfjs-dist');
  const worker = await import('pdfjs-dist/build/pdf.worker.min.mjs?url');
  pdfjs.GlobalWorkerOptions.workerSrc = worker.default;
  const doc = await pdfjs.getDocument({ data: new Uint8Array(arrayBuffer) }).promise;
  const pages = [];
  for (let i = 1; i <= doc.numPages; i++) {
    const tc = await (await doc.getPage(i)).getTextContent();
    let lastY = null, line = '';
    const lines = [];
    for (const it of tc.items) {
      const y = Math.round(it.transform?.[5] ?? 0);
      if (lastY !== null && Math.abs(y - lastY) > 2) { lines.push(line.trim()); line = ''; }
      line += (line && !line.endsWith(' ') ? ' ' : '') + it.str;
      lastY = y;
      if (it.hasEOL) { lines.push(line.trim()); line = ''; lastY = null; }
    }
    if (line.trim()) lines.push(line.trim());
    pages.push(lines.filter(Boolean).join('\n'));
  }
  return pages.join('\n');
}

const first = (text, patterns, flags = 'i') => {
  for (const p of patterns) {
    const m = text.match(new RegExp(p, flags));
    if (m) return m;
  }
  return null;
};

const OTHERS = { 'trade republic': 'Trade Republic', scalable: 'Scalable Capital', comdirect: 'comdirect', consorsbank: 'Consorsbank', flatex: 'Flatex' };  // i18n-ok: names
const brokerOf = (low, plugins) => plugins.find((m) => (m.statements || []).some((word) => low.includes(word)))?.name
  || Object.entries(OTHERS).find(([word]) => low.includes(word))?.[1] || 'Depot';  // i18n-ok: stored as the broker

/** chosen: whose statement it is. Without it the words in the manifests of the installed plugins decide. */
export function parseBrokerDocument(text, filename = '', chosen = null, plugins = []) {
  if (!text?.trim()) return [];
  const low = text.toLowerCase();
  const broker = chosen || brokerOf(low, plugins);
  let type = 'BUY';
  if (['ertragsgutschrift', 'dividendengutschrift', 'ausschüttung', 'dividende'].some((k) => low.includes(k))) type = 'DIVIDEND';
  else if (['wertpapierverkauf', 'verkauf', 'sale'].some((k) => low.includes(k))) type = 'SELL';

  const isinM = text.match(/\b([A-Z]{2}[A-Z0-9]{9}[0-9])\b/);
  if (!isinM) return [];
  const isin = isinM[1].toUpperCase();
  let name = isin;
  for (const p of ['Wertpapierbezeichnung\\s*:?\\s*([^\\n\\r]+)', 'Bezeichnung\\s*:?\\s*([^\\n\\r]+)', 'Gattungsbezeichnung\\s*:?\\s*([^\\n\\r]+)']) {
    const m = text.match(new RegExp(p, 'i'));
    if (m) { const c = m[1].trim().split('  ')[0].trim(); if (c.length > 2) { name = c; break; } }
  }
  if (name === isin) {
    const lines = text.split('\n');
    const idx = lines.findIndex((l) => l.includes(isin));
    const prev = idx > 0 ? lines[idx - 1].trim() : '';
    if (prev.length > 3 && !['depot', 'abrechnung', 'iban', 'bic', 'bank'].some((k) => prev.toLowerCase().includes(k))) name = prev;
  }
  const dateM = first(text, [
    '(?:Ausführungstag|Schlusstag|Handelstag|Ausführungsdatum|Schlussnoten-Datum|Schlusstag/-zeit)\\s*:?\\s*(\\d{2}\\.\\d{2}\\.\\d{4})',
    '(?:Zahltag|Valuta|Handelstag am)\\s*:?\\s*(\\d{2}\\.\\d{2}\\.\\d{4})', '(?:Datum|am)\\s*:?\\s*(\\d{2}\\.\\d{2}\\.\\d{4})']);
  const date = dateM ? dateM[1] : new Date().toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric' });

  let shares = 0, price = 0;
  const ex = text.match(/Ausgeführt:\s*([0-9]+(?:,[0-9]+)?)\s*Stk\.?\s*zu\s*([0-9]+(?:,[0-9]+)?)\s*(?:EUR)?/i);
  if (ex) { shares = num(ex[1]); price = num(ex[2]); }
  if (shares <= 0) {
    const m = first(text, ['(?:Nominale\\s*/\\s*Stück|Nominale\\s*Stück|Nominale|Stück|STK|Stk\\.)\\s*:?\\s*([0-9]+(?:[.,][0-9]+)?)', '([0-9]+(?:[.,][0-9]+)?)\\s*(?:Stück|STK|Stk\\.)']);
    if (m) shares = num(m[1]);
  }
  if (price <= 0) {
    const m = first(text, ['(?:Ausführungskurs|Kurs|Ausführungspreis)\\s*:?\\s*(?:EUR|USD)?\\s*([0-9]+(?:[.,][0-9]+)?)', '(?:zu\\s*(?:EUR|USD)?\\s*([0-9]+(?:[.,][0-9]+)?)\\s*(?:je|pro|Stk|EUR|USD))']);
    if (m) price = num(m[1]);
  }
  const totM = first(text, [
    '(?:Endbetrag zu Ihren Lasten|Zu Ihren Lasten|Ausmachender Betrag|Abrechnungsbetrag|Endbetrag zu Ihren Gunsten|Zu Ihren Gunsten|Endbetrag|Nettobetrag|Kurswert)\\s*:?\\s*(?:EUR|USD)?\\s*([0-9]+(?:[.,][0-9]+)?)',
    '(?:EUR|USD)\\s*([0-9]+(?:[.,][0-9]+)?)\\s*(?:zu Ihren Lasten|zu Ihren Gunsten|Lastschrift)']);
  let total = totM ? num(totM[1]) : 0;
  const feeM = text.match(/(?:Provision\s*\/\s*Entgelt|Provision|Handelsplatzentgelt|Entgelt|Spesen|Transaktionsentgelt)\s*:?\s*(?:EUR|USD)?\s*([0-9]+(?:[.,][0-9]+)?)/i);
  const fees = feeM ? num(feeM[1]) : 0;
  const taxM = text.match(/(?:Kapitalertragsteuer|Abgeltungsteuer|Solidaritätszuschlag|Kirchensteuer|Einbehaltene Steuern)\s*:?\s*(?:EUR|USD)?\s*([0-9]+(?:[.,][0-9]+)?)/i);
  const taxes = taxM ? num(taxM[1]) : 0;
  if (shares > 0 && price > 0 && total <= 0) total = Math.round((shares * price + fees + taxes) * 100) / 100;
  else if (shares > 0 && total > 0 && price <= 0) price = Math.round((total / shares) * 10000) / 10000;
  else if (price > 0 && total > 0 && shares <= 0) shares = Math.round((total / price) * 10000) / 10000;
  if (shares <= 0 && total <= 0) return [];

  let orderNo = null;
  const om = first(text, ['(?:Abrechnung(?:s)?-Nr\\.|Abrechnung\\s+Nr\\.|Auftragsnummer|Auftrags-Nr\\.|Geschäfts-Nr\\.|Order-Nr\\.|Referenz-Nr\\.)\\s*:?\\s*([A-Za-z0-9\\-/._]+)', '(?:Auftragsnummer|Abrechnung)\\s+([A-Za-z0-9\\-/]+)']);
  // a real order/statement number contains digits ("Kauf" from "Abrechnung Kauf" is not one)
  if (om && om[1].trim().length >= 4 && /\d/.test(om[1]) && !om[1].toLowerCase().startsWith('ausführung')) orderNo = `${broker}-${om[1].trim()}`;
  if (!orderNo) orderNo = `${broker}-${isin}-${date.replace(/\./g, '')}-${Math.round(shares * 1000)}`;
  return [{ broker, isin, name, type, shares: Math.round(shares * 1e5) / 1e5, price: Math.round(price * 1e4) / 1e4, total_amount: Math.round(total * 100) / 100,
    fees: Math.round(fees * 100) / 100, taxes: Math.round(taxes * 100) / 100, order_no: orderNo, date, source_file: filename || `${broker} PDF-Abrechnung` }];
}
