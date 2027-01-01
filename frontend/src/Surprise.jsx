// Small surprises: the banner about today or the last completed trading day and a saying about money.
import { useEffect, useRef, useState } from 'react';
import { X, EyeOff, Trash2, Play } from 'lucide-react';
import { Celebration } from './Celebration';
import { EVENTS } from './surpriseEvents';
import { Medal, Spark } from './SurpriseCard';
import library from './sprueche.json';
import { sayingsFor, isHidden, sourceOf } from './sayings';
import { askFor, newState } from './bannerAsk';
import { useData, put, load } from './cache';
import { attempt, send } from './send';
import { Placeholder } from './Placeholder';
import { money, signedMoney } from './utils';
import { useChosenCurrency } from './CurrencyNotes';
import { t, fmtDate, getLang } from './i18n';

const post = (url, body) => fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined });
const localDay = () => new Date().toLocaleDateString('sv-SE');

/* ---------------------------------------------------------------- banner */

// per depot (and run): its banner until it is closed, the day this window has asked, whether its scene is still to be seen
const states = new Map();
const stateOf = (key) => {
  if (!states.has(key)) states.set(key, newState());
  return states.get(key);
};

const dayName = (iso) => fmtDate(new Date(`${iso}T12:00:00`), { weekday: 'long', day: 'numeric', month: 'long' });
const monday = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate() - ((d.getDay() + 6) % 7)).getTime();

const shortDay = (iso) => fmtDate(new Date(`${iso}T12:00:00`), { day: 'numeric', month: 'long' });

function words(b) {
  const day = new Date(`${b.date}T12:00:00`);
  const win = b.tone === 'win';
  const month = fmtDate(day, { month: 'long' });
  const week = monday(day) === monday(new Date()) ? 'this_week' : 'week';
  const title = {
    record: () => (win ? t('surprise.record_win') : t('surprise.record_loss')),
    mark: () => t('surprise.mark', { mark: money(b.mark, b.currency, 0) }),
    high: () => t('surprise.high'),
    month: () => t(`surprise.day_${b.tone}_month`, { month }),
    week: () => t(`surprise.day_${b.tone}_${week}`),
    run: () => t(`surprise.run_${b.tone}`, { days: b.days }),
    rebound: () => t('surprise.rebound'),
    recovered: () => t('surprise.recovered'),
    drawdown: () => t('surprise.drawdown'),
    streak: () => t(`surprise.streak_${b.tone}`, { days: b.days }),
    best_month: () => t('surprise.best_month'),
    turnaround: () => t(`surprise.turnaround_${b.tone}`),
    swing: () => t('surprise.swing', { days: b.days }),
  }[b.kind]();
  const today = t('surprise.today');
  const onDay = b.live ? t('surprise.today_text', { change: signedMoney(b.change, b.currency) }) : t('surprise.on_a_day', { change: signedMoney(b.change, b.currency) });
  const total = t('surprise.gain_total', { profit: signedMoney(b.profit, b.currency) });
  const amount = b.amount === undefined ? '' : signedMoney(b.amount, b.currency);
  const text = {
    mark: () => onDay,
    run: () => t('surprise.run_text', { amount, days: b.days, day: shortDay(b.date) }),
    rebound: () => t('surprise.rebound_text', { day: b.live ? today : dayName(b.date), change: signedMoney(b.change, b.currency), days: b.days, amount }),
    recovered: () => `${t('surprise.recovered_text', { days: b.days })} ${onDay}`,
    drawdown: () => t('surprise.drawdown_text', { amount, day: shortDay(b.date) }),
    streak: () => t('surprise.streak_text', { amount, day: shortDay(b.date) }),
    best_month: () => t('surprise.best_month_text', { month, amount }),
    turnaround: () => t('surprise.turnaround_text', { amount, change: signedMoney(b.change, b.currency) }),
    swing: () => t('surprise.swing_text', { amount: money(b.amount, b.currency) }),
  }[b.kind]?.() ?? total;
  // the figure in the middle of the full-screen scene
  const figure = { high: b.change, mark: b.profit, recovered: b.profit, rebound: b.change, turnaround: b.change, swing: b.change }[b.kind] ?? b.amount ?? b.change;
  const eyebrow = b.live || b.date === localDay() ? today : dayName(b.date);
  return { title, text, figure, eyebrow };
}

