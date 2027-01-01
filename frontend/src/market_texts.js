// The stock analysis arrives with finished German texts, from the server and from the phone alike. The AI tools
// read the same data, so it stays as it is and the app translates what it shows: fixed texts by lookup in
// the catalogue (market.*), sentences with figures by pattern. Anything unknown is shown unchanged.
import { getLang, known, plainForms, t, term, twoPlaces } from './i18n.js';

const num = (s) => Number(String(s).replace(',', '.'));
const digits = (s) => (String(s).split(/[.,]/)[1] || '').length;
const n = (s) => ({ n: num(s), d: digits(s) });
const pct = (s) => ({ pct: num(s), d: digits(s), s: String(s).startsWith('+') });
let shown = {}; // the row the text belongs to: its currency and the rate its amounts were converted with
const eur = (s) => (shown.currency ? { n: num(s) * shown.rate, c: shown.currency } : { eur: num(s) });

const V = '([+-]?\\d+(?:[.,]\\d+)?)';
const rule = (source, fn) => [new RegExp(source.replaceAll('{v}', V), 'g'), fn];
const RULES = [
  rule('Im Schnitt bringt ein 4-Wochen-Trade hier voraussichtlich {v} % \\(nach Kosten\\), einfaches Halten {v} %\\.', // i18n-ok
    (_, a, b) => t('market.pat_edge', { a: pct(a), b: pct(b) })),
  rule('Früher brachten solche Trades im Schnitt {v} %, Halten {v} %\\.', (_, a, b) => t('market.pat_past', { a: pct(a), b: pct(b) })), // i18n-ok
  rule('Top-Kaufsignal: Extrem starker Swing-Trade mit CRV von {v}:1 an der Unterstützung\\. Geringes Risiko: Stop bei {v} € \\(-{v} %\\), Ziel {v} € \\(\\+{v} %\\)\\.', // i18n-ok
    (_, c, s, sp, g, gp) => t('market.pat_top', { c: n(c), s: eur(s), sp: pct(sp), g: eur(g), gp: pct(gp) })),
  rule('Klares Kaufsignal: Überzeugendes Chance-Risiko-Verhältnis von {v}:1 an Unterstützung\\. Stop {v} € \\(-{v} %\\), Ziel {v} € \\(\\+{v} %\\)\\.', // i18n-ok
    (_, c, s, sp, g, gp) => t('market.pat_clear', { c: n(c), s: eur(s), sp: pct(sp), g: eur(g), gp: pct(gp) })),
  rule('Kein Kauf empfohlen \\(Zu hohes Risiko\\): Das Chance-Risiko-Verhältnis \\({v}:1\\) ist ungünstig bzw\\. Kurs liegt am Widerstand\\. Stop-Risiko \\(-{v} %\\) ist zu hoch für das verbleibende Potenzial \\(\\+{v} %\\)\\.', // i18n-ok
    (_, c, sp, gp) => t('market.pat_none', { c: n(c), sp: pct(sp), gp: pct(gp) })),
  rule('Warten auf Rücksetzer: Aktuell kein klares Signal \\(CRV {v}:1\\)\\. Warten bis der Kurs näher an die Unterstützung \\({v} €\\) kommt\\.', // i18n-ok
    (_, c, s) => t('market.pat_wait', { c: n(c), s: eur(s) })),
  rule('Kaufsignal: Ein kurzfristiger Trade schneidet hier besser ab als Halten\\. Stop {v} € \\(-{v} %\\), Ziel {v} € \\(\\+{v} %\\)\\.', // i18n-ok
    (_, s, sp, g, gp) => t('market.pat_signal', { s: eur(s), sp: pct(sp), g: eur(g), gp: pct(gp) })),
  rule('Kein Kaufsignal: Ein kurzfristiger Trade lohnt sich hier nicht mehr als einfach zu halten\\. Die Kursmarken taugen nur als Orientierung für Limit- und Stop-Orders\\.', // i18n-ok
    () => t('market.pat_no_signal')),
  rule('Modell: {v} % Ziel zuerst, {v} % Stop zuerst, {v} % weder noch\\.', (_, a, b, c) => t('market.pat_model', { a: pct(a), b: pct(b), c: pct(c) })), // i18n-ok
  rule('Modell: {v} % Ziel zuerst, {v} % Stop zuerst\\.', (_, a, b) => t('market.pat_model_short', { a: pct(a), b: pct(b) })), // i18n-ok
  rule('Erwarteter Ertrag {v} % nach Kosten \\(ohne Optionsschein-Aufgeld/Finanzierung\\)\\.', (_, a) => t('market.pat_expected', { a: pct(a) })), // i18n-ok
  rule('Fällt der Kurs unter {v} € \\(-{v} %\\), ist das Trade-Szenario widerlegt: verkaufen statt verbilligen\\.', // i18n-ok
    (_, s, sp) => t('market.pat_stop', { s: eur(s), sp: pct(sp) })),
  rule('Wer die Aktie stattdessen langfristig halten will, sollte das vor dem Kauf entscheiden – nicht erst nach dem Verlust\\.', () => t('market.pat_hold_long')), // i18n-ok
  [/Qualitäts-Einstufung: (.+?) \(KGV ([^)]*)\)\. Das ist eine Beschreibung, keine Erholungsgarantie\./g, // i18n-ok
    (_, quality, pe) => t('market.pat_quality', { quality: known('market', quality), pe: pe === '–' ? pe : t('market.pat_figure', { x: n(pe) }) })],
  [/^bis (\d+) Handelstage$/g, (_, days) => t('market.pat_days', { n: Number(days) })], // i18n-ok
  [/^([\d.]+) Mrd\. (.+)$/g, (_, v, unit) => t('market.pat_billion', { x: n(v), unit: known('market', unit) })], // i18n-ok
  [/^([\d.]+) Mio\. (.+)$/g, (_, v, unit) => t('market.pat_million', { x: n(v), unit: known('market', unit) })], // i18n-ok
];

/** `row`: what the text belongs to. Its amounts are in euro and follow the currency the row was converted to (local/converted.js). */
export function marketText(text, row) {
  if (!text || typeof text !== 'string') return text;
  text = RULES.reduce((s, [re]) => s.replace(re, twoPlaces), text);
  shown = row?.currency && row.rate ? row : {};
  if (getLang() === 'de' && plainForms()) return shown.currency ? RULES.filter(([re]) => re.source.includes('€')).reduce((s, [re, fn]) => s.replace(re, fn), text) : text;
  const fixed = known('market', text);
  if (fixed !== text) return fixed;
  const out = RULES.reduce((s, [re, fn]) => s.replace(re, fn), text);
  return out !== text ? out : term('sector', text);
}
