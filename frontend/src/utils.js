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
