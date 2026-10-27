export const eur = (v, digits = 2) =>
  v == null || Number.isNaN(v) ? '–' : new Intl.NumberFormat('de-DE', { style: 'currency', currency: 'EUR', minimumFractionDigits: digits, maximumFractionDigits: digits }).format(v);

export const num = (v, digits = 2) =>
  v == null || Number.isNaN(v) ? '–' : new Intl.NumberFormat('de-DE', { minimumFractionDigits: digits, maximumFractionDigits: digits }).format(v);

export const signed = (v, digits = 2) => (v == null ? '–' : `${v > 0 ? '+' : ''}${num(v, digits)}`);
export const signedEur = (v, digits = 2) => (v == null ? '–' : `${v > 0 ? '+' : ''}${eur(v, digits)}`);
export const pct = (v, digits = 2) => (v == null ? '–' : `${v > 0 ? '+' : ''}${num(v, digits)} %`);
export const compactEur = (v) => {
  if (v == null) return '–';
  if (Math.abs(v) >= 1e6) return new Intl.NumberFormat('de-DE', { style: 'currency', currency: 'EUR', notation: 'compact', maximumFractionDigits: 1 }).format(v);
  return eur(v, 0);
};

export const tone = (v) => (v > 0 ? 'text-emerald-400' : v < 0 ? 'text-rose-400' : 'text-slate-400');

export const parseDate = (s) => {
  if (!s) return null;
  if (s.includes('.')) {
    const [d, m, y] = s.split('.');
    return new Date(+y, +m - 1, +d);
  }
  return new Date(s.slice(0, 10));
};

export const shortDate = (iso) => {
  const d = new Date(iso);
  return d.toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit' });
};
export const monthLabel = (ym) => {
  const [y, m] = ym.split('-');
  return new Date(+y, +m - 1, 1).toLocaleDateString('de-DE', { month: 'short', year: '2-digit' });
};
export const monthFullLabel = (ym) => {
  if (!ym) return '';
  const [y, m] = ym.split('-');
  return new Date(+y, +m - 1, 1).toLocaleDateString('de-DE', { month: 'long', year: 'numeric' });
};

/** Calculates month-by-month return (%) and profit (€) since tracking began */
export const calcMonthlyPerformance = (points = [], statsMonths = []) => {
  if (!points || !points.length) {
    if (statsMonths && statsMonths.length) {
      return statsMonths.map((sm) => ({
        month: sm.month,
        label: monthLabel(sm.month),
        fullLabel: monthFullLabel(sm.month),
        twr: sm.twr ?? 0,
        gain: sm.gain ?? sm.realized ?? 0,
        realized: sm.realized ?? 0,
        bought: sm.bought ?? 0,
        sold: sm.sold ?? 0,
        fees: sm.fees ?? 0,
        taxes: sm.taxes ?? 0,
        endValue: sm.end_value ?? 0,
        startValue: sm.start_value ?? 0,
        days: sm.days ?? 0,
      }));
    }
    return [];
  }

  const byMonth = {};
  for (const pt of points) {
    const m = (pt.date || '').slice(0, 7);
    if (!m || m.length < 7) continue;
    (byMonth[m] ??= []).push(pt);
  }

  const statsMap = Object.fromEntries((statsMonths || []).map((sm) => [sm.month, sm]));
  const sortedMonths = Object.keys(byMonth).sort();
  const result = [];
  let prevPt = null;

  for (const m of sortedMonths) {
    const pts = byMonth[m];
    const firstPt = pts[0];
    const lastPt = pts[pts.length - 1];
    const baseTwr = prevPt ? prevPt.twr : 0;
    const baseProfit = prevPt ? prevPt.profit : 0;
    const baseValue = prevPt ? prevPt.value : firstPt.value;

    const twr = ((1 + (lastPt.twr ?? 0) / 100) / (1 + (baseTwr ?? 0) / 100) - 1) * 100;
    const gain = (lastPt.profit ?? 0) - (baseProfit ?? 0);
    const sm = statsMap[m] || {};

    result.push({
      month: m,
      label: monthLabel(m),
      fullLabel: monthFullLabel(m),
      twr: Math.round(twr * 100) / 100,
      gain: Math.round(gain * 100) / 100,
      startValue: baseValue,
      endValue: lastPt.value,
      realized: sm.realized ?? 0,
      bought: sm.bought ?? 0,
      sold: sm.sold ?? 0,
      fees: sm.fees ?? 0,
      taxes: sm.taxes ?? 0,
      days: pts.length,
      startDate: firstPt.date,
      endDate: lastPt.date,
    });
    prevPt = lastPt;
  }
  return result;
};

