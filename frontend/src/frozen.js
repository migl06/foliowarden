// The simulation of the AI agent is frozen: its log and its status texts stay German, character by character.
// What the app shows of them is translated here, by pattern. Unknown texts (the agent's own words) stay as they are.
import { date, getLang, known, plainForms, t, twoPlaces } from './i18n.js';

const n = (v, d) => ({ n: Number(v), d: d ?? (String(v).split('.')[1] || '').length });
const pct = (v) => ({ pct: Number(v), d: (v.split('.')[1] || '').length, s: v.startsWith('+') });
const eur = (v) => ({ eur: Number(v) });

const at = (v) => ({ date: v, f: 'time' });
const day = (v) => (plainForms() ? v : date(`${v}2000`, 'short')); // 05.11.

const WHOLE = [
  [/^manuell gestartet$/, () => t('frozen.manual')],
  [/^Limit erreicht, neuer Versuch ab (\S+) Uhr$/, (m) => t('frozen.limit_retry', { time: at(m[1]) })],
  [/^Limit erreicht, nach dem Zurücksetzen ist die Handelsphase vorbei – kein neuer Versuch heute$/, () => t('frozen.limit_over')],
  [/^Fehlgeschlagen, neuer Versuch ab (\S+) Uhr$/, (m) => t('frozen.failed_retry', { time: at(m[1]) })],
  [/^Protokoll ab Eintrag (\d+) verändert – Ergebnisse nicht mehr vertrauenswürdig\.$/, (m) => t('frozen.log_changed', { id: m[1] })],
  [/^(\d+) Einträge, Prüfsummen-Kette intakt\.$/, (m) => t('frozen.log_ok', { n: Number(m[1]) })],
  [/^Vom Nutzer beendet$/, () => t('frozen.ended')],
  [/^(Gewinnsicherung|Stop-Loss) bei (\S+) € ausgelöst am ([\d.]+) um (\S+) Uhr(?:( \(| – Kurslücke, )Kurs (\S+) €\)?)?$/, (m) => {
    const text = t(m[1] === 'Stop-Loss' ? 'frozen.stop_hit' : 'frozen.profit_hit', { stop: eur(m[2]), day: { date: m[3] }, time: at(m[4]) });
    return m[6] ? `${text} (${t(m[5] === ' (' ? 'frozen.price' : 'frozen.price_gap', { price: eur(m[6]) })})` : text;
  }],
  [/^Gewinnsicherung: Hoch (\S+) € am ([\d.]+) um (\S+) Uhr – Stop (\S+) % darunter \(mindestens Einstand\) nachgezogen$/,
    (m) => t('frozen.trailed', { high: eur(m[1]), day: day(m[2]), time: at(m[3]), below: pct(m[4]) })],
  [/^\+(\d+) % erreicht \((\S+) € am ([\d.]+) um (\S+) Uhr\) – Stop automatisch auf Einstand$/,
    (m) => t('frozen.breakeven', { gain: pct(`+${m[1]}`), high: eur(m[2]), day: day(m[3]), time: at(m[4]) })],
];
const PARTS = [
  [/Erneute Prüfung in der Zielzone: /g, () => t('frozen.zone_again')],
  [/Zielzone erreicht: /g, () => t('frozen.zone')],
  [/weiter gestiegen auf (\S+) % \(bei der letzten Prüfung (\S+) %\)/g, (_, a, b) => t('frozen.rose', { a: pct(a), b: pct(b) })],
  [/(\S+) Prozentpunkte unter das Hoch von (\S+) % zurückgefallen, jetzt (\S+) %/g, (_, a, b, c) => t('frozen.fell', { a: n(a), b: pct(b), c: pct(c) })],
  [/([+-]\d+(?:\.\d+)?) %/g, (_, a) => t('frozen.pct', { a: pct(a) })],
];

