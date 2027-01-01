import React, { useState, useEffect, useRef, useMemo } from 'react';
import {
  Crosshair,
  CandlestickChart,
  TrendingUp,
  Globe,
  Plus,
  Trash2,
  X,
  ExternalLink,
  Sliders,
  Maximize2,
  Minimize2,
} from 'lucide-react';
import { currencySign, date, fmtDate, fmtNumber, getLang, number, percent, plainForms, readNumber, t, toDate, typedNumber } from './i18n';
import { NumberInput } from './NumberInput';
import { money } from './utils';
import { useNarrow } from './Fold';
import { useTextScale } from './textScale.js';

const CURRENCY_SYMBOLS = {
  EUR: '€',
  USD: '$',
  GBP: '£',
  GBp: 'p',
  CHF: 'CHF',
  JPY: '¥',
  CAD: 'CA$',
  AUD: 'AU$',
  SEK: 'kr',
  NOK: 'kr',
  DKK: 'kr',
  HKD: 'HK$',
  CNY: '¥',
};

const german = () => getLang() === 'de' && plainForms();

export function formatCurrencyPrice(val, curr = 'EUR') {
  if (val == null || isNaN(val)) return '–';
  const sym = CURRENCY_SYMBOLS[curr] || curr;
  // Germany writes "1,00 €" and "$ 1,00"; the others their own way
  if (!german() && curr !== 'GBp') {
    try { return fmtNumber(Number(val), { style: 'currency', currency: curr }); } catch { /* not a currency code */ }
  }
  const numStr = number(Number(val));
  if (sym === '€') return `${numStr} €`;
  if (sym === '$' || sym === '£' || sym === '¥') return `${sym} ${numStr}`;
  return `${numStr} ${sym}`;
}

/** The dates of a chart come written the German way; other languages get them written again. */
function pointLabel(p, period) {
  if (!p) return '';
  if (german() || !p.full_date) return p.date || '';
  const how = { '1d': 'time', '5d': 'moment', '1mo': 'short' }[period];
  return how ? date(p.full_date, how) : fmtDate(toDate(p.full_date), { month: '2-digit', year: '2-digit' });
}
const fullLabel = (p, period) => (german() || !p?.full_date ? p?.full_date || p?.date : date(p.full_date, ['1d', '5d'].includes(period) ? 'full' : 'date'));
const PERIODS = () => [['1d', t('range_btn.1D')], ['5d', t('chart_pro.5d')], ['1mo', t('range_btn.1M')], ['6mo', t('range_btn.6M')], ['1y', t('range_btn.1Y')], ['5y', t('chart_pro.5y')]];

export function resolveTradingViewSymbol(symbol) {
  if (!symbol) return 'NASDAQ:AAPL';
  const s = symbol.trim().toUpperCase();
  if (s.endsWith('.DE')) return `XETR:${s.replace('.DE', '')}`;
  if (s.endsWith('.F')) return `FWB:${s.replace('.F', '')}`;
  if (s.endsWith('.PA')) return `EURONEXT:${s.replace('.PA', '')}`;
  if (s.endsWith('.AS')) return `EURONEXT:${s.replace('.AS', '')}`;
  if (s.endsWith('.L')) return `LSE:${s.replace('.L', '')}`;
  if (s.endsWith('.SW')) return `SIX:${s.replace('.SW', '')}`;
  if (s.includes('-USD')) return `BINANCE:${s.replace('-USD', 'USDT')}`;
  return s;
}

/** TradingView official Advanced Real-Time Chart iframe embed */
export function TradingViewEmbed({ symbol, isFullscreen = false, onToggleFullscreen }) {
  const tvSymbol = resolveTradingViewSymbol(symbol);

  const config = useMemo(() => ({
    autosize: true,
    symbol: tvSymbol,
    interval: 'D',
    timezone: 'Europe/Berlin',
    theme: 'dark',
    style: '1',
    locale: getLang(),
    toolbar_bg: '#0f172a',
    enable_publishing: false,
    allow_symbol_change: true,
    calendar: false,
    hide_top_toolbar: false,
    support_host: 'https://www.tradingview.com',
  }), [tvSymbol, getLang()]);

  const iframeSrc = `https://www.tradingview-widget.com/embed-widget/advanced-chart/?locale=${getLang()}#${encodeURIComponent(JSON.stringify(config))}`;

  return (
    <div className={`relative rounded-2xl overflow-hidden border border-slate-700 bg-slate-950/80 shadow-xl ${isFullscreen ? 'flex-1 flex flex-col min-h-0' : 'mb-4'}`}>
      <div className="flex items-center justify-between px-3 py-2 bg-slate-800/80 border-b border-slate-700/80 text-xs shrink-0">
        <div className="flex items-center gap-2 text-slate-300">
          <Globe size={14} className="text-sky-400" />
          <span className="font-semibold">TradingView Advanced Chart</span>{/* i18n-ok: product name */}
          <span className="text-[11px] text-slate-400 bg-slate-900/80 px-2 py-0.5 rounded border border-slate-700">
            {tvSymbol}
          </span>
        </div>
        <div className="flex items-center gap-2">
          {onToggleFullscreen && (
            <button
              onClick={onToggleFullscreen}
              className="flex items-center gap-1 text-[11px] px-2 py-1 rounded-lg bg-slate-700/80 hover:bg-slate-700 text-slate-200 transition"
              title={isFullscreen ? t('chart_pro.full_close') : t('chart_pro.full_here')}
            >
              {isFullscreen ? <Minimize2 size={12} /> : <Maximize2 size={12} />}
              <span>{isFullscreen ? t('chart_pro.shrink') : t('chart_pro.full_pc')}</span>
            </button>
          )}
          <a
            href={`https://www.tradingview.com/symbols/${encodeURIComponent(tvSymbol)}/`}
            target="_blank"
            rel="noopener noreferrer" // i18n-ok
            className="flex items-center gap-1 text-[11px] text-sky-400 hover:text-sky-300 transition px-1.5 py-1"
            title={t('chart_pro.tv_open')}
          >
            <span>{t('chart_pro.tv_on')}</span>
            <ExternalLink size={12} />
          </a>
        </div>
      </div>
      <div className={`w-full ${isFullscreen ? 'flex-1 min-h-[500px]' : 'h-[450px]'}`}>
        <iframe
          title={`TradingView-${tvSymbol}`}
          src={iframeSrc}
          className="w-full h-full border-0"
          loading="lazy"
        />
      </div>
    </div>
  );
}

