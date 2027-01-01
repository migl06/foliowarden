import { t, euro, number, percent, date, fmtNumber, fmtDate, inCurrency, money as inMoney } from './i18n';

export const eur = (v, digits = 2) => (v == null || Number.isNaN(v) ? '–' : euro(v, digits));
export const num = (v, digits = 2) => (v == null || Number.isNaN(v) ? '–' : number(v, digits));

export const signed = (v, digits = 2) => (v == null ? '–' : `${v > 0 ? '+' : ''}${num(v, digits)}`);
export const signedEur = (v, digits = 2) => (v == null ? '–' : `${v > 0 ? '+' : ''}${eur(v, digits)}`);
export const pct = (v, digits = 2) => (v == null ? '–' : percent(signed(v, digits)));
/** A share: like pct, without the plus. */
export const share = (v, digits = 2) => (v == null ? '–' : percent(num(v, digits)));
export const compactEur = (v) => {
  if (v == null) return '–';
  if (Math.abs(v) >= 1e6) return fmtNumber(v, { style: 'currency', currency: 'EUR', notation: 'compact', maximumFractionDigits: 1 });
  return eur(v, 0);
};
/** Amounts that were converted, with the currency they are in now; everything that stays in euro uses the three above. */
export const money = (v, ccy = 'EUR', digits = 2) => (v == null || Number.isNaN(v) ? '–' : inMoney(v, ccy, digits));
export const signedMoney = (v, ccy = 'EUR', digits = 2) => (v == null || Number.isNaN(v) ? '–' : inMoney(v, ccy, digits, true));
export const compactMoney = (v, ccy = 'EUR') => {
  if (ccy === 'EUR') return compactEur(v);
  if (v == null || Number.isNaN(v) || Math.abs(v) < 1e6) return money(v, ccy, 0);
  return inCurrency(fmtNumber(Math.abs(v), { notation: 'compact', maximumFractionDigits: 1 }), ccy, v < 0 ? '-' : '');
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

export const shortDate = (iso) => date(iso, 'short');
export const monthLabel = (ym) => {
  const [y, m] = ym.split('-');
  return fmtDate(new Date(+y, +m - 1, 1), { month: 'short', year: '2-digit' });
};
export const monthFullLabel = (ym) => {
  if (!ym) return '';
  const [y, m] = ym.split('-');
  return fmtDate(new Date(+y, +m - 1, 1), { month: 'long', year: 'numeric' });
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

async function saveOnPhone(name, content) {
  const [{ Native }, { confirmDialog }] = await Promise.all([import('./local/net'), import('./dialog')]);
  let message;
  try {
    await Native.saveFile({ name, content, mime: 'text/csv' });
    message = t('backup.saved', { name });
  } catch {
    message = t('common.failed');
  }
  await confirmDialog(message);
}

export const downloadCsv = (filename, rows) => {
  const esc = (v) => `"${String(v ?? '').replace(/"/g, '""')}"`;
  const csv = rows.map((r) => r.map(esc).join(';')).join('\n');
  // the phone's WebView ignores download links: the app writes the file into the downloads itself
  if (globalThis.window?.Capacitor?.isNativePlatform?.()) return saveOnPhone(filename, '\ufeff' + csv);
  const url = URL.createObjectURL(new Blob(['﻿' + csv], { type: 'text/csv;charset=utf-8' }));
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
};

/** dd.mm.yyyy as the depot stores days. For people: date() of i18n.js. */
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

    const formattedDate = fmtDate(target, { day: 'numeric', month: 'short' });
    const fullFormatted = date(target);

    if (diffDays === 0) {
      return { label: t('earn.today'), sub: formattedDate, fullText: t('earn.day_paren', { day: t('earn.today'), date: formattedDate }), days: 0, urgent: true, isToday: true };
    }
    if (diffDays === 1) {
      return { label: t('earn.tomorrow'), sub: formattedDate, fullText: t('earn.day_paren', { day: t('earn.tomorrow'), date: formattedDate }), days: 1, urgent: true, isTomorrow: true };
    }
    if (diffDays > 1 && diffDays <= 7) {
      return { label: t('earn.in_short', { n: diffDays }), sub: formattedDate, fullText: t('earn.in_days', { date: formattedDate, n: diffDays }), days: diffDays, urgent: true };
    }
    if (diffDays > 7 && diffDays <= 30) {
      return { label: formattedDate, sub: t('earn.in_short', { n: diffDays }), fullText: t('earn.in_days', { date: formattedDate, n: diffDays }), days: diffDays, urgent: false };
    }
    if (diffDays > 30) {
      return { label: formattedDate, sub: null, fullText: `${formattedDate} (${fullFormatted})`, days: diffDays, urgent: false };
    }
    if (diffDays < 0 && diffDays >= -7) {
      return { label: formattedDate, sub: t('earn.recent'), fullText: t('earn.day_paren', { day: formattedDate, date: t('earn.recent') }), days: diffDays, past: true };
    }
    return { label: formattedDate, sub: null, fullText: fullFormatted, days: diffDays, past: diffDays < 0 };
  } catch {
    return { label: String(dateStr), sub: null, fullText: String(dateStr), days: null, urgent: false };
  }
}