// Longer sentences the frozen simulation and the rules portfolio write, as they stand in the code; the figures in them
// are {holes}. Only whole sentences match, so the agent's own words are not touched.
const SENTENCES = [
  ['r_live', "ECHTGELD: Jede Order geht an den Broker, wird mit echtem Geld ausgeführt und lässt sich nicht rückgängig machen. Dieses Depot hat seinen eigenen Lauf des KI-Agenten: gleiche Regeln wie in der Simulation, eigene Entscheidungen."], // i18n-ok
  ['r_capital', "Startkapital {a} € Spielgeld. Kein Kredit, kein Leerverkauf.", { a: 'thousands' }], // i18n-ok
  ['r_stake', "Einsatz {a} € Echtgeld. Kein Kredit, kein Leerverkauf.", { a: 'thousands' }], // i18n-ok
  ['r_universe', "Nur Aktien aus der {list} ({n} Werte) mit höchstens {v} % Jahresschwankung (letzte 12 Monate) zum Kaufzeitpunkt – keine Werte, die in wenigen Tagen {c} % fallen.", { list: 'word', n: 'num', v: 'num', c: 'num' }], // i18n-ok
  ['r_universe_plain', "Nur Aktien aus der {list} ({n} Werte) mit höchstens {v} % Jahresschwankung (letzte 12 Monate) zum Kaufzeitpunkt.", { list: 'word', n: 'num', v: 'num' }], // i18n-ok
  ['r_min_order', "Jeder Kauf und jeder Verkauf mindestens {a} € (Ausnahme: Stop-Loss). Nur ganze Stücke.", { a: 'eur' }], // i18n-ok
  ['r_no_partial', "Keine Teilverkäufe: verkauft wird immer die ganze Position."], // i18n-ok
  ['r_limits', "Pro Aktie höchstens {a} %, pro Branche höchstens {b} % des Sim-Depots (geprüft beim Kauf).", { a: 'num', b: 'num' }], // i18n-ok
  ['r_only_profit', "Verkauf nur im Plus (nach Spread). Verluste entstehen nur über den Stop-Loss."], // i18n-ok
  ['r_stop', "Jeder Kauf braucht einen Stop-Loss {a}–{b} % unter dem Kaufkurs. Er wird automatisch ausgeführt, bei einer Kurslücke zum Eröffnungskurs.", { a: 'num', b: 'num' }], // i18n-ok
  ['r_stops_up', "Stops dürfen nur nachgezogen werden, nie gesenkt. Zwischen −{a} % und Einstand ist kein Stop erlaubt (normale Schwankung).", { a: 'num' }], // i18n-ok
  ['r_trailing', "Gewinnsicherung (automatisch): ab +{a} % springt der Stop mindestens auf Einstand und läuft dann unter dem Höchstkurs mit – Abstand {m}× die normale Tagesschwankung der Aktie, mindestens {b} %. Dreht die Aktie, verkauft die App automatisch; steigt sie, läuft der Gewinn weiter.", { a: 'num', m: 'num', b: 'num' }], // i18n-ok
  ['r_zone', "Zielzone: erreicht eine Aktie +{a} %, startet die App eine zusätzliche Runde des KI-Agenten (höchstens eine pro Tag): halten oder in einen klar besseren Kandidaten tauschen.", { a: 'num' }], // i18n-ok
  ['r_zone_again', "Hält er die Position, ruft die App ihn erneut, wenn sie {a} Prozentpunkte weiter steigt oder {b} Prozentpunkte unter ihr Hoch fällt (ebenfalls höchstens eine Zusatzrunde pro Tag).", { a: 'num', b: 'num' }], // i18n-ok
  ['r_take', "Gewinnmitnahme: ab +{a} % (nach Spread) ist Verkaufen und Tauschen der Standard – Der KI-Agent muss begründen, wenn er trotzdem hält.", { a: 'num' }], // i18n-ok
  ['r_breakeven', "Ab +{a} % zieht die App den Stop automatisch auf Einstand: aus einem Gewinner wird kein Verlierer.", { a: 'num' }], // i18n-ok
  ['r_hours', "Handelszeiten (deutsche Zeit, Sommer-/Winterzeit wird automatisch umgerechnet): US-Aktien über Tradegate 8:00–22:00 Uhr (auch vorbörslich, wie gettex), europäische Aktien zu ihren Börsenzeiten. An Börsenfeiertagen wird nicht gehandelt; an US-Feiertagen auch keine US-Aktien über Tradegate. Live-Kurs mit {s} % Spread und {f} € Gebühr{w}.", { s: 'num', f: 'eur', w: 'note' }], // i18n-ok
  ['r_dividends', "Dividenden schreibt die App zum Ex-Tag brutto gut, wie ein Broker. Am Ex-Tag fällt der Kurs etwa um die Dividende; das ist kein Verlust, kann aber einen engen Stop auslösen. Die Steuer wird nur geschätzt (26,375 % auf realisierte Gewinne und Dividenden)."], // i18n-ok
  ['r_no_dividends', "Dividenden werden nicht gutgeschrieben. Die Steuer wird nur geschätzt (26,375 % auf realisierte Gewinne)."], // i18n-ok
  ['b_sell_zone', "Verkaufen ab +{a} % (Zielzone), wenn die Aktie nicht mehr unter den Top {n} der Rangliste ist, keinen Aufwärtstrend mehr hat oder überkauft ist (RSI über {r}). Sonst halten, die Gewinnsicherung läuft mit.", { a: 'num', n: 'num', r: 'num' }], // i18n-ok
  ['b_sell_weak', "Verkaufen im Plus, wenn die Aktie in den letzten {a} % der Rangliste steht oder keinen Aufwärtstrend mehr hat und ein Top-{n}-Kandidat mit gutem Setup handelbar ist.", { a: 'num', n: 'num' }], // i18n-ok
  ['b_buy', "Kaufen: der Reihe nach die besten Werte der Rangliste (Top {n}) mit Setup {setups}, jede Branche nur einmal, nicht in den {d} Handelstagen vor Quartalszahlen.", { n: 'num', setups: 'setups', d: 'num' }], // i18n-ok
  ['b_size', "Größe: etwa {a} % des Depots je Position, höchstens {n} Positionen; Stop-Loss −{s} %.", { a: 'num', n: 'num', s: 'num' }], // i18n-ok
  ['b_no_news', "Keine Nachrichten, keine Fundamentaldaten, keine KI: nur die Rangliste und die festen Regeln."], // i18n-ok
  ['b_no_change', "Keine Änderung: alle Positionen erfüllen die Halte-Regeln, kein passender Kauf."], // i18n-ok
  ['s_under', "Verkaufswert unter {a} €", { a: 'eur' }], // i18n-ok
  ['s_loss', "im Minus – nur Stop-Loss"], // i18n-ok
  ['s_closed', "Börse geschlossen ("], // i18n-ok
  ['s_hours', ", Mo–Fr {a}–{b} Uhr deutscher Zeit", { a: 'time', b: 'time' }], // i18n-ok
  ['s_holiday', ", heute Feiertag ({h})", { h: 'word' }], // i18n-ok
  ['p_stop', "Ein Stop kostet {a} % ({x}), ein Gewinner bringt {b} % ({y}).", { a: 'num', x: 'text', b: 'num', y: 'text' }], // i18n-ok
  ['p_eats', "Ein Stop frisst also {a} Gewinner.", { a: 'num' }], // i18n-ok
  ['p_need', "Damit das Depot vorne liegt, müssen {a} % der Trades aufgehen", { a: 'num' }], // i18n-ok
  ['p_so_far', "(bisher {a} % von {n})", { a: 'num', n: 'num' }], // i18n-ok
  ['p_ref', "Brächte ein Gewinner im Schnitt +{a} %, reichten {b} %.", { a: 'num', b: 'num' }], // i18n-ok
  ['p_wins', "Ø der {n} Gewinner bisher", { n: 'num' }], // i18n-ok
  ['p_one_win', "der eine Gewinner bisher"], // i18n-ok
  ['p_zone', "Zielzone +{a} %", { a: 'num' }], // i18n-ok
  ['p_losses', "Ø der {n} Verlierer bisher", { n: 'num' }], // i18n-ok
  ['p_one_loss', "der eine Verlierer bisher"], // i18n-ok
  ['p_open', "was die {n} offenen Stops unter Einstand im Schnitt kosten", { n: 'num' }], // i18n-ok
  ['p_middle', "Mitte des Stop-Bereichs"], // i18n-ok
  ['a_split', "Aktiensplit {r}:1 am {day}: jetzt {n} Stück, Stop {s} €", { r: 'num', day: 'day', n: 'num', s: 'eur' }], // i18n-ok
  ['a_dividend', "Dividende {a} {c} je Aktie, Ex-Tag {day}: {n} Stück = {b} € brutto, gutgeschrieben zum Ex-Tag", { a: 'num', c: 'text', day: 'day', n: 'num', b: 'eur' }], // i18n-ok
  ['a_broker_stop', "Stop beim Broker ausgelöst: {n} Stück zu {a} €", { n: 'num', a: 'eur' }], // i18n-ok
];
const HOLE = { num: '([+-]?\\d+(?:[.,]\\d+)?)', thousands: '(\\d+(?:\\.\\d{3})*)', eur: '(\\d+(?:\\.\\d+)?)', day: '([\\d.]+\\d)', text: '(.+?)', word: '(.+?)', time: '(.+?)', note: '( \\([^)]*\\))?', setups: '(.+?)' };
const FILL = {
  num: (v) => n(v.replace(',', '.')),
  thousands: (v) => ({ eur: Number(v.replaceAll('.', '')), d: 0 }),
  eur: (v) => ({ eur: Number(v), d: (v.split('.')[1] || '').length }),
  day: (v) => ({ date: v }),
  text: (v) => v,
  time: at,
  note: (v) => v || '',
  word: (v) => known('frozen', v),
  setups: (v) => v.replace(/„([^“]+)“/g, (_, s) => `“${known('setup', known('frozen', s))}”`).replaceAll(' oder ', ` ${t('frozen.or')} `),
};
const escape = (s) => s.replace(/[.*+?^$()|[\]\\]/g, '\\$&');
const compiled = SENTENCES.map(([key, german, holes = {}]) => {
  const names = [];
  const source = german.split(/\{(\w+)\}/).map((part, i) => {
    if (i % 2 === 0) return escape(part);
    names.push(part);
    return HOLE[holes[part]];
  }).join('');
  // the catalogue leaves out the € of amounts, the formatted value brings its own
  return [new RegExp(source, 'g'), (...m) => t(`frozen.${key}`, Object.fromEntries(names.map((name, i) => [name, FILL[holes[name]](m[i + 1])])))];
});