function Show({ banner, onDone }) {
  const { title, text, figure, eyebrow } = words(banner);
  return <Celebration occasion={banner} eyebrow={eyebrow} title={title} text={text} amount={figure} format={(v) => signedMoney(v, banner.currency)} onDone={onDone} />;
}

export function Banner({ banner, onClose }) {
  const win = banner.tone === 'win';
  const { title, text, figure, eyebrow } = words(banner);
  return (
    <div role="status" className={`surprise-win relative overflow-hidden rounded-2xl border bg-slate-900/70 p-4 ${win ? 'border-emerald-500/30' : 'border-rose-500/25'}`}>
      <div className="flex items-start gap-3">
        <Medal occasion={banner} />
        <div className="min-w-0 mr-auto">
          <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">{eyebrow}</div>
          <div className="text-sm font-semibold text-slate-100">{title}</div>
        </div>
        <div className={`text-lg font-bold tabular-nums whitespace-nowrap ${win ? 'text-emerald-300' : 'text-rose-300'}`}>{signedMoney(figure, banner.currency)}</div>
        {onClose && <button type="button" onClick={onClose} aria-label={t('common.close')} className="shrink-0 -mr-2 -mt-1.5 p-2 rounded-lg text-slate-500 hover:text-slate-100 hover:bg-slate-800/70"><X size={16} /></button>}
      </div>
      <div className="mt-2 flex items-end gap-4">
        <div className="min-w-0 flex-1 text-[13px] text-slate-400">
          {text}
          {banner.more?.length > 0 && <div className="mt-1.5 flex flex-wrap gap-1.5">{banner.more.map((o) => <span key={o.kind} className="rounded-full border border-slate-700 px-2 py-0.5 text-[11px] text-slate-300">{words(o).title}</span>)}</div>}
        </div>
        <Spark values={banner.spark} tone={banner.tone} className="h-9 w-24 sm:w-40 shrink-0" />
      </div>
    </div>
  );
}

/** Asks for something to show about the depot on screen; `run` tells the runs of a simulation apart. `prices` changes with every price
 *  update and `news` with every event another device has shown: then it asks at once. */
export function DayBanner({ depot, run, prices, news }) {
  const key = `${depot}:${run || ''}`;
  const [banner, setBanner] = useState(() => stateOf(key).shown);
  const [, redraw] = useState(0);
  const ask = useRef(() => {});
  useEffect(() => {
    let alive = true;
    const s = stateOf(key);
    const send = () => post('/api/surprise/banner', { depot }).then((r) => (r.ok ? r.json() : null)).then((d) => d?.banner);
    ask.current = (now = false) => {
      const under = askFor(s, send, { now, visible: document.visibilityState === 'visible', today: localDay() });
      setBanner(s.shown);
      // also after a switch of tabs or accounts while under way
      under?.then(() => { if (alive) { setBanner(s.shown); if (s.want) ask.current(); } });
    };
    const again = () => ask.current();
    again();
    const timer = setInterval(again, 30e3);
    document.addEventListener('visibilitychange', again); // the app stays open over night
    return () => { alive = false; ask.current = () => {}; clearInterval(timer); document.removeEventListener('visibilitychange', again); };
  }, [depot, key]);
  const last = useRef([prices, news]);
  useEffect(() => {
    if (last.current[0] === prices && last.current[1] === news) return;
    last.current = [prices, news];
    ask.current(true);
  }, [prices, news]);
  if (!banner) return null;
  return (
    <div className="mb-4">
      <Banner banner={banner} onClose={() => { Object.assign(stateOf(key), { shown: null, moment: false }); setBanner(null); ask.current(); }} />
      {stateOf(key).moment && <Show banner={banner} onDone={() => { stateOf(key).moment = false; redraw((n) => n + 1); ask.current(); }} />}
    </div>
  );
}

/* ---------------------------------------------------------------- sayings */

// the same order on every device, mixed over languages and kinds
const hash = (s) => [...s].reduce((h, c) => Math.imul(h ^ c.charCodeAt(0), 16777619), 2166136261) >>> 0;
let step = 0; // clicks of this window
// days since 1970 in local time: a new saying every day
const dayNumber = () => Math.floor((Date.now() - new Date().getTimezoneOffset() * 60e3) / 864e5);

function pool(cfg) {
  const own = cfg.own.map((q) => ({ ...q, quelle: '' }));
  return [...sayingsFor(library, getLang()), ...own].filter((q) => !isHidden(q, cfg.hidden)).sort((a, b) => hash(a.text) - hash(b.text));
}

