// What an AI card shows: its values come from the server (no AI involved), this draws them. On the phone they are those of the
// last sync (local/kiValues.js).
import { load as fetchNow, useMany } from './cache';
import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { Loader2 } from 'lucide-react';
import { LineChart, BarChart, Donut, HBars } from './charts';
import { PALETTE, compactEur, eur, monthLabel, num, pct, share, shortDate, signedEur, tone } from './utils';
import { date, t } from './i18n';

export const post = async (url, body) => {
  const r = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof d.detail === 'string' ? d.detail : t('kidash.no_answer'));
  return d;
};

const SIGNED = /^(profit|profit_pct|day_change|day_pct|gain|twr|ki_twr|regel_twr|dax|msci|sp500|realized|since_added_pct)$/;
// the columns of a query of its own say it themselves, the others by their name
const isSigned = (c) => c.signed ?? SIGNED.test(c.key);

/** Formats a value by the type the server names. */
const fmt = (v, type, signed) => {
  if (v == null || v === '') return '–';
  if (type === 'eur') return signed ? signedEur(v) : eur(v);
  if (type === 'pct') return signed ? pct(v) : share(v);
  if (type === 'int') return num(v, 0);
  if (type === 'num') return num(v, Number.isInteger(v) ? 0 : 2);
  if (type === 'date') return date(String(v).slice(0, 10));
  if (type === 'month') return monthLabel(v);
  return String(v);
};

/** Gives its child the height that is left in a card of fixed height; otherwise the usual one. */
function Fill({ on, usual, children }) {
  const ref = useRef(null);
  const [h, setH] = useState(usual);
  useLayoutEffect(() => {
    if (!on) return undefined;
    const o = new ResizeObserver(() => setH(ref.current.clientHeight));
    o.observe(ref.current);
    return () => o.disconnect();
  }, [on]);
  if (!on) return children(usual);
  return <div ref={ref} className="relative flex-1 min-h-[100px]"><div className="absolute inset-x-0 top-0">{children(Math.max(100, h))}</div></div>;
}

/** A query of its own can offer several views to switch between. */
export function CardBody({ card, d }) {
  const [at, setAt] = useState(0);
  if (!(d?.views?.length > 1)) return <View card={card} d={d} />;
  const view = d.views[at] || d.views[0];
  return (
    <div className={card.height ? 'h-full flex flex-col' : ''}>
      <div className="flex flex-wrap gap-1 mb-2">
        {d.views.map((v, i) => <button key={i} aria-pressed={v === view} onClick={() => setAt(i)} className={`px-2.5 py-1 rounded-lg text-xs transition ${v === view ? 'bg-sky-500/15 text-sky-200' : 'text-slate-400 hover:bg-slate-800'}`}>{v.name || i + 1}</button>)}
      </div>
      <div className={card.height ? 'flex-1 min-h-0 flex flex-col' : ''}><View key={at} card={card} d={view} /></div>
    </div>
  );
}

