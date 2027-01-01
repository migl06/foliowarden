// PDF import on the phone: text extraction with pdf.js + the same parsing as backend/pdf_parser.py,
// with the same patterns. tests/pdf_statements.json holds both to the same results.
import RULES from './pdfRules.json' with { type: 'json' };
import { fromBroker, rounded } from './converted';
import { EURO, known, unit } from '../currency.js';

/** Why a statement is refused: key of the text for the user and its values. `needs`: it can be read with the rates of this currency. */
export class StatementError extends Error {
  constructor(key, needs = null, values = {}) { super(key); Object.assign(this, { key, needs, values }); }
}

const regex = (pattern, flags = 'gi') => {
  while (/<[a-z_]+>/.test(pattern)) pattern = pattern.replace(/<([a-z_]+)>/g, (_, part) => RULES.parts[part]);
  return new RegExp(pattern, flags);
};
const has = (text, pattern) => regex(pattern, 'i').test(text);
const refuse = (...why) => { throw new StatementError(...why); };

/** 1.234,56 and 1.234 are thousands, 0.123 and 12.5 decimals. null: not a number written the German way. */
export function germanNumber(text) {
  let s = String(text ?? '').trim();
  if (has(s, RULES.numbers.comma)) s = s.replace(/\./g, '').replace(',', '.');
  else if (has(s, RULES.numbers.thousands)) s = s.replace(/\./g, '');
  else if (!has(s, RULES.numbers.point)) return null;
  const value = Number(s);
  return value <= 1e12 ? value : null;
}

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

const OTHERS = { 'trade republic': 'Trade Republic', scalable: 'Scalable Capital', comdirect: 'comdirect', consorsbank: 'Consorsbank', flatex: 'Flatex' };  // i18n-ok: names
const brokerOf = (low, plugins) => plugins.find((m) => (m.statements || []).some((word) => low.includes(word)))?.name
  || Object.entries(OTHERS).find(([word]) => low.includes(word))?.[1] || 'Depot';  // i18n-ok: stored as the broker

const clean = (text) => (text || '').normalize('NFC').replace(/[\u00ad\ufeff\u200b]/g, '').replace(/\r\n?/g, '\n').replace(/[^\S\n]/g, ' ')
  .replace(/ {3,}/g, '  ').replace(/ *\n[ \n]*/g, '\n').trim();

function kinds(text) {
  const found = Object.keys(RULES.kinds).filter((kind) => has(text, RULES.kinds[kind]));
  return found.length ? found : has(text, RULES.plan) ? ['BUY'] : [];
}

/** Nothing but words of a title: "Wertpapierabrechnung Kauf", not a sentence that mentions a sale. */
function isTitle(line) {
  let rest = line;
  for (const pattern of [RULES.plan, ...Object.values(RULES.kinds)]) rest = rest.replace(regex(pattern), ' ');
  return kinds(line).length > 0 && (rest.match(regex('<letter>+')) || []).every((w) => RULES.title_words.includes(w.toLowerCase()));
}

/** BUY, SELL or DIVIDEND from the title or the head, never from the small print. */
function typeOf(text, isinAt, name) {
  const end = text.search(regex(RULES.head_end, 'i'));
  const head = text.slice(0, end < 0 ? isinAt : Math.min(isinAt, end));
  if (has(head, RULES.cancelled)) refuse('pdf.cancelled');
  const titles = (part) => kinds(part.split('\n').filter(isTitle).join('\n'));
  const found = [() => titles(head), () => kinds(head.replaceAll(name, ' ')), () => titles(text)].reduce((had, look) => (had.length ? had : look()), []);
  return found.length === 1 ? found[0] : refuse('pdf.kind');
}

function nameOf(text, isin) {
  for (const pattern of RULES.names) {
    const name = text.match(regex(pattern, 'i'))?.[1].trim().split('  ')[0].trim() || '';
    if (name.length > 2) return name;
  }
  const lines = text.split('\n');
  const before = (lines[lines.findIndex((l) => l.includes(isin)) - 1] || '').trim();
  return before.length > 3 && !RULES.not_a_name.some((w) => before.toLowerCase().includes(w)) ? before : isin;
}

