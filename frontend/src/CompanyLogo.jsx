import React, { useState, useEffect } from 'react';

// Generates a consistent, pleasant color gradient for the fallback avatar
function getAvatarGradient(text = '') {
  const gradients = [
    'from-blue-600 to-indigo-800',
    'from-emerald-600 to-teal-800',
    'from-violet-600 to-purple-800',
    'from-amber-600 to-orange-800',
    'from-sky-600 to-cyan-800',
    'from-rose-600 to-pink-800',
    'from-indigo-600 to-slate-800',
    'from-teal-600 to-emerald-800',
  ];
  let hash = 0;
  for (let i = 0; i < text.length; i++) {
    hash = (hash << 5) - hash + text.charCodeAt(i);
    hash |= 0;
  }
  return gradients[Math.abs(hash) % gradients.length];
}

export function CompanyLogo({ symbol = '', isin = '', name = '', size = 32, className = '' }) {
  const [attempt, setAttempt] = useState(0);

  const cleanSym = symbol ? symbol.split('.')[0].toUpperCase() : '';
  const rawSym = symbol ? symbol.toUpperCase() : '';
  const isinClean = isin ? isin.trim().toUpperCase() : '';

  // Reset attempt if symbol or isin changes
  useEffect(() => {
    setAttempt(0);
  }, [symbol, isin]);

  // Candidate URLs in priority order
  const urls = [];
  const invented = rawSym.endsWith('.DEMO') || isinClean.startsWith('XXDEMO'); // demo.py: would match a real company's logo
  if (invented) { /* initials only */ } else if (isinClean && isinClean.length === 12) {
    urls.push(`https://assets.parqet.com/logos/isin/${encodeURIComponent(isinClean)}`);
  }
  if (rawSym && !invented) {
    urls.push(`https://assets.parqet.com/logos/symbol/${encodeURIComponent(rawSym)}`);
  }
  if (cleanSym && cleanSym !== rawSym && !invented) {
    urls.push(`https://assets.parqet.com/logos/symbol/${encodeURIComponent(cleanSym)}`);
  }

  const currentUrl = attempt < urls.length ? urls[attempt] : null;

  const initials = (name || symbol || '?')
    .replace(/[^a-zA-Z0-9 ]/g, '')
    .trim()
    .split(/\s+/)
    .slice(0, 2)
    .map((w) => w[0]?.toUpperCase())
    .join('') || (cleanSym ? cleanSym.slice(0, 2) : '?');

  const px = typeof size === 'number' ? `${size}px` : size;
  const numSize = typeof size === 'number' ? size : parseInt(size, 10) || 32;

  if (!currentUrl) {
    return (
      <div
        className={`shrink-0 rounded-xl bg-gradient-to-br ${getAvatarGradient(symbol || name)} flex items-center justify-center font-bold text-white shadow-inner border border-white/10 select-none ${className}`}
        style={{
          width: px,
          height: px,
          minWidth: px,
          minHeight: px,
          fontSize: `${Math.max(10, Math.round(numSize * 0.42))}px`,
        }}
        title={name || symbol}
      >
        {initials}
      </div>
    );
  }

  return (
    <div
      className={`shrink-0 rounded-xl overflow-hidden bg-slate-900 border border-slate-700/60 shadow-sm flex items-center justify-center ${className}`}
      style={{ width: px, height: px, minWidth: px, minHeight: px }}
      title={name || symbol}
    >
      <img
        src={currentUrl}
        alt={name || symbol || 'Logo'}
        onError={() => setAttempt((a) => a + 1)}
        className="w-full h-full object-cover"
        loading="lazy"
      />
    </div>
  );
}