function View({ card, d }) {
  const fixed = !!card.height;
  const scroll = fixed ? '' : 'max-h-[28rem]'; // a card of fixed height scrolls as a whole
  if (!d) return <div className="py-10 flex justify-center"><Loader2 size={18} className="animate-spin text-slate-600" /></div>;
  if (d.missing) return <p className="text-sm text-slate-500 py-4">{t('kidash.no_values')}</p>;
  if (d.error) return <p className="text-sm text-amber-200/90 py-4">{d.error}</p>;
  if (!d.rows.length) return <p className="text-sm text-slate-500 py-4">{t('kidash.no_data')}</p>;
  const kind = d.kind || card.kind;
  const [first, second] = d.columns;
  if (kind === 'number') {
    const signed = first.signed ?? SIGNED.test(card.aggregate === 'count' ? '' : card.fields?.[0]);
    const v = d.rows[0].value;
    return <div className={`text-3xl font-semibold tabular-nums ${signed ? tone(v) : 'text-slate-100'}`}>{fmt(v, first.type, signed)}</div>;
  }
  if (kind === 'line') {
    const percent = second.type === 'pct';
    const axis = (x) => (first.type === 'month' || String(x).length === 7 ? monthLabel(x) : shortDate(x));
    if (d.rows.length < 2) return <p className="text-sm text-slate-500 py-4">{t('kidash.few_days')}</p>;
    const lines = d.columns.slice(1);
    return (
      <div className={fixed ? 'h-full flex flex-col' : ''}>
        {lines.length > 1 && (
          <div className="flex flex-wrap gap-x-4 gap-y-1 mb-2 text-xs text-slate-400">
            {lines.map((c, i) => {
              const last = d.rows[d.rows.length - 1][c.key];
              return <span key={c.key} className="flex items-center gap-1.5"><span className="w-2.5 h-2.5 rounded-full" style={{ background: PALETTE[i % PALETTE.length] }} />{c.label}<span className={`tabular-nums ${isSigned(c) ? tone(last) : 'text-slate-200'}`}>{fmt(last, c.type, isSigned(c))}</span></span>;
            })}
          </div>
        )}
        <Fill on={fixed} usual={260}>{(height) => <LineChart data={d.rows.map((r) => ({ ...r, date: r[first.key] }))} series={lines.map((c, i) => ({ key: c.key, label: c.label, color: PALETTE[i % PALETTE.length], area: lines.length === 1 }))}
          height={height} zeroLine={lines.every(isSigned)} xFormat={axis} yFormat={percent ? (v) => share(v, 0) : second.type === 'eur' ? compactEur : (v) => num(v, 0)}
          tipFormat={(v) => fmt(v, second.type, isSigned(second))} />}</Fill>
      </div>
    );
  }
  if (kind === 'table') {
    return (
      <div className={`overflow-x-auto ${fixed ? '' : 'overflow-y-auto'} ${scroll} -mx-1`}>
        <table className="w-full text-sm">
          <thead className="sticky top-0 bg-slate-900"><tr className="text-xs text-slate-500">
            {d.columns.map((c, i) => <th key={c.key} className={`font-medium py-1.5 px-1 whitespace-nowrap ${i && !['text', 'date', 'month'].includes(c.type) ? 'text-right' : 'text-left'}`}>{c.label}</th>)}
          </tr></thead>
          <tbody className="divide-y divide-slate-800/70">
            {d.rows.map((r, k) => (
              <tr key={k}>{d.columns.map((c, i) => {
                const signed = isSigned(c), text = ['text', 'date', 'month'].includes(c.type);
                return <td key={c.key} className={`py-1.5 px-1 ${i && !text ? 'text-right tabular-nums whitespace-nowrap' : ''} ${signed ? tone(r[c.key]) : i ? 'text-slate-300' : 'text-slate-200'}`}>{fmt(r[c.key], c.type, signed)}</td>;
              })}</tr>
            ))}
          </tbody>
        </table>
      </div>
    );
  }
  const signed = isSigned(second);
  const rows = d.rows.map((r) => ({ label: fmt(r[first.key], first.type), value: r[second.key] ?? 0 }));
  const show = (v) => fmt(v, second.type, signed);
  if (kind === 'donut' && second.type === 'eur') return <Donut slices={rows} centerTop={t('common.total')} centerBottom={eur(rows.reduce((s, r) => s + r.value, 0), 0)} />;
  if (kind === 'column') return <Fill on={fixed} usual={220}>{(height) => <BarChart data={rows} height={height} colorByTone={signed} format={second.type === 'eur' ? compactEur : show} tipFormat={show} />}</Fill>;
  return <div className={`${scroll} overflow-y-auto pr-1`}><HBars rows={rows} format={show} colorByTone={signed} /></div>;
}

/** [key, loader] of the values of a dashboard's AI cards. Only what they depend on is in the key: moving or resizing reloads nothing. */
export function kiRequest(cards) {
  const wanted = cards.filter((c) => c.type === 'ki').map((c) => ({ ...c.ki, id: c.id })).sort((a, b) => (a.id < b.id ? -1 : 1));
  if (!wanted.length) return null;
  const list = JSON.stringify(wanted);
  return [`/api/ki/data#${list}`, () => post('/api/ki/data', { cards: JSON.parse(list) })];
}

/** Values of the open dashboard's AI cards by card id. Those of the other dashboards are loaded along, so that changing
    the tab loads nothing. */
export function useKiValues(boards, board, refreshSec) {
  const requests = boards.map((b) => kiRequest(b.cards));
  const loaded = useMany(requests.map((r) => r?.[0] || ''), requests.map((r) => r?.[1]));
  const at = boards.indexOf(board);
  const key = requests[at]?.[0];
  const { data, error } = loaded[at] || {};
  // what a card showed stays until its new value is there
  const last = useRef({});
  const before = last.current[board.id] || {};
  if (data) last.current[board.id] = { ...before, ...data };
  useEffect(() => {
    if (!key) return undefined;
    const timer = setInterval(() => document.visibilityState === 'visible' && fetchNow(key).catch(() => {}), Math.max(refreshSec || 0, 60) * 1000);
    return () => clearInterval(timer);
  }, [key, refreshSec]);
  if (data) return last.current[board.id];
  return error ? Object.fromEntries(board.cards.map((c) => [c.id, before[c.id] || { error: error.message }])) : before;
}