function sentences(text) {
  const out = compiled.reduce((s, [re, fn]) => s.replace(re, fn), text);
  return out === text ? known('frozen', text) : out;
}

// Sentences that report a result get two places. Rules and the limits in them stay as they are written.
const FIGURES = [
  /Stop \S+ % darunter \(mindestens Einstand\)/g, // i18n-ok
  /weiter gestiegen auf \S+ % \(bei der letzten Prüfung \S+ %\)/g, // i18n-ok
  /unter das Hoch von \S+ % zurückgefallen, jetzt \S+ %/g, // i18n-ok
  /Ein Stop kostet \S+ % \([^)]*\), ein Gewinner bringt \S+ %/g, // i18n-ok
  /müssen \S+ % der Trades aufgehen/g, // i18n-ok
  /\(bisher \S+ % von/g, // i18n-ok
  /Brächte ein Gewinner im Schnitt \+\S+ %, reichten \S+ %/g, // i18n-ok
  /Regel-Depot ohne KI: [+-][\d.,]+ %/g, // i18n-ok
  /6 Monate [+-][\d.,]+ %, Jahresschwankung [\d.,]+ %/g, // i18n-ok
  /Verkauft [^()]+ \([+-][\d.,]+ %\)/g, // i18n-ok
];
const ZONE = /^(Zielzone erreicht|Erneute Prüfung in der Zielzone): /; // i18n-ok

export function frozen(text) {
  if (!text || typeof text !== 'string') return text;
  text = FIGURES.reduce((s, re) => s.replace(re, twoPlaces), text);
  if (ZONE.test(text)) text = text.replace(/[+-][\d.,]+ %/g, twoPlaces); // i18n-ok
  if (getLang() === 'de') return text;
  for (const [re, fn] of WHOLE) {
    const m = re.exec(text);
    if (m) return fn(m);
  }
  if (!ZONE.test(text)) return sentences(text);
  return PARTS.reduce((s, [re, fn]) => s.replace(re, fn), text);
}
