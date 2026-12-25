import { useCallback, useEffect, useRef, useState } from 'react';
import {
  Bell, RefreshCw, Loader2, Check, X, ChevronDown, ChevronUp, ExternalLink, FlaskConical, CheckCheck, Settings2,
} from 'lucide-react';
import { eur, num, share, GAIN, LOSS } from './utils';
import { t, fmtDate, localized, term } from './i18n';
import { useGrow, EASE, CountUp, GrowBar, Reveal } from './anim';
import { EarningsBadge } from './Earnings';

const post = (url, body) => fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined });

export const ACTIONS = {
  BUY: { get label() { return t('action.BUY'); }, cls: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30' },
  SELL: { get label() { return t('action.SELL'); }, cls: 'bg-rose-500/15 text-rose-300 border-rose-500/30' },
  REDUCE: { get label() { return t('action.REDUCE'); }, cls: 'bg-orange-500/15 text-orange-300 border-orange-500/30' },
  SWAP: { get label() { return t('action.SWAP'); }, cls: 'bg-violet-500/15 text-violet-300 border-violet-500/30' },
  INFO: { get label() { return t('action.INFO'); }, cls: 'bg-slate-700/40 text-slate-300 border-slate-600/50' },
};
const ACCENT = { BUY: '#34d399', SELL: '#fb7185', REDUCE: '#fb923c', SWAP: '#a78bfa', INFO: '#64748b' };
const SEV_DOT = { high: 'bg-rose-400', medium: 'bg-amber-400', info: 'bg-slate-500' };

const fmtTime = (iso) => (iso ? fmtDate(new Date(iso), { weekday: 'short', day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' }) : '–');

/* ---------------------------------------------------------------- data hook */

export function useAdvisor() {
  const [data, setData] = useState(null);
  const [toasts, setToasts] = useState([]);
  const seen = useRef(null);

  const load = useCallback(async () => {
    try {
      const d = await fetch('/api/advisor').then((r) => (r.ok ? r.json() : Promise.reject()));
      setData(d);
      return d;
    } catch { return null; }
  }, []);

  // announce alerts we have not seen on this device yet (system notifications are sent by whoever found them)
  useEffect(() => {
    if (!data?.alerts) return;
    if (seen.current == null) {
      try { seen.current = new Set(JSON.parse(localStorage.getItem('depot.seenAlerts') || '[]')); } catch { seen.current = new Set(); }
      if (!seen.current.size) { data.alerts.forEach((a) => seen.current.add(a.id)); }
    }
    const fresh = data.alerts.filter((a) => !a.read && !seen.current.has(a.id));
    data.alerts.forEach((a) => seen.current.add(a.id));
    try { localStorage.setItem('depot.seenAlerts', JSON.stringify([...seen.current].slice(-300))); } catch { /* private mode */ }
    if (!fresh.length) return;
    setToasts((list) => [...list, ...fresh.slice(0, 3)]);
  }, [data]);

  useEffect(() => {
    load();
    const timer = setInterval(load, 60000);
    const events = ['depot:notify', 'depot:sync'];   // settings changed, the phone imported data
    events.forEach((e) => window.addEventListener(e, load));
    return () => { clearInterval(timer); events.forEach((e) => window.removeEventListener(e, load)); };
  }, [load]);

  // poll faster while an analysis is running
  useEffect(() => {
    if (!data?.running && !data?.backtest_state?.running) return;
    const timer = setTimeout(load, 3000);
    return () => clearTimeout(timer);
  }, [data, load]);

  const act = useCallback(async (url) => { await post(url); return load(); }, [load]);
  return {
    data, load, toasts,
    dropToast: (id) => setToasts((list) => list.filter((x) => x.id !== id)),
    run: async () => { await post('/api/advisor/run'); setData((d) => (d ? { ...d, running: true } : d)); setTimeout(load, 1500); },
    markRead: (id) => act(`/api/alerts/${id}/read`),
    dismiss: (id) => act(`/api/alerts/${id}/dismiss`),
    readAll: () => act('/api/alerts/read-all'),
    runBacktest: () => act('/api/backtest/run'),
  };
}

/* ---------------------------------------------------------------- pieces */

/** The backtest reports its steps in German (the sharing server reads them too): shown in the app's language. */
function backtestStep({ progress = '' }) {
  const m = /(\d+)\/(\d+)/.exec(progress);
  return m ? t('backtest.prices', { i: m[1], n: { n: Number(m[2]) } })
    : /Swing/.test(progress) ? t('backtest.swing') : /Momentum/.test(progress) ? t('backtest.rules') : t('backtest.running');
}

function AlertItem({ a: alert, adv, openStock, compact, i = 0 }) {
  const a = localized(alert);
  const [open, setOpen] = useState(false);
  const act = ACTIONS[a.action] || ACTIONS.INFO;
  return (
    <Reveal as="li" delay={Math.min(i, 8) * 70} className={`rounded-xl border border-l-[3px] p-3 hover:border-slate-600 ${a.read ? 'border-slate-800 bg-slate-950/40' : 'border-slate-700 bg-slate-900/80'}`}
      style={{ borderLeftColor: ACCENT[a.action] || ACCENT.INFO }}>
      <div className="flex items-start gap-2.5">
        <span className={`mt-1.5 w-2 h-2 rounded-full shrink-0 ${SEV_DOT[a.severity]}`} title={a.severity} />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className={`text-[10px] font-bold px-1.5 py-0.5 rounded border ${act.cls}`}>{act.label}</span>
            <span className={`text-sm ${a.read ? 'text-slate-300' : 'text-slate-100 font-semibold'}`}>{a.title}</span>
          </div>
          {!compact && <p className="text-xs text-slate-400 mt-1 leading-relaxed">{a.message}</p>}
          {open && (
            <div className="mt-2 space-y-1.5">
              {compact && <p className="text-xs text-slate-400 leading-relaxed">{a.message}</p>}
              <p className="text-[11px] text-slate-500 leading-relaxed border-l-2 border-slate-700 pl-2">{a.evidence}</p>
              <div className="text-[10px] text-slate-600">{t('sig.since', { created_at: fmtTime(a.created_at), updated_at: fmtTime(a.updated_at) })}</div>
            </div>
          )}
          <div className="flex flex-wrap items-center gap-3 mt-2 text-[11px]">
            <button onClick={() => setOpen((v) => !v)} className="text-sky-400 hover:text-sky-300 flex items-center gap-0.5">
              {open ? <ChevronUp size={12} /> : <ChevronDown size={12} />}{open ? t('common.less') : compact ? t('sig.details_reason') : t('sig.reason')}
            </button>
            {a.symbol && openStock && (
              <button onClick={() => openStock({ symbol: a.symbol, name: a.name || a.symbol })} className="text-slate-400 hover:text-slate-200 flex items-center gap-1"><ExternalLink size={11} />{t('sig.stock')}</button>
            )}
            {!a.read && <button onClick={() => adv.markRead(a.id)} className="text-slate-400 hover:text-slate-200 flex items-center gap-1"><Check size={11} />{t('sig.read')}</button>}
            <button onClick={() => adv.dismiss(a.id)} className="text-slate-500 hover:text-rose-300 flex items-center gap-1"><X size={11} />{t('sig.hide')}</button>
          </div>
        </div>
      </div>
    </Reveal>
  );
}

function MiniBar({ value, max, color, label }) {
  return (
    <div className="flex items-center justify-end gap-2">
      <GrowBar pct={(value / max) * 100} color={color} height={5} className="w-8" />
      <span className="min-w-11 text-right whitespace-nowrap">{label}</span>
    </div>
  );
}

function RunLine({ adv }) {
  const d = adv.data;
  if (!d) return null;
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-slate-500">
      <span>{t('sig.last', { time: fmtTime(d.run?.time) })}</span>
      <span>{t('sig.next', { x: d.next_run ? fmtTime(d.next_run) : t('sig.next_off') })}</span>
      {d.backtest_state?.running && <span className="text-sky-400 flex items-center gap-1"><Loader2 size={11} className="animate-spin" />{backtestStep(d.backtest_state)}</span>}
    </div>
  );
}

/* ---------------------------------------------------------------- drawer behind the bell */

export function AlertsDrawer({ adv, openStock, onClose, onSettings }) {
  const d = adv.data;
  const alerts = d?.alerts || [];
  const actionable = alerts.filter((a) => a.action !== 'INFO').length;

  useEffect(() => {
    const esc = (e) => { if (e.key === 'Escape') onClose(); };
    document.addEventListener('keydown', esc);
    return () => document.removeEventListener('keydown', esc);
  }, [onClose]);

  return (
    <div className="fixed inset-0 z-50 bg-black/60 flex justify-end" onClick={onClose}>
      <aside role="dialog" aria-modal="true" aria-label={t('widget.signals')} onClick={(e) => e.stopPropagation()}
        className="fade-up w-full max-w-md h-full flex flex-col bg-slate-950 border-l border-slate-800 shadow-2xl pt-[env(safe-area-inset-top)] pb-[env(safe-area-inset-bottom)]">
        <header className="p-4 border-b border-slate-800 space-y-2">
          <div className="flex items-center gap-2">
            <h2 className="text-base font-semibold text-slate-100">{t('widget.signals')}</h2>
            {d?.unread > 0 && <span className="text-[11px] px-2 py-0.5 rounded-full bg-rose-500/20 text-rose-300">{t('sig.unread', { unread: d.unread })}</span>}
            <button onClick={onSettings} title={t('sig.settings')} className="ml-auto p-1.5 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800"><Settings2 size={17} /></button>
            <button autoFocus onClick={onClose} title={t('common.close')} className="p-1.5 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800"><X size={18} /></button>
          </div>
          <RunLine adv={adv} />
          <div className="flex items-center gap-2">
            <button onClick={adv.run} disabled={d?.running} className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs border border-slate-700 text-slate-200 hover:bg-slate-800 disabled:opacity-60">
              {d?.running ? <Loader2 size={13} className="animate-spin" /> : <RefreshCw size={13} />}{d?.running ? t('sig.analysing') : t('notify.analyse')}
            </button>
            {d?.unread > 0 && (
              <button onClick={adv.readAll} className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs text-slate-400 hover:text-slate-200 hover:bg-slate-800"><CheckCheck size={13} />{t('sig.read_all')}</button>
            )}
          </div>
        </header>

        <div className="flex-1 overflow-y-auto overscroll-contain p-4">
          {!d ? (
            <div className="py-6 flex justify-center"><Loader2 className="animate-spin text-slate-500" size={20} /></div>
          ) : !alerts.length ? (
            <p className="text-sm text-slate-400">
              {d.run?.time ? t('sig.nothing') : t('sig.no_run')}
            </p>
          ) : (
            <>
              <div className="text-xs text-slate-400 mb-2.5">
                {actionable ? t('sig.actionable', { n: actionable }) : t('sig.only_info')} · {t('sig.reasons_note')}
              </div>
              <ul className="space-y-2">
                {alerts.map((a, i) => <AlertItem key={a.id} i={i} a={a} adv={adv} openStock={openStock} />)}
              </ul>
            </>
          )}
        </div>
        <p className="text-[10px] text-slate-600 px-4 py-3 border-t border-slate-800">{t('sig.disclaimer')}</p>
      </aside>
    </div>
  );
}

/* ---------------------------------------------------------------- widgets */

const Empty = ({ children }) => <div className="text-sm text-slate-500 py-8 text-center">{children}</div>;

// without notifications nothing is analysed in the background, so the cards offer to do it now
const NotYet = ({ adv }) => (
  <div className="text-center py-6 space-y-3">
    <p className="text-sm text-slate-500">{t('sig.none_yet')}</p>
    <button onClick={adv.run} disabled={adv.data?.running} className="px-3 py-1.5 rounded-lg text-xs bg-sky-500 text-slate-950 font-medium disabled:opacity-60">
      {adv.data?.running ? t('sig.analysing') : t('notify.analyse')}
    </button>
  </div>
);

export function SignalsWidget({ ctx, opts }) {
  const adv = ctx.advisor;
  const alerts = (adv?.data?.alerts || []).filter((a) =>
    opts.filter === 'buy' ? a.action === 'BUY' : opts.filter === 'sell' ? ['SELL', 'REDUCE', 'SWAP'].includes(a.action) : opts.filter === 'action' ? a.action !== 'INFO' : true);
  if (!adv?.data) return <Empty>{t('common.loading')}</Empty>;
  return (
    <div className="space-y-2">
      <RunLine adv={adv} />
      {alerts.length > 0 && (
        <div className="flex flex-wrap gap-1.5 py-1">
          {Object.entries(alerts.reduce((m, a) => ({ ...m, [a.action]: (m[a.action] || 0) + 1 }), {})).map(([k, n]) => (
            <span key={k} className={`text-[11px] font-semibold px-2 py-0.5 rounded-full border ${(ACTIONS[k] || ACTIONS.INFO).cls}`}>{n}× {(ACTIONS[k] || ACTIONS.INFO).label}</span>
          ))}
        </div>
      )}
      {!alerts.length ? <Empty>{t('sig.no_match')}</Empty> : (
        <ul className="space-y-2">{alerts.slice(0, Number(opts.count)).map((a, i) => <AlertItem key={a.id} i={i} a={a} adv={adv} openStock={ctx.openStock} compact />)}</ul>
      )}
    </div>
  );
}

export function HoldingsCheckWidget({ ctx }) {
  const d = ctx.advisor?.data;
  const rows = d?.holdings || [];
  const alerts = d?.alerts || [];
  if (!d) return <Empty>{t('common.loading')}</Empty>;
  if (!rows.length) return <NotYet adv={ctx.advisor} />;
  return (
    <div className="overflow-x-auto -mx-2">
      <table className="w-full min-w-[560px] text-sm whitespace-nowrap">
        <thead className="text-[11px] text-slate-500 uppercase tracking-wide">
          <tr className="text-right">
            <th className="py-2 px-2 text-left font-medium">{t('common.position')}</th>
            <th className="font-medium pl-3" title={t('sig.weight_tip')}>{t('common.weight')}</th>
            <th className="font-medium" title={t('sig.trend_tip')}>{t('sig.trend')}</th>
            <th className="font-medium" title={t('sig.momentum_tip')}>{t('sig.momentum')}</th>
            <th className="font-medium" title={t('sig.history_tip')}>{t('sig.history')}</th>
            <th className="font-medium pr-2" title={t('sig.tax_tip')}>{t('sig.tax')}</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-800/70">
          {rows.map((h) => {
            const f = h.features || {};
            const own = alerts.filter((a) => a.symbol === h.symbol && a.action !== 'INFO');
            return (
              <tr key={h.symbol} className="text-right hover:bg-slate-800/40 cursor-pointer" onClick={() => ctx.openStock({ symbol: h.symbol, name: h.name })}>
                <td className="py-2.5 px-2 text-left whitespace-normal">
                  <div className="font-medium truncate max-w-[220px]">{h.name}</div>
                  <div className="flex flex-wrap items-center gap-1 mt-0.5">
                    {h.fund && <span className="text-[10px] text-slate-500">{t('sig.fund')}</span>}
                    {own.map((a) => <span key={a.id} className={`text-[9px] font-bold px-1 rounded border ${(ACTIONS[a.action] || ACTIONS.INFO).cls}`}>{(ACTIONS[a.action] || ACTIONS.INFO).label}</span>)}
                    {h.earnings_date && <EarningsBadge dateStr={h.earnings_date} compact />}
                  </div>
                </td>
                <td className="tabular-nums pl-3">{share(h.weight)}</td>
                <td className={`tabular-nums ${f.dist_sma200_pct == null ? 'text-slate-500' : f.uptrend ? 'text-emerald-400' : f.dist_sma200_pct < 0 ? 'text-rose-400' : 'text-amber-300'}`}>
                  {f.dist_sma200_pct == null ? '–' : `${f.uptrend ? '↗' : f.dist_sma200_pct < 0 ? '↘' : '→'} ${share(f.dist_sma200_pct)}`}
                </td>
                <td className="tabular-nums text-slate-300">{h.momentum_rank_pct == null ? '–' : <MiniBar value={h.momentum_rank_pct} max={100} color={h.momentum_rank_pct >= 67 ? GAIN : h.momentum_rank_pct >= 34 ? '#fbbf24' : LOSS} label={`${num(h.momentum_rank_pct, 0)}/100`} />}</td>
                <td className="tabular-nums text-slate-300">{h.history_3y ? <MiniBar value={h.history_3y.positive_pct} max={100} color={h.history_3y.positive_pct >= 70 ? GAIN : h.history_3y.positive_pct >= 50 ? '#fbbf24' : LOSS} label={share(h.history_3y.positive_pct)} /> : '–'}</td>
                <td className="tabular-nums text-slate-400 pr-2">{h.tax_if_sold > 0 ? eur(h.tax_if_sold, 0) : eur(0, 0)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="text-[11px] text-slate-500 mt-2 px-2">{t('sig.table_note')}</p>
    </div>
  );
}

export function CandidatesWidget({ ctx, opts }) {
  const d = ctx.advisor?.data;
  const c = d?.candidates || [];
  if (!d) return <Empty>{t('common.loading')}</Empty>;
  if (!d.run?.time) return <NotYet adv={ctx.advisor} />;
  if (!c.length) return <Empty>{t('sig.no_candidates')}</Empty>;
  const m = d.backtest?.momentum;
  return (
    <div className="space-y-2">
      <ul className="divide-y divide-slate-800/70">
        {c.slice(0, Number(opts.count)).map((x) => (
          <li key={x.symbol} className="py-2 flex items-center gap-3 cursor-pointer hover:bg-slate-800/40 -mx-2 px-2 rounded-lg" onClick={() => ctx.openStock({ symbol: x.symbol, name: x.name })}>
            <div className="min-w-0">
              <div className="text-sm font-medium truncate flex items-center gap-1.5">
                <span>{x.name}</span>
                {x.held && <span className="text-[10px] text-sky-400">{t('sig.held')}</span>}
                {x.earnings_date && <EarningsBadge dateStr={x.earnings_date} compact />}
              </div>
              <div className="text-[11px] text-slate-500">{t('sig.volatility', { sector: term('sector', x.sector), pct: { pct: x.features?.vol_annual_pct, d: 0 } })}</div>
            </div>
            <div className="ml-auto text-right">
              <div className="text-sm font-semibold text-emerald-400 tabular-nums">{x.features?.mom_12_1 > 0 ? '+' : ''}{share(x.features?.mom_12_1)}</div>
              <GrowBar pct={x.momentum_rank_pct} color={GAIN} height={4} className="mt-1 ml-auto w-24" />
              <div className="text-[10px] text-slate-500 mt-0.5">{t('sig.rank', { momentum_rank_pct: x.momentum_rank_pct })}</div>
            </div>
          </li>
        ))}
      </ul>
      {m && <p className="text-[11px] text-slate-500">{t('sig.momentum_proof', { a: { pct: m.excess_vs_universe_pa_pct, d: 1 }, b: { pct: m.periods_beating_universe_pct, d: 0 } })}</p>}
    </div>
  );
}

const calibVerdict = (dev) => (dev <= 5 ? [t('sig.calib_very_good'), 'text-emerald-400', '#34d399'] : dev <= 10 ? [t('sig.calib_good'), 'text-sky-400', '#38bdf8'] : dev <= 18 ? [t('sig.calib_fair'), 'text-amber-400', '#fbbf24'] : [t('sig.calib_poor'), 'text-rose-400', '#fb7185']);

function CalibrationChart({ rows }) {
  const [on, ref] = useGrow(150);
  const H = 130;
  return (
    <div ref={ref}>
      <div className="flex items-end gap-2 sm:gap-4 border-b border-slate-700" style={{ height: H + 22 }}>
        {rows.map((c, i) => {
          const pr = Math.max(0, Math.min(100, c.predicted_pct)), ac = Math.max(0, Math.min(100, c.actual_pct));
          const bar = (v, cls, d) => (
            <div className="relative flex-1 flex items-end h-full">
              <div className={`w-full rounded-t-md ${cls}`} style={{ height: on ? `${v}%` : '0%', transition: `height 1.1s ${EASE} ${i * 90 + d}ms` }} />
              <span className="absolute left-0 right-0 text-center text-[10px] tabular-nums text-slate-300" style={{ bottom: `calc(${v}% + 3px)`, opacity: on ? 1 : 0, transition: `opacity .6s ease ${700 + i * 90 + d}ms` }}>{num(v, 0)}</span>
            </div>
          );
          return (
            <div key={c.bucket} className="flex-1 flex flex-col items-center h-full min-w-0">
              <div className="flex items-end gap-1 w-full h-full">
                {bar(pr, 'bg-sky-400/25 border border-sky-400/50', 0)}
                {bar(ac, 'bg-gradient-to-t from-emerald-600 to-emerald-300', 120)}
              </div>
            </div>
          );
        })}
      </div>
      <div className="flex gap-2 sm:gap-4 mt-1.5">
        {rows.map((c) => <div key={c.bucket} className="flex-1 text-center text-[10px] text-slate-500 truncate">{c.bucket}</div>)}
      </div>
      <div className="flex items-center justify-center gap-4 mt-3 text-[11px] text-slate-400">
        <span className="flex items-center gap-1.5"><i className="w-2.5 h-2.5 rounded-sm bg-sky-400/25 border border-sky-400/50" />{t('sig.model_said')}</span>
        <span className="flex items-center gap-1.5"><i className="w-2.5 h-2.5 rounded-sm bg-emerald-400" />{t('sig.happened')}</span>
      </div>
    </div>
  );
}

function RuleCard({ r, i }) {
  const big = Math.max(Math.abs(r.rule ?? 0), Math.abs(r.hold ?? 0), 0.01);
  const edge = (r.rule ?? 0) - (r.hold ?? 0);
  const row = (label, v, delay) => (
    <div className="flex items-center gap-2">
      <span className="w-16 text-[11px] text-slate-500 shrink-0">{label}</span>
      <GrowBar pct={(Math.abs(v ?? 0) / big) * 100} color={(v ?? 0) >= 0 ? GAIN : LOSS} height={8} delay={delay} className="flex-1" />
      <span className={`w-16 text-right text-xs tabular-nums ${(v ?? 0) >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>{v == null ? '–' : `${v > 0 ? '+' : ''}${share(v, 2)}`}</span>
    </div>
  );
  return (
    <Reveal delay={150 + (i % 2) * 100} className="rounded-xl border border-slate-800 bg-slate-950/40 p-3.5">
      <div className="flex items-start justify-between gap-2 mb-2.5">
        <div>
          <div className="text-sm font-medium text-slate-200">{r.label}</div>
          <div className="text-[11px] text-slate-500">{t('sig.cases', { n: r.n })}{r.horizon ? ` · ${r.horizon}` : ''}</div>
        </div>
        <span className={`shrink-0 text-[11px] font-semibold px-2 py-0.5 rounded-full border tabular-nums ${edge >= 0 ? 'text-emerald-300 border-emerald-500/30 bg-emerald-500/10' : 'text-rose-300 border-rose-500/30 bg-rose-500/10'}`}>{edge >= 0 ? '+' : ''}{num(edge, 2)} {t('sig.pp')}</span>
      </div>
      <div className="space-y-1.5">{row(t('sig.with_rule'), r.rule, 300)}{row(r.baseLabel || t('sig.hold'), r.hold, 420)}</div>
    </Reveal>
  );
}

export function ModelCheckWidget({ ctx }) {
  const adv = ctx.advisor;
  const bt = adv?.data?.backtest;
  if (!adv?.data) return <Empty>{t('common.loading')}</Empty>;
  const running = adv.data.backtest_state?.running;
  if (!bt?.generated_at) {
    return (
      <div className="text-center py-6 space-y-3">
        <p className="text-sm text-slate-400">{t('sig.no_backtest')}</p>
        <button onClick={adv.runBacktest} disabled={running} className="px-3 py-1.5 rounded-lg text-xs bg-sky-500 text-slate-950 font-medium disabled:opacity-60">{running ? backtestStep(adv.data.backtest_state) : t('sig.backtest_start')}</button>
      </div>
    );
  }
  const st = bt.swing_status || {};
  const rules = [
    ...[[t('sig.swing_support'), st.IN_BUY_ZONE], [t('sig.swing_near'), st.NEAR_BUY_ZONE], [t('sig.swing_mid'), st.WAIT_FOR_DIP], [t('sig.swing_resistance'), st.RESISTANCE_ZONE]]
      .filter(([, v]) => v).map(([label, v]) => ({ label, n: v.n, rule: v.avg_return_pct, hold: v.hold_return_pct })),
    bt.momentum?.samples && { label: t('sig.strong_momentum'), horizon: t('sig.days60'), n: bt.momentum.samples, rule: bt.momentum.top_third_return_pct, hold: bt.momentum.universe_return_pct, baseLabel: t('sig.all_stocks') },
    bt.trend_break?.events && { label: t('sig.trend_break'), horizon: t('sig.days60'), n: bt.trend_break.events, rule: bt.trend_break.after_signal_return_pct, hold: bt.trend_break.normal_return_pct, baseLabel: t('sig.normal') },
    bt.rsi_oversold?.events && { label: t('sig.oversold'), horizon: t('sig.days20'), n: bt.rsi_oversold.events, rule: bt.rsi_oversold.after_oversold_return_pct, hold: bt.rsi_oversold.normal_return_pct, baseLabel: t('sig.normal') },
  ].filter(Boolean);
  const calib = bt.swing_calibration || [];
  const dev = calib.length ? calib.reduce((a, c) => a + Math.abs(c.predicted_pct - c.actual_pct), 0) / calib.length : null;
  const [vText, vCls, vColor] = dev == null ? ['', '', '#38bdf8'] : calibVerdict(dev);
  return (
    <div className="space-y-6">
      {dev != null && (
        <div className="grid gap-6 md:grid-cols-[minmax(0,220px)_1fr] items-center">
          <Reveal className="text-center md:text-left">
            <div className="text-xs uppercase tracking-wide text-slate-500">{t('sig.honesty')}</div>
            <div className={`text-3xl font-semibold mt-1 tabular-nums ${vCls}`}>Ø <CountUp value={dev} format={(v) => num(v, 1)} /> {t('sig.pp')}</div>
            <div className={`text-sm font-medium mt-0.5 ${vCls}`}>{vText}</div>
            <GrowBar pct={Math.max(4, 100 - Math.min(dev, 25) * 4)} color={vColor} height={6} delay={300} className="mt-3" />
            <p className="text-[11px] text-slate-500 mt-2 leading-relaxed">{t('sig.honesty_note')}</p>
          </Reveal>
          <CalibrationChart rows={calib} />
        </div>
      )}
      <div>
        <div className="text-xs uppercase tracking-wide text-slate-500 mb-2.5">{t('sig.rules')}{' '}<span className="normal-case text-slate-600">{t('sig.rules_note')}</span></div>
        <div className="grid gap-3 md:grid-cols-2">{rules.map((r, i) => <RuleCard key={r.label} r={r} i={i} />)}</div>
      </div>
      <div className="flex flex-wrap items-center gap-2 text-[10px] text-slate-500">
        <span>{t('sig.backtest_state', { time: fmtTime(bt.generated_at), n: bt.symbols?.length ?? 0, from: bt.period_from })} {bt.caveat && t('backtest.caveat')}</span>
        <button onClick={adv.runBacktest} disabled={running} className="ml-auto flex items-center gap-1 px-2 py-1 rounded border border-slate-700 text-slate-300 hover:bg-slate-800 disabled:opacity-60">
          {running ? <Loader2 size={11} className="animate-spin" /> : <FlaskConical size={11} />}{running ? backtestStep(adv.data.backtest_state) : t('sig.recalculate')}
        </button>
      </div>
    </div>
  );
}

/* ---------------------------------------------------------------- toasts + bell */

export function AlertToasts({ adv, onOpen }) {
  useEffect(() => {
    if (!adv.toasts.length) return;
    const timer = setTimeout(() => adv.dropToast(adv.toasts[0].id), 9000);
    return () => clearTimeout(timer);
  }, [adv]);
  if (!adv.toasts.length) return null;
  return (
    <div className="fixed z-[60] right-4 bottom-24 md:bottom-6 space-y-2 w-[min(92vw,380px)]">
      {adv.toasts.map((alert) => {
        const a = localized(alert);
        const act = ACTIONS[a.action] || ACTIONS.INFO;
        return (
          <div key={a.id} className="rounded-xl border border-slate-700 bg-slate-900/95 backdrop-blur p-3 shadow-2xl cursor-pointer" onClick={() => { onOpen(); adv.dropToast(a.id); }}>
            <div className="flex items-center gap-2">
              <span className={`text-[10px] font-bold px-1.5 py-0.5 rounded border ${act.cls}`}>{act.label}</span>
              <span className="text-sm font-semibold text-slate-100 truncate">{a.title}</span>
              <button className="ml-auto text-slate-500 hover:text-slate-300" onClick={(e) => { e.stopPropagation(); adv.dropToast(a.id); }}><X size={14} /></button>
            </div>
            <p className="text-xs text-slate-400 mt-1 line-clamp-2">{a.message}</p>
          </div>
        );
      })}
    </div>
  );
}

export function AlertBell({ adv, onClick }) {
  const n = adv.data?.unread || 0;
  return (
    <button title={t('widget.signals')} onClick={onClick} className="relative w-9 h-9 shrink-0 flex items-center justify-center rounded-xl text-slate-400 hover:text-slate-100 hover:bg-slate-800/70 transition">
      <Bell size={17} />
      {n > 0 && <span className="absolute top-0.5 right-0.5 min-w-4 h-4 px-1 rounded-full bg-rose-500 text-[10px] font-semibold text-white flex items-center justify-center ring-2 ring-slate-950">{n}</span>}
    </button>
  );
}