function dateOf(text) {
  for (const pattern of RULES.dates) {
    for (const m of text.matchAll(regex(pattern))) {
      const [d, mo, y] = m[1].split('.').map(Number), day = new Date(Date.UTC(2000, mo - 1, d));
      day.setUTCFullYear(y, mo - 1, d);
      if (y > 0 && day.getUTCMonth() === mo - 1 && day.getUTCDate() === d) return m[1];
    }
  }
  return refuse('pdf.no_date');
}

const isEuro = (s) => ['EUR', '€'].includes(s.toUpperCase());

/** [value or null if unreadable, its currency as written or null, where the number ends] of every match. */
function written(text, pattern) {
  const out = [];
  for (const m of text.matchAll(regex(pattern))) {
    const [, before, number, ...after] = m;
    if (!has(number, RULES.numbers.date)) out.push([germanNumber(number), before || after.find(Boolean) || null, m.index + m[0].lastIndexOf(number) + number.length]);
  }
  return out;
}

/** [value or null if unreadable, true: euro, false: another currency, null: not said] of every match. */
function amounts(text, pattern) {
  const out = [];
  for (const [read, ccy, end] of written(text, pattern)) {
    let value = read, euro = ccy ? isEuro(ccy) : null;
    if (euro === false) {      // "USD 110,00 EUR 100,00"
      const also = text.slice(end).split('\n')[0].match(regex(RULES.euro, 'i'));
      if (also) { value = germanNumber(also[1] || also[2]); euro = true; }
    }
    out.push([value, euro]);
  }
  return out;
}

const usable = (found, onlyEuro) => found.filter(([, euro]) => euro || (euro === null && !onlyEuro)).map(([value]) => value);

/** The first usable amount, 0 if there is none. One that cannot be read is no reason to guess. */
function first(found, onlyEuro) {
  const values = usable(found, onlyEuro), value = values.find(Boolean) || 0;
  if (!value && values.includes(null)) refuse('pdf.number');
  return value;
}

const isForeign = (text, found) => found.some(([, euro]) => euro === false) || has(text, RULES.exchange_rate)
  || RULES.foreign.some((p) => [...text.matchAll(regex(p))].some((m) => !isEuro(m[1])));

const sum = (list) => list.reduce((a, b) => a + b, 0);

/** The taxes added up, of(pattern): the amounts of one; the ways to count are explained at _taxes_of in backend/pdf_parser.py. */
function taxesOf(of, explains) {
  const [capital, ...others] = RULES.taxes.parts.map(of), flat = of(RULES.taxes.flat), whole = of(RULES.taxes.sum);
  const ways = [(v) => sum([...new Set(v)]), (v) => sum(v.slice(0, 1)), sum]
    .map((count) => (count(capital) || count(flat)) + sum(others.map(count)) || count(whole));
  return [...ways, ...ways.map((w) => -w)].find((x) => x && explains(x)) ?? ways[0];
}

/** Whether the text has this number as 1.234, which may also be a little more than one. */
const writtenWithPoint = (text, value) => value >= 1000 && value < 1e6 && value % 1 === 0
  && has(text, `(?<![0-9.,])${Math.trunc(value / 1000)}\\.${String(value % 1000).padStart(3, '0')}(?![0-9]|[.,][0-9])`);

/** [shares, price]. 1.234 means thousands, unless only the decimal reading comes near the amount paid. */
function inScale(text, shares, price, value) {
  const near = (s, p) => s * p / value > 0.5 && s * p / value < 2;
  if (shares && price && value && !near(shares, price)) {
    if (writtenWithPoint(text, shares) && near(shares / 1000, price)) return [shares / 1000, price];
    if (writtenWithPoint(text, price) && near(shares, price / 1000)) return [shares, price / 1000];
  }
  return [shares, price];
}

function orderNoOf(text) {
  for (const pattern of RULES.order) {
    const m = text.match(regex(pattern, 'i'));
    // a real order/statement number contains digits ("Kauf" from "Abrechnung Kauf" is not one)
    if (m && m[1].length >= 4 && /[0-9]/.test(m[1])) return m[1];
  }
  return null;
}