export const PALETTE = ['#38bdf8', '#34d399', '#a78bfa', '#fbbf24', '#f472b6', '#fb923c', '#2dd4bf', '#818cf8', '#f87171', '#a3e635'];
export const GAIN = '#34d399';
export const LOSS = '#fb7185';

export const downloadCsv = (filename, rows) => {
  const esc = (v) => `"${String(v ?? '').replace(/"/g, '""')}"`;
  const csv = rows.map((r) => r.map(esc).join(';')).join('\n');
  const url = URL.createObjectURL(new Blob(['﻿' + csv], { type: 'text/csv;charset=utf-8' }));
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
};

export const toDeDate = (iso) => (iso ? iso.split('-').reverse().join('.') : '');
export const toIsoDate = (de) => (de && de.includes('.') ? de.split('.').reverse().join('-') : de || '');

export function formatEarningsInfo(dateStr) {
  if (!dateStr) return null;
  try {
    const s = String(dateStr).slice(0, 10);
    const parts = s.split('-');
    if (parts.length !== 3) return { label: s, sub: null, fullText: s, days: null, urgent: false };
    const [y, m, d] = parts.map(Number);
    const target = new Date(y, m - 1, d);
    const today = new Date();
    today.setHours(0, 0, 0, 0);
    target.setHours(0, 0, 0, 0);
    const diffDays = Math.round((target - today) / (1000 * 60 * 60 * 24));

    const months = ['Jan.', 'Feb.', 'März', 'Apr.', 'Mai', 'Juni', 'Juli', 'Aug.', 'Sept.', 'Okt.', 'Nov.', 'Dez.'];
    const formattedDate = `${d}. ${months[m - 1]}`;
    const fullFormatted = `${d}.${String(m).padStart(2, '0')}.${y}`;

    if (diffDays === 0) {
      return { label: 'Heute', sub: formattedDate, fullText: `Heute (${formattedDate})`, days: 0, urgent: true, isToday: true };
    }
    if (diffDays === 1) {
      return { label: 'Morgen', sub: formattedDate, fullText: `Morgen (${formattedDate})`, days: 1, urgent: true, isTomorrow: true };
    }
    if (diffDays > 1 && diffDays <= 7) {
      return { label: `in ${diffDays} T.`, sub: formattedDate, fullText: `${formattedDate} (in ${diffDays} Tagen)`, days: diffDays, urgent: true };
    }
    if (diffDays > 7 && diffDays <= 30) {
      return { label: formattedDate, sub: `in ${diffDays} T.`, fullText: `${formattedDate} (in ${diffDays} Tagen)`, days: diffDays, urgent: false };
    }
    if (diffDays > 30) {
      return { label: formattedDate, sub: null, fullText: `${formattedDate} (${fullFormatted})`, days: diffDays, urgent: false };
    }
    if (diffDays < 0 && diffDays >= -7) {
      return { label: formattedDate, sub: 'vor kurzem', fullText: `${formattedDate} (vor kurzem)`, days: diffDays, past: true };
    }
    return { label: formattedDate, sub: null, fullText: fullFormatted, days: diffDays, past: diffDays < 0 };
  } catch {
    return { label: String(dateStr), sub: null, fullText: String(dateStr), days: null, urgent: false };
  }
}
