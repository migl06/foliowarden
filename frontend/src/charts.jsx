import { createContext, useContext, useEffect, useId, useLayoutEffect, useRef, useState } from 'react';
import { PALETTE, GAIN, LOSS, money, compactMoney, signedMoney, pct, num, share, tone } from './utils';
import { useGrow, EASE } from './anim';
import { t, plainForms } from './i18n';
import { tickIndexes } from './chartTicks.js';
import { useTextScale } from './textScale.js';

/** Pixels a chart grows beyond its usual height, to fill a card that was made taller. */
export const ChartRoom = createContext(0);

function useWidth() {
  const ref = useRef(null);
  const [w, setW] = useState(400);
  // measured before the first frame, so that a chart is not drawn once in the wrong size
  useLayoutEffect(() => { if (ref.current) setW(Math.max(120, ref.current.clientWidth)); }, []);
  useEffect(() => {
    if (!ref.current) return;
    const ro = new ResizeObserver(([e]) => setW(Math.max(120, e.contentRect.width)));
    ro.observe(ref.current);
    return () => ro.disconnect();
  }, []);
  return [ref, w];
}

const niceTicks = (min, max, n = 4) => {
  if (min === max) { max = min + 1; }
  const step = (max - min) / n;
  return Array.from({ length: n + 1 }, (_, i) => min + step * i);
};

// room left of a chart for its values; a phone shows them in a larger font
const axisRoom = () => (window.innerWidth < 768 ? 62 : 52);
// "CHF 120,000" is longer than an amount in euro, and so is "EUR 120’000" in Switzerland
const roomFor = (labels, ccy, scale) => (ccy || !plainForms() || scale > 1 ? Math.max(axisRoom(), Math.max(...labels.map((l) => l.length)) * (window.innerWidth < 768 ? 7.4 : 5.8) * scale + 10) : axisRoom());

/** Multi-series line/area chart with hover tooltip and 2-point range measurement. series: [{key,label,color,area,dashed}]
    ccy: the currency of the amounts, nothing for euro. */
