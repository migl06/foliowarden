import { useCallback, useEffect, useRef, useState } from 'react';
import {
  LayoutDashboard, Table2, ArrowLeftRight, Layers, Search, RefreshCw, CloudDownload, Loader2, Eye, Timer
} from 'lucide-react';
import Dashboard from './Dashboard';
import { useAutoReveal } from './anim';
import StructureAndDividends from './StructureAndDividends';
import { PositionsView, TradesView, ResearchView, SyncView, StockDetailView } from './Views';
import { DEFAULT_CONFIG, CONFIG_VERSION, WIDGETS } from './widgets';
import { eur, signedEur, pct, tone } from './utils';
import { useAdvisor, AlertBell, AlertToasts } from './Signals';
import WatchlistView from './Watchlists';
import { REFRESH_OPTIONS, useRefreshSetting, useLiveRefresh } from './live';
import { refreshWidget } from './local/widget';
import { updateFavicon } from './favicon';

const TABS = [
  { id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { id: 'positions', label: 'Positionen', icon: Table2 },
  { id: 'trades', label: 'Handel', icon: ArrowLeftRight },
  { id: 'structure', label: 'Struktur', icon: Layers },
  { id: 'watchlist', label: 'Watchlist', icon: Eye },
  { id: 'research', label: 'Recherche', icon: Search },
  { id: 'sync', label: 'Sync', icon: CloudDownload },
];

const getJson = (url) => fetch(url).then((r) => (r.ok ? r.json() : Promise.reject(new Error(url))));

const sanitizeConfig = (cfg) => {
  if (!cfg?.views?.length || cfg.version !== CONFIG_VERSION) return DEFAULT_CONFIG;
  const views = cfg.views
    .map((v) => ({ ...v, widgets: (v.widgets || []).filter((w) => WIDGETS[w.type]).map((w) => ({ ...w, opts: { ...WIDGETS[w.type].defaults, ...w.opts, ...(w.type === 'value_chart' ? { mode: { profit: 'gain', percent: 'twr' }[w.opts?.mode] || w.opts?.mode || 'value' } : {}) } })) }))
    .filter((v) => v.id);
  if (!views.length) return DEFAULT_CONFIG;
  return { version: CONFIG_VERSION, active: views.some((v) => v.id === cfg.active) ? cfg.active : views[0].id, views };
};

export default function App() {
  const [tab, setTab] = useState('dashboard'); // app always opens on the dashboard
  const mainRef = useRef(null);
  useAutoReveal(mainRef);
  const [portfolio, setPortfolio] = useState({ summary: {}, positions: [] });
  const [tradeHistory, setTradeHistory] = useState({ summary: {}, closed_trades: [] });
  const [transactions, setTransactions] = useState([]);
  const [analysis, setAnalysis] = useState(null);
  const [analytics, setAnalytics] = useState(null);
  const [history, setHistory] = useState([]);
  const [stats, setStats] = useState(null);
  const [sync, setSync] = useState({ bank: { status: 'idle', message: 'Bereit' }, musterbroker: { status: 'idle', message: 'Bereit' } });
  const [logs, setLogs] = useState([]);
  const [settings, setSettings] = useState({});
  const [config, setConfig] = useState(() => {
    try { return sanitizeConfig(JSON.parse(localStorage.getItem('depot.config'))); } catch { return DEFAULT_CONFIG; }
  });
  const [configReady, setConfigReady] = useState(false);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [stock, setStock] = useState(null);
  const prevStatus = useRef('idle');
  const advisor = useAdvisor();
  const [refreshSec, setRefreshSec] = useRefreshSetting();

  // every part is shown as soon as it arrives: on the phone, charts and analysis need many Yahoo lookups
  // (half a minute or more after a fresh sync) and must not hide the positions that are already there
  const loadData = useCallback(async () => {
    const part = (url, set) => getJson(url).then(set).catch(() => {});
    await Promise.all([
      part('/api/portfolio', (v) => { setPortfolio(v); setLoading(false); refreshWidget(); }),
      part('/api/portfolio/closed-trades', setTradeHistory), part('/api/transactions', setTransactions),
      part('/api/portfolio/analysis', setAnalysis), part('/api/portfolio/analytics', setAnalytics),
      part('/api/portfolio/history', (v) => setHistory(v.points || [])), part('/api/portfolio/stats', setStats),
    ]);
    setLoading(false);
    refreshWidget();
  }, []);

  const loadSync = useCallback(async () => {
    try {
      const [s, st] = await Promise.all([getJson('/api/sync/status'), getJson('/api/settings')]);
      setSync(s.state); setLogs(s.logs || []); setSettings(st);
    } catch { /* offline */ }
  }, []);

  const reloadAll = useCallback((withData = true) => { loadSync(); if (withData) loadData(); }, [loadData, loadSync]);

  useEffect(() => {
    loadData(); loadSync();
    getJson('/api/ui-config').then((c) => { if (c?.views) setConfig(sanitizeConfig(c)); }).catch(() => {}).finally(() => setConfigReady(true));
    const t = setInterval(loadSync, 2500);
    return () => clearInterval(t);
  }, [loadData, loadSync]);

  // reload data when a sync just finished
  useEffect(() => {
    const cur = sync.musterbroker.status + sync.bank.status;
    if (prevStatus.current.includes('fetching') && !cur.includes('fetching') && cur.includes('success')) loadData();
    prevStatus.current = cur;
  }, [sync, loadData]);

  // persist layout (localStorage + server so phone and PC share it)
  useEffect(() => {
    localStorage.setItem('depot.config', JSON.stringify(config));
    if (!configReady) return;
    const t = setTimeout(() => {
      fetch('/api/ui-config', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(config) }).catch(() => {});
    }, 600);
    return () => clearTimeout(t);
  }, [config, configReady]);

  const refreshPrices = async () => {
    setRefreshing(true);
    try { await fetch('/api/portfolio/refresh-prices', { method: 'POST' }); await loadData(); } finally { setRefreshing(false); }
  };

  // live mode: fresh quotes, then every number that depends on them (summary, analytics, chart, stats)
  useLiveRefresh(refreshSec, async () => {
    const pf = await fetch('/api/portfolio/refresh-prices', { method: 'POST' }).then((r) => (r.ok ? r.json() : Promise.reject()));
    setPortfolio(pf);
    const [ay, hi, st] = await Promise.allSettled([getJson('/api/portfolio/analytics'), getJson('/api/portfolio/history'), getJson('/api/portfolio/stats')]);
    if (ay.status === 'fulfilled') setAnalytics(ay.value);
    if (hi.status === 'fulfilled') setHistory(hi.value.points || []);
    if (st.status === 'fulfilled') setStats(st.value);
    refreshWidget();
  });

  // update browser tab title and dynamic favicon with live day change (refreshed in the chosen interval)
  useEffect(() => {
    const s = portfolio?.summary;
    if (!s || s.day_change_amount == null) {
      document.title = 'DepotLive';
      updateFavicon(null);
      return;
    }
    const dayEur = signedEur(s.day_change_amount).replace(/\u00a0/g, ' ');
    const dayPct = s.day_change_percent != null ? ` (${pct(s.day_change_percent).replace(/\u00a0/g, ' ')})` : '';
    document.title = `DepotLive • ${dayEur}${dayPct}`;
    updateFavicon(s.day_change_amount);
  }, [portfolio?.summary?.day_change_amount, portfolio?.summary?.day_change_percent]);

  const showSignals = () => {
    setTab('dashboard');
    setTimeout(() => document.getElementById('signals-panel')?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 50);
  };

  const ctx = {
    summary: portfolio.summary || {}, positions: portfolio.positions || [], history, stats, tradeHistory, transactions,
    analysis, analytics, openStock: setStock, reloadData: loadData, advisor,
  };
  const s = ctx.summary;
  const syncing = ['connecting', 'waiting_for_2fa', 'fetching'].some((x) => sync.musterbroker.status === x || sync.bank.status === x);

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 pb-24 md:pb-10">
      <div className="pointer-events-none fixed inset-x-0 top-0 h-72 bg-gradient-to-b from-sky-500/10 to-transparent" />
      <header className="sticky top-0 z-40 backdrop-blur-xl bg-slate-950/80 border-b border-slate-800/80 pt-[env(safe-area-inset-top)]">
        <div className="max-w-[1400px] mx-auto px-4 sm:px-6 h-16 flex items-center gap-4">
          <div className="flex items-center gap-2 font-semibold tracking-tight">
            <img src="/icon.svg" alt="" className="w-8 h-8 rounded-[10px]" />
            <span className="hidden sm:inline">DepotLive</span>
          </div>
          <nav className="hidden md:flex gap-1 ml-4">
            {TABS.map(({ id, label, icon: Icon }) => (
              <button key={id} onClick={() => { setStock(null); setTab(id); }} className={`flex items-center gap-2 px-3.5 py-2 rounded-xl text-sm transition ${tab === id && !stock ? 'bg-slate-800 text-white' : 'text-slate-400 hover:text-slate-200 hover:bg-slate-900'}`}>
                <Icon size={16} />{label}{id === 'sync' && syncing && <Loader2 size={12} className="animate-spin text-sky-400" />}
              </button>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-2 sm:gap-4">
            <div className="text-right leading-tight">
              <div className="text-sm font-semibold tabular-nums">{eur(s.total_value)}</div>
              <div className={`text-xs tabular-nums ${tone(s.day_change_amount)}`}>{signedEur(s.day_change_amount)} · {pct(s.day_change_percent)}</div>
            </div>
            <label title="Automatisch aktualisieren" className="flex items-center gap-1 px-2 py-2 rounded-xl border border-slate-800 text-slate-300 text-xs">
              <Timer size={14} className={refreshSec ? 'text-emerald-400' : 'text-slate-500'} />
              <select value={refreshSec} onChange={(e) => setRefreshSec(Number(e.target.value))} className="bg-transparent outline-none tabular-nums">
                {REFRESH_OPTIONS.map(([v, l]) => <option key={v} value={v} className="bg-slate-900">{l}</option>)}
              </select>
            </label>
            <AlertBell adv={advisor} onClick={showSignals} />
            <button title="Kurse aktualisieren" onClick={refreshPrices} className="p-2.5 rounded-xl border border-slate-800 hover:bg-slate-900 text-slate-300">
              <RefreshCw size={16} className={refreshing ? 'animate-spin' : ''} />
            </button>
          </div>
        </div>
      </header>

      <main ref={mainRef} className="relative max-w-[1400px] mx-auto px-4 sm:px-6 py-6">
        {loading ? (
          <div className="py-32 flex justify-center"><Loader2 className="animate-spin text-slate-500" size={28} /></div>
        ) : stock ? (
          <StockDetailView stock={stock} onClose={() => setStock(null)} refreshSec={refreshSec} />
        ) : (
          <>
            {tab === 'dashboard' && <Dashboard ctx={ctx} config={config} onChange={setConfig} />}
            {tab === 'positions' && <PositionsView ctx={ctx} />}
            {tab === 'trades' && <TradesView ctx={ctx} />}
            {tab === 'structure' && (
              <StructureAndDividends portfolio={portfolio} tradeHistory={tradeHistory} portfolioAnalysis={analysis}
                onRefresh={loadData} loading={refreshing} openStockAnalysis={(sym) => setStock({ symbol: sym, name: sym })} />
            )}
            {tab === 'watchlist' && <WatchlistView openStock={setStock} refreshSec={refreshSec} />}
            {tab === 'research' && <ResearchView ctx={ctx} />}
            {tab === 'sync' && <SyncView sync={sync} settings={settings} setSettings={setSettings} logs={logs} reloadAll={reloadAll} />}
          </>
        )}
      </main>

      <nav className="md:hidden fixed bottom-0 inset-x-0 z-40 bg-slate-950/95 backdrop-blur-xl border-t border-slate-800 grid grid-cols-7 pb-[env(safe-area-inset-bottom)]">
        {TABS.map(({ id, label, icon: Icon }) => (
          <button key={id} onClick={() => { setStock(null); setTab(id); }} className={`flex flex-col items-center gap-1 py-2.5 text-[10px] ${tab === id && !stock ? 'text-sky-400' : 'text-slate-500'}`}>
            <Icon size={19} />{label}
          </button>
        ))}
      </nav>

      <AlertToasts adv={advisor} onOpen={showSignals} />
    </div>
  );
}