/** [shares, price, total]: what is missing follows from the rest. A purchase costs fees and taxes on top, everything else is paid out without them. */
function workedOut(type, shares, price, total, marketValue, fees, taxes) {
  const costs = type === 'BUY' ? fees + taxes : -fees - taxes;
  if (!total && !marketValue) total = Math.max(shares * price + costs, 0);
  const value = marketValue || (total > costs ? total - costs : total);
  total ||= marketValue;
  if (!price && shares) price = value / shares;
  else if (!shares && price && type !== 'DIVIDEND') shares = rounded(value / price, 4);
  if (total <= 0 || (type !== 'DIVIDEND' && rounded(shares, 5) <= 0)) refuse('pdf.no_amount');
  return [shares, price, total];
}

/* ---------------------------------------------------------------- statements in another currency */
// The rules are explained at the functions of the same names in backend/pdf_parser.py.

const SIGNS = { '€': EURO, '£': 'GBP' };      // $ and ¥ belong to several countries
/** [currency, how many of these make one of it] as written in a statement, null: it does not say which. */
const unitOf = (s) => unit(s) || unit(s.toUpperCase()) || (SIGNS[s] ? [SIGNS[s], 1] : /^[a-z]+$/i.test(s) ? [s.toUpperCase(), 1] : null);

const foreignCodes = (text) => new Set(RULES.foreign.flatMap((p) => [...text.matchAll(regex(p))].map((m) => unitOf(m[1])?.[0])).filter((c) => c && c !== EURO));

/** [currencies named, the number as written, "1 EUR = …"?] of every exchange rate. */
function rateLines(text) {
  const out = [];
  for (const [, line] of text.matchAll(regex(RULES.rate_lines))) {
    const one = line.match(regex(RULES.one_is, 'i')), rest = one ? line.slice(one.index + one[0].length) : line;
    const number = [...rest.matchAll(regex('<num>'))].map((n) => n[1]).find((n) => !has(n, RULES.numbers.date));
    if (number) out.push([[...line.matchAll(regex('<cur>'))].map((c) => unitOf(c[1])?.[0]).filter(Boolean), number, !!one]);
  }
  return out;
}

/** Units per euro of the exchange rate on the statement, null without one. Refused where it stays open which way round it is meant. */
function bankRate(lines, code, ecb) {
  const distance = (rate) => Math.abs(Math.log(rate / ecb)), found = [];
  for (const [codes, number, one] of lines) {
    if (codes.some((c) => c !== code && c !== EURO)) continue;      // between two other currencies
    const value = germanNumber(number);
    if (!value) refuse('pdf.rate');
    if (value === 1 && !codes.length) continue;      // "Devisenkurs 1,0000" stands on statements without an exchange
    const perEuro = codes[0] === EURO;
    const read = has(number, RULES.numbers.thousands) ? [value, Number(number)] : [value];
    const ways = one || (perEuro && !ecb) ? read.map((v) => (one && !perEuro ? 1 / v : v)) : read.flatMap((v) => [v, 1 / v]);
    if (!ecb) {
      if ((one || perEuro) && read.length === 1) found.push(ways[0]);
      continue;
    }
    const rate = ways.reduce((a, b) => (distance(b) < distance(a) ? b : a));
    const both = !one && distance(1 / rate) < 0.03;      // near 1 both ways look right
    if (distance(rate) > (one || codes.includes(EURO) ? 0.15 : 0.05) || (both && !(perEuro && read.includes(rate)))) refuse('pdf.rate');
    found.push(rate);
  }
  if (found.length && Math.max(...found) / Math.min(...found) > 1.001) refuse('pdf.rate');
  return found[0] ?? null;
}

/** A statement whose final amount is not in euro. The rate of the bank counts, or what it says the amount is in euro; without either the
 * one of the ECB for that day. Two currencies without a rate are not clear. */