export function LineChart({ data, series, height = 240, xFormat = (x) => x, ccy, yFormat = (v) => compactMoney(v, ccy), tipFormat = (v) => money(v, ccy), zeroLine = false, rangeMeasure = true, mark = null }) {
  const room = useContext(ChartRoom);
  height += room;
  const scale = useTextScale();
  const [ref, width] = useWidth();
  const [hover, setHover] = useState(null);
  const [dateA, setDateA] = useState(null);
  const [dateB, setDateB] = useState(null);
  const lastTouch = useRef(0); // touch devices: scrub only while the finger is down; ignore the emulated mouse/click after it
  const [grown, growRef] = useGrow();
  const clipId = `reveal-${useId().replace(/:/g, '')}`;

  if (!data || data.length < 2) return <div ref={ref} className="text-sm text-slate-500 py-10 text-center">{t('chart.too_little')}</div>;
  const vals = data.flatMap((d) => series.map((s) => d[s.key]).filter((v) => v != null));
  let min = Math.min(...vals), max = Math.max(...vals);
  if (zeroLine) { min = Math.min(min, 0); max = Math.max(max, 0); }
  const span = max - min || 1;
  min -= span * 0.06; max += span * 0.06;
  const ticks = niceTicks(min, max);
  const pad = { l: roomFor(ticks.map(yFormat), ccy, scale), r: 10, t: 10, b: 24 };
  const iw = width - pad.l - pad.r, ih = height - pad.t - pad.b;
  const x = (i) => pad.l + (i / (data.length - 1)) * iw;
  const y = (v) => pad.t + ih - ((v - min) / (max - min)) * ih;
  const xt = tickIndexes(data.length, (window.innerWidth < 768 ? iw * 0.75 : iw) / scale, (i) => xFormat(data[i].date));
  const marked = mark ? data.findIndex((d) => d.date === mark) : -1;   // a day "Zeig mir" points at

  // Find index by date string (robust against live price updates without resetting selection)
  const findIdx = (dStr) => {
    if (!dStr || !data || !data.length) return null;
    const exact = data.findIndex((d) => d.date === dStr);
    if (exact !== -1) return exact;
    const t = new Date(dStr).getTime();
    if (Number.isNaN(t)) return null;
    let best = 0, bestDiff = Infinity;
    for (let i = 0; i < data.length; i++) {
      const diff = Math.abs(new Date(data[i].date).getTime() - t);
      if (diff < bestDiff) { bestDiff = diff; best = i; }
    }
    return bestDiff < 30 * 864e5 ? best : null;
  };

  const rangeA = findIdx(dateA);
  const rangeB = findIdx(dateB);

  const idxFromX = (clientX, el) => {
    const r = el.getBoundingClientRect();
    const i = Math.round(((clientX - r.left - pad.l) / iw) * (data.length - 1));
    return Math.max(0, Math.min(data.length - 1, i));
  };
  const getIdxFromEvent = (e) => (e.clientX == null ? null : idxFromX(e.clientX, e.currentTarget));

  const isEmulated = () => Date.now() - lastTouch.current < 700;
  const onMove = (e) => {
    if (isEmulated()) return;
    const i = getIdxFromEvent(e);
    if (i != null) setHover(i);
  };

  // Touch: one finger = look at a point (gone on release); two fingers = measure the range between them (gone on release).
  const onTouch = (e) => {
    lastTouch.current = Date.now();
    const t = e.touches;
    if (!t.length) { setHover(null); setDateA(null); setDateB(null); return; }
    const el = e.currentTarget;
    if (t.length >= 2 && rangeMeasure) {
      const a = data[idxFromX(t[0].clientX, el)], b = data[idxFromX(t[1].clientX, el)];
      setHover(null);
      if (a && b) { setDateA(a.date); setDateB(b.date); }
    } else {
      setDateA(null); setDateB(null);
      setHover(idxFromX(t[0].clientX, el));
    }
  };

  const handleClick = (e) => {
    if (!rangeMeasure || isEmulated()) return;
    const i = getIdxFromEvent(e);
    if (i == null || Number.isNaN(i) || !data[i]) return;
    if (dateA == null) {
      // 1st click: set Point A
      setDateA(data[i].date);
      setDateB(null);
    } else if (dateB == null) {
      // 2nd click: if same point, cancel; else lock Point B!
      if (rangeA === i) {
        setDateA(null);
        setDateB(null);
      } else {
        setDateB(data[i].date);
      }
    } else {
      // 3rd click: both already set -> click anywhere cancels!
      setDateA(null);
      setDateB(null);
    }
  };

  // Live range preview: while Point A is set and Point B not yet, target follows hover!
  const isMeasuring = rangeA != null;
  const isLocked = rangeA != null && rangeB != null;
  const targetIdx = isLocked ? rangeB : (hover != null ? hover : rangeA);

  const idx1 = isMeasuring ? Math.min(rangeA, targetIdx) : null;
  const idx2 = isMeasuring ? Math.max(rangeA, targetIdx) : null;
  const p1 = idx1 != null ? data[idx1] : null;
  const p2 = idx2 != null ? data[idx2] : null;

  let calcReturn = null;
  let calcGain = null;
  let durStr = '';
  let diffDaysAll = 0;

  if (p1 && p2) {
    const d1 = new Date(p1.date);
    const d2 = new Date(p2.date);
    const diffDays = Math.max(0, Math.round((d2 - d1) / 864e5));
    diffDaysAll = diffDays;
    durStr = diffDays === 0 ? t('chart.same_day') : diffDays >= 30 ? t('chart.months_about', { days: t('chart.days', { n: diffDays }), m: num(diffDays / 30.4, 1) }) : t('chart.days', { n: diffDays });

    if (p1.twr != null && p2.twr != null) {
      calcReturn = ((1 + p2.twr / 100) / (1 + p1.twr / 100) - 1) * 100;
    } else if (p1.gainPct != null && p2.gainPct != null) {
      calcReturn = ((1 + p2.gainPct / 100) / (1 + p1.gainPct / 100) - 1) * 100;
    } else if (p1.close != null && p2.close != null) {
      calcReturn = p1.close > 0 ? ((p2.close - p1.close) / p1.close) * 100 : 0;
    } else if (series.length && p1[series[0].key] != null && p2[series[0].key] != null) {
      const v1 = p1[series[0].key], v2 = p2[series[0].key];
      calcReturn = v1 !== 0 ? ((v2 - v1) / Math.abs(v1)) * 100 : 0;
    }

    if (p1.profit != null && p2.profit != null) {
      calcGain = p2.profit - p1.profit;
    } else if (p1.gain != null && p2.gain != null) {
      calcGain = p2.gain - p1.gain;
    } else if (p1.close != null && p2.close != null) {
      calcGain = p2.close - p1.close;
    } else if (p1.value != null && p2.value != null) {
      calcGain = p2.value - p1.value;
    }
  }

  return (
    <div ref={ref} className="relative select-none w-full min-w-0">
      <svg
        ref={growRef}
        data-room={room}
        width={width}
        height={height}
        onMouseMove={onMove}
        onMouseLeave={() => setHover(null)}
        onTouchStart={onTouch}
        onTouchMove={onTouch}
        onTouchEnd={onTouch}
        onTouchCancel={onTouch}
        onClick={handleClick}
        style={{ cursor: isLocked ? 'pointer' : 'crosshair', touchAction: 'pan-y pinch-zoom' }}
      >
        <defs>
          <clipPath id={clipId}><rect x="0" y="0" height={height} style={{ width: grown ? width : 0, transition: `width 1.4s ${EASE}` }} /></clipPath>
          {series.map((s) => (
            <linearGradient key={s.key} id={`g-${s.key}`} x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={s.color} stopOpacity="0.35" />
              <stop offset="100%" stopColor={s.color} stopOpacity="0" />
            </linearGradient>
          ))}
        </defs>
        {ticks.map((t, i) => (
          <g key={i}>
            <line x1={pad.l} x2={width - pad.r} y1={y(t)} y2={y(t)} stroke="#1e293b" />
            <text x={pad.l - 6} y={y(t) + 4} textAnchor="end" fontSize="10" fill="#64748b">{yFormat(t)}</text>
          </g>
        ))}
        {zeroLine && <line x1={pad.l} x2={width - pad.r} y1={y(0)} y2={y(0)} stroke="#475569" strokeDasharray="3 3" />}
        {xt.map((i) => (
          <text key={i} x={x(i)} y={height - 6} textAnchor={i === 0 ? 'start' : i === data.length - 1 ? 'end' : 'middle'} fontSize="10" fill="#64748b">{xFormat(data[i].date)}</text>
        ))}
        {series.map((s) => {
          const pts = data.map((d, i) => (d[s.key] == null ? null : [x(i), y(d[s.key])])).filter(Boolean);
          const path = pts.map((p, i) => `${i ? 'L' : 'M'}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(' ');
          return (
            <g key={s.key} clipPath={`url(#${clipId})`}>
              {s.area && <path d={`${path} L${pts[pts.length - 1][0]},${pad.t + ih} L${pts[0][0]},${pad.t + ih} Z`} fill={`url(#g-${s.key})`} />}
              <path d={path} fill="none" stroke={s.color} strokeWidth="2" strokeDasharray={s.dashed ? '5 4' : undefined} strokeLinejoin="round" />
            </g>
          );
        })}

        {/* Shaded Area and Lines for Active Range (both Live-Hover and Locked) */}
        {idx1 != null && idx2 != null && (
          <g>
            <rect
              x={x(idx1)}
              y={pad.t}
              width={Math.max(2, x(idx2) - x(idx1))}
              height={ih}
              fill="#0284c7"
              fillOpacity={isLocked ? 0.20 : 0.12}
            />
            <line x1={x(idx1)} x2={x(idx1)} y1={pad.t} y2={pad.t + ih} stroke="#38bdf8" strokeWidth="2" strokeDasharray="4 3" />
            <line x1={x(idx2)} x2={x(idx2)} y1={pad.t} y2={pad.t + ih} stroke="#38bdf8" strokeWidth={isLocked ? "2" : "1.5"} strokeDasharray={isLocked ? "4 3" : "2 2"} />
            {series.map((s) => (
              <g key={s.key}>
                {data[idx1][s.key] != null && <circle cx={x(idx1)} cy={y(data[idx1][s.key])} r="4.5" fill="#38bdf8" stroke="#0f172a" strokeWidth="2" />}
                {data[idx2][s.key] != null && <circle cx={x(idx2)} cy={y(data[idx2][s.key])} r="4.5" fill="#38bdf8" stroke="#0f172a" strokeWidth="2" />}
              </g>
            ))}
          </g>
        )}

        {/* Start Point Marker (when waiting for 2nd point) */}
        {rangeA != null && rangeB == null && (
          <g>
            <line x1={x(rangeA)} x2={x(rangeA)} y1={pad.t} y2={pad.t + ih} stroke="#38bdf8" strokeWidth="2" strokeDasharray="3 3" />
            {series.map((s) => data[rangeA][s.key] != null && (
              <g key={s.key}>
                <circle cx={x(rangeA)} cy={y(data[rangeA][s.key])} r="9" fill="none" stroke="#38bdf8" strokeWidth="1.5" opacity="0.6" />
                <circle cx={x(rangeA)} cy={y(data[rangeA][s.key])} r="5" fill="#38bdf8" stroke="#0f172a" strokeWidth="2" />
              </g>
            ))}
          </g>
        )}

        {/* Regular hover crosshair (only when not measuring) */}
        {hover != null && !isMeasuring && (
          <g>
            <line x1={x(hover)} x2={x(hover)} y1={pad.t} y2={pad.t + ih} stroke="#64748b" />
            {series.map((s) => data[hover][s.key] != null && <circle key={s.key} cx={x(hover)} cy={y(data[hover][s.key])} r="4" fill={s.color} stroke="#0f172a" strokeWidth="2" />)}
          </g>
        )}
        {marked >= 0 && data[marked][series[0].key] != null && (
          <g pointerEvents="none">
            <line x1={x(marked)} x2={x(marked)} y1={pad.t} y2={pad.t + ih} stroke="#38bdf8" strokeDasharray="3 3" />
            <circle data-ki={`day:${mark}`} cx={x(marked)} cy={y(data[marked][series[0].key])} r="7" fill="#38bdf8" fillOpacity="0.35" stroke="#38bdf8" strokeWidth="2" />
          </g>
        )}
      </svg>

      {/* Floating Measurement Card: Centered HUD with smooth live preview and locked state */}
      {isMeasuring && idx1 != null && idx2 != null && (() => {
        const hasSpan = idx1 !== idx2;
        return (
          <div
            className={`absolute z-30 pointer-events-none rounded-xl px-3.5 py-2 text-xs shadow-2xl backdrop-blur-md min-w-[260px] max-w-[calc(100%-16px)] border transition-colors duration-150 ${
              isLocked
                ? 'bg-slate-900/95 border-emerald-500/50 shadow-emerald-950/40'
                : 'bg-slate-900/95 border-sky-500/50 shadow-sky-950/40'
            }`}
            style={{
              left: '50%',
              transform: 'translateX(-50%)',
              top: '8px',
            }}
          >
            <div className="flex items-center justify-between gap-2 border-b border-slate-800 pb-1.5 mb-1.5">
              <div className="flex items-center gap-1.5 min-w-0">
                <span className={`text-[10px] font-bold px-1.5 py-0.5 rounded tracking-wide shrink-0 ${
                  isLocked ? 'bg-emerald-500/20 text-emerald-300' : 'bg-sky-500/20 text-sky-300 animate-pulse'
                }`}>
                  {isLocked ? t('chart.measured') : t('chart.live_span')}
                </span>
                <span className="text-[11px] font-medium text-slate-300 truncate">
                  {hasSpan ? (
                    <>{xFormat(p1.date, true)} <span className="text-slate-500">→</span> {xFormat(p2.date, true)}</>
                  ) : (
                    <span>{t('chart.start_at', { date: xFormat(p1.date, true) })}</span>
                  )}
                </span>
              </div>
              <div className="flex items-center gap-1.5 shrink-0">
                <span className="text-[10px] font-medium px-1.5 py-0.5 rounded bg-slate-800 text-slate-400">
                  {durStr || t('chart.days', { n: 0 })}
                </span>
                <button
                  type="button"
                  onClick={(e) => { e.stopPropagation(); setDateA(null); setDateB(null); }}
                  className="pointer-events-auto text-slate-400 hover:text-rose-400 p-0.5 ml-0.5 transition rounded hover:bg-slate-800"
                  title={t('chart.stop_measuring')}
                >
                  ✕
                </button>
              </div>
            </div>

            <div className="grid grid-cols-2 gap-3 mb-1.5">
              <div>
                <div className="text-[10px] uppercase tracking-wide text-slate-400 font-semibold">{t('common.return')}</div>
                <div className={`text-base font-bold tabular-nums ${tone(calcReturn ?? 0)}`}>
                  {pct(calcReturn ?? 0)}
                </div>
                {diffDaysAll >= 365 && calcReturn != null && calcReturn > -100 && (
                  <div className="text-[10px] text-slate-400 tabular-nums">{pct((Math.pow(1 + calcReturn / 100, 365 / diffDaysAll) - 1) * 100)} p. a.</div>
                )}
              </div>
              <div>
                <div className="text-[10px] uppercase tracking-wide text-slate-400 font-semibold">
                  {p1.close != null ? t('chart.price_change') : t('common.gain')}
                </div>
                <div className={`text-base font-bold tabular-nums ${tone(calcGain ?? 0)}`}>
                  {signedMoney(calcGain ?? 0, ccy)}
                </div>
              </div>
            </div>

            {(p1.value != null || p1.close != null || (series.length && p1[series[0].key] != null)) && (
              <div className="text-[11px] text-slate-400 tabular-nums flex items-center justify-between gap-2 pt-1 border-t border-slate-800/80">
                <span>
                  {p1.close != null ? t('chart.start') : t('chart.start_value')}:{' '}
                  <strong className="text-slate-200">{money(p1.close ?? p1.value ?? p1[series[0].key], ccy)}</strong>
                </span>
                <span>
                  {p1.close != null ? (isLocked ? t('chart.end') : t('chart.now')) : (isLocked ? t('chart.end_value') : t('chart.now'))}:{' '}
                  <strong className="text-slate-200">{money(p2.close ?? p2.value ?? p2[series[0].key], ccy)}</strong>
                </span>
              </div>
            )}

            <div className={`text-[10px] mt-1.5 text-center ${isLocked ? 'text-slate-400' : 'text-sky-400/90 font-medium'}`}>
              {isLocked
                ? t('chart.click_close')
                : (hasSpan ? t('chart.click_set') : t('chart.click_second'))}
            </div>
          </div>
        );
      })()}

      {/* Edge-safe hover tooltip (only when NOT measuring) */}
      {hover != null && !isMeasuring && (() => {
        const hX = x(hover);
        const shift = iw > 0 ? Math.max(0, Math.min(1, (hX - pad.l) / iw)) : 0.5;
        return (
          <div
            className="absolute top-1 pointer-events-none rounded-lg bg-slate-800/95 border border-slate-700 px-3 py-2 text-xs shadow-xl z-20 whitespace-nowrap max-w-[calc(100%-16px)]"
            style={{
              left: Math.max(pad.l, Math.min(width - pad.r, hX)),
              transform: `translateX(-${shift * 100}%)`,
            }}
          >
            <div className="text-slate-400 mb-1">{xFormat(data[hover].date, true)}</div>
            {series.map((s) => (
              <div key={s.key} className="flex items-center gap-2">
                <span className="w-2 h-2 rounded-full shrink-0" style={{ background: s.color }} />
                <span className="text-slate-300">{s.label}</span>
                <span className="ml-auto pl-3 font-medium text-slate-100">
                  {s.tipFormat ? s.tipFormat(data[hover][s.key]) : tipFormat(data[hover][s.key])}
                </span>
              </div>
            ))}
          </div>
        );
      })()}
    </div>
  );
}

/** Vertical bar chart; colorByTone paints negatives red. data: [{label,value}] */
export function BarChart({ data, height = 220, colorByTone = true, color = PALETTE[0], ccy, format = (v) => compactMoney(v, ccy), tipFormat = (v) => money(v, ccy) }) {
  const room = useContext(ChartRoom);
  height += room;
  const scale = useTextScale();
  const [ref, width] = useWidth();
  const [grown, growRef] = useGrow();
  const [hover, setHover] = useState(null);
  if (!data || !data.length) return <div ref={ref} className="text-sm text-slate-500 py-10 text-center">{t('common.no_data')}</div>;
  const vals = data.map((d) => d.value);
  const min = Math.min(0, ...vals), max = Math.max(0, ...vals);
  const ticks = niceTicks(min, max);
  const pad = { l: roomFor(ticks.map(format), ccy, scale), r: 8, t: 10, b: 24 };
  const iw = width - pad.l - pad.r, ih = height - pad.t - pad.b;
  const span = (max - min) || 1;
  const y = (v) => pad.t + ih - ((v - min) / span) * ih;
  const bw = Math.min(46, (iw / data.length) * 0.65);
  const cx = (i) => pad.l + (i + 0.5) * (iw / data.length);
  const every = Math.max(1, Math.ceil(((window.innerWidth < 768 ? 60 : 44) * scale) / (iw / data.length))); // narrow charts label only every n-th bar
  return (
    <div ref={ref} className="relative w-full min-w-0">
      <svg ref={growRef} data-room={room} width={width} height={height}>
        {ticks.map((t, i) => (
          <g key={i}>
            <line x1={pad.l} x2={width - pad.r} y1={y(t)} y2={y(t)} stroke="#1e293b" />
            <text x={pad.l - 6} y={y(t) + 4} textAnchor="end" fontSize="10" fill="#64748b">{format(t)}</text>
          </g>
        ))}
        <line x1={pad.l} x2={width - pad.r} y1={y(0)} y2={y(0)} stroke="#475569" />
        {data.map((d, i) => {
          const top = Math.min(y(d.value), y(0)), h = Math.max(2, Math.abs(y(d.value) - y(0)));
          return (
            <g key={i} onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
              <rect x={cx(i) - iw / data.length / 2} y={pad.t} width={iw / data.length} height={ih} fill="transparent" />
              <rect x={cx(i) - bw / 2} y={top} width={bw} height={h} rx="4" fill={colorByTone ? (d.value >= 0 ? GAIN : LOSS) : color} opacity={hover == null || hover === i ? 1 : 0.5}
                style={{ transformBox: 'fill-box', transformOrigin: d.value >= 0 ? 'bottom' : 'top', transform: grown ? 'scaleY(1)' : 'scaleY(0)', transition: `transform .9s ${EASE} ${Math.min(i, 24) * 25}ms, opacity .15s` }} />
              {i % every === 0 && <text x={window.innerWidth < 768 ? Math.min(cx(i), width - 24 * scale) : cx(i)} y={height - 6} textAnchor="middle" fontSize="10" fill="#64748b">{d.label}</text>}
            </g>
          );
        })}
      </svg>
      {/* Edge-safe bar tooltip */}
      {hover != null && (() => {
        const bX = cx(hover);
        const shift = iw > 0 ? Math.max(0, Math.min(1, (bX - pad.l) / iw)) : 0.5;
        return (
          <div
            className="absolute top-1 pointer-events-none rounded-lg bg-slate-800/95 border border-slate-700 px-3 py-2 text-xs shadow-xl z-20 whitespace-nowrap max-w-[calc(100%-16px)]"
            style={{
              left: Math.max(pad.l, Math.min(width - pad.r, bX)),
              transform: `translateX(-${shift * 100}%)`,
            }}
          >
            <div className="text-slate-400">{data[hover].label}</div>
            <div className="font-semibold text-slate-100">{tipFormat(data[hover].value)}</div>
          </div>
        );
      })()}
    </div>
  );
}

/** Donut with legend. slices: [{label,value,sub?}] */
export function Donut({ slices, centerTop, centerBottom, size = 180, ccy }) {
  const [hover, setHover] = useState(null);
  const [grown, growRef] = useGrow();
  const total = slices.reduce((s, x) => s + x.value, 0);
  if (!total) return <div className="text-sm text-slate-500 py-10 text-center">{t('common.no_data')}</div>;
  const r = size / 2 - 14, c = 2 * Math.PI * r;
  let acc = 0;
  return (
    <div className="flex flex-col @lg:flex-row items-center gap-4 min-w-0">
      <div ref={growRef} className="relative shrink-0" style={{ width: size, height: size }}>
        <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} className="-rotate-90">
          <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="#1e293b" strokeWidth="18" />
          {slices.map((s, i) => {
            const len = (s.value / total) * c;
            const el = (
              <circle key={i} cx={size / 2} cy={size / 2} r={r} fill="none" stroke={PALETTE[i % PALETTE.length]}
                strokeWidth={hover === i ? 22 : 18} strokeDasharray={grown ? `${Math.max(len - 2, 0)} ${c - len + 2}` : `0 ${c}`} strokeDashoffset={-acc}
                onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)} style={{ transition: `stroke-width .15s, stroke-dasharray 1.1s ${EASE} ${i * 90}ms` }} />
            );
            acc += len;
            return el;
          })}
        </svg>
        <div className="absolute inset-0 flex flex-col items-center justify-center text-center pointer-events-none">
          <div className="text-xs text-slate-400">{hover != null ? slices[hover].label : centerTop}</div>
          <div className="text-lg font-semibold text-slate-100">{hover != null ? share((slices[hover].value / total) * 100) : centerBottom}</div>
        </div>
      </div>
      <ul className="w-full space-y-1.5 text-sm">
        {slices.map((s, i) => (
          <li key={i} className="flex items-center gap-2" onMouseEnter={() => setHover(i)} onMouseLeave={() => setHover(null)}>
            <span className="w-2.5 h-2.5 rounded-full shrink-0" style={{ background: PALETTE[i % PALETTE.length] }} />
            <span className="truncate text-slate-300">{s.label}</span>
            <span className="ml-auto whitespace-nowrap text-slate-400 tabular-nums">{share((s.value / total) * 100)}</span>
            <span className={`${ccy || !plainForms() ? 'min-w-16 shrink-0 whitespace-nowrap' : 'w-16'} text-right text-slate-200 tabular-nums`}>{money(s.value, ccy, 0)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

/** Horizontal bars. rows: [{label,value,sub?}] */
export function HBars({ rows, ccy, format = (v) => money(v, ccy), colorByTone = true, max: maxProp }) {
  const [grown, growRef] = useGrow();
  if (!rows.length) return <div className="text-sm text-slate-500 py-6 text-center">{t('common.no_data')}</div>;
  const max = maxProp || Math.max(...rows.map((r) => Math.abs(r.value))) || 1;
  return (
    <ul ref={growRef} className="space-y-2.5">
      {rows.map((r, i) => (
        <li key={i}>
          <div className="flex justify-between text-sm mb-1">
            <span className="text-slate-300 truncate pr-2">{r.label}</span>
            <span className="tabular-nums text-slate-200 max-md:whitespace-nowrap">{format(r.value)}{r.sub ? <span className="text-slate-500 ml-2">{r.sub}</span> : null}</span>
          </div>
          <div className="h-1.5 rounded-full bg-slate-800 overflow-hidden">
            <div className="h-full rounded-full" style={{ width: grown ? `${Math.max(2, (Math.abs(r.value) / max) * 100)}%` : '0%', transition: `width 1s ${EASE} ${Math.min(i, 20) * 60}ms`, background: colorByTone ? (r.value >= 0 ? GAIN : LOSS) : PALETTE[i % PALETTE.length] }} />
          </div>
        </li>
      ))}
    </ul>
  );
}

export function Ring({ value, max, label, sub, size = 150 }) {
  const [grown, growRef] = useGrow();
  const r = size / 2 - 12, c = 2 * Math.PI * r, f = Math.max(0, Math.min(1, max ? value / max : 0));
  return (
    <div ref={growRef} className="relative" style={{ width: size, height: size }}>
      <svg width={size} height={size} className="-rotate-90">
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="#1e293b" strokeWidth="12" />
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="#38bdf8" strokeWidth="12" strokeLinecap="round" strokeDasharray={`${grown ? f * c : 0} ${c}`} style={{ transition: `stroke-dasharray 1.2s ${EASE}` }} />
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center">
        <div className="text-xl font-semibold">{label}</div>
        <div className="text-xs text-slate-400">{sub}</div>
      </div>
    </div>
  );
}

export function Sparkline({ values, width = 80, height = 28 }) {
  if (!values || values.length < 2) return null;
  const min = Math.min(...values), max = Math.max(...values), span = max - min || 1;
  const pts = values.map((v, i) => `${(i / (values.length - 1)) * width},${height - 2 - ((v - min) / span) * (height - 4)}`).join(' ');
  const up = values[values.length - 1] >= values[0];
  return <svg width={width} height={height}><polyline points={pts} fill="none" stroke={up ? GAIN : LOSS} strokeWidth="1.8" strokeLinejoin="round" /></svg>;
}