/** Interactive Stock Chart with Crosshair, Currency Switcher, Line/Candle Mode, Custom Price Lines & Fullscreen Popup */
export function StockProChart({ data, stock, period, onPeriodChange }) {
  const narrow = useNarrow(), scale = useTextScale();
  const [viewMode, setViewMode] = useState('native'); // 'native' | 'tradingview'
  const [chartType, setChartType] = useState('area'); // 'area' | 'candles'
  const [currencyMode, setCurrencyMode] = useState('VIEW'); // 'VIEW': the currency of the app | 'ORIG': where it is traded
  const [showBuyPrice, setShowBuyPrice] = useState(true);
  const [show52w, setShow52w] = useState(false);
  const [showTarget, setShowTarget] = useState(true);
  const [isAddingLine, setIsAddingLine] = useState(false);
  const [newLinePrice, setNewLinePrice] = useState('');
  const [newLineLabel, setNewLineLabel] = useState('Support'); // i18n-ok: stored
  const [newLineColor, setNewLineColor] = useState('#f59e0b');
  const [isFullscreen, setIsFullscreen] = useState(false);

  // Close fullscreen on Escape key
  useEffect(() => {
    if (!isFullscreen) return;
    const handleKeyDown = (e) => {
      if (e.key === 'Escape') setIsFullscreen(false);
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isFullscreen]);

  // Custom user horizontal lines (persisted in localStorage)
  const symbolKey = data?.symbol || stock?.symbol || stock?.isin || 'stock';
  const storageKey = `depotlive_chart_lines_${symbolKey}`;
  const [customLines, setCustomLines] = useState(() => {
    try {
      const saved = localStorage.getItem(storageKey);
      return saved ? JSON.parse(saved) : [];
    } catch {
      return [];
    }
  });

  const saveLines = (lines) => {
    setCustomLines(lines);
    try {
      localStorage.setItem(storageKey, JSON.stringify(lines));
    } catch {}
  };

  const handleAddLine = () => {
    const p = readNumber(newLinePrice);
    if (!p || isNaN(p) || p <= 0) return;
    // Store price in EUR base
    const priceEur = p / perEuro;
    const line = {
      id: Date.now().toString(),
      priceEur,
      label: newLineLabel.trim() || t('chart_pro.line'),
      color: newLineColor,
    };
    saveLines([...customLines, line]);
    setNewLinePrice('');
    setIsAddingLine(false);
  };

  const handleDeleteLine = (id) => {
    saveLines(customLines.filter((l) => l.id !== id));
  };

  // Currencies info
  const origCurr = data?.original_currency || 'EUR';
  const shown = data?.currency || 'EUR';
  const hasMultipleCurrencies = origCurr !== shown;
  const isOrig = currencyMode === 'ORIG' && hasMultipleCurrencies;
  const activeCurrency = isOrig ? origCurr : shown;
  const eurRate = data?.eur_rate || 1;
  const perEuro = isOrig ? 1 / eurRate : data?.rate ?? 1;  // the lines are stored in euro
  const price = (v) => (isOrig || shown === 'EUR' ? formatCurrencyPrice(v, activeCurrency) : money(v, shown));
  // Beside a depot in another currency (a simulation, a missing rate) the cost has no value of its day here.
  const costIn = stock?.currency || 'EUR';
  const cost = !stock?.buy_price ? null : isOrig ? stock.buy_price / ((costIn === 'EUR' ? 1 : data?.rate ?? 1) * eurRate) : costIn === shown ? stock.buy_price : null;

  // Raw chart points
  const rawPoints = data?.chart_points || [];

  // Active chart points mapped to active currency
  const points = useMemo(() => {
    if (!rawPoints.length) return [];
    return rawPoints.map((p, idx) => {
      const close = isOrig && p.close_orig != null ? p.close_orig : p.close;
      const open = isOrig && p.open_orig != null ? p.open_orig : (p.open != null ? p.open : close);
      const high = isOrig && p.high_orig != null ? p.high_orig : (p.high != null ? p.high : Math.max(open, close));
      const low = isOrig && p.low_orig != null ? p.low_orig : (p.low != null ? p.low : Math.min(open, close));
      return {
        ...p,
        idx,
        close,
        open,
        high,
        low,
      };
    });
  }, [rawPoints, isOrig]);

  // Dimension & scale calculation
  const containerRef = useRef(null);
  const [containerWidth, setContainerWidth] = useState(600);
  useEffect(() => {
    if (!containerRef.current) return;
    const updateWidth = () => {
      if (containerRef.current) {
        setContainerWidth(containerRef.current.clientWidth || 600);
      }
    };
    updateWidth();
    const ro = new ResizeObserver(updateWidth);
    ro.observe(containerRef.current);
    return () => ro.disconnect();
  }, [isFullscreen]);

  const chartHeight = isFullscreen ? Math.max(400, Math.min(620, window.innerHeight - 260)) : 270;
  // "CHF 1,234.50" needs more room than "$ 1.234,50"
  const longest = isOrig || shown === 'EUR' ? 0 : price(Math.max(...rawPoints.map((p) => p.high ?? p.close ?? 0), data?.target_price || 0, 1000)).length;
  const highest = Math.max(0, ...rawPoints.map((p) => (isOrig ? p.high_orig ?? p.close_orig : null) ?? p.high ?? p.close ?? 0),
    (isOrig ? data?.target_price_orig : data?.target_price) || 0, (show52w && (isOrig ? data?.fifty_two_week_high_orig : data?.fifty_two_week_high)) || 0, cost || 0, ...customLines.map((l) => l.priceEur * perEuro));
  // a phone writes the axis in 11 px, and larger with the system's font size; 1.1: the axis goes a little above the highest price
  const axis = narrow ? price(highest * 1.1).length * 6.7 * scale + 12 : 0;
  const pad = { l: 12, r: Math.max(64, longest * 6.1 * scale + 12, axis), t: 18, b: 24 };
  const iw = Math.max(10, containerWidth - pad.l - pad.r);
  const ih = Math.max(10, chartHeight - pad.t - pad.b);

  // Price domain calculation
  const { minVal, maxVal, span } = useMemo(() => {
    if (!points.length) return { minVal: 0, maxVal: 100, span: 100 };
    let min = Infinity;
    let max = -Infinity;
    for (const p of points) {
      if (p.low != null && p.low < min) min = p.low;
      if (p.close != null && p.close < min) min = p.close;
      if (p.high != null && p.high > max) max = p.high;
      if (p.close != null && p.close > max) max = p.close;
    }
    // Include reference lines if active
    if (showBuyPrice && cost) {
      min = Math.min(min, cost);
      max = Math.max(max, cost);
    }
    if (show52w) {
      const low52 = isOrig ? data?.fifty_two_week_low_orig : data?.fifty_two_week_low;
      const high52 = isOrig ? data?.fifty_two_week_high_orig : data?.fifty_two_week_high;
      if (low52) min = Math.min(min, low52);
      if (high52) max = Math.max(max, high52);
    }
    if (showTarget) {
      const tp = isOrig ? data?.target_price_orig : data?.target_price;
      if (tp) {
        min = Math.min(min, tp);
        max = Math.max(max, tp);
      }
    }
    // Include custom user lines
    for (const cl of customLines) {
      const p = cl.priceEur * perEuro;
      min = Math.min(min, p);
      max = Math.max(max, p);
    }

    if (min === max || !isFinite(min) || !isFinite(max)) {
      min = (min || 100) * 0.95;
      max = (max || 100) * 1.05;
    }
    const padding = (max - min) * 0.08 || 1;
    min -= padding;
    max += padding;
    return { minVal: min, maxVal: max, span: max - min };
  }, [points, showBuyPrice, show52w, showTarget, customLines, isOrig, cost, data, perEuro]);

  // Coordinate mappers
  const yCoord = (v) => pad.t + ih - ((v - minVal) / span) * ih;
  const xCoord = (idx) => pad.l + (idx / Math.max(1, points.length - 1)) * iw;
  const priceFromY = (y) => minVal + ((pad.t + ih - y) / ih) * span;

  // Crosshair state
  const [crosshair, setCrosshair] = useState(null);

  const lastTouch = useRef(0); // touch: crosshair only while the finger is down; ignore the emulated mouse events after it
  const moveTo = (clientX, clientY) => {
    if (!containerRef.current || !points.length) return;
    const rect = containerRef.current.getBoundingClientRect();
    const mouseX = clientX - rect.left;
    const mouseY = clientY - rect.top;

    if (mouseX < pad.l || mouseX > containerWidth - pad.r || mouseY < pad.t || mouseY > pad.t + ih) {
      setCrosshair(null);
      return;
    }

    // Find closest point index
    const relX = (mouseX - pad.l) / iw;
    const idx = Math.max(0, Math.min(points.length - 1, Math.round(relX * (points.length - 1))));
    const price = priceFromY(mouseY);
    setCrosshair({
      x: xCoord(idx),
      y: mouseY,
      pointIndex: idx,
      price,
    });
  };

  const emulated = () => Date.now() - lastTouch.current < 700;
  const handleMouseMove = (e) => { if (!emulated()) moveTo(e.clientX, e.clientY); };
  const handleMouseLeave = () => setCrosshair(null);
  const handleTouch = (e) => {
    lastTouch.current = Date.now();
    const touch = e.touches[0];
    if (touch) moveTo(touch.clientX, touch.clientY); else setCrosshair(null);
  };

  const handleChartClick = () => {
    if (!crosshair || emulated()) return;
    setNewLinePrice(typedNumber(crosshair.price.toFixed(2)));
    setIsAddingLine(true);
  };

  // Hovered point data
  const activePt = crosshair ? points[crosshair.pointIndex] : points[points.length - 1];
  const firstPt = points[0];
  const periodChgPct = (firstPt && activePt && firstPt.close > 0)
    ? ((activePt.close - firstPt.close) / firstPt.close) * 100
    : 0;

  // Grid tick marks
  const yTicks = useMemo(() => {
    const count = isFullscreen ? 6 : 4;
    const step = span / count;
    return Array.from({ length: count + 1 }, (_, i) => minVal + step * i);
  }, [minVal, span, isFullscreen]);

  // Reference lines definitions
  const refLines = useMemo(() => {
    const list = [];

    if (showBuyPrice && cost) {
      list.push({
        id: 'buy_price',
        label: t('chart_pro.cost', { price: price(cost) }),
        price: cost,
        color: '#38bdf8',
        dashed: true,
      });
    }

    if (show52w) {
      const low52 = isOrig ? data?.fifty_two_week_low_orig : data?.fifty_two_week_low;
      const high52 = isOrig ? data?.fifty_two_week_high_orig : data?.fifty_two_week_high;
      if (low52) {
        list.push({
          id: '52w_low',
          label: t('chart_pro.low52', { low52: price(low52) }),
          price: low52,
          color: '#ef4444',
          dashed: true,
        });
      }
      if (high52) {
        list.push({
          id: '52w_high',
          label: t('chart_pro.high52', { high52: price(high52) }),
          price: high52,
          color: '#10b981',
          dashed: true,
        });
      }
    }

    if (showTarget) {
      const tp = isOrig ? data?.target_price_orig : data?.target_price;
      if (tp) {
        list.push({
          id: 'target_price',
          label: t('chart_pro.target', { tp: price(tp) }),
          price: tp,
          color: '#10b981',
          dashed: true,
        });
      }
    }

    // Custom user lines
    for (const cl of customLines) {
      const at = cl.priceEur * perEuro;
      list.push({
        id: cl.id,
        label: `${cl.label} ${price(at)}`,
        price: at,
        color: cl.color || '#f59e0b',
        dashed: true,
        isCustom: true,
      });
    }

    return list;
  }, [showBuyPrice, show52w, showTarget, customLines, isOrig, cost, data, perEuro, activeCurrency, getLang()]);

  const marks = refLines.map((rl) => ({ ...rl, y: yCoord(rl.price) })).filter(({ y }) => y >= pad.t - 10 && y <= pad.t + ih + 10).map((m) => ({ ...m, at: m.y }));
  if (narrow) {   // the labels of lines close together stand below each other
    const gap = 17 * scale;
    marks.sort((a, b) => a.y - b.y).forEach((m, i) => { if (i) m.at = Math.max(m.y, marks[i - 1].at + gap); });
    for (let i = marks.length - 1, end = chartHeight - gap / 2; i >= 0; i--, end -= gap) marks[i].at = Math.min(marks[i].at, end);
  }
  const covered = (y) => narrow && marks.some((m) => Math.abs(m.at - y) < 16 * scale);

  // SVG Area path
  const areaPath = useMemo(() => {
    if (!points.length) return '';
    const coords = points.map((p, i) => `${xCoord(i)},${yCoord(p.close)}`);
    const line = coords.join(' L ');
    const bottom = pad.t + ih;
    return `M ${coords[0]} L ${line} L ${xCoord(points.length - 1)},${bottom} L ${xCoord(0)},${bottom} Z`;
  }, [points, minVal, span, containerWidth, chartHeight, pad.r]);

  const linePath = useMemo(() => {
    if (!points.length) return '';
    return 'M ' + points.map((p, i) => `${xCoord(i)},${yCoord(p.close)}`).join(' L ');
  }, [points, minVal, span, containerWidth, chartHeight, pad.r]);

  // Candle width
  const candleW = Math.max(3, Math.min(18, (iw / Math.max(1, points.length)) * 0.7));

  // The Native Chart Card element
  const renderNativeChart = () => (
    <div className={`rounded-2xl border border-slate-700/80 bg-slate-900/90 p-3 sm:p-4 shadow-xl ${isFullscreen ? 'flex-1 flex flex-col min-h-0' : ''}`}>
      {/* Chart Controls Bar: Style, Currency, Reference Lines, Add Line */}
      <div className="flex flex-wrap items-center justify-between gap-2 mb-3 pb-2.5 border-b border-slate-800 shrink-0">
        {/* Style & Currency Controls */}
        <div className="flex flex-wrap items-center gap-2">
          {/* Line vs Candle Switcher */}
          <div className="flex items-center gap-0.5 bg-slate-800/80 p-0.5 rounded-lg border border-slate-700">
            <button
              onClick={() => setChartType('area')}
              className={`px-2 py-0.5 rounded text-[11px] font-medium flex items-center gap-1 transition ${
                chartType === 'area' ? 'bg-slate-700 text-sky-300' : 'text-slate-400 hover:text-slate-200'
              }`}
              title={t('chart_pro.area_title')}
            >
              <TrendingUp size={12} />
              <span>{t('chart_pro.area')}</span>
            </button>
            <button
              onClick={() => setChartType('candles')}
              className={`px-2 py-0.5 rounded text-[11px] font-medium flex items-center gap-1 transition ${
                chartType === 'candles' ? 'bg-slate-700 text-sky-300' : 'text-slate-400 hover:text-slate-200'
              }`}
              title={t('chart_pro.candles_title')}
            >
              <CandlestickChart size={12} />
              <span>{t('chart_pro.candles')}</span>
            </button>
          </div>

          {/* Currency Switcher */}
          {hasMultipleCurrencies && (
            <div className="flex items-center gap-0.5 bg-slate-800/80 p-0.5 rounded-lg border border-slate-700">
              <button
                onClick={() => setCurrencyMode('VIEW')}
                className={`px-2 py-0.5 rounded text-[11px] font-medium transition ${
                  !isOrig ? 'bg-sky-500/25 text-sky-200 font-bold' : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                {shown} ({currencySign(shown)})
              </button>
              <button
                onClick={() => setCurrencyMode('ORIG')}
                className={`px-2 py-0.5 rounded text-[11px] font-medium transition ${
                  isOrig ? 'bg-sky-500/25 text-sky-200 font-bold' : 'text-slate-400 hover:text-slate-200'
                }`}
              >
                {origCurr} ({CURRENCY_SYMBOLS[origCurr] || origCurr})
              </button>
            </div>
          )}
        </div>

        {/* Reference Line Toggles & Custom Line Button */}
        <div className="flex flex-wrap items-center gap-1 text-[11px]">
          {cost != null && (
            <button
              onClick={() => setShowBuyPrice(!showBuyPrice)}
              className={`px-2 py-0.5 rounded-lg border transition ${
                showBuyPrice
                  ? 'bg-sky-500/15 text-sky-300 border-sky-500/30'
                  : 'text-slate-500 border-slate-800 hover:text-slate-300'
              }`}
            >
              {t('chart_pro.cost_short')}
            </button>
          )}
          {data?.target_price && (
            <button
              onClick={() => setShowTarget(!showTarget)}
              className={`px-2 py-0.5 rounded-lg border transition ${
                showTarget
                  ? 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
                  : 'text-slate-500 border-slate-800 hover:text-slate-300'
              }`}
            >
              {t('chart_pro.price_target')}
            </button>
          )}
          {data?.fifty_two_week_high && (
            <button
              onClick={() => setShow52w(!show52w)}
              className={`px-2 py-0.5 rounded-lg border transition ${
                show52w
                  ? 'bg-amber-500/15 text-amber-300 border-amber-500/30'
                  : 'text-slate-500 border-slate-800 hover:text-slate-300'
              }`}
            >
              52W
            </button>
          )}
          <button
            onClick={() => setIsAddingLine(!isAddingLine)}
            className={`px-2 py-0.5 rounded-lg border flex items-center gap-1 transition ${
              isAddingLine
                ? 'bg-amber-500/20 text-amber-300 border-amber-500/40'
                : 'bg-slate-800 hover:bg-slate-700 text-slate-300 border-slate-700'
            }`}
          >
            <Plus size={12} />
            <span>{t('chart_pro.line')}</span>
          </button>
        </div>
      </div>

      {/* Inline Add-Line Bar */}
      {isAddingLine && (
        <div className="flex flex-wrap items-center gap-2 p-2 mb-3 rounded-xl bg-slate-950/60 border border-amber-500/30 text-xs shrink-0">
          <span className="text-amber-400 font-semibold flex items-center gap-1">
            <Sliders size={13} />
            {t('chart_pro.new_line')}
          </span>
          <div className="flex items-center gap-1">
            <span className="text-slate-400">{t('chart_pro.price')}</span>
            <NumberInput
              placeholder={typedNumber(210.5)}
              value={newLinePrice}
              onChange={setNewLinePrice}
              box="w-24"
              className="bg-slate-800 border border-slate-700 rounded px-2 py-0.5 text-xs text-slate-100 tabular-nums"
              autoFocus
            />
            <span className="text-slate-400">{isOrig ? CURRENCY_SYMBOLS[activeCurrency] || activeCurrency : currencySign(shown)}</span>
          </div>
          <div className="flex items-center gap-1">
            <span className="text-slate-400">{t('chart_pro.name')}</span>
            <input
              type="text"
              placeholder={t('chart_pro.support')}
              value={newLineLabel}
              onChange={(e) => setNewLineLabel(e.target.value)}
              className="bg-slate-800 border border-slate-700 rounded px-2 py-0.5 text-xs text-slate-100 w-32"
            />
          </div>
          <div className="flex items-center gap-1">
            {['#f59e0b', '#38bdf8', '#10b981', '#ef4444', '#a855f7'].map((col) => (
              <button
                key={col}
                onClick={() => setNewLineColor(col)}
                className={`w-4 h-4 rounded-full border ${newLineColor === col ? 'border-white scale-110' : 'border-transparent'}`}
                style={{ background: col }}
              />
            ))}
          </div>
          <button
            onClick={handleAddLine}
            className="px-2.5 py-1 rounded bg-amber-500 hover:bg-amber-400 text-slate-950 font-bold ml-auto text-xs"
          >
            {t('common.add')}
          </button>
          <button
            onClick={() => setIsAddingLine(false)}
            className="p-1 text-slate-400 hover:text-slate-200"
          >
            <X size={14} />
          </button>
        </div>
      )}

      {/* Interactive OHLC HUD Bar (like TradingView) */}
      <div className="flex flex-wrap items-center justify-between text-xs mb-2 px-1 text-slate-400 tabular-nums shrink-0">
        <div className="flex items-center gap-3">
          <span className="text-slate-300 font-medium">
            {fullLabel(activePt, period) || '–'}
          </span>
          {activePt?.open != null && (
            <div className="flex flex-wrap items-center gap-x-2 text-[11px]">
              <span>O: <strong className="text-slate-200">{price(activePt.open)}</strong></span>
              <span>H: <strong className="text-emerald-400">{price(activePt.high)}</strong></span>
              <span>L: <strong className="text-rose-400">{price(activePt.low)}</strong></span>
              <span>C: <strong className="text-slate-100">{price(activePt.close)}</strong></span>
            </div>
          )}
        </div>
        <div className="flex items-center gap-2">
          <span className={`font-semibold ${periodChgPct >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
            {periodChgPct >= 0 ? '+' : ''}{percent(periodChgPct)}
          </span>
          <span className="text-[10px] text-slate-500">{t('chart_pro.in_period')}</span>
        </div>
      </div>

      {/* SVG Chart with Crosshair & Reference Lines */}
      <div
        ref={containerRef}
        className="relative select-none cursor-crosshair overflow-hidden w-full flex-1 max-md:flex-none"
        style={{ height: chartHeight, touchAction: 'pan-y pinch-zoom' }}
        onMouseMove={handleMouseMove}
        onMouseLeave={handleMouseLeave}
        onTouchStart={handleTouch}
        onTouchMove={handleTouch}
        onTouchEnd={handleTouch}
        onTouchCancel={handleTouch}
        onClick={handleChartClick}
      >
        <svg width={containerWidth} height={chartHeight} className="overflow-visible block">
          <defs>
            <linearGradient id="proAreaGrad" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor="#38bdf8" stopOpacity="0.32" />
              <stop offset="100%" stopColor="#38bdf8" stopOpacity="0.0" />
            </linearGradient>
          </defs>

          {/* Horizontal Grid lines & Y-axis labels */}
          {yTicks.map((tick) => {
            const y = yCoord(tick);
            return (
              <g key={tick}>
                <line
                  x1={pad.l}
                  y1={y}
                  x2={containerWidth - pad.r}
                  y2={y}
                  stroke="#334155"
                  strokeDasharray="3 3"
                  strokeOpacity="0.4"
                />
                {!covered(y) && <text
                  x={containerWidth - pad.r + 6}
                  y={y + 3}
                  fill="#64748b"
                  fontSize={isFullscreen ? "11" : "10"}
                  fontFamily="monospace"
                >
                  {price(tick)}
                </text>}
              </g>
            );
          })}

          {/* Reference & Custom Lines (Dashed with labels) */}
          {marks.map((rl) => {
            const { y, at } = rl;
            return (
              <g key={rl.id}>
                <line
                  x1={pad.l}
                  y1={y}
                  x2={containerWidth - pad.r}
                  y2={y}
                  stroke={rl.color}
                  strokeWidth="1.5"
                  strokeDasharray="4 4"
                  strokeOpacity="0.85"
                />
                {/* Badge on the right axis */}
                <rect
                  x={containerWidth - pad.r + 2}
                  y={at - 8 * scale}
                  width={pad.r - 4}
                  height={16 * scale}
                  rx="3"
                  fill="#0f172a"
                  stroke={rl.color}
                  strokeWidth="1"
                />
                <text
                  x={containerWidth - pad.r + 6}
                  y={at + 3.5 * scale}
                  fill={rl.color}
                  fontSize="9"
                  fontWeight="bold"
                  fontFamily="sans-serif"
                >
                  {price(rl.price)}
                </text>
              </g>
            );
          })}

          {/* Chart Series: Area or Candles */}
          {chartType === 'area' ? (
            <>
              <path d={areaPath} fill="url(#proAreaGrad)" />
              <path d={linePath} fill="none" stroke="#38bdf8" strokeWidth="2" strokeLinejoin="round" />
            </>
          ) : (
            /* Candlestick series */
            points.map((p, i) => {
              const cx = xCoord(i);
              const isUp = p.close >= p.open;
              const col = isUp ? '#10b981' : '#f43f5e';
              const yO = yCoord(p.open);
              const yC = yCoord(p.close);
              const yH = yCoord(p.high);
              const yL = yCoord(p.low);
              const top = Math.min(yO, yC);
              const bodyH = Math.max(1.5, Math.abs(yC - yO));

              return (
                <g key={i}>
                  {/* High-Low Wick */}
                  <line x1={cx} y1={yH} x2={cx} y2={yL} stroke={col} strokeWidth="1.2" />
                  {/* Body */}
                  <rect
                    x={cx - candleW / 2}
                    y={top}
                    width={candleW}
                    height={bodyH}
                    fill={col}
                    stroke={col}
                    strokeWidth="0.5"
                    rx="1"
                  />
                </g>
              );
            })
          )}

          {/* Fadenkreuz (Crosshair) */}
          {crosshair && (
            <g pointerEvents="none">
              {/* Vertical line */}
              <line
                x1={crosshair.x}
                y1={pad.t}
                x2={crosshair.x}
                y2={pad.t + ih}
                stroke="#94a3b8"
                strokeWidth="1"
                strokeDasharray="3 3"
                strokeOpacity="0.85"
              />
              {/* Horizontal line */}
              <line
                x1={pad.l}
                y1={crosshair.y}
                x2={containerWidth - pad.r}
                y2={crosshair.y}
                stroke="#94a3b8"
                strokeWidth="1"
                strokeDasharray="3 3"
                strokeOpacity="0.85"
              />
              {/* Highlight point circle on price */}
              <circle
                cx={crosshair.x}
                y={yCoord(activePt?.close ?? crosshair.price)}
                r="4.5"
                fill="#38bdf8"
                stroke="#0f172a"
                strokeWidth="2"
              />
              {/* Y-Axis Price Badge */}
              <rect
                x={containerWidth - pad.r + 2}
                y={crosshair.y - 10 * scale}
                width={pad.r - 4}
                height={20 * scale}
                rx="4"
                fill="#1e293b"
                stroke="#38bdf8"
                strokeWidth="1.5"
              />
              <text
                x={containerWidth - pad.r + 6}
                y={crosshair.y + 3.5 * scale}
                fill="#f8fafc"
                fontSize="10"
                fontWeight="bold"
                fontFamily="monospace"
              >
                {price(crosshair.price)}
              </text>
              {/* X-Axis Date Badge */}
              <rect
                x={Math.max(pad.l, Math.min(containerWidth - pad.r - 60 * scale, crosshair.x - 30 * scale))}
                y={pad.t + ih + 3}
                width={60 * scale}
                height={18 * scale}
                rx="3"
                fill="#1e293b"
                stroke="#64748b"
                strokeWidth="1"
              />
              <text
                x={Math.max(pad.l, Math.min(containerWidth - pad.r - 60 * scale, crosshair.x - 30 * scale)) + 30 * scale}
                y={pad.t + ih + 3 + 12 * scale}
                textAnchor="middle"
                fill="#f8fafc"
                fontSize="9"
                fontWeight="medium"
              >
                {pointLabel(activePt, period)}
              </text>
            </g>
          )}
        </svg>
      </div>

      {/* Reference and Custom Lines Pills / Chips */}
      {refLines.length > 0 && (
        <div className="flex flex-wrap items-center gap-1.5 mt-3 pt-2.5 border-t border-slate-800/80 text-[11px] shrink-0">
          <span className="text-slate-500 text-[10px] uppercase font-semibold mr-1 flex items-center gap-1">
            <Crosshair size={12} />
            {t('chart_pro.lines')}
          </span>
          {refLines.map((rl) => (
            <div
              key={rl.id}
              className="flex items-center gap-1.5 px-2 py-0.5 rounded-lg border bg-slate-800/60"
              style={{ borderColor: `${rl.color}50` }}
            >
              <span className="w-2 h-2 rounded-full shrink-0" style={{ background: rl.color }} />
              <span className="text-slate-200">{rl.label}</span>
              {rl.isCustom && (
                <button
                  onClick={() => handleDeleteLine(rl.id)}
                  className="text-slate-400 hover:text-rose-400 p-0.5 ml-0.5 transition"
                  title={t('chart_pro.remove_line')}
                >
                  <Trash2 size={11} />
                </button>
              )}
            </div>
          ))}
          <span className="text-[10px] text-slate-500 ml-auto hidden sm:inline">
            {t('chart_pro.tip')}
          </span>
        </div>
      )}
    </div>
  );

  return (
    <div className="mb-4">
      {/* Top Toolbar: View switcher, Chart style, Currency toggle, Line toggles */}
      <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
        {/* Left: View Mode (Aktienchart vs TradingView) */}
        <div className="flex items-center gap-1 bg-slate-800/80 p-0.5 rounded-xl border border-slate-700/80">
          <button
            onClick={() => setViewMode('native')}
            className={`px-3 py-1 rounded-lg text-xs font-semibold flex items-center gap-1.5 transition ${
              viewMode === 'native'
                ? 'bg-sky-500 text-slate-950 shadow'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <TrendingUp size={13} />
            <span>{t('chart_pro.stock_chart')}</span>
          </button>
          <button
            onClick={() => setViewMode('tradingview')}
            className={`px-3 py-1 rounded-lg text-xs font-semibold flex items-center gap-1.5 transition ${
              viewMode === 'tradingview'
                ? 'bg-sky-500 text-slate-950 shadow'
                : 'text-slate-400 hover:text-slate-200'
            }`}
          >
            <Globe size={13} />
            <span>TradingView</span>
          </button>
        </div>

        {/* Right: Period Buttons & Fullscreen button */}
        <div className="flex max-md:flex-wrap items-center gap-1">
          {PERIODS().map(([p, l]) => (
            <button
              key={p}
              onClick={() => onPeriodChange(p)}
              className={`px-2.5 py-1 max-md:min-w-10 rounded-lg text-xs font-medium transition ${
                period === p
                  ? 'bg-sky-500/20 text-sky-200 border border-sky-500/40'
                  : 'text-slate-400 hover:bg-slate-800'
              }`}
            >
              {l}
            </button>
          ))}
          <button
            onClick={() => setIsFullscreen(true)}
            className="px-2.5 py-1 rounded-lg text-xs font-medium text-slate-300 bg-slate-800 hover:bg-slate-700 border border-slate-700 flex items-center gap-1.5 transition ml-1"
            title={t('chart_pro.popup')}
          >
            <Maximize2 size={13} className="text-sky-400" />
            <span className="hidden sm:inline">{t('chart_pro.full')}</span>
          </button>
        </div>
      </div>

      {/* Main inline view */}
      {viewMode === 'tradingview' ? (
        <TradingViewEmbed
          symbol={data?.symbol || stock?.symbol || stock?.isin}
          onToggleFullscreen={() => setIsFullscreen(true)}
        />
      ) : (
        renderNativeChart()
      )}

      {/* Fullscreen Popup Modal on user's computer */}
      {isFullscreen && (
        <div role="dialog" aria-modal="true"
          className="fixed inset-0 z-[60] bg-black/85 backdrop-blur-md flex flex-col items-center justify-center p-2 sm:p-5"
          onClick={() => setIsFullscreen(false)}
        >
          <div
            className="w-full max-w-6xl max-h-[96vh] h-full flex flex-col rounded-2xl bg-slate-900 border border-slate-700 p-4 sm:p-6 shadow-2xl overflow-y-auto"
            onClick={(e) => e.stopPropagation()}
          >
            {/* Fullscreen Modal Header */}
            <div className="flex flex-wrap items-center justify-between gap-3 pb-3 mb-3 border-b border-slate-800 shrink-0">
              <div className="flex max-md:flex-wrap items-center gap-2 sm:gap-3">
                <h3 className="text-base sm:text-lg font-bold text-slate-100">
                  {data?.name || stock?.name || symbolKey}
                </h3>
                <span className="text-xs text-slate-400 px-2 py-0.5 rounded bg-slate-800 border border-slate-700 font-mono">
                  {data?.symbol || symbolKey}
                </span>
                <span className="text-base sm:text-lg font-bold tabular-nums text-slate-100 ml-1 sm:ml-2">
                  {price(isOrig ? data?.price_orig || data?.price : data?.price)}
                </span>
                {data?.day_change_percent != null && (
                  <span className={`text-xs font-semibold tabular-nums ${data.day_change_percent >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>
                    {t('chart_pro.today_change', { change: `${data.day_change_percent >= 0 ? '+' : ''}${percent(data.day_change_percent)}` })}
                  </span>
                )}
              </div>

              {/* Header Right: Mode switcher & Big Close 'X' Button */}
              <div className="flex flex-wrap items-center gap-2">
                {/* Switcher inside fullscreen */}
                <div className="flex items-center gap-1 bg-slate-800/80 p-0.5 rounded-xl border border-slate-700/80 text-xs">
                  <button
                    onClick={() => setViewMode('native')}
                    className={`px-2.5 py-1 rounded-lg font-semibold flex items-center gap-1 transition ${
                      viewMode === 'native'
                        ? 'bg-sky-500 text-slate-950 shadow'
                        : 'text-slate-400 hover:text-slate-200'
                    }`}
                  >
                    <TrendingUp size={12} />
                    <span>{t('chart_pro.stock_chart')}</span>
                  </button>
                  <button
                    onClick={() => setViewMode('tradingview')}
                    className={`px-2.5 py-1 rounded-lg font-semibold flex items-center gap-1 transition ${
                      viewMode === 'tradingview'
                        ? 'bg-sky-500 text-slate-950 shadow'
                        : 'text-slate-400 hover:text-slate-200'
                    }`}
                  >
                    <Globe size={12} />
                    <span>TradingView</span>
                  </button>
                </div>

                {/* Period switcher inside fullscreen */}
                <div className="hidden md:flex gap-1">
                  {PERIODS().map(([p, l]) => (
                    <button
                      key={p}
                      onClick={() => onPeriodChange(p)}
                      className={`px-2 py-1 rounded-lg text-xs font-medium transition ${
                        period === p
                          ? 'bg-sky-500/20 text-sky-200 border border-sky-500/40'
                          : 'text-slate-400 hover:bg-slate-800'
                      }`}
                    >
                      {l}
                    </button>
                  ))}
                </div>

                {/* Close Button 'X' */}
                <button
                  onClick={() => setIsFullscreen(false)}
                  className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-slate-800 hover:bg-slate-700 text-slate-200 hover:text-white border border-slate-700 text-xs font-semibold transition ml-1"
                  title={t('chart_pro.popup_close')}
                >
                  <X size={16} />
                  <span>{t('common.close')}</span>
                </button>
              </div>
            </div>

            {/* Modal Body: Active Chart */}
            <div className="flex-1 flex flex-col min-h-0">
              {viewMode === 'tradingview' ? (
                <TradingViewEmbed
                  symbol={data?.symbol || stock?.symbol || stock?.isin}
                  isFullscreen={true}
                  onToggleFullscreen={() => setIsFullscreen(false)}
                />
              ) : (
                renderNativeChart()
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
