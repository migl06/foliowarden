import { useContext, useState } from 'react';
import { AlertTriangle, CalendarDays, Bot, Coins, Moon, Target } from 'lucide-react';
import { eur, money, signedMoney, pct, num, tone, share, formatEarningsInfo } from './utils';
import { t, date, fmtDate, toDate } from './i18n';
import { frozen } from './frozen';
import { Short, useShort } from './short';

const Empty = ({ children }) => <div className="text-sm text-slate-500 py-8 text-center">{children}</div>;
const dayOf = (iso) => fmtDate(toDate(iso), { weekday: 'short', day: '2-digit', month: '2-digit' });

/** Stop, purchase price, review zone and current price of a simulated position on one line. */
function StopBar({ p }) {
  const top = Math.max(p.protect_price || 0, p.take_profit_price, p.target_mid_price || 0, p.price);
  const lo = Math.min(p.stop, p.price);
  const x = (v) => `${Math.min(100, Math.max(0, ((v - lo) / (top - lo || 1)) * 100))}%`;
  const goal = p.target_mid_price || p.protect_price || p.take_profit_price;
  return (
    <div title={t('glance.stop_line', { stop: eur(p.stop), avg_price: eur(p.avg_price), take_profit_price: eur(p.take_profit_price), goal: eur(goal) })}>
      <div className="relative h-1.5 rounded-full bg-gradient-to-r from-rose-500/50 via-slate-700 to-emerald-500/50">
        <div className="absolute -top-0.5 h-2.5 w-0.5 bg-slate-300" style={{ left: x(p.avg_price) }} />
        <div className="absolute -top-0.5 h-2.5 w-0.5 bg-amber-300" style={{ left: x(p.take_profit_price) }} />
        <div className="absolute -top-1 h-3.5 w-3.5 -ml-[7px] rounded-full border-2 border-slate-950 bg-sky-400" style={{ left: x(p.price) }} />
      </div>
      <div className="flex justify-between text-[10px] text-slate-500 mt-1 tabular-nums"><span>{t('glance.stop', { stop: eur(p.stop) })}</span><span>{t('glance.goal', { goal: eur(goal) })}</span></div>
    </div>
  );
}

export function PositionsGlance({ ctx }) {
  const [rows, more, short] = useShort([...ctx.positions].sort((a, b) => b.total_value - a.total_value));
  if (!rows.length) return <Empty>{t('common.no_positions')}</Empty>;
  return (
    <>
    <ul className="divide-y divide-slate-800/70">
      {rows.map((p) => (
        <li key={p.id} onClick={() => ctx.openStock(p)} className="py-2 -mx-2 px-2 rounded-lg cursor-pointer hover:bg-slate-800/40 grid grid-cols-[minmax(0,1fr)_auto] @xl:grid-cols-[minmax(0,1.1fr)_minmax(0,1.3fr)_4.5rem_6rem] items-center gap-x-4 gap-y-1.5">
          <div className="min-w-0">
            <div className="truncate text-sm font-medium">{p.name}</div>
            <div className="text-xs text-slate-500 tabular-nums">{money(p.total_value, p.currency, 0)} · {share(p.weight)}</div>
          </div>
          <div className={short && !p.sim ? 'hidden' : 'col-span-2 row-start-2 @xl:col-span-1 @xl:row-start-auto'}>
            {p.sim ? <StopBar p={p.sim} /> : <div className="text-xs text-slate-500 tabular-nums">{money(p.buy_price, p.currency)} → <span className="text-slate-300">{money(p.current_price, p.currency)}</span></div>}
          </div>
          <div className="hidden @xl:block text-right text-xs tabular-nums"><div className="text-slate-500">{t('common.today_lc')}</div><div className={tone(p.day_change_percent)}>{pct(p.day_change_percent)}</div></div>
          <div className="text-right tabular-nums"><div className={`text-sm font-semibold ${tone(p.profit_loss_percent)}`}>{pct(p.profit_loss_percent)}</div><div className={`text-xs ${tone(p.profit_loss_amount)}`}>{signedMoney(p.profit_loss_amount, p.currency)}</div></div>
        </li>
      ))}
    </ul>
    {more}
    </>
  );
}

/** "heute, 12:00 Uhr" for the time the server names (it knows holidays and short trading days). */
function nextRound(sim) {
  if (!sim.next_round || new Date(sim.next_round) < new Date()) return null; // the phone may show an older snapshot
  const [day, time] = sim.next_round.split('T');
  return `${day === new Date().toLocaleDateString('sv-SE') ? t('common.today_lc') : dayOf(day)}, ${t('common.clock', { time: time.slice(0, 5) })}`;
}