function inAnotherCurrency(text, tx, shares, table) {
  const all = (key) => RULES[key].flatMap((p) => written(text, p));
  const totals = all('total'), finals = totals.length ? totals : all('market_value');
  const units = finals.map(([, s]) => (s ? unitOf(s) : null)), code = units[0]?.[0];
  if (!code || units.some((u) => u?.[0] !== code) || code === EURO) refuse('pdf.no_euro');
  const others = foreignCodes(text), lines = rateLines(text);
  others.delete(code);
  if (others.size && !lines.length) refuse('pdf.no_euro');
  const noRate = () => refuse('pdf.no_rate', null, { currency: code, day: tx.date });
  if (!known(code)) noRate();
  if (!table) refuse('pdf.no_euro', code);

  const meant = (s) => (s ? unitOf(s) : others.size ? null : [code, 1]);
  /** The first amount that says it is in this currency, or says nothing where there is no other. */
  const firstOf = (key) => {
    for (const [value, s] of all(key)) {
      const u = meant(s);
      if (u?.[0] !== code) continue;
      if (value === null) refuse('pdf.number');
      if (value) return value / u[1];
    }
    return 0;
  };
  let price = firstOf('price'), total = firstOf('total');
  const marketValue = firstOf('market_value');
  [shares, price] = inScale(text, shares, price, marketValue || total);
  const paid = total || marketValue;
  if (!paid) refuse('pdf.no_amount');
  const ecb = table.near(tx.date)?.rate ?? null;
  let rate = bankRate(lines, code, ecb);
  const near = rate || ecb;
  if (!near) noRate();
  // an amount in euro that is the one paid
  const euros = [...new Set([...text.matchAll(regex(RULES.euro))].map((m) => germanNumber(m[1] || m[2])))]
    .filter((e) => e && Math.abs(Math.log(paid / e / near)) < (rate ? 0.005 + 0.005 / e : 0.05));
  if (euros.length > 1) refuse('pdf.rate');
  const source = rate || euros.length ? 'bank' : 'ecb';
  rate ||= euros.length ? paid / euros[0] : ecb;

  const bare = RULES.rates.reduce((s, p) => s.replace(regex(p), ''), text);
  const costs = (pattern) => written(bare, pattern).map(([value, s]) => {
    const u = meant(s);
    if (value === null) refuse('pdf.number');
    if (value && ![code, EURO].includes(u?.[0])) refuse('pdf.no_euro');
    return !value ? 0 : u[0] === EURO ? value * rate : value / u[1];
  }).filter(Boolean);
  const fees = costs(RULES.fees[0])[0] || 0;
  const gross = marketValue || shares * price, sign = tx.type === 'BUY' ? 1 : -1;
  const taxes = taxesOf(costs, (x) => gross && total && Math.abs(gross + sign * (fees + x) - total) < 0.02 * Math.max(rate, 1));
  [shares, price, total] = workedOut(tx.type, shares, price, total, marketValue, fees, taxes);
  const out = fromBroker({ ...tx, shares, price: rounded(price, 4), total_amount: rounded(total, 2), fees: rounded(fees, 2), taxes: rounded(taxes, 2) }, code, rounded(rate, 9), source);
  return euros.length ? { ...out, total_amount: euros[0] } : out;
}

/** Throws a StatementError with the reason when something needed is missing or not clear: nothing is guessed.
    chosen: whose statement it is. Without it the words in the manifests of the installed plugins decide.
    table: the rates (fx.js) of the currency a refusal asked for, see readStatement(). */
export function parseBrokerDocument(raw, filename = '', chosen = null, plugins = [], table = null) {
  const text = clean(raw);
  const broker = chosen || brokerOf(text.toLowerCase(), plugins);
  const isinM = text.match(regex(RULES.isin, ''));
  if (!isinM) refuse('pdf.unknown');
  const isin = isinM[1];
  const name = nameOf(text, isin);
  const type = typeOf(text, isinM.index, name);
  const date = dateOf(text);

  const found = ['price', 'total', 'market_value'].map((k) => RULES[k].map((p) => amounts(text, p)));
  const foreign = isForeign(text, found.flat(2));
  let [price, total, marketValue] = found.map((lists) => lists.reduce((had, one) => had || first(one, foreign), 0));
  let shares = 0;
  for (const pattern of RULES.shares) {
    const numbers = [...text.matchAll(regex(pattern))].map((m) => m[1]).filter((n) => !has(n, RULES.numbers.date));
    shares ||= first(numbers.map((n) => [germanNumber(n), null]), false);
  }
  const stored = (count, more) => {
    const number = orderNoOf(text) || `${isin}-${date.replace(/\./g, '')}-${Math.trunc(count * 1000)}`;
    return [{ broker, isin, name, type, ...more, shares: rounded(count, 5), order_no: `${broker}-${number}`, date, source_file: filename || `${broker} PDF-Abrechnung` }];  // i18n-ok: how it is stored
  };
  if (foreign && !total && !marketValue) {
    const more = inAnotherCurrency(text, { type, date }, shares, table);
    return stored(more.shares, more);
  }
  [shares, price] = inScale(text, shares, price, marketValue || total);

  const bare = RULES.rates.reduce((s, p) => s.replace(regex(p), ''), text);
  const fees = first(amounts(bare, RULES.fees[0]), foreign);
  const gross = marketValue || shares * price, sign = type === 'BUY' ? 1 : -1;
  const ofTax = (pattern) => { const list = amounts(bare, pattern); first(list, foreign); return usable(list, foreign).filter(Boolean); };
  const taxes = taxesOf(ofTax, (x) => gross && total && Math.abs(gross + sign * (fees + x) - total) < 0.02);
  [shares, price, total] = workedOut(type, shares, price, total, marketValue, fees, taxes);
  return stored(shares, { price: rounded(price, 4), total_amount: rounded(total, 2), fees: rounded(fees, 2), taxes: rounded(taxes, 2) });
}

