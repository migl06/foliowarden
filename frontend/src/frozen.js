// The simulation of the AI agent is frozen: its log and its status texts stay German, character by character.
// What the app shows of them is translated here, by pattern. Unknown texts (the agent's own words) stay as they are.
import { getLang, t } from './i18n.js';

const n = (v, d) => ({ n: Number(v), d: d ?? (String(v).split('.')[1] || '').length });
const pct = (v) => ({ pct: Number(v), d: (v.split('.')[1] || '').length, s: v.startsWith('+') });
const eur = (v) => ({ eur: Number(v) });

const WHOLE = [
  [/^manuell gestartet$/, () => t('frozen.manual')],
  [/^Limit erreicht, neuer Versuch ab (\S+) Uhr$/, (m) => t('frozen.limit_retry', { time: m[1] })],
  [/^Limit erreicht, nach dem Zurücksetzen ist die Handelsphase vorbei – kein neuer Versuch heute$/, () => t('frozen.limit_over')],
  [/^Fehlgeschlagen, neuer Versuch ab (\S+) Uhr$/, (m) => t('frozen.failed_retry', { time: m[1] })],
  [/^Protokoll ab Eintrag (\d+) verändert – Ergebnisse nicht mehr vertrauenswürdig\.$/, (m) => t('frozen.log_changed', { id: m[1] })],
  [/^(\d+) Einträge, Prüfsummen-Kette intakt\.$/, (m) => t('frozen.log_ok', { n: Number(m[1]) })],
  [/^Vom Nutzer beendet$/, () => t('frozen.ended')],
  [/^(Gewinnsicherung|Stop-Loss) bei (\S+) € ausgelöst am ([\d.]+) um (\S+) Uhr(?:( \(| – Kurslücke, )Kurs (\S+) €\)?)?$/, (m) => {
    const text = t(m[1] === 'Stop-Loss' ? 'frozen.stop_hit' : 'frozen.profit_hit', { stop: eur(m[2]), day: { date: m[3] }, time: m[4] });
    return m[6] ? `${text} (${t(m[5] === ' (' ? 'frozen.price' : 'frozen.price_gap', { price: eur(m[6]) })})` : text;
  }],
  [/^Gewinnsicherung: Hoch (\S+) € am ([\d.]+) um (\S+) Uhr – Stop (\S+) % darunter \(mindestens Einstand\) nachgezogen$/,
    (m) => t('frozen.trailed', { high: eur(m[1]), day: m[2], time: m[3], below: pct(m[4]) })],
  [/^\+(\d+) % erreicht \((\S+) € am ([\d.]+) um (\S+) Uhr\) – Stop automatisch auf Einstand$/,
    (m) => t('frozen.breakeven', { gain: pct(`+${m[1]}`), high: eur(m[2]), day: m[3], time: m[4] })],
];
const PARTS = [
  [/Erneute Prüfung in der Zielzone: /g, () => t('frozen.zone_again')],
  [/Zielzone erreicht: /g, () => t('frozen.zone')],
  [/weiter gestiegen auf (\S+) % \(bei der letzten Prüfung (\S+) %\)/g, (_, a, b) => t('frozen.rose', { a: pct(a), b: pct(b) })],
  [/(\S+) Prozentpunkte unter das Hoch von (\S+) % zurückgefallen, jetzt (\S+) %/g, (_, a, b, c) => t('frozen.fell', { a: n(a), b: pct(b), c: pct(c) })],
  [/([+-]\d+(?:\.\d+)?) %/g, (_, a) => t('frozen.pct', { a: pct(a) })],
];

export function frozen(text) {
  if (!text || typeof text !== 'string' || getLang() === 'de') return text;
  for (const [re, fn] of WHOLE) {
    const m = re.exec(text);
    if (m) return fn(m);
  }
  if (!/^(Zielzone erreicht|Erneute Prüfung in der Zielzone): /.test(text)) return text;
  return PARTS.reduce((s, [re, fn]) => s.replace(re, fn), text);
}
