// Small surprises: the day's banner about the last completed trading day and a saying about money.
import { useEffect, useState } from 'react';
import { X, PartyPopper, CloudRain, EyeOff, Trash2 } from 'lucide-react';
import library from './sprueche.json';
import { useData, put } from './cache';
import { Placeholder } from './Placeholder';
import { eur, signedEur } from './utils';
import { t, fmtDate, getLang } from './i18n';

const post = (url, body) => fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined });
const localDay = () => new Date().toLocaleDateString('sv-SE');

/* ---------------------------------------------------------------- banner */

let shown = null;   // the banner of this window until it is closed
let asked = '';     // day on which this window has asked
let request = null;

const dayName = (iso) => fmtDate(new Date(`${iso}T12:00:00`), { weekday: 'long', day: 'numeric', month: 'long' });
const monday = (d) => new Date(d.getFullYear(), d.getMonth(), d.getDate() - ((d.getDay() + 6) % 7)).getTime();

function words(b) {
  const day = new Date(`${b.date}T12:00:00`);
  const win = b.tone === 'win';
  const month = fmtDate(day, { month: 'long' });
  const week = monday(day) === monday(new Date()) ? 'this_week' : 'week';
  const title = {
    record: win ? t('surprise.record_win') : t('surprise.record_loss'),
    mark: t('surprise.mark', { mark: eur(b.mark, 0) }),
    high: t('surprise.high'),
    month: t(`surprise.day_${b.tone}_month`, { month }),
    week: t(`surprise.day_${b.tone}_${week}`),
  }[b.kind];
  const gain = b.kind === 'high' || b.kind === 'mark' ? ` ${t('surprise.gain_total', { profit: signedEur(b.profit) })}` : '';
  return { title, text: t('surprise.on_a_day', { day: dayName(b.date), change: signedEur(b.change) }) + gain };
}

export function Banner({ banner, onClose }) {
  const win = banner.tone === 'win';
  const Icon = win ? PartyPopper : CloudRain;
  const { title, text } = words(banner);
  return (
    <div role="status" className={`relative overflow-hidden flex items-start gap-3 rounded-2xl border px-4 py-3 ${win ? 'surprise-win border-emerald-500/40 bg-emerald-500/10' : 'border-slate-700 bg-slate-900/70'}`}>
      {win && <span className="surprise-sparks" aria-hidden="true">{[8, 22, 37, 55, 71, 88].map((x, i) => <i key={x} style={{ left: `${x}%`, animationDelay: `${i * 0.12}s` }} />)}</span>}
      <Icon size={20} className={`mt-0.5 shrink-0 ${win ? 'text-emerald-300' : 'text-slate-500'}`} />
      <div className="min-w-0 mr-auto">
        <div className={`text-sm font-semibold ${win ? 'text-emerald-100' : 'text-slate-300'}`}>{title}</div>
        <div className={`text-sm tabular-nums ${win ? 'text-emerald-200/80' : 'text-slate-400'}`}>{text}</div>
      </div>
      {onClose && <button type="button" onClick={onClose} aria-label={t('common.close')} className="relative shrink-0 -mr-1.5 -mt-0.5 p-2 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800/70"><X size={16} /></button>}
    </div>
  );
}

/** Asks once a day for the banner; only mounted while the real depot is shown. */
export function DayBanner() {
  const [banner, setBanner] = useState(shown);
  useEffect(() => {
    let alive = true;
    const ask = () => {
      if (document.visibilityState !== 'visible') return;
      if (asked !== localDay()) {
        asked = localDay();
        shown = null;
        setBanner(null);
        request = post('/api/surprise/banner').then((r) => (r.ok ? r.json() : null))
          .then((d) => { shown = d?.banner || null; }).catch(() => { asked = ''; });
      }
      request.then(() => alive && setBanner(shown)); // also after a switch of tabs or accounts while under way
    };
    ask();
    document.addEventListener('visibilitychange', ask); // the app stays open over night
    return () => { alive = false; document.removeEventListener('visibilitychange', ask); };
  }, []);
  if (!banner) return null;
  return <div className="mb-4"><Banner banner={banner} onClose={() => { shown = null; setBanner(null); }} /></div>;
}

/* ---------------------------------------------------------------- sayings */