export function Upcoming({ ctx }) {
  const max = useContext(Short) ? 4 : Infinity;
  const [all, setAll] = useState(false);
  const items = [];
  const sim = ctx.sim;
  const near = sim?.view || {}; // from the user's profile: how close to stop or target is worth a line
  const add = (rank, Icon, cls, title, text, p) => items.push({ rank, Icon, cls, title, text, p });
  for (const p of ctx.positions) {
    const s = p.sim;
    if (s && Math.abs(s.stop_dist_pct) <= near.near_stop_pct) add(0, AlertTriangle, 'text-rose-300', t('glance.stop_near', { name: p.name }), t('glance.to_stop', { stop_dist_pct: num(Math.abs(s.stop_dist_pct)), stop: eur(s.stop) }), p);
    if (s?.profit_locked) add(3, Target, 'text-emerald-300', t('glance.locked', { name: p.name }), t('glance.stop_trails', { stop: eur(s.stop) }), p);
    else if (s && s.take_profit_dist_pct <= 0) add(1, Target, 'text-amber-300', t('glance.in_zone', { name: p.name }), s.protect_dist_pct > 0 ? t('glance.to_lock', { protect_dist_pct: num(s.protect_dist_pct) }) : t('glance.lock_reached'), p);
    else if (s && s.take_profit_dist_pct <= near.near_target_pct) add(2, Target, 'text-amber-300', t('glance.zone_near', { name: p.name }), t('glance.to_go', { take_profit_dist_pct: num(s.take_profit_dist_pct) }), p);
    const e = formatEarningsInfo(p.earnings_date);
    if (e?.days != null && e.days >= 0 && e.days <= 45) add(100 + e.days, CalendarDays, e.days <= 7 ? 'text-amber-300' : 'text-slate-400', t('glance.earnings', { name: p.name }), e.fullText, p);
    if (p.next_ex_date && p.days_until_ex >= 0 && p.days_until_ex <= 45) add(100 + p.days_until_ex, Coins, 'text-emerald-300', t('glance.dividend', { name: p.name }), t('glance.ex_day', { next_ex_date: date(p.next_ex_date) }), p);
  }
  if (sim?.run?.active) {
    const at = nextRound(sim);
    if (at) add(10, Bot, 'text-sky-300', t('glance.next_round'), at);
    const names = (sim.sessions || []).filter((s) => s.closed_days > 2).map((s) => t('glance.closed_until', { name: s.name, next_day: dayOf(s.next_day) }));
    if (names.length) add(11, Moon, 'text-slate-400', t('glance.long_break'), names.join(' · '));
  }
  if (!items.length) return <Empty>{t('glance.nothing')}</Empty>;
  items.sort((a, b) => a.rank - b.rank);
  const more = items.length - max;
  return (
    <>
    <ul className={`space-y-2.5 ${max === Infinity ? 'max-h-[30rem] overflow-y-auto' : ''}`}>
      {(all ? items : items.slice(0, max)).map(({ Icon, cls, title, text, p }, i) => (
        <li key={i} onClick={p && (() => ctx.openStock(p))} className={`flex gap-2.5 text-sm ${p ? 'cursor-pointer hover:text-white' : ''}`}>
          <Icon size={15} className={`mt-0.5 shrink-0 ${cls}`} />
          <div className="min-w-0"><div className="font-medium text-slate-200">{title}</div><div className="text-xs text-slate-500">{text}</div></div>
        </li>
      ))}
    </ul>
    {more > 0 && <button onClick={() => setAll(!all)} className="mt-2 py-2 text-xs text-sky-300">{all ? t('common.show_less') : t('glance.more', { more })}</button>}
    </>
  );
}

const plain = (t) => t.replace(/\*\*/g, '').replace(/\[([^\]]+)\]\([^)]+\)/g, '$1').trim();
const DID = { BUY: 'text-emerald-300', SELL: 'text-amber-300', STOP: 'text-slate-300' };   // texts: did.<type>
const did = (type) => (DID[type] ? t(`did.${type}`) : type);

/** Real depot: the latest trades. Simulation: what the last round did, in the agent's own words. */
export function LatestWidget({ ctx }) {
  if (!ctx.sim) {
    const rows = ctx.transactions.slice(0, 7);
    if (!rows.length) return <Empty>{t('common.no_transactions')}</Empty>;
    return (
      <ul className="divide-y divide-slate-800/70">
        {rows.map((x, i) => (
          <li key={x.id ?? i} className="py-2 flex gap-3 text-sm">
            <div className="min-w-0"><div className="truncate font-medium">{x.name}</div><div className="text-xs text-slate-500">{did(x.type)} · {date(x.date)}</div></div>
            <div className="ml-auto tabular-nums text-slate-300 shrink-0">{money(Math.abs(x.total_amount), x.currency, 0)}</div>
          </li>
        ))}
      </ul>
    );
  }
  const a = ctx.sim.agent;
  if (!a?.started) return <Empty>{t('glance.no_round')}</Empty>;
  const round = (ctx.sim.rounds || []).find((r) => r.type === 'round');
  const acts = round && round.ts >= a.started.slice(0, 16) ? round.actions || [] : [];
  const lead = a.running ? t('glance.round_running') : plain((a.summary || frozen(a.limit_note) || '').split(/\n\s*\n/).filter((x) => !/^\s*[|#]/.test(x)).slice(0, 5).join('\n\n'));
  return (
    <div className="text-sm">
      <div className="text-xs text-slate-500">
        {t('common.clock', { time: fmtDate(new Date(a.started), { weekday: 'short', day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }) })}
        {' · '}<span className={a.running ? 'text-sky-300' : a.ok ? 'text-emerald-400' : 'text-rose-400'}>{a.running ? t('round.running') : a.ok ? t('round.ok') : t('round.failed')}</span>
      </div>
      {a.trigger && <div className="text-xs text-amber-300 mt-1">{frozen(a.trigger)}</div>}
      {acts.length > 0 && <ul className="mt-2 space-y-1">{acts.map((x, i) => <li key={i}><span className={DID[x.kind]}>{did(x.kind)}</span> {x.name}</li>)}</ul>}
      <p className="mt-2 text-slate-300 leading-relaxed whitespace-pre-line line-clamp-[13]">{lead}</p>
      {ctx.openAgent && <button onClick={ctx.openAgent} className="mt-2 text-xs text-sky-300 hover:text-sky-200">{t('glance.all_rounds')}</button>}
    </div>
  );
}