/** parseBrokerDocument() with the rates of the ECB where the statement needs them. rates: see fx.js. */
export async function readStatement(rates, ...args) {
  try {
    return parseBrokerDocument(...args);
  } catch (e) {
    if (!e?.needs) throw e;
    return parseBrokerDocument(...args, await rates(e.needs));
  }
}

const dayOf = (d) => ((d || '').includes('.') ? d.trim().split('.').reverse().join('-') : (d || '').slice(0, 10));

/** [type, shares] as earlier versions read this statement. What they stored has these, right or wrong. */
export function earlierReading(raw) {
  const text = clean(raw), low = text.toLowerCase(), rules = RULES.earlier;
  const number = (s) => Number(s.includes('.') && s.includes(',') ? s.replace(/\./g, '').replace(',', '.') : s.replace(',', '.'));
  const read = (kind) => rules[kind].map((p) => number(text.match(regex(p, 'i'))?.[1] || '0')).find((v) => v > 0) || 0;
  const both = text.match(regex(rules.in_one, 'i'));
  const type = rules.dividend.some((w) => low.includes(w)) ? 'DIVIDEND' : rules.sale.some((w) => low.includes(w)) ? 'SELL' : 'BUY';
  const shares = (both && number(both[1])) || read('shares'), price = (both && number(both[2])) || read('price');
  return [type, shares ? rounded(shares, 5) : price ? rounded(read('total') / price, 4) : 0];
}

/** The stored booking this statement belongs to, or null for a new one; the rules are explained at stored_row in backend/pdf_parser.py. */
export function storedRow(all, tx, earlier = null) {
  const start = `${tx.broker}-${tx.isin}-`, file = tx.source_file;
  const noName = `${tx.broker} PDF-Abrechnung`;  // i18n-ok: how it is stored
  const made = (r) => !!r.order_no?.startsWith(start) && /^[0-9]{8}-[0-9]+(?:-[A-Z]+)?$/.test(r.order_no.slice(start.length));
  const sameDay = (r) => dayOf(r.date) === dayOf(tx.date);
  const ofPlugin = (r) => (r.source_file || '').startsWith(`${tx.broker} `) && !made(r)
    && !(r.order_no?.startsWith(`${tx.broker}-`) && [file, noName].includes(r.source_file));
  const same = (r) => {
    if (r.order_no === tx.order_no) return !made(tx) || r.type === tx.type || (r.source_file === file && (!earlier || r.type === earlier[0]));
    return r.type === tx.type && Math.abs(r.shares - tx.shares) < 1e-6 && sameDay(r) && (!r.order_no || (made(r) && made(tx)));
  };
  const rows = all.filter((r) => r.broker === tx.broker && r.isin === tx.isin);
  const rank = (r) => (r.order_no !== tx.order_no ? 2 : 0) + (r.source_file !== file ? 1 : 0);
  let found = rows.filter(same).sort((a, b) => rank(a) - rank(b));
  if (!found.length && made(tx) && file !== noName) {
    found = rows.filter((r) => made(r) && r.source_file === file && sameDay(r)
      && (!earlier || (Math.abs(r.shares - earlier[1]) < 1e-4 && (r.type === earlier[0] || Math.abs(r.shares - tx.shares) > 1e-6))));
    if (found.length > 1) refuse('pdf.several');
  }
  if (found.length && ofPlugin(found[0])) refuse('pdf.known');
  return found[0] || null;
}