// the same order on every device, mixed over languages and kinds
const hash = (s) => [...s].reduce((h, c) => Math.imul(h ^ c.charCodeAt(0), 16777619), 2166136261) >>> 0;
let step = 0; // clicks of this window
// days since 1970 in local time: a new saying every day
const dayNumber = () => Math.floor((Date.now() - new Date().getTimezoneOffset() * 60e3) / 864e5);

function pool(cfg) {
  const own = cfg.own.map((q) => ({ ...q, quelle: '' }));
  // German readers get both languages of the library; everyone else the English part
  const known = getLang() === 'de' ? library : library.filter((q) => q.sprache === 'en');
  return [...known, ...own].filter((q) => !cfg.hidden.includes(q.text)).sort((a, b) => hash(a.text) - hash(b.text));
}

export function Quote({ config, onHide }) {
  const [n, setN] = useState(step);
  const list = pool(config);
  if (!list.length) return null;
  const q = list[(dayNumber() + n) % list.length];
  // who said it; without a person, what kind of saying it is (own ones are the reader's)
  const source = q.quelle.split(', https://')[0] || t(`surprise.by_${q.art || 'own'}`);
  return (
    // a fixed height, so that neither loading nor the next saying moves anything
    <figure className={`group relative mx-auto w-full max-w-2xl h-52 sm:h-44 overflow-hidden ${box}`}>
      <span aria-hidden="true" className="pointer-events-none absolute left-4 top-1 sm:left-6 font-serif text-7xl leading-none text-sky-400/25 select-none">“</span>
      <button type="button" onClick={() => { step = n + 1; setN(step); }} title={t('surprise.next')}
        className="w-full h-full flex flex-col items-center justify-center-safe gap-3 overflow-y-auto px-5 text-center rounded-xl">
        <blockquote lang={q.sprache} className={`max-w-2xl font-serif text-balance break-words text-slate-200 ${q.text.length > 110 ? 'text-base leading-snug' : 'text-lg sm:text-xl leading-snug'}`}>{q.text}</blockquote>
        <figcaption className="text-xs text-slate-500">— {source}</figcaption>
      </button>
      {onHide && <button type="button" onClick={() => onHide(q.text)} title={t('surprise.hide')} aria-label={t('surprise.hide')}
        className="absolute right-2 top-2 p-2 rounded-lg text-slate-600 hover:text-slate-300 md:opacity-0 md:group-hover:opacity-100 focus-visible:opacity-100"><EyeOff size={14} /></button>}
    </figure>
  );
}

async function store(current, changes) {
  put('/api/surprise', { ...current, ...changes }); // at once on screen
  await post('/api/surprise', changes);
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
const example = (tone) => {
  const d = new Date();
  do d.setDate(d.getDate() - 1); while (d.getDay() === 0 || d.getDay() === 6);
  return { tone, kind: tone === 'win' ? 'record' : 'month', date: d.toLocaleDateString('sv-SE'), change: tone === 'win' ? 123.45 : -67.89, profit: 1234.56 };
};

export function SurpriseSettings() {
  const { data, error } = useData('/api/surprise');
  const [text, setText] = useState('');
  const [preview, setPreview] = useState(false);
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
            <label key={key} className="py-3 flex items-start gap-3 cursor-pointer">
              <span className="mr-auto min-w-0">
                <span className="block text-sm text-slate-200">{t(`surprise.${key}`)}</span>
                <span className="block text-[11px] text-slate-500 leading-relaxed">{t(`surprise.${key}_desc`)}</span>
              </span>
              <input type="checkbox" role="switch" className="mt-1 w-4 h-4 shrink-0 accent-sky-500" checked={data[key]} onChange={(e) => store(data, { [key]: e.target.checked })} />
            </label>
          ))}
        </div>
        <p className="text-[11px] text-slate-500 mb-3">{t('surprise.note')}</p>
        <button type="button" className={button} aria-expanded={preview} onClick={() => setPreview((p) => !p)}>{preview ? t('surprise.preview_close') : t('surprise.preview')}</button>
        {preview && (
          <div className="mt-3 space-y-2">
            <p className="text-[11px] text-slate-500">{t('surprise.preview_note')}</p>
            <Banner banner={example('win')} />
            <Banner banner={example('loss')} />
            <Quote config={data} />
          </div>
        )}
      </section>
      <section className={`${box} space-y-3`}>
        <h3 className={heading}>{t('surprise.own')}</h3>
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