export function Quote({ config, onHide }) {
  const [n, setN] = useState(step);
  const list = pool(config);
  if (!list.length) return null;
  const q = list[(dayNumber() + n) % list.length];
  // who said it (own ones are the reader's)
  const source = sourceOf(q.quelle, t) || t('surprise.by_own');
  return (
    // a fixed height, so that neither loading nor the next saying moves anything
    <figure className={`group relative mx-auto w-full max-w-2xl h-52 sm:h-44 overflow-hidden ${box}`}>
      <span aria-hidden="true" className="pointer-events-none absolute left-4 top-1 sm:left-6 font-serif text-7xl leading-none text-sky-400/25 select-none">“</span>
      <button type="button" onClick={() => { step = n + 1; setN(step); }} title={t('surprise.next')}
        className="w-full h-full flex flex-col items-center justify-center-safe gap-3 overflow-y-auto px-5 text-center rounded-xl">
        <blockquote lang={q.sprache} className={`max-w-2xl font-serif text-balance break-words text-slate-200 ${q.text.length > 110 ? 'text-base leading-snug' : 'text-lg sm:text-xl leading-snug'}`}>{q.text}</blockquote>
        <figcaption className="text-xs text-slate-500">— {source}{q.original ? ` (${t('surprise.translated')})` : ''}</figcaption>
      </button>
      {onHide && <button type="button" onClick={() => onHide(q.text)} title={t('surprise.hide')} aria-label={t('surprise.hide')}
        className="absolute right-2 top-2 p-2 rounded-lg text-slate-600 hover:text-slate-300 md:opacity-0 md:group-hover:opacity-100 focus-visible:opacity-100"><EyeOff size={14} /></button>}
    </figure>
  );
}

async function store(current, changes) {
  put('/api/surprise', { ...current, ...changes }); // at once on screen
  if (!await attempt(() => send('/api/surprise', changes))) await load('/api/surprise').catch(() => put('/api/surprise', current));
}

export function DailyQuote() {
  const { data } = useData('/api/surprise');
  if (data && !data.quotes) return null;
  // the card keeps its place while loading
  return <div className="mt-4 min-h-52 sm:min-h-44">{data && <Quote config={data} onHide={(t) => store(data, { hidden: [...data.hidden, t] })} />}</div>;
}

/* ---------------------------------------------------------------- settings */

const box = 'rounded-2xl border border-slate-800 bg-slate-900/60 p-4 sm:p-5';
const heading = 'text-[13px] font-semibold uppercase tracking-wider text-slate-400';
const button = 'px-3 py-2 rounded-xl text-sm border border-slate-700 text-slate-300 hover:bg-slate-800 disabled:opacity-40';
const inp = 'bg-slate-800 border border-slate-700 rounded-lg px-2.5 py-1.5 text-sm text-slate-100';
const SWITCHES = ['win', 'loss', 'quotes'];   // texts: surprise.<key> and surprise.<key>_desc
// invented figures for trying an event out
const example = (event) => {
  const [tone, kind] = event.split('.');
  const d = new Date();
  do d.setDate(d.getDate() - 1); while (d.getDay() === 0 || d.getDay() === 6);
  const sign = tone === 'win' ? 1 : -1;
  const days = { run: 5, streak: 7, rebound: 3, recovered: 34, swing: 21 }[kind];
  const amount = { run: 412.3, streak: 268.9, rebound: -187.4, drawdown: -640.2, best_month: 918.75, turnaround: -96.4, swing: 357.8 }[kind];
  return {
    tone, kind, days, mark: 5000, date: d.toLocaleDateString('sv-SE'), change: sign * (kind === 'rebound' ? 231.6 : 123.45), profit: 5034.56,
    amount: amount === undefined ? undefined : ['run', 'streak', 'turnaround'].includes(kind) ? sign * amount : amount,
    live: kind === 'turnaround' || kind === 'swing',
    spark: [3, 5, 4, 8, 7, 11, 9, 6, 8, 13, 12, 15, 14, 19, 17, 24].map((v) => 5034.56 - 123 + (sign > 0 ? v : 27 - v) * 6),
  };
};
const eventName = (event) => t(`surprise.ev_${event.replace('.', '_')}`);

