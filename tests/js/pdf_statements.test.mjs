// PDF statements on the phone (frontend/src/local/pdf.js, sync.js) with the invented ones of tests/pdf_statements.json.
// Run by tests/test_pdf_statements.py, or: node --test tests/js/pdf_statements.test.mjs
import { test, beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { registerHooks } from 'node:module';

const stubs = {
  './net': `export const isNative = false; export const Native = {}; export const httpGet = null, getText = null, realFetch = null;
    export const getJson = async (url) => globalThis.ecb(url);`,
  './db': `const get = (k, d) => globalThis.store[k] ?? d;
    export const kvGet = async (k, d) => get(k, d); export const kvSet = async (k, v) => { globalThis.store[k] = v; };
    export const kvUpdate = async (k, d, fn) => { globalThis.store[k] = await fn(structuredClone(get(k, d))); };
    export const getSetting = async (k, d) => d, getSettings = async () => ({}), setSetting = null, getTransactions = async () => get('transactions', []);
    export const addTransaction = async (x) => { globalThis.store.transactions = [...get('transactions', []), { ...x, id: 99 }]; };`,
  '../i18n': 'export const t = (k, v) => { globalThis.said = v; return k; };',
  'pdfjs-dist': `export const GlobalWorkerOptions = {};
    export const getDocument = ({ data }) => ({ promise: Promise.resolve({ numPages: 1, getPage: async () => ({ getTextContent: async () => (
      { items: new TextDecoder().decode(data).split('\\n').map((str) => ({ str, hasEOL: true })) }) }) }) });`,
  'pdfjs-dist/build/pdf.worker.min.mjs?url': 'export default "";',
};
registerHooks({
  resolve: (spec, context, next) => (stubs[spec] ? { url: `stub:${spec}`, shortCircuit: true } : next(spec.startsWith('.') && !/\.\w+$/.test(spec) ? `${spec}.js` : spec, context)),
  load: (url, context, next) => (url.startsWith('stub:') ? { format: 'module', source: stubs[url.slice(5)], shortCircuit: true }
    : next(url, /\/frontend\/.*\.js$/.test(url) ? { ...context, format: 'module' } : context)),
});
const { earlierReading, germanNumber, parseBrokerDocument, readStatement, storedRow } = await import('../../frontend/src/local/pdf.js');
const { table } = await import('../../frontend/src/local/fx.js');
const { importPdfFiles } = await import('../../frontend/src/local/sync.js');
const CASES = JSON.parse(readFileSync(new URL('../pdf_statements.json', import.meta.url), 'utf8'));
beforeEach(() => { globalThis.store = {}; });

test('numbers', () => {
  for (const [text, want] of CASES.numbers) assert.equal(germanNumber(text), want, text);
});

test('statements', () => {
  for (const { what, text, want, refused } of CASES.statements) {
    if (refused) { assert.throws(() => parseBrokerDocument(text, 'a.pdf'), { key: refused }, what); continue; }
    const [got] = parseBrokerDocument(text, 'a.pdf');
    assert.deepEqual(Object.fromEntries(Object.keys(want).map((k) => [k, got[k]])), want, what);
  }
});

test('statements in another currency', async () => {
  for (const { what, text, rates, want, refused, values } of CASES.other_currency) {
    const reading = readStatement(async (ccy) => table(ccy, rates), text, 'a.pdf', null, []);
    if (refused) await assert.rejects(reading, (e) => e.key === refused && !e.needs && (!values || JSON.stringify(e.values) === JSON.stringify(values)), what);
    else {
      const [got] = await reading;
      assert.deepEqual(Object.fromEntries(Object.keys(want).map((k) => [k, got[k]])), want, what);
    }
  }
});

test('which stored booking is meant', () => {
  for (const { what, rows, tx, earlier, row, refused } of CASES.stored) {
    if (refused) assert.throws(() => storedRow(rows, tx, earlier), { key: refused }, what);
    else assert.equal(storedRow(rows, tx, earlier)?.id ?? null, row, what);
  }
});

test('how earlier versions read', () => {
  for (const { what, text, want } of CASES.earlier) assert.deepEqual(earlierReading(text), want, what);
});

const ISIN = 'XX0000000001';
const TEXT = `Wertpapierabrechnung Kauf\nBeispiel AG\nISIN ${ISIN}\nSchlusstag 05.03.2026\nStück 1.234,5\nKurs 10,00\nEndbetrag 12.345,00`;
const read = (text, name = 'a.pdf') => {
  const form = new FormData();
  form.append('files', new File([text], name));
  form.append('broker', 'Musterbroker');
  return importPdfFiles(form);
};

test('reading again corrects the old booking', async () => {
  globalThis.store.transactions = [{ id: 7, created_at: 'x', broker: 'Musterbroker', isin: ISIN, type: 'DIVIDEND', shares: 1.234, date: '05.03.2026',
    order_no: `Musterbroker-${ISIN}-05032026-1234`, source_file: 'a.pdf' }];
  for (let i = 0; i < 2; i++) {
    assert.equal((await read(TEXT)).imported_count, 1);
    const rows = globalThis.store.transactions;
    assert.deepEqual(rows.map((r) => [r.id, r.created_at, r.type, r.shares, r.total_amount]), [[7, 'x', 'BUY', 1234.5, 12345]]);
  }
});

test('the same statement in dollars twice, then in euro', async () => {
  let asked = 0;
  globalThis.ecb = async () => { asked += 1; return { dataSets: [{ series: { 0: { observations: { 0: [1.25] } } } }], structure: { dimensions: { observation: [{ values: [{ id: '2026-03-04' }] }] } } }; };
  const keys = ['total_amount', 'orig_amount', 'orig_currency', 'orig_rate', 'orig_source'];
  for (let i = 0; i < 2; i++) {
    assert.equal((await read(TEXT.replace('12.345,00', '12.345,00 USD'))).imported_count, 1);
    assert.deepEqual(globalThis.store.transactions.map((r) => keys.map((k) => r[k])), [[9876, 12345, 'USD', 1.25, 'ecb']]);
  }
  assert.equal(asked, 1);
  await read(TEXT);
  assert.deepEqual(globalThis.store.transactions.map((r) => keys.map((k) => r[k])), [[12345, undefined, undefined, undefined, undefined]]);
  const res = await read(TEXT.replace('05.03.2026', '05.05.2026').replace('12.345,00', '12.345,00 USD'), 'b.pdf');      // the last rate is two months old
  assert.deepEqual([res.results[0].message, globalThis.store.transactions.length], ['pdf.no_rate', 1]);
});

test('bought and sold as many on one day', async () => {
  for (let i = 0; i < 2; i++) { await read(TEXT); await read(TEXT.replace('Kauf', 'Verkauf'), 'b.pdf'); }
  assert.deepEqual(globalThis.store.transactions.map((r) => r.type), ['BUY', 'SELL']);
});

test('different statements with the same file name', async () => {
  for (let i = 0; i < 2; i++) {
    for (const text of [TEXT, TEXT.replace('1.234,5', '5').replace('12.345,00', '50,00'), TEXT.replace('Kauf', 'Verkauf')]) await read(text);
  }
  assert.deepEqual(globalThis.store.transactions.map((r) => [r.type, r.shares]), [['BUY', 1234.5], ['BUY', 5], ['SELL', 1234.5]]);
});

test('refused with the reason and nothing stored', async () => {
  const res = await read(TEXT.replace('Schlusstag 05.03.2026', ''));
  assert.deepEqual([res.success, res.results[0].message, globalThis.store], [false, 'pdf.no_date', {}]);
});
