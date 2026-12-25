// How an occasion looks: its sign, the figure and the course of the profit up to it.
import { useId } from 'react';
import { Activity, CalendarCheck, CloudLightning, CloudRain, Coins, Flame, Mountain, RefreshCw, Rocket, Star, TrendingDown, TrendingUp, Trophy, Undo2 } from 'lucide-react';

const ICONS = {
  record: [Trophy, CloudLightning], recovered: [Mountain], mark: [Coins], high: [TrendingUp], run: [Rocket, TrendingDown], rebound: [RefreshCw],
  streak: [Flame, CloudRain], drawdown: [TrendingDown, TrendingDown], best_month: [CalendarCheck], month: [Star, CloudRain], week: [Star, CloudRain],
  turnaround: [Undo2], swing: [Activity],
};

export function Medal({ occasion, big }) {
  const win = occasion.tone === 'win';
  const [up, down] = ICONS[occasion.kind] || [Star, CloudRain];
  const Icon = (win ? up : down) || up;
  return (
    <span aria-hidden="true" className={`grid shrink-0 place-items-center rounded-full ring-1 ${big ? 'h-20 w-20 medal-big' : 'h-11 w-11'} ${
      win ? 'bg-gradient-to-br from-emerald-400/30 to-emerald-600/5 text-emerald-300 ring-emerald-400/40' : 'bg-gradient-to-br from-rose-400/25 to-slate-600/10 text-rose-300 ring-rose-400/30'}`}>
      <Icon size={big ? 36 : 20} strokeWidth={1.75} />
    </span>
  );
}

export function Spark({ values, tone, className = '' }) {
  const id = useId();
  if (!values || values.length < 2) return null;
  const min = Math.min(...values), span = Math.max(...values) - min || 1;
  const xy = values.map((v, i) => [(i / (values.length - 1)) * 100, 27 - ((v - min) / span) * 24]);
  const line = xy.map(([x, y], i) => `${i ? 'L' : 'M'}${x.toFixed(2)} ${y.toFixed(2)}`).join(' ');
  const color = tone === 'win' ? '#34d399' : '#fb7185';
  const [x, y] = xy[xy.length - 1];
  return (
    <div aria-hidden="true" className={`relative ${className}`}>
      <svg viewBox="0 0 100 30" preserveAspectRatio="none" className="spark h-full w-full overflow-visible">
        <defs><linearGradient id={id} x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={color} stopOpacity=".28" /><stop offset="1" stopColor={color} stopOpacity="0" /></linearGradient></defs>
        <path d={`${line} L100 30 L0 30 Z`} fill={`url(#${id})`} />
        <path d={line} fill="none" stroke={color} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" vectorEffect="non-scaling-stroke" />
      </svg>
      <span className="absolute h-2 w-2 -translate-x-1/2 -translate-y-1/2 rounded-full" style={{ left: `${x}%`, top: `${(y / 30) * 100}%`, background: color, boxShadow: `0 0 10px ${color}` }} />
    </div>
  );
}
