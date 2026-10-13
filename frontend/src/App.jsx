import { useCallback, useEffect, useRef, useState } from 'react';
import {
  LayoutDashboard, Table2, ArrowLeftRight, Layers, Search, RefreshCw, CloudDownload, TrendingUp, Loader2
} from 'lucide-react';
import Dashboard from './Dashboard';
import StructureAndDividends from './StructureAndDividends';
import { PositionsView, TradesView, ResearchView, SyncView, StockModal } from './Views';
import { DEFAULT_CONFIG, WIDGETS } from './widgets';
import { eur, signedEur, pct, tone } from './utils';
import { useAdvisor, AlertBell, AlertToasts } from './Signals';

const TABS = [
  { id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { id: 'positions', label: 'Positionen', icon: Table2 },
  { id: 'trades', label: 'Handel', icon: ArrowLeftRight },
  { id: 'structure', label: 'Struktur', icon: Layers },
  { id: 'research', label: 'Recherche', icon: Search },
  { id: 'sync', label: 'Sync', icon: CloudDownload },
];

const getJson = (url) => fetch(url).then((r) => (r.ok ? r.json() : Promise.reject(new Error(url))));

const sanitizeConfig = (cfg) => {
  if (!cfg?.views?.length) return DEFAULT_CONFIG;
  const views = cfg.views
    .map((v) => ({ ...v, widgets: (v.widgets || []).filter((w) => WIDGETS[w.type]).map((w) => ({ ...w, opts: { ...WIDGETS[w.type].defaults, ...w.opts, ...(w.type === 'value_chart' ? { mode: { profit: 'gain', percent: 'twr' }[w.opts?.mode] || w.opts?.mode || 'value' } : {}) } })) }))
    .filter((v) => v.id);
  if (!views.length) return DEFAULT_CONFIG;
  return { active: views.some((v) => v.id === cfg.active) ? cfg.active : views[0].id, views };
};

export default function App() {
  const [tab, setTab] = useState(() => localStorage.getItem('depot.tab') || 'dashboard');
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

  const loadData = useCallback(async () => {
    const [pf, th, tx, an, ay, hi, st] = await Promise.allSettled([
      getJson('/api/portfolio'), getJson('/api/portfolio/closed-trades'), getJson('/api/transactions'),
      getJson('/api/portfolio/analysis'), getJson('/api/portfolio/analytics'), getJson('/api/portfolio/history'), getJson('/api/portfolio/stats'),
    ]);
    if (pf.status === 'fulfilled') setPortfolio(pf.value);
    if (th.status === 'fulfilled') setTradeHistory(th.value);
    if (tx.status === 'fulfilled') setTransactions(tx.value);
    if (an.status === 'fulfilled') setAnalysis(an.value);
    if (ay.status === 'fulfilled') setAnalytics(ay.value);
    if (hi.status === 'fulfilled') setHistory(hi.value.points || []);
    if (st.status === 'fulfilled') setStats(st.value);
    setLoading(false);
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

  useEffect(() => { localStorage.setItem('depot.tab', tab); }, [tab]);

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
      <header className="sticky top-0 z-40 backdrop-blur-xl bg-slate-950/80 border-b border-slate-800/80">
        <div className="max-w-[1400px] mx-auto px-4 sm:px-6 h-16 flex items-center gap-4">
          <div className="flex items-center gap-2 font-semibold tracking-tight">
            <span className="w-8 h-8 rounded-xl bg-gradient-to-br from-sky-400 to-emerald-400 flex items-center justify-center text-slate-950"><TrendingUp size={18} /></span>
            <span className="hidden sm:inline">DepotLive</span>
          </div>
          <nav className="hidden md:flex gap-1 ml-4">
            {TABS.map(({ id, label, icon: Icon }) => (
              <button key={id} onClick={() => setTab(id)} className={`flex items-center gap-2 px-3.5 py-2 rounded-xl text-sm transition ${tab === id ? 'bg-slate-800 text-white' : 'text-slate-400 hover:text-slate-200 hover:bg-slate-900'}`}>
                <Icon size={16} />{label}{id === 'sync' && syncing && <Loader2 size={12} className="animate-spin text-sky-400" />}
              </button>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-4">
            <div className="text-right leading-tight">
              <div className="text-sm font-semibold tabular-nums">{eur(s.total_value)}</div>
              <div className={`text-xs tabular-nums ${tone(s.day_change_amount)}`}>{signedEur(s.day_change_amount)} · {pct(s.day_change_percent)}</div>
            </div>
            <AlertBell adv={advisor} onClick={showSignals} />
            <button title="Kurse aktualisieren" onClick={refreshPrices} className="p-2.5 rounded-xl border border-slate-800 hover:bg-slate-900 text-slate-300">
              <RefreshCw size={16} className={refreshing ? 'animate-spin' : ''} />
            </button>
          </div>
        </div>
      </header>

      <main className="relative max-w-[1400px] mx-auto px-4 sm:px-6 py-6">
        {loading ? (
          <div className="py-32 flex justify-center"><Loader2 className="animate-spin text-slate-500" size={28} /></div>
        ) : (
          <>
            {tab === 'dashboard' && <Dashboard ctx={ctx} config={config} onChange={setConfig} />}
            {tab === 'positions' && <PositionsView ctx={ctx} reload={loadData} />}
            {tab === 'trades' && <TradesView ctx={ctx} />}
            {tab === 'structure' && (
              <StructureAndDividends portfolio={portfolio} tradeHistory={tradeHistory} portfolioAnalysis={analysis}
                onRefresh={loadData} loading={refreshing} openStockAnalysis={(sym) => setStock({ symbol: sym, name: sym })} />
            )}
            {tab === 'research' && <ResearchView ctx={ctx} />}
            {tab === 'sync' && <SyncView sync={sync} settings={settings} setSettings={setSettings} logs={logs} reloadAll={reloadAll} />}
          </>
        )}
      </main>

      <nav className="md:hidden fixed bottom-0 inset-x-0 z-40 bg-slate-950/95 backdrop-blur-xl border-t border-slate-800 grid grid-cols-6 pb-[env(safe-area-inset-bottom)]">
        {TABS.map(({ id, label, icon: Icon }) => (
          <button key={id} onClick={() => setTab(id)} className={`flex flex-col items-center gap-1 py-2.5 text-[10px] ${tab === id ? 'text-sky-400' : 'text-slate-500'}`}>
            <Icon size={19} />{label}
          </button>
        ))}
      </nav>

      {stock && <StockModal stock={stock} onClose={() => setStock(null)} />}
      <AlertToasts adv={advisor} onOpen={showSignals} />
    </div>
  );
}
