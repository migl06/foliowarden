import { useEffect, useState } from 'react';
import { indexName } from './comparisonList';
import {
  Bot, ShieldCheck, ShieldAlert, Play, Square, ChevronRight, Database, Sparkles, Search, ListChecks, ArrowRightLeft,
  ShoppingCart, NotebookPen, Check, X, Clock, Zap, Shield, TrendingUp, Layers, Wallet, Ban, Scale, Lock, Target,
} from 'lucide-react';
import { Card } from './Views';
import { ModelBadge, ProfileMissing } from './SimOverview';
import { isLive, isOldRun, onPhone, phoneNote, simModelName, startRun, useSimAction } from './simRun';
import { Fold, useNarrow } from './Fold';
import { eur, signedEur, pct, num, share, tone } from './utils';
import { isoDay, useKiTarget } from './kiPoint';
import { t, date, fmtDate, germanTime, plainForms, term } from './i18n';
import { frozen } from './frozen';


const KIND = { START: ['start', 'text-sky-300'], BUY: ['buy', 'text-emerald-300'], SELL: ['sell', 'text-amber-300'], STOP: ['stop', 'text-slate-300'], DIV: ['div', 'text-emerald-300'], SPLIT: ['split', 'text-sky-300'], NOTE: ['note', 'text-violet-300'], END: ['end', 'text-rose-300'], RULES: ['rules', 'text-sky-300'] };
const FLAG = { ZIEL_ERREICHT: 'sim.flag_target', SCHNELLGEWINN: 'sim.flag_quick', STOP_NAH: 'sim.flag_stop' };
const TRIGGER = { stop: 'sim.trigger_stop', profit_stop: 'sim.trigger_profit', trailing: 'sim.trigger_trailing', auto_breakeven: 'sim.trigger_auto' };
const triggerText = (x) => (TRIGGER[x] ? ` ${t(TRIGGER[x])}` : '');
// Times and periods of the rules come from the user's profile via the server; an older snapshot on the phone may lack them
const roundAt = (sim, key = 'sim.at_time') => (sim.view?.round_time ? ` ${germanTime(key, sim.view.round_time)}` : '');
const shortTerm = (sim) => (sim.predictions?.windows?.short_days ? `1–${sim.predictions.windows.short_days}` : t('sim.few'));
const midTerm = (sim) => {
  const m = Math.round((sim.predictions?.windows?.mid_days || 0) / 21);
  return m > 1 ? t('sim.months_to', { m }) : m === 1 ? t('sim.one_month') : t('sim.mid_term');
};
const STATUS = { erreicht: 'text-emerald-400', verfehlt: 'text-rose-400', offen: 'text-slate-400' };
const th = 'py-2 pr-3 font-medium whitespace-nowrap';
const td = 'py-2 pr-3 tabular-nums whitespace-nowrap';

const Stat = ({ label, children }) => (
  <div><div className="text-xs text-slate-500">{label}</div><div className="text-base font-semibold tabular-nums mt-0.5">{children}</div></div>
);
const Reason = ({ label = t('sim.why_bought'), text }) => (text ? (
  <details className="mt-1 text-xs text-slate-400"><summary className="cursor-pointer text-sky-300/80 hover:text-sky-300 select-none">{label}</summary><div className="mt-1 whitespace-pre-line text-slate-300 leading-relaxed max-w-3xl">{text}</div></details>
) : null);

function Forecast({ f }) {
  if (!f) return <span className="text-slate-600">–</span>;
  return (
    <div>
      <div>+{num(f.target_pct)} % → {eur(f.target_price)} <span className="text-slate-500">({f.prob_pct ?? '?'} %)</span></div>
      <div className={`text-xs ${STATUS[f.status]}`}>
        {f.status === 'erreicht' ? t('sim.fc_hit', { hit_date: date(f.hit_date) }) : f.status === 'verfehlt' ? t('sim.fc_missed') : t('sim.fc_open', { days_left: f.days_left })}
        {f.max_gain_pct != null && <span className="text-slate-500">{' '}{t('sim.fc_max', { max_gain_pct: pct(f.max_gain_pct) })}</span>}
      </div>
    </div>
  );
}

function HitRate({ label, s }) {
  return (
    <div className="rounded-xl border border-slate-800 bg-slate-950/40 p-4">
      <div className="text-xs uppercase tracking-wide text-slate-500">{label}</div>
      <div className="text-2xl font-semibold tabular-nums mt-1">{s.hit_rate_pct == null ? '–' : share(s.hit_rate_pct)}</div>
      <div className="text-xs text-slate-400 mt-1">
        {s.evaluated ? t('sim.hits_of', { hits: s.hits, evaluated: s.evaluated }) : t('sim.none_evaluated')}{s.open ? t('sim.still_open', { open: s.open, x: s.open_hits ? t('sim.open_hits', { open_hits: s.open_hits }) : '' }) : ''}
      </div>
      {s.avg_predicted_pct != null && <div className="text-xs text-slate-500 mt-0.5">{t('sim.avg_predicted', { avg_predicted_pct: num(s.avg_predicted_pct) })}</div>}
    </div>
  );
}