export function SurpriseSettings() {
  const { data, error } = useData('/api/surprise');
  const [text, setText] = useState('');
  const [playing, setPlaying] = useState(null);
  const currency = useChosenCurrency();
  if (!data) return <Placeholder h={300} pending={!error} className={box}>{error ? t('common.settings_failed') : t('common.settings_loading')}</Placeholder>;
  const add = (e) => {
    e.preventDefault();
    const saying = text.trim();
    if (!saying) return;
    // the usual short words tell the two languages of the library apart
    const sprache = /\b(the|and|is|you|a|of)\b/i.test(saying) ? 'en' : 'de';
    store(data, { own: [...data.own.filter((q) => q.text !== saying), { text: saying, sprache }], hidden: data.hidden.filter((h) => h !== saying) });
    setText('');
  };
  const list = (rows, label, icon, act) => (
    <ul className="divide-y divide-slate-800">
      {rows.map((t) => (
        <li key={t} className="flex items-center gap-2 py-1.5 text-sm text-slate-300">
          <span className="mr-auto min-w-0 break-words">{t}</span>
          <button type="button" onClick={() => act(t)} className="shrink-0 px-2 py-1 rounded-lg text-xs text-slate-400 hover:text-slate-100 hover:bg-slate-800 flex items-center gap-1">{icon}{label}</button>
        </li>
      ))}
    </ul>
  );
  return (
    <div className="space-y-4">
      <section className={box}>
        <h3 className={heading}>{t('surprise.title')}</h3>
        <div className="divide-y divide-slate-800">
          {SWITCHES.map((key) => (
            <div key={key} className="py-3">
              <label className="flex items-start gap-3 max-md:min-h-11 cursor-pointer">
                <span className="mr-auto min-w-0">
                  <span className="block text-sm text-slate-200">{t(`surprise.${key}`)}</span>
                  <span className="block text-[11px] text-slate-500 leading-relaxed">{t(`surprise.${key}_desc`)}</span>
                </span>
                <input type="checkbox" role="switch" className="mt-1 w-4 h-4 shrink-0 accent-sky-500" checked={data[key]} onChange={(e) => store(data, { [key]: e.target.checked })} />
              </label>
              {key !== 'quotes' && (
                <ul className="mt-2 grid gap-x-6 sm:grid-cols-2">
                  {EVENTS.filter((event) => event.startsWith(`${key}.`)).map((event) => (
                    <li key={event} className="flex items-center gap-2">
                      <label className={`mr-auto flex min-w-0 items-center gap-2 py-1.5 max-md:min-h-11 text-[13px] cursor-pointer ${data[key] ? 'text-slate-300' : 'text-slate-600'}`}>
                        <input type="checkbox" className="w-3.5 h-3.5 shrink-0 accent-sky-500" disabled={!data[key]} checked={!data.off?.includes(event)}
                          onChange={(e) => store(data, { off: e.target.checked ? data.off.filter((x) => x !== event) : [...(data.off || []), event] })} />
                        {eventName(event)}
                      </label>
                      <button type="button" onClick={() => setPlaying(event)} title={t('surprise.preview')} aria-label={`${t('surprise.preview')}: ${eventName(event)}`}
                        className="shrink-0 p-1.5 rounded-lg text-slate-500 hover:text-slate-100 hover:bg-slate-800"><Play size={13} /></button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          ))}
        </div>
        <p className="text-[11px] text-slate-500">{t('surprise.note')} {t('surprise.preview_note')}</p>
        {playing && <Show key={playing} banner={{ ...example(playing), currency }} onDone={() => setPlaying(null)} />}
      </section>
      <section className={`${box} space-y-3`}>
        <h3 className={heading}>{t('surprise.own')}</h3>
        <p className="text-[11px] text-slate-500 leading-relaxed">{t('surprise.wikiquote')}</p>
        <form onSubmit={add} className="flex gap-2">
          <input className={`${inp} flex-1 min-w-0`} value={text} maxLength={200} onChange={(e) => setText(e.target.value)} placeholder={t('surprise.yours')} aria-label={t('surprise.own_one')} />
          <button type="submit" className={button} disabled={!text.trim()}>{t('common.add')}</button>
        </form>
        {list(data.own.map((q) => q.text), t('common.delete'), <Trash2 size={12} />, (t) => store(data, { own: data.own.filter((q) => q.text !== t) }))}
        {data.hidden.length > 0 && (
          <details>
            <summary className="text-xs text-slate-400 cursor-pointer">{t('surprise.hidden_n', { length: data.hidden.length })}</summary>
            {list(data.hidden, t('surprise.show_again'), <EyeOff size={12} />, (t) => store(data, { hidden: data.hidden.filter((h) => h !== t) }))}
          </details>
        )}
      </section>
    </div>
  );
}