/** Minimal Markdown for the instruction text: headings, lists, **bold**, `code`. */
function inline(text) {
  return text.split(/(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\([^)]+\))/g).map((part, i) => {
    if (part.startsWith('**')) return <strong key={i} className="text-slate-100">{part.slice(2, -2)}</strong>;
    if (part.startsWith('`')) return <code key={i} className="text-sky-300 text-[0.85em]">{part.slice(1, -1)}</code>;
    const link = part.match(/^\[([^\]]+)\]\((https?:\/\/[^)\s]+)\)$/);
    if (link) return <a key={i} href={link[2]} target="_blank" rel="noreferrer" className="text-sky-300 hover:underline">{link[1]}</a>;
    return part;
  });
}
const mdCells = (row) => row.replace(/^\||\|$/g, '').split('|').map((c) => c.trim());
function MdTable({ rows }) {
  const [head, ...rest] = rows.map(mdCells);
  const body = rest.filter((r) => !r.every((c) => /^:?-+:?$/.test(c)));
  return (
    <div className="overflow-x-auto my-1">
      <table className="w-full text-xs sm:text-sm">
        <thead><tr>{head.map((c, i) => <th key={i} className="text-left font-medium text-slate-400 py-1 pr-3 whitespace-nowrap">{inline(c)}</th>)}</tr></thead>
        <tbody>{body.map((r, ri) => <tr key={ri} className="border-t border-slate-800/70">{r.map((c, ci) => <td key={ci} className="py-1 pr-3 align-top">{inline(c)}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}
function Markdown({ text }) {
  const lines = text.split('\n');
  const out = [];
  for (let i = 0; i < lines.length; i += 1) {
    const line = lines[i];
    const s = line.trim();
    if (s.startsWith('|')) {
      const rows = [];
      while (i < lines.length && lines[i].trim().startsWith('|')) { rows.push(lines[i].trim()); i += 1; }
      i -= 1;
      out.push(<MdTable key={i} rows={rows} />);
      continue;
    }
    const indent = line.match(/^\s*/)[0].length;
    const bullet = s.match(/^(-|\d+\.)\s+(.*)$/);
    if (!s) out.push(<div key={i} className="h-1" />);
    else if (/^#{1,4} /.test(s)) out.push(<h4 key={i} className="text-base font-semibold text-slate-100 pt-3">{inline(s.replace(/^#+ /, ''))}</h4>);
    else if (bullet) {
      out.push(
        <div key={i} className="flex gap-2" style={{ paddingLeft: `${indent * 0.45 + 0.25}rem` }}>
          <span className="text-slate-500 shrink-0">{bullet[1] === '-' ? '•' : bullet[1]}</span><span>{inline(bullet[2])}</span>
        </div>,
      );
    } else out.push(<p key={i} style={{ paddingLeft: indent ? `${indent * 0.45 + 1.1}rem` : 0 }}>{inline(s)}</p>);
  }
  return <div className="space-y-1.5 text-sm text-slate-300 leading-relaxed">{out}</div>;
}

/** Who trades the book: the AI agent or the fixed rules of the control group. */
const actorOf = (sim) => {
  const id = sim?.book === 'regel' ? 'regel' : 'ki';
  return { id, who: t(`sim.who_${id}`), by: t(`sim.by_${id}`), of: t(`sim.of_${id}`), short: t(`sim.short_${id}`) };
};

/** Where the price is between stop-loss and target. */
function RangeBar({ p }) {
  const top = Math.max(p.protect_price || 0, p.take_profit_price, p.target_mid_price || 0, p.price);
  const lo = Math.min(p.stop, p.price);
  const x = (v) => `${Math.min(100, Math.max(0, ((v - lo) / (top - lo || 1)) * 100))}%`;
  return (
    <div className="mt-4 mb-6">
      <div className="relative h-2 rounded-full bg-gradient-to-r from-rose-500/50 via-slate-700 to-emerald-500/50">
        <div className="absolute -top-1 h-4 w-0.5 bg-slate-300" style={{ left: x(p.avg_price) }} title={t('sim.bar_avg', { avg_price: eur(p.avg_price) })} />
        <div className="absolute -top-1 h-4 w-0.5 bg-amber-300" style={{ left: x(p.take_profit_price) }} title={t('sim.bar_zone', { take_profit_pct: num(p.take_profit_pct, 0), take_profit_price: eur(p.take_profit_price) })} />
        {p.protect_price && <div className="absolute -top-1 h-4 w-0.5 bg-emerald-400" style={{ left: x(p.protect_price) }} title={t('sim.bar_protect', { protect_price: eur(p.protect_price), protect_pct: num(p.protect_pct, 0) })} />}
        <div className="absolute -top-1.5 h-5 w-5 -ml-2.5 rounded-full border-2 border-slate-950 bg-sky-400" style={{ left: x(p.price) }} title={t('sim.bar_price', { price: eur(p.price) })} />
      </div>
      <div className="relative text-[11px] text-slate-500 mt-2 md:h-4 max-md:flex max-md:flex-wrap max-md:justify-between max-md:gap-x-3">
        <span className="md:absolute md:left-0 text-rose-300">{t('sim.stop_at', { stop: eur(p.stop) })}</span>
        <span className="md:absolute md:-translate-x-1/2" style={{ left: x(p.avg_price) }}>{t('sim.entry')}</span>
        <span className="md:absolute md:right-0 text-emerald-300">{p.target_mid_price && p.target_mid_price >= (p.protect_price || p.take_profit_price) ? t('sim.target_at', { target_mid_price: eur(p.target_mid_price) }) : t('sim.protection_at', { x: eur(p.protect_price || p.take_profit_price) })}</span>
      </div>
    </div>
  );
}

const Info = ({ label, value, children, accent = 'text-slate-100' }) => (
  <div className="rounded-xl bg-slate-950/40 border border-slate-800 p-3">
    <div className="text-xs text-slate-500">{label}</div>
    <div className={`font-semibold tabular-nums ${accent}`}>{value}</div>
    <div className="text-xs text-slate-400 mt-1 leading-relaxed">{children}</div>
  </div>
);

const fcText = (f) => (!f ? null : f.status === 'erreicht' ? t('sim.fc_hit_mark', { hit_date: date(f.hit_date) }) : f.status === 'verfehlt' ? t('sim.fc_missed_mark') : t('sim.fc_running', { days_left: f.days_left, x: f.max_gain_pct != null ? t('sim.fc_max_so_far', { max_gain_pct: pct(f.max_gain_pct) }) : '' }));

function PositionCard({ sim, p, forecast, actor }) {
  return (
    <div data-ki={`pos:${p.name}`} className="rounded-2xl border border-slate-800 bg-slate-900/40 p-4">
      <div className="flex flex-wrap items-start gap-2">
        <div>
          <div className="text-lg font-semibold">{p.name}</div>
          <div className="text-xs text-slate-500">{t('sim.pos_line', { x: term('sector', p.sector), shares: p.shares, opened_date: date(p.opened_date), weight_pct: num(p.weight_pct) })}</div>
        </div>
        <div className="ml-auto text-right">
          <div className={`text-lg font-semibold tabular-nums ${tone(p.value - p.cost)}`}>{signedEur(p.value - p.cost)}</div>
          <div className="text-xs tabular-nums text-slate-500">{t('sim.if_sold')}{' '}<span className={tone(p.gain)}>{signedEur(p.gain)} · {pct(p.gain_pct)}</span></div>
        </div>
      </div>
      {(p.flags.length > 0 || p.profit_locked) && <div className="mt-2 flex flex-wrap gap-1.5">{p.profit_locked && <span className="text-xs px-2 py-0.5 rounded-md bg-emerald-500/15 text-emerald-200">{t('sim.gain_locked')}</span>}{p.flags.map((f) => <span key={f} className="text-xs px-2 py-0.5 rounded-md bg-sky-500/15 text-sky-200">{FLAG[f] ? t(FLAG[f]) : f}</span>)}</div>}

      {p.price_as_of !== undefined && <div className="mt-2 text-xs text-amber-300">{p.price_as_of ? t('sim.old_price', { price_as_of: date(p.price_as_of, 'moment') }) : t('sim.no_price')}</div>}

      <RangeBar p={p} />

      <div className="grid sm:grid-cols-2 gap-2.5">
        <Info label={t('sim.entry_to_price')} value={`${eur(p.avg_price)} → ${eur(p.price)}`}>
          {t('sim.invested_now', { cost: eur(p.cost), value: eur(p.value), x: p.opened_date === new Date().toLocaleDateString('sv-SE') ? t('sim.bought_today') : t('sim.today_change', { day_pct: pct(p.day_pct) }) })}
        </Info>
        <Info label={t('sim.stop_auto')} value={eur(p.stop)} accent="text-rose-300">
          {p.stop >= p.breakeven_stop - 0.01
            ? <>{t('sim.stop_above_entry')}</>
            : <>{t('sim.stop_would', { stop: eur(p.stop), stop_pct_from_entry: pct(p.stop_pct_from_entry), stop_result_eur: signedEur(p.stop_result_eur, 0), stop_result_pct: pct(p.stop_result_pct) })}</>}
          {' '}{t('sim.distance', { stop_dist_pct: num(Math.abs(p.stop_dist_pct)) })}
        </Info>
        <Info label={t('sim.protect_auto')} value={p.profit_locked ? t('sim.protect_active', { stop: eur(p.stop) }) : t('sim.from_price', { price: eur(p.protect_price || p.take_profit_price) })} accent="text-emerald-300">
          {p.trail_pct == null
            ? <>{t('sim.breakeven_from', { take_profit_pct: num(p.take_profit_pct, 0) })}</>
            : p.profit_locked
              ? <>{t('sim.trailing_active', { trail_pct: num(p.trail_pct), stop_result_eur: signedEur(p.stop_result_eur, 0), stop_result_pct: pct(p.stop_result_pct) })}</>
              : <>{t('sim.trailing_ahead', { protect_dist_pct: pct(p.protect_dist_pct), protect_price: eur(p.protect_price), protect_pct: num(p.protect_pct, 0), trail_pct: num(p.trail_pct) })}{' '}{p.take_profit_dist_pct > 0 ? <>{t('sim.zone_check_ahead', { take_profit_price: eur(p.take_profit_price), take_profit_pct: num(p.take_profit_pct, 0), who: actor.who })}</> : <>{t('sim.zone_check_now', { take_profit_pct: num(p.take_profit_pct, 0), who: actor.who })}</>}</>}
        </Info>
        {actor.id === 'regel' ? (
          <Info label={t('sim.hold_rule')} value={sim.view ? t('sim.hold_rule_value', { hold_top: sim.view.hold_top, hold_rsi_max: num(sim.view.hold_rsi_max, 0) }) : '–'}>
            {t('sim.hold_rule_text', { take_profit_pct: num(p.take_profit_pct, 0), x: sim.view ? ` ${sim.view.hold_top}` : '' })}
          </Info>
        ) : (
          <Info label={t('sim.forecast_at_buy')} value={p.target_short_price ? `${eur(p.target_short_price)} / ${eur(p.target_mid_price)}` : '–'}>
            {p.target_short_price ? <>
              {t('sim.forecast_short', { sim: shortTerm(sim), target_short_pct: num(p.target_short_pct), x: p.prob_short_pct == null ? '?' : num(p.prob_short_pct), short: fcText(forecast?.short) })}<br />
              {t('sim.forecast_mid', { sim: midTerm(sim), target_mid_pct: num(p.target_mid_pct), x: p.prob_mid_pct == null ? '?' : num(p.prob_mid_pct), mid: fcText(forecast?.mid) })}
            </> : t('sim.no_forecast')}
          </Info>
        )}
      </div>

      {p.flags.includes('ZIEL_ERREICHT') && (
        <div className="mt-3 rounded-xl bg-amber-900/20 border border-amber-900/50 p-3">
          <div className="text-xs text-amber-400 mb-1 font-semibold">{t('sim.zone_title', { who: actor.who })}</div>
          <div className="text-sm text-slate-300 whitespace-pre-line leading-relaxed">
            {t('sim.zone_text', { take_profit_pct: num(p.take_profit_pct, 0), who: actor.who, sim: roundAt(sim), recheck_step_pct: num(p.recheck_step_pct, 0), recheck_step_pct2: num(p.recheck_step_pct, 0) })}
          </div>
        </div>
      )}
      <Reason label={t('sim.why_who_bought', { who: actor.who })} text={p.reason} />
      <div className="mt-2 text-xs text-slate-500">
        {t('sim.held_since', { x: p.sellable ? t('sim.sellable') : t('sim.not_sellable', { by: actor.by, sell_block: frozen(p.sell_block) }), trading_days: p.trading_days })}
      </div>
    </div>
  );
}

const agentText = (agent) => (agent?.started
  ? `${date(agent.started, 'moment')} · ${agent.running ? t('sim.running') : agent.ok ? t('sim.success') : frozen(agent.limit_note) || t('sim.aborted')}${agent.trigger ? ` · ${frozen(agent.trigger)}` : ''}`
  : t('sim.none_yet'));

/** AI agent vs. control group without AI vs. MSCI World since the start (both depots run with the same rules). */
export function SimCompare({ sim, compact = false }) {
  const narrow = useNarrow();
  const c = sim.compare || {};
  const items = [
    { id: 'ki', label: t('sim.short_ki'), sub: simModelName(sim) && sim.book === 'ki' ? simModelName(sim) : t('sim.with_ai'), v: c.ki?.return_pct, eur: c.ki?.return_eur, cls: 'border-amber-500/40 bg-amber-500/10', text: 'text-amber-200' },
    { id: 'regel', label: t('sim.without_ai'), sub: t('sim.rules_depot'), v: c.regel?.return_pct, eur: c.regel?.return_eur, cls: 'border-teal-500/40 bg-teal-500/10', text: 'text-teal-200' },
    { id: 'bm', label: indexName(c.benchmark?.name), sub: t('sim.buy_and_hold'), v: c.benchmark?.return_pct, cls: 'border-slate-700 bg-slate-800/40', text: 'text-slate-200' },
  ];
  const gain = (i) => signedEur(i.eur, narrow && Math.abs(i.eur) >= 1000 ? 0 : 2);   // narrow columns: no cents
  // "vorne" only once there is something to compare (not on the start day, not on a tie)
  const vals = items.map((i) => i.v).filter((v) => v != null);
  const best = Math.max(...vals);
  const started = c.ki?.start_date && c.ki.start_date < new Date().toLocaleDateString('sv-SE');
  const showBest = started && vals.filter((v) => Math.abs(v - best) < 0.005).length === 1;
  return (
    <div className={`tiles tiles-3 grid grid-cols-3 gap-2 ${compact ? '' : 'sm:gap-3'}`}>
      {items.map((i) => (
        <div key={i.id} className={`rounded-xl border p-3 max-md:p-2.5 ${i.cls} ${sim.book === i.id ? 'ring-1 ring-white/20' : ''}`}>
          <div className={`text-xs font-semibold ${i.text}`}>{i.label}{showBest && i.v === best && <span className="ml-1.5 text-[10px] px-1.5 py-0.5 rounded bg-white/10 text-white">{t('sim.ahead')}</span>}</div>
          <div className={`text-xl font-bold tabular-nums mt-0.5 max-md:whitespace-nowrap ${tone(i.v)}`}>{i.v == null ? '–' : pct(i.v)}</div>
          {narrow && i.eur != null && <div className="text-[11px] text-slate-400 tabular-nums">{gain(i)}</div>}
          <div className="text-[11px] text-slate-400 truncate max-sm:whitespace-normal">{!narrow && i.eur != null ? `${gain(i)} · ` : ''}{i.sub}</div>
        </div>
      ))}
    </div>
  );
}

/** Stop-loss, profit protection, forecast and buy reason for every open position. */
export function SimPositionCards({ sim }) {
  const narrow = useNarrow();
  const pr = sim.predictions || { items: [] };
  if (!sim.positions?.length) return null;
  const card = (p) => <PositionCard key={p.symbol} sim={sim} p={p} actor={actorOf(sim)} forecast={pr.items.find((i) => i.symbol === p.symbol && i.date === p.opened_date)} />;
  if (narrow) {
    return (
      <div className="space-y-2">
        <h2 className="text-sm text-slate-400 px-1">{t('sim.cards_title')}</h2>
        {sim.positions.map((p) => <Fold key={p.symbol} title={p.name} hint={t('sim.cards_hint', { stop: eur(p.stop), stop_dist_pct: num(Math.abs(p.stop_dist_pct)) })}
          badge={<span className={`text-sm font-medium tabular-nums ${tone(p.value - p.cost)}`}>{signedEur(p.value - p.cost)}</span>}><div className="-mx-2">{card(p)}</div></Fold>)}
      </div>
    );
  }
  return (
    <Card title={t('sim.cards_title_long')}>
      {/* flex, not grid: a last row with fewer cards shares the full width */}
      <div className="flex flex-wrap gap-3">{sim.positions.map((p) => <div key={p.symbol} className="flex flex-col *:flex-1 min-w-0 grow basis-full lg:basis-[calc(50%-0.375rem)] 2xl:basis-[calc(33.333%-0.5rem)]">{card(p)}</div>)}</div>
    </Card>
  );
}

/** Closed trades with Claude's buy and sell reasons and what triggered the sale. */
export function SimClosedTrades({ sim }) {
  const closed = sim.closed || [];
  return (
    <Card title={t('sim.closed_title')}>
      {closed.length === 0 ? <div className="text-sm text-slate-500 py-4 text-center">{t('sim.closed_none')}</div> : (
        <div className="overflow-x-auto"><table className="w-full text-sm">
          <thead><tr className="text-left text-xs text-slate-500 border-b border-slate-800">
            {[t('sim.col_stock'), t('sim.kind_buy'), t('sim.kind_sell'), t('sim.col_days'), t('sim.col_invested'), t('sim.col_proceeds'), t('sim.col_gain'), t('sim.col_sold_by')].map((h) => <th key={h} className={th}>{h}</th>)}
          </tr></thead>
          <tbody>{closed.map((c) => (
            <tr key={`${c.symbol}-${c.closed_date}-${c.sell_value}`} data-ki={`closed:${isoDay(c.closed_date)}:${c.name}`} className="border-b border-slate-800/60 align-top">
              <td className="py-2 pr-3 min-w-[12rem]"><div className="font-medium">{c.name}</div><Reason text={c.buy_reason} /><Reason label={t('sim.why_sold')} text={c.sell_reason} /></td>
              <td className={td}>{date(c.opened_date)}</td>
              <td className={td}>{date(c.closed_date)}</td>
              <td className={td}>{c.days}</td>
              <td className={td}>{eur(c.buy_value)}</td>
              <td className={td}>{eur(c.sell_value)}</td>
              <td className={`${td} ${tone(c.profit)}`}>{signedEur(c.profit)}<div className="text-xs">{pct(c.profit_pct)}</div></td>
              <td className={td}>{c.trigger === 'stop' ? <span className="text-rose-300">Stop-Loss</span> : c.trigger === 'profit_stop' ? <span className="text-emerald-300">{t('sim.protection')}</span> : actorOf(sim).short}</td>
            </tr>
          ))}</tbody>
        </table></div>
      )}
    </Card>
  );
}

/** Claude's forecasts at purchase vs. what actually happened, with hit rates. */
export function SimForecasts({ sim }) {
  const pr = sim.predictions || { items: [], short: {}, mid: {}, windows: {} };
  return (
    <Card title={t('sim.forecast_check')}>
      <div className="grid sm:grid-cols-2 gap-3 mb-4">
        <HitRate label={t('sim.short_targets', { x: pr.windows?.short_days ?? '?' })} s={pr.short || {}} />
        <HitRate label={t('sim.mid_targets', { x: pr.windows?.mid_days ?? '?' })} s={pr.mid || {}} />
      </div>
      {pr.items.length === 0 ? <div className="text-sm text-slate-500 py-4 text-center">{t('sim.no_forecasts')}</div> : (
        <div className="overflow-x-auto"><table className="w-full text-sm">
          <thead><tr className="text-left text-xs text-slate-500 border-b border-slate-800">
            {[t('sim.col_stock'), t('sim.kind_buy'), t('sim.col_fc_short'), t('sim.col_fc_mid'), t('sim.col_trade_result')].map((h) => <th key={h} className={th}>{h}</th>)}
          </tr></thead>
          <tbody>{pr.items.map((i) => (
            <tr key={`${i.symbol}-${i.date}-${i.price}`} data-ki={`forecast:${isoDay(i.date)}:${i.name}`} className="border-b border-slate-800/60 align-top">
              <td className="py-2 pr-3 font-medium whitespace-nowrap">{i.name}</td>
              <td className={td}>{date(i.date)}<div className="text-xs text-slate-500">{eur(i.price)}</div></td>
              <td className={td}><Forecast f={i.short} /></td>
              <td className={td}><Forecast f={i.mid} /></td>
              <td className={td}>{i.outcome ? <><span className={tone(i.outcome.profit_pct)}>{pct(i.outcome.profit_pct)}</span><div className="text-xs text-slate-500">{i.outcome.state === 'verkauft' ? `${t('sim.sold_on', { day: date(i.outcome.date) })}${triggerText(i.outcome.trigger)}` : t('sim.still_held')}</div></> : '–'}</td>
            </tr>
          ))}</tbody>
        </table></div>
      )}
      <p className="text-xs text-slate-500 mt-3">{t('sim.forecast_note')}</p>
    </Card>
  );
}

const AGENT_VIEWS = [
  { id: 'data', label: 'sim.view_data', hint: 'sim.view_data_hint', icon: Database }, // i18n-ok
  { id: 'guide', label: 'sim.view_guide', hint: 'sim.view_guide_hint', icon: Sparkles }, // i18n-ok
];

/** The KI-Agent tab: status on top, then either the raw data or the illustrated explanation of its instructions. */
export function AgentView({ sim, reload }) {
  const [view, setView] = useState(() => { try { return localStorage.getItem('depot.agentView') === 'guide' ? 'guide' : 'data'; } catch { return 'data'; } });
  const pick = (v) => { setView(v); try { localStorage.setItem('depot.agentView', v); } catch { /* private mode */ } };
  const kiTarget = useKiTarget();
  useEffect(() => { if (kiTarget?.tab === 'agent' && kiTarget.sub) setView(kiTarget.sub); }, [kiTarget?.n]); // eslint-disable-line react-hooks/exhaustive-deps
  if (sim.book === 'regel') return <RegelView sim={sim} />;
  return (
    <div className="space-y-4">
      <AgentStatus sim={sim} reload={reload} />
      <div className="flex flex-wrap gap-1 rounded-2xl bg-slate-900/70 border border-slate-800 p-1 w-fit">
        {AGENT_VIEWS.map(({ id, label, hint, icon: Icon }) => (
          <button key={id} onClick={() => pick(id)} className={`flex items-center gap-2.5 px-4 py-2 rounded-xl text-left transition ${view === id ? (id === 'guide' ? 'bg-gradient-to-r from-violet-500/25 to-sky-500/20 text-white border border-violet-400/30' : 'bg-slate-800 text-white border border-slate-700') : 'text-slate-400 hover:text-slate-200 border border-transparent'}`}>
            <Icon size={16} className={view === id && id === 'guide' ? 'text-violet-300' : ''} />
            <span><span className="block text-sm font-medium">{t(label)}</span><span className="block text-[11px] text-slate-500">{t(hint)}</span></span>
          </button>
        ))}
      </div>
      {view === 'guide' ? <AgentGuide sim={sim} /> : <AgentData sim={sim} />}
    </div>
  );
}

/** The control group's tab: how it decides, its last round, then the same raw data as for the AI agent. */
function RegelView({ sim }) {
  const run = sim.run, bot = sim.agent;
  return (
    <div className="space-y-4">
      <Card title={t('sim.rules_depot_title')}>
        <div className="text-sm text-slate-400 space-y-1">
          <div className="flex flex-wrap items-center gap-2 pb-1">
            <span className="text-xs px-2 py-0.5 rounded-md bg-teal-500/15 text-teal-200 border border-teal-500/30">{t('sim.no_ai_rules')}</span>
            <span className="text-xs text-slate-500">{t('sim.same_start')}</span>
          </div>
          <div>{t('sim.last_round', { bot: agentText(bot) })}</div>
          <div>{t('sim.bot_schedule', { sim: roundAt(sim, 'sim.from_time'), take_profit_review_pct: num(run.rules.take_profit_review_pct, 0) })}</div>
          {!run.active && <div className="text-amber-300">{t('sim.ended_note')}</div>}
        </div>
        {bot?.summary && <Reason label={t('sim.last_round_result')} text={frozen(bot.summary)} />}
      </Card>
      <div data-ki="bot_rules"><Section title={t('sim.how_rules_decide')} sub={t('sim.how_rules_sub')}>
        <div className="space-y-2.5">
          {(sim.bot_rules || []).map((r, i) => (
            <div key={r} className={`flex gap-3 rounded-xl border p-3.5 ${TONE.teal.box}`}>
              <span className="w-7 h-7 rounded-lg flex items-center justify-center shrink-0 bg-teal-500/15 text-teal-300 text-sm font-bold">{i + 1}</span>
              <span className="text-sm text-slate-200 leading-relaxed">{frozen(r)}</span>
            </div>
          ))}
        </div>
        <div className="mt-4"><SimCompare sim={sim} /></div>
      </Section></div>
      <AgentData sim={sim} />
    </div>
  );
}

function AgentStatus({ sim, reload }) {
  const { busy, msg, act } = useSimAction(reload);
  const run = sim.run, agent = sim.agent;
  const live = isLive(sim);
  return (
      <Card title={t('sim.short_ki')} action={
        onPhone() || isOldRun(sim) ? null : <div className="flex gap-2">
          {run.active ? <>
            <button disabled={busy || agent?.running} onClick={() => act(live ? '/api/live/agent/run' : '/api/sim/agent/run')} className="px-3 py-1.5 rounded-lg text-xs border border-slate-700 hover:bg-slate-800 text-slate-300 disabled:opacity-40"><Bot size={13} className="inline mr-1" />{t('sim.run_now')}</button>
            <button disabled={busy} onClick={() => act(live ? '/api/live/end' : '/api/sim/end', live ? `${t('sim.end_live')} ${t('sim.end_live_note')}` : t('sim.end_sim'))} className="px-3 py-1.5 rounded-lg text-xs border border-slate-700 hover:bg-slate-800 text-slate-400"><Square size={12} className="inline mr-1" />{t('sim.end')}</button>
          </> : (
            <button disabled={busy} onClick={() => startRun(live, act)} className="px-3 py-1.5 rounded-lg text-xs bg-sky-500 hover:bg-sky-400 text-slate-950 font-medium disabled:opacity-40"><Play size={12} className="inline mr-1" />{live ? t('sim.new_live') : t('sim.new_sim')}</button>
          )}
        </div>}>
        <ProfileMissing sim={sim} />
        <div className="text-sm text-slate-400 space-y-1">
          {onPhone() && <div className="text-xs text-sky-300">{phoneNote()}</div>}
          <div className="flex flex-wrap items-center gap-2 pb-1">
            <ModelBadge sim={sim} />
            {sim.instructions && <span className="text-xs text-slate-500">{t('sim.fixed_model', { model: sim.instructions.model_name, x: sim.instructions.prompt_version ? t('sim.prompt_version', { prompt_version: sim.instructions.prompt_version }) : '' })}</span>}
          </div>
          <div>{t('sim.last_round_line', { agent: agentText(agent), x: agent?.model_name && !agent.running ? t('sim.with_model', { model_name: agent.model_name }) : '', x2: agent?.turns ? t('sim.steps', { turns: agent.turns }) : '', x3: agent?.duration_s ? t('sim.minutes', { x: Math.round(agent.duration_s / 60) }) : '' })}</div>
          {live ? <div>{t('sim.auto_live', { sim: roundAt(sim, 'sim.from_time'), take_profit_review_pct: num(run.rules.take_profit_review_pct, 0) })}</div> : <div>{t('sim.auto_sim', { sim: roundAt(sim), take_profit_review_pct: num(run.rules.take_profit_review_pct, 0) })}</div>}
          {!run.active && <div className="text-amber-300">{live ? t('sim.live_ended') : t('sim.sim_ended', { x: sim.view ? ` (${eur(sim.view.start_capital_eur, 0)})` : '' })}</div>}
        </div>
        {agent?.summary && !agent.running && (
          <details className="mt-1 text-xs text-slate-400"><summary className="cursor-pointer text-sky-300/80 hover:text-sky-300 select-none">{t('sim.final_report')}</summary><div className="mt-2 max-w-3xl"><Markdown text={agent.summary} /></div></details>
        )}
        {msg && <div className="text-sm text-slate-300 mt-2">{msg}</div>}
      </Card>
  );
}

const OUTCOME = {
  target: ['sim.out_target', 'text-emerald-300 border-emerald-500/40 bg-emerald-500/10'],
  sold: ['sim.out_sold', 'text-amber-300 border-amber-500/40 bg-amber-500/10'],
  stop: ['sim.out_stop', 'text-rose-300 border-rose-500/40 bg-rose-500/10'],
  profit_stop: ['sim.out_profit', 'text-teal-300 border-teal-500/40 bg-teal-500/10'],
};
const roundWhen = (ts) => date(new Date(ts), 'weekday_moment');
const roundLabel = (it) => (it.type === 'auto' ? t('sim.by_app')
  : it.trigger && it.trigger !== 'manuell gestartet' /* i18n-ok */ ? `Zusatzrunde (${frozen(it.trigger)})`
    : it.trigger ? t('sim.manual')
      : /^Zusatzrunde/i.test(it.journal || '') ? t('sim.extra_round')
        : /^Regel-Runde/.test(it.journal || '') ? t('sim.rule_round') : t('sim.round')); // i18n-ok

function RoundAction({ a }) {
  const box = 'rounded-lg border border-slate-800 bg-slate-950/40 p-2.5 text-sm';
  const [outLabel, outCls] = OUTCOME[a.outcome] || [];
  if (a.kind === 'BUY') {
    return (
      <div className={box}>
        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5">
          <span className="font-medium text-emerald-300">{t('sim.bought')}</span><span className="font-medium">{a.name}</span>
          <span className="tabular-nums text-slate-300">{a.shares} × {eur(a.price)} = {eur(a.amount)}</span>
          {a.stop != null && <span className="text-xs text-slate-400 tabular-nums">{t('sim.stop_at', { stop: eur(a.stop) })}</span>}
        </div>
        <Reason label={t('sim.why_bought')} text={a.reason} />
      </div>
    );
  }
  if (a.kind === 'SPLIT') {
    return (
      <div className={box}>
        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5">
          <span className="font-medium text-sky-300">{t('sim.kind_split')}</span><span className="font-medium">{a.name}</span>
        </div>
        {a.reason && <div className="mt-1.5 text-xs text-slate-300 leading-relaxed">{frozen(a.reason)}</div>}
      </div>
    );
  }
  if (a.kind === 'DIV') {
    return (
      <div className={box}>
        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5">
          <span className="font-medium text-emerald-300">{t('sim.kind_div')}</span><span className="font-medium">{a.name}</span>
          <span className="tabular-nums text-slate-300">{a.shares} × {eur(a.price)} = {eur(a.amount)}</span>
        </div>
        {a.reason && <div className="mt-1.5 text-xs text-slate-300 leading-relaxed whitespace-pre-line max-w-3xl">{frozen(a.reason)}</div>}
      </div>
    );
  }
  if (a.kind === 'SELL') {
    return (
      <div className={box}>
        <div className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5">
          <span className="font-medium text-amber-300">{t('sim.sold')}</span><span className="font-medium">{a.name}</span>
          <span className="tabular-nums text-slate-300">{a.shares} × {eur(a.price)} = {eur(a.amount)}</span>
          {a.profit != null && <span className={`tabular-nums font-medium ${tone(a.profit)}`}>{signedEur(a.profit)} ({pct(a.profit_pct)}){a.days != null ? ` ${t('sim.after_days', { n: a.days })}` : ''}</span>}
          {outLabel && <span className={`text-[11px] px-2 py-0.5 rounded-md border ${outCls}`}>{t(outLabel)}</span>}
        </div>
        {a.reason && <div className="mt-1.5 text-xs text-slate-300 leading-relaxed whitespace-pre-line max-w-3xl">{frozen(a.reason)}</div>}
      </div>
    );
  }
  return (
    <div className={box}>
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5">
        <span className="font-medium text-slate-300">{a.auto ? t('sim.stop_moved_auto') : t('sim.stop_moved')}</span><span className="font-medium">{a.name}</span>
        <span className="tabular-nums text-slate-300">{a.prev_stop != null ? `${eur(a.prev_stop)} → ` : ''}{eur(a.stop)}</span>
      </div>
      {a.reason && <div className="mt-1.5 text-xs text-slate-300 leading-relaxed whitespace-pre-line max-w-3xl">{frozen(a.reason)}</div>}
    </div>
  );
}

/** What a round did in a few words, so the list can be scanned without opening every round. */
function RoundChips({ it }) {
  const acts = it.actions || [];
  const bought = acts.filter((a) => a.kind === 'BUY');
  const sold = acts.filter((a) => a.kind === 'SELL');
  const stops = acts.filter((a) => a.kind === 'STOP');
  const divs = acts.filter((a) => a.kind === 'DIV');
  const chip = (cls, text, k) => <span key={k} className={`text-[11px] px-2 py-0.5 rounded-md border ${cls}`}>{text}</span>;
  const out = [];
  if (bought.length) out.push(chip('text-emerald-300 border-emerald-500/40 bg-emerald-500/10', t('sim.chip_bought', { x: bought.map((a) => a.name).join(', ') }), 'b'));
  sold.forEach((a, i) => out.push(chip(a.profit >= 0 ? 'text-amber-300 border-amber-500/40 bg-amber-500/10' : 'text-rose-300 border-rose-500/40 bg-rose-500/10',
    `${it.type === 'auto' ? t(OUTCOME[a.outcome]?.[0] || 'sim.sold') : t('sim.sold')}: ${a.name}${a.profit_pct != null ? ` ${pct(a.profit_pct)}` : ''}`, `s${i}`)));
  if (stops.length) out.push(chip('text-slate-300 border-slate-600 bg-slate-800/60', t('sim.chip_stops', { x: stops.map((a) => a.name).join(', ') }), 'p'));
  if (divs.length) out.push(chip('text-emerald-300 border-emerald-500/40 bg-emerald-500/10', t('sim.chip_divs', { x: divs.map((a) => `${a.name} ${eur(a.amount)}`).join(', ') }), 'd'));
  const splits = acts.filter((a) => a.kind === 'SPLIT');
  if (splits.length) out.push(chip('text-sky-300 border-sky-500/40 bg-sky-500/10', t('sim.chip_splits', { x: splits.map((a) => a.name).join(', ') }), 'sp'));
  if (it.type === 'round' && it.exit_code && !acts.length) out.push(chip('text-rose-300 border-rose-500/40 bg-rose-500/10', t('sim.round_aborted'), 'x'));
  else if (it.type === 'round' && !acts.length) out.push(chip('text-slate-400 border-slate-700 bg-slate-800/40', t('sim.no_trades'), 'n'));
  return out;
}

/** Every past round, newest first: what was bought, sold and protected and why, plus the report written at the end. */
function RoundHistory({ sim }) {
  const items = sim.rounds || [];
  const narrow = useNarrow();
  const [shown, setShown] = useState(narrow ? 5 : 15);
  const actor = actorOf(sim);
  const nRounds = items.filter((it) => it.type === 'round').length;
  const kiTarget = useKiTarget();
  const wanted = kiTarget?.key.startsWith('round:') ? kiTarget.key.slice(6) : null;
  const roundKey = (it) => String(it.started || it.ts || '').slice(0, 16);
  useEffect(() => { if (wanted) setShown((n) => Math.max(n, items.findIndex((it) => roundKey(it) === wanted) + 1)); }, [kiTarget?.n, items.length]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <Card title={t('sim.round_history', { of: actor.of })} action={nRounds ? <span className="text-xs text-slate-500 whitespace-nowrap">{t('sim.rounds', { n: nRounds })}</span> : null}>
      {!items.length ? <div className="text-sm text-slate-500 py-4 text-center">{t('sim.no_rounds')}</div> : (
        <div className="space-y-2">
          {items.slice(0, shown).map((it, i) => {
            const ki = `round:${roundKey(it)}`;
            if (it.type === 'start') return <div key={it.ts} data-ki={ki} className="text-sm text-sky-300 px-3 py-2">{t('sim.run_started', { ts: roundWhen(it.ts), x: isLive(sim) ? t('sim.live_run') : t('sim.simulation'), capital: eur(it.capital) })}</div>;
            if (it.type === 'rules') return <div key={`rules-${it.ts}`} data-ki={ki} className="text-sm text-sky-300 px-3 py-2">{t('sim.rules_changed', { ts: roundWhen(it.ts), reason: frozen(it.reason) })}</div>;
            if (it.type === 'end') {
              return <div key={it.ts} data-ki={ki} className="text-sm text-rose-300 px-3 py-2">{t('sim.ended_line', { ts: roundWhen(it.ts), x: isLive(sim) ? t('sim.live_run') : t('sim.simulation'), x2: it.final_value != null ? t('sim.final_value', { final_value: eur(it.final_value), return_pct: pct(it.return_pct, 2) }) : '', x3: it.reason ? ` · ${frozen(it.reason)}` : '' })}</div>;
            }
            const meta = [it.model_name, it.turns ? t('sim.steps_short', { turns: it.turns }) : null, it.duration_s ? t('sim.minutes_short', { x: Math.max(1, Math.round(it.duration_s / 60)) }) : null].filter(Boolean).join(' · ');
            return (
              <details key={`${it.type}-${it.ts}`} data-ki={ki} open={i === 0 && !narrow} className="group rounded-xl border border-slate-800 bg-slate-950/40 p-3">
                <summary className="cursor-pointer select-none flex items-start gap-2 list-none [&::-webkit-details-marker]:hidden">
                  <ChevronRight size={16} className="mt-0.5 shrink-0 text-slate-500 transition-transform group-open:rotate-90" />
                  <span className="flex flex-wrap items-center gap-x-3 gap-y-1.5">
                    <span className="text-sm font-medium text-slate-100 tabular-nums">{roundWhen(it.ts)}</span>
                    <span className="text-xs text-violet-300">{roundLabel(it)}</span>
                    <RoundChips it={it} />
                  </span>
                </summary>
                <div className="mt-3 space-y-3">
                  {meta && <div className="text-xs text-slate-500">{meta}</div>}
                  {!!it.actions?.length && <div className="space-y-2">{it.actions.map((a, k) => <RoundAction key={`${a.kind}-${a.ts}-${k}`} a={a} />)}</div>}
                  {it.report && (
                    <div className="rounded-lg border border-slate-800 bg-slate-950/50 p-3">
                      <div className="text-xs uppercase tracking-wide text-slate-500 mb-1.5">{t('sim.report_of', { of: actor.of })}</div>
                      <Markdown text={it.report} />
                    </div>
                  )}
                  {it.error && !it.report?.includes(it.error) && <div className="text-xs text-rose-300 whitespace-pre-line">{frozen(it.error)}</div>}
                  {it.journal && (it.report
                    ? <Reason label={t('sim.show_journal_of', { of: actor.of })} text={it.journal} />
                    : <div className="text-sm text-slate-300 whitespace-pre-line leading-relaxed max-w-3xl">{it.journal}</div>)}
                </div>
              </details>
            );
          })}
          {items.length > shown && <button onClick={() => setShown((n) => n + 20)} className="text-xs text-sky-300 hover:text-sky-200 px-3 py-1.5">{t('sim.show_older', { x: items.length - shown })}</button>}
        </div>
      )}
    </Card>
  );
}

/** A long card: open on the PC, folded on the phone. */
function Long({ title, action, children }) {
  return useNarrow() ? <Fold title={title}>{action && <div className="mb-3">{action}</div>}{children}</Fold> : <Card title={title} action={action}>{children}</Card>;
}

/** The raw view: statistics, journal, ledger, rules and the instructions word for word. */
function AgentData({ sim }) {
  const run = sim.run, s = sim.summary;
  // same basis as dashboard and header: current value minus purchase cost (the spread of a sale shown separately)
  const unrealized = (sim.positions || []).reduce((a, p) => a + p.value - p.cost, 0);
  const ledger = sim.ledger || [];
  return (
    <div className="space-y-4">
      <div data-ki="stats"><Card title={isLive(sim) ? t('sim.stats_live') : t('sim.stats_sim')}>
        <div className="tiles grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-4">
          <Stat label={t('sim.realized')}><span className={tone(s.realized)}>{signedEur(s.realized)}</span></Stat>
          <Stat label={t('sim.unrealized')}><span className={tone(unrealized)}>{signedEur(unrealized)}</span><div className="text-xs font-normal text-slate-500">{t('sim.after_spread', { unrealized: signedEur(s.unrealized) })}</div></Stat>
          <Stat label={t('sim.tax_estimate')}>{eur(s.est_tax_realized)}</Stat>
          <Stat label={t('sim.dividends')}>{eur(s.dividends ?? 0)}</Stat>
          {s.payoff && (
            <Stat label={t('sim.needed_rate')}>
              <span title={frozen(s.payoff.text)}>{num(s.payoff.needed_win_rate_pct)} %</span>
              <div className="text-xs font-normal text-slate-500">
                {s.payoff.stop_costs_wins != null ? t('sim.stop_vs_wins', { stop_costs_wins: num(s.payoff.stop_costs_wins, 1) }) : ''}
                {s.payoff.actual_win_rate_pct != null ? t('sim.so_far', { actual_win_rate_pct: num(s.payoff.actual_win_rate_pct) }) : ''}
              </div>
            </Stat>
          )}
          <Stat label={t('sim.avg_win_loss')}><span className="text-emerald-400">{pct(s.avg_win_pct)}</span> / <span className="text-rose-400">{pct(s.avg_loss_pct)}</span></Stat>
          <Stat label={t('sim.best_worst')}><span className="text-emerald-400">{pct(s.best_trade_pct)}</span> / <span className="text-rose-400">{pct(s.worst_trade_pct)}</span></Stat>
          <Stat label={t('sim.profit_factor')}>{s.profit_factor ?? '–'}</Stat>
          <Stat label={t('sim.avg_holding')}>{s.avg_days == null ? '–' : t('sim.days_value', { avg_days: num(s.avg_days, 1) })}</Stat>
          <Stat label={t('sim.buys_sells')}>{s.buys} / {s.sells}</Stat>
          <Stat label={t('sim.out_stop')}>{s.stop_outs}</Stat>
          <Stat label={t('sim.invested')}>{eur(s.invested_value)}</Stat>
          <Stat label={t('sim.cash')}>{eur(s.cash)}</Stat>
          <Stat label={t('sim.sectors')}>{(sim.sectors || []).map((x) => `${term('sector', x.sector)} ${num(x.pct)} %`).join(' · ') || '–'}</Stat>
        </div>
      </Card></div>

      <div data-ki="rounds"><RoundHistory sim={sim} /></div>

      <Long title={t('sim.log_title')} action={sim.integrity?.ok
        ? <span className="text-xs text-emerald-400 flex items-center gap-1"><ShieldCheck size={14} />{t('sim.log_entries', { length: ledger.length })}</span>
        : <span className="text-xs text-rose-400 flex items-center gap-1"><ShieldAlert size={14} />{frozen(sim.integrity?.message)}</span>}>
        <div className="space-y-3">{ledger.map((e) => {
          const [label, cls] = e.kind === 'NOTE' ? [t('sim.journal_of', { of: actorOf(sim).of }), KIND.NOTE[1]] : KIND[e.kind] ? [t(`sim.kind_${KIND[e.kind][0]}`), KIND[e.kind][1]] : [e.kind, ''];
          return (
            <div key={e.id} data-ki={`ledger:${e.id}`} className="border-b border-slate-800/60 pb-3 text-sm">
              <div className="flex flex-wrap gap-x-3 items-baseline">
                <span className={`font-medium ${cls}`}>{label}{triggerText(e.trigger)}</span>
                {e.name && <span className="font-medium">{e.name}</span>}
                {e.shares != null && e.price != null && e.kind !== 'STOP' && <span className="tabular-nums text-slate-300">{e.shares} × {eur(e.price)} = {eur(Math.abs(e.amount))}</span>}
                {e.kind === 'START' && <span className="tabular-nums">{eur(e.amount)}</span>}
                {e.stop != null && e.kind !== 'SELL' && <span className="text-slate-400 tabular-nums">{t('sim.stop_at', { stop: eur(e.stop) })}</span>}
                <span className="ml-auto text-xs text-slate-500">{plainForms() ? fmtDate(new Date(e.ts), { dateStyle: 'medium', timeStyle: 'medium' }) : date(new Date(e.ts), 'full')}</span>
              </div>
              {e.plan && <div className="text-xs text-slate-400 mt-1">{t('sim.expectation', { x: e.plan.target_short_pct != null && t('sim.expect_short', { target_short_pct: num(e.plan.target_short_pct), x: e.plan.prob_short_pct == null ? '?' : num(e.plan.prob_short_pct) }), x2: e.plan.target_mid_pct != null && t('sim.expect_mid', { target_mid_pct: num(e.plan.target_mid_pct), x: e.plan.prob_mid_pct == null ? '?' : num(e.plan.prob_mid_pct) }) })}</div>}
              {e.reason && (e.kind === 'NOTE' ? <Reason label={t('sim.show_journal')} text={e.reason} /> : <div className="text-slate-300 mt-1 whitespace-pre-line">{frozen(e.reason)}</div>)}
            </div>
          );
        })}</div>
      </Long>

      <div data-ki="rules"><Long title={isLive(sim) ? t('sim.rules_title_live') : t('sim.rules_title_sim')}>
        <p className="text-xs text-slate-500 mb-3">{t('sim.rules_note')}</p>
        <ul className="text-sm text-slate-300 space-y-1.5 list-disc pl-5">{run.rules_text.map((r) => <li key={r}>{frozen(r)}</li>)}</ul>
      </Long></div>

      {sim.instructions && (
        <div data-ki="instructions"><Long title={t('sim.instructions_title')}>
          <p className="text-xs text-slate-500 mb-4">{t('sim.instructions_note')}</p>
          <div className="rounded-xl border border-slate-800 bg-slate-950/50 p-5">
            <Markdown text={sim.instructions.system} />
            <div className="mt-5 pt-4 border-t border-slate-800">
              <div className="text-xs uppercase tracking-wide text-slate-500 mb-1">{t('sim.task_each_round')}</div>
              <p className="text-sm text-slate-300">{sim.instructions.task}</p>
            </div>
            <div className="mt-4 text-xs text-slate-500">{t('sim.tools_allowed', { x: sim.instructions.tools.map((s) => s.replace('mcp__depotlive__', '')).join(', ') })}</div>
          </div>
        </Long></div>
      )}
    </div>
  );
}

/* ---------------- "So handelt der KI-Agent": the instructions (profile + frozen rules) made easy to read.
   Numbers come from the frozen rules of this run, the wording about the strategy from the profile (texts.json, guide). */

const TONE = {
  sky: { box: 'border-sky-500/30 bg-sky-500/[0.07]', icon: 'bg-sky-500/15 text-sky-300', text: 'text-sky-300', dot: 'bg-sky-400' },
  emerald: { box: 'border-emerald-500/30 bg-emerald-500/[0.07]', icon: 'bg-emerald-500/15 text-emerald-300', text: 'text-emerald-300', dot: 'bg-emerald-400' },
  amber: { box: 'border-amber-500/30 bg-amber-500/[0.07]', icon: 'bg-amber-500/15 text-amber-300', text: 'text-amber-300', dot: 'bg-amber-400' },
  rose: { box: 'border-rose-500/30 bg-rose-500/[0.07]', icon: 'bg-rose-500/15 text-rose-300', text: 'text-rose-300', dot: 'bg-rose-400' },
  violet: { box: 'border-violet-500/30 bg-violet-500/[0.07]', icon: 'bg-violet-500/15 text-violet-300', text: 'text-violet-300', dot: 'bg-violet-400' },
  slate: { box: 'border-slate-700 bg-slate-800/30', icon: 'bg-slate-700/50 text-slate-300', text: 'text-slate-300', dot: 'bg-slate-500' },
  teal: { box: 'border-teal-500/30 bg-teal-500/[0.07]', icon: 'bg-teal-500/15 text-teal-300', text: 'text-teal-300', dot: 'bg-teal-400' },
};

const Section = ({ title, sub, children }) => (
  <section className="rounded-2xl border border-slate-800 bg-slate-900/60 p-5 sm:p-6">
    <h3 className="text-lg font-semibold text-slate-100">{title}</h3>
    {sub && <p className="text-sm text-slate-400 mt-0.5">{sub}</p>}
    <div className="mt-5">{children}</div>
  </section>
);

const Bullets = ({ items }) => <ul className="mt-2 space-y-1.5 text-sm text-slate-300">{(items || []).map((s) => <li key={s}>• {s}</li>)}</ul>;

const IconBox = ({ icon: Icon, tone }) => (
  <div className={`w-10 h-10 rounded-xl flex items-center justify-center shrink-0 ${TONE[tone].icon}`}><Icon size={19} /></div>
);

function AgentGuide({ sim }) {
  const R = sim.run.rules;
  const model = simModelName(sim);
  const G = sim.view?.guide || {};
  const trail = R.trailing_from_pct != null;
  const tp = num(R.take_profit_review_pct, 0);
  const protectPct = R.trailing_from_pct ?? R.breakeven_stop_at_pct;

  // opening hours of today in German time from the backend calendar (summer/winter time and holidays included)
  const sess = Object.fromEntries((sim.sessions || []).map((x) => [x.exchange, x]));
  const usOpen = sess.US?.open || '15:30';
  const day = [
    { time: date(sess.TG?.open || '08:00', 'time'), tone: 'sky', title: t('sim.day_us'), text: t('sim.day_us_text') },
    { time: date(sess.DE?.open || '09:00', 'time'), tone: 'sky', title: t('sim.day_eu'), text: t('sim.day_eu_text') },
    { time: date(usOpen, 'time'), tone: 'sky', title: t('sim.day_us_open'), text: t('sim.day_us_open_text', { x: usOpen === '14:30' ? t('sim.day_dst') : '' }) },
    { time: sim.view?.round_time ? date(sim.view.round_time, 'time') : t('sim.daily'), tone: 'violet', title: t('sim.daily_round'), text: t('sim.daily_round_text') },
    { time: 'jederzeit', tone: 'emerald', title: isLive(sim) ? t('sim.stops_broker') : t('sim.stops_like_broker'), text: isLive(sim) ? t('sim.stops_broker_text') : t('sim.stops_sim_text') },
    { time: t('sim.day_at_gain', { tp }), tone: 'amber', title: t('sim.extra_round'), text: t('sim.extra_round_text') },
    { time: `${date(sess.DE?.close || '17:30', 'time')} · ${date(sess.TG?.close || '22:00', 'time')}`, tone: 'slate', title: t('sim.market_close'), text: t('sim.market_close_text') },
  ];
  const steps = [
    { icon: Search, tone: 'sky', title: t('sim.step_check'), text: t('sim.step_check_text') },
    { icon: ListChecks, tone: 'sky', title: t('sim.step_compare'), text: t('sim.step_compare_text') },
    { icon: ArrowRightLeft, tone: 'amber', title: t('sim.step_sell'), text: t('sim.step_sell_text', { tp }) },
    { icon: ShoppingCart, tone: 'emerald', title: t('sim.step_buy'), text: t('sim.step_buy_text') },
    { icon: NotebookPen, tone: 'violet', title: t('sim.step_journal'), text: t('sim.step_journal_text') },
  ];
  const rules = [
    { big: `≥ ${num(R.min_order_eur, 0)} €`, text: t('sim.rule_min_order'), icon: Wallet, tone: 'sky' },
    { big: `≤ ${num(R.max_position_pct, 0)} %`, text: t('sim.rule_max_position'), icon: Target, tone: 'sky' },
    { big: `≤ ${num(R.max_sector_pct, 0)} %`, text: t('sim.rule_max_sector'), icon: Layers, tone: 'sky' },
    { big: `${num(R.stop_min_pct, 0)}–${num(R.stop_max_pct, 0)} %`, text: t('sim.rule_stop'), icon: Shield, tone: 'rose' },
    { big: t('sim.rule_only_profit'), text: t('sim.rule_only_profit_text'), icon: TrendingUp, tone: 'emerald' },
    { big: t('sim.rule_only_up'), text: t('sim.rule_only_up_text'), icon: Lock, tone: 'emerald' },
    { big: `≤ ${num(R.max_volatility_pct, 0)} %`, text: t('sim.rule_volatility'), icon: Scale, tone: 'amber' },
    { big: t('sim.rule_whole'), text: R.partial_sells ? t('sim.rule_partial_ok') : t('sim.rule_no_partial'), icon: Ban, tone: 'slate' },
    { big: t('sim.rule_spread', { spread_pct: num(R.spread_pct, 1) }), text: t('sim.rule_fee', { fee_eur: num(R.fee_eur, 0) }), icon: Zap, tone: 'slate' },
  ];
  const may = [t('sim.may_data'), t('sim.may_news'), t('sim.may_trade', { x: isLive(sim) ? t('sim.portfolio') : t('sim.sim_portfolio') }), t('sim.may_stops'), t('sim.may_journal')];
  const mayNot = [t('sim.not_real'), t('sim.not_commands'), t('sim.not_rules'), t('sim.not_lower'), t('sim.not_log')];

  return (
    <div className="space-y-4">
      {/* in one sentence */}
      <section className="relative overflow-hidden rounded-2xl border border-violet-500/30 bg-gradient-to-br from-violet-600/20 via-sky-600/10 to-emerald-600/10 p-6 sm:p-8">
        <div className="absolute -right-10 -top-10 w-48 h-48 rounded-full bg-violet-500/10 blur-2xl" />
        <div className="relative flex flex-wrap items-center gap-2 text-xs">
          <span className="px-2 py-0.5 rounded-md bg-violet-500/20 text-violet-200 border border-violet-400/30">{t('sim.model_badge', { x: model || t('sim.unknown') })}</span>
          <span className="px-2 py-0.5 rounded-md bg-slate-800/80 text-slate-300">{isLive(sim) ? t('sim.stake') : t('sim.start_capital')} {eur(R.start_capital_eur, 0)} {isLive(sim) ? t('sim.real_money') : t('sim.play_money')}</span>
          <span className="px-2 py-0.5 rounded-md bg-slate-800/80 text-slate-300">{t('sim.trades_weekdays')}</span>
        </div>
        {G.headline && <p className="relative mt-4 text-xl sm:text-2xl font-semibold leading-snug text-white max-w-4xl">{G.headline}</p>}
        {G.goal && <p className="relative mt-2 text-sm text-slate-300 max-w-3xl">{G.goal}</p>}
      </section>

      {/* the control group */}
      <Section title={t('sim.compare_title')} sub={t('sim.compare_sub')}>
        <SimCompare sim={sim} />
      </Section>

      {/* a trading day */}
      <Section title={t('sim.trading_day')} sub={t('sim.trading_day_sub')}>
        <div className="grid sm:grid-cols-2 lg:grid-cols-4 xl:grid-cols-7 gap-3">
          {day.map((d) => (
            <div key={d.title} className={`rounded-xl border p-3.5 ${TONE[d.tone].box}`}>
              <div className="flex items-center gap-2"><span className={`w-2 h-2 rounded-full ${TONE[d.tone].dot}`} /><span className={`text-xs font-semibold tabular-nums ${TONE[d.tone].text}`}>{d.time}</span></div>
              <div className="mt-1.5 text-sm font-semibold text-slate-100">{d.title}</div>
              <div className="text-xs text-slate-400 mt-0.5 leading-relaxed">{d.text}</div>
            </div>
          ))}
        </div>
        {sim.sessions?.length > 0 && (
          <div className="mt-4 flex flex-wrap items-center gap-2 text-xs">
            <span className="text-slate-500">{t('sim.today')}</span>
            {sim.sessions.map((x) => (
              <span key={x.exchange} className={`px-2.5 py-1 rounded-lg border ${x.closed ? 'border-rose-500/30 bg-rose-500/10 text-rose-200' : x.open_now ? 'border-emerald-500/30 bg-emerald-500/10 text-emerald-200' : 'border-slate-700 bg-slate-800/50 text-slate-300'}`}>
                {frozen(x.name)} {x.closed ? t('sim.closed_because', { closed: frozen(x.closed) }) : `${x.open}–${x.close}${x.short_day ? t('sim.shortened') : ''} · ${x.open_now ? 'offen' : 'zu'}`}
              </span>
            ))}
          </div>
        )}
        <div className={`mt-3 rounded-xl border p-3.5 text-sm text-slate-300 leading-relaxed ${TONE.sky.box}`}>
          <span className="font-semibold text-sky-200">{t('sim.dst_title')}{' '}</span>
          {t('sim.dst_text')}
        </div>
      </Section>

      {/* one round */}
      <Section title={t('sim.round_steps')} sub={t('sim.round_steps_sub')}>
        <div className="grid sm:grid-cols-2 xl:grid-cols-5 gap-3">
          {steps.map((st, i) => (
            <div key={st.title} className={`relative rounded-xl border p-4 ${TONE[st.tone].box}`}>
              <div className="flex items-center gap-3"><IconBox icon={st.icon} tone={st.tone} /><span className={`text-3xl font-bold tabular-nums ${TONE[st.tone].text} opacity-60`}>{i + 1}</span></div>
              <div className="mt-3 font-semibold text-slate-100">{st.title}</div>
              <div className="text-sm text-slate-400 mt-1 leading-relaxed">{st.text}</div>
              {i < steps.length - 1 && <ChevronRight size={18} className="hidden xl:block absolute -right-[15px] top-1/2 -translate-y-1/2 text-slate-600" />}
            </div>
          ))}
        </div>
      </Section>

      {/* life of a position */}
      <Section title={t('sim.life_title')} sub={t('sim.life_sub')}>
        <div className="relative pt-7 pb-2">
          <div className="flex h-4 rounded-full overflow-hidden">
            <div className="w-[22%] bg-gradient-to-r from-rose-600 to-rose-400/70" />
            <div className="w-[34%] bg-gradient-to-r from-slate-600/80 to-slate-500/60" />
            <div className="w-[8%] bg-amber-400/70" />
            <div className="w-[36%] bg-gradient-to-r from-emerald-500/60 to-emerald-400" />
          </div>
          {[['22%', t('sim.life_stop', { stop_min_pct: num(R.stop_min_pct, 0), stop_max_pct: num(R.stop_max_pct, 0) }), 'text-rose-300'], ['45%', t('sim.entry'), 'text-slate-200'],
            ['56%', t('sim.life_check', { tp }), 'text-amber-300'], ['64%', t('sim.life_protect', { protectPct: num(protectPct, 0) }), 'text-emerald-300']].map(([left, label, cls], i) => (
            <div key={label} className="absolute top-0 -translate-x-1/2 flex flex-col items-center" style={{ left }}>
              <span className={`text-xs font-semibold whitespace-nowrap ${cls} ${i === 2 ? '-translate-x-6' : i === 3 ? 'translate-x-6' : ''}`}>{label}</span>
              <span className="w-0.5 h-9 bg-slate-300/70 mt-0.5" />
            </div>
          ))}
        </div>
        <div className="grid md:grid-cols-2 xl:grid-cols-4 gap-3 mt-4">
          <div className={`rounded-xl border p-4 ${TONE.rose.box}`}>
            <div className="flex items-center gap-2 font-semibold text-rose-200"><Shield size={16} />Stop-Loss</div>
            <p className="text-sm text-slate-300 mt-1.5 leading-relaxed">{t('sim.life_stop_text', { stop_min_pct: num(R.stop_min_pct, 0), stop_max_pct: num(R.stop_max_pct, 0), x: G.usual_stop ? `, ${G.usual_stop}` : '' })}</p>
          </div>
          <div className={`rounded-xl border p-4 ${TONE.slate.box}`}>
            <div className="flex items-center gap-2 font-semibold text-slate-200"><Clock size={16} />{t('sim.normal_swing')}</div>
            <p className="text-sm text-slate-300 mt-1.5 leading-relaxed">{G.normal_swing || t('sim.normal_swing_text')}</p>
          </div>
          <div className={`rounded-xl border p-4 ${TONE.amber.box}`}>
            <div className="flex items-center gap-2 font-semibold text-amber-200"><ArrowRightLeft size={16} />{t('sim.check_from', { tp })}</div>
            <p className="text-sm text-slate-300 mt-1.5 leading-relaxed">{t('sim.check_from_text')}</p>
          </div>
          <div className={`rounded-xl border p-4 ${TONE.emerald.box}`}>
            <div className="flex items-center gap-2 font-semibold text-emerald-200"><TrendingUp size={16} />{t('sim.protect_from', { protectPct: num(protectPct, 0) })}</div>
            <p className="text-sm text-slate-300 mt-1.5 leading-relaxed">
              {trail
                ? <>{t('sim.protect_trail_text', { trailing_atr_mult: num(R.trailing_atr_mult, 0), trailing_min_pct: num(R.trailing_min_pct, 0) })}</>
                : <>{t('sim.protect_even_text')}</>}
            </p>
          </div>
        </div>
        {G.protection && <p className="text-xs text-slate-500 mt-3">{G.protection}</p>}
      </Section>

      {/* the decision in the target zone */}
      <Section title={t('sim.decision_title', { tp })} sub={t('sim.decision_sub')}>
        <div className="grid md:grid-cols-2 gap-3">
          <div className={`rounded-xl border p-5 ${TONE.emerald.box}`}>
            <div className="flex items-center gap-3"><IconBox icon={TrendingUp} tone="emerald" /><div><div className="font-semibold text-emerald-200">{t('sim.let_run')}</div><div className="text-xs text-slate-400">{t('sim.let_run_when')}</div></div></div>
            <p className="text-sm text-slate-200 mt-4">{t('sim.let_run_text', { protectPct: num(protectPct, 0) })}</p>
          </div>
          <div className={`rounded-xl border p-5 ${TONE.amber.box}`}>
            <div className="flex items-center gap-3"><IconBox icon={ArrowRightLeft} tone="amber" /><div><div className="font-semibold text-amber-200">{t('sim.take_or_swap')}</div><div className="text-xs text-slate-400">{t('sim.take_when')}</div></div></div>
            <p className="text-xs text-slate-400 mt-4">{t('sim.quick_win', { quick_win_days: num(R.quick_win_days, 0) })}</p>
          </div>
        </div>
        {G.looks_at && (
          <div className={`rounded-xl border p-4 mt-3 ${TONE.slate.box}`}>
            <div className="text-xs uppercase tracking-wide text-slate-500 mb-2">{t('sim.looks_at')}</div>
            <Bullets items={G.looks_at} />
          </div>
        )}
      </Section>

      {/* hard rules */}
      <Section title={t('sim.fixed_rules')} sub={t('sim.rules_note')}>
        <div className="grid sm:grid-cols-2 lg:grid-cols-3 gap-3">
          {rules.map((r) => (
            <div key={r.big} className={`flex items-center gap-3.5 rounded-xl border p-4 ${TONE[r.tone].box}`}>
              <IconBox icon={r.icon} tone={r.tone} />
              <div><div className={`text-lg font-bold ${TONE[r.tone].text}`}>{r.big}</div><div className="text-sm text-slate-300 leading-snug">{r.text}</div></div>
            </div>
          ))}
        </div>
      </Section>

      {/* what it buys */}
      {G.orientation && <Section title={t('sim.buys_by')}>
        <div className="grid lg:grid-cols-2 gap-5">
          <div className="space-y-4">
            <div>
              <div className="text-xs uppercase tracking-wide text-slate-500 mb-2">{t('sim.good_entries')}</div>
              <div className="flex flex-wrap gap-2">{(G.good_entries || []).map((s) => <span key={s} className="px-3 py-1.5 rounded-lg text-sm bg-emerald-500/15 text-emerald-200 border border-emerald-500/30">{s}</span>)}</div>
            </div>
            <div>
              <div className="text-xs uppercase tracking-wide text-slate-500 mb-2">{t('sim.risky_entries')}</div>
              <div className="flex flex-wrap gap-2">{(G.risky_entries || []).map((s) => <span key={s} className="px-3 py-1.5 rounded-lg text-sm bg-rose-500/15 text-rose-200 border border-rose-500/30">{s}</span>)}</div>
            </div>
            <div className={`rounded-xl border p-4 ${TONE.sky.box}`}>
              <div className="font-semibold text-sky-200">{t('sim.orientation')}</div>
              <Bullets items={G.orientation} />
            </div>
          </div>
          <div className="space-y-4">
            <div className={`rounded-xl border p-4 ${TONE.violet.box}`}>
              <div className="font-semibold text-violet-200">{t('sim.before_buying')}</div>
              <Bullets items={G.before_buying} />
            </div>
            <div className={`rounded-xl border p-4 ${TONE.amber.box}`}>
              <div className="font-semibold text-amber-200">{t('sim.in_every_order')}</div>
              <div className="mt-2 flex flex-wrap gap-2 text-sm">
                {(G.order_fields || [t('sim.field_reason'), t('sim.field_targets'), t('sim.field_probability')]).map((s) => <span key={s} className="px-2.5 py-1 rounded-lg bg-slate-900/60 border border-slate-700 text-slate-200">{s}</span>)}
              </div>
              <p className="text-xs text-slate-400 mt-2">{G.realistic || t('sim.evaluated_later')}</p>
            </div>
          </div>
        </div>
      </Section>}

      {/* the role model */}
      {G.role_model && <Section title={t('sim.role_model')} sub={G.role_model.sub}>
        <div className="tiles grid grid-cols-2 lg:grid-cols-4 gap-3">
          {(G.role_model.facts || []).map(([big, s]) => (
            <div key={s} className="rounded-xl border border-slate-800 bg-slate-950/40 p-4"><div className="text-2xl font-bold text-sky-300">{big}</div><div className="text-sm text-slate-400">{s}</div></div>
          ))}
        </div>
        <div className="grid md:grid-cols-2 gap-3 mt-3">
          <div className={`rounded-xl border p-4 ${TONE.emerald.box}`}>
            <div className="font-semibold text-emerald-200">{t('sim.worked')}</div>
            <p className="text-sm text-slate-300 mt-1">{G.role_model.worked}</p>
          </div>
          <div className={`rounded-xl border p-4 ${TONE.rose.box}`}>
            <div className="font-semibold text-rose-200">{t('sim.lesson')}</div>
            <p className="text-sm text-slate-300 mt-1">{G.role_model.lesson}</p>
          </div>
        </div>
      </Section>}

      {/* allowed / not allowed */}
      <Section title={t('sim.may_title')}>
        <div className="grid md:grid-cols-2 gap-3">
          <div className={`rounded-xl border p-5 ${TONE.emerald.box}`}>
            <div className="font-semibold text-emerald-200 mb-3">{t('sim.may')}</div>
            <ul className="space-y-2 text-sm text-slate-200">{may.map((s) => <li key={s} className="flex gap-2"><Check size={16} className="text-emerald-400 shrink-0 mt-0.5" />{s}</li>)}</ul>
          </div>
          <div className={`rounded-xl border p-5 ${TONE.rose.box}`}>
            <div className="font-semibold text-rose-200 mb-3">{t('sim.may_not')}</div>
            <ul className="space-y-2 text-sm text-slate-200">{mayNot.map((s) => <li key={s} className="flex gap-2"><X size={16} className="text-rose-400 shrink-0 mt-0.5" />{s}</li>)}</ul>
          </div>
        </div>
      </Section>

      <p className="text-xs text-slate-500 px-1">{t('sim.summary_note')}</p>
    </div>
  );
}
