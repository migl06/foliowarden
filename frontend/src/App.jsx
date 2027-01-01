import { Fragment, useCallback, useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore } from 'react';
import {
  LayoutDashboard, Table2, ArrowLeftRight, Layers, Search, RefreshCw, CloudDownload, Loader2, Eye, Bot, Wallet, ChevronDown, Check, Calculator, ShieldAlert, Menu, X, Settings, Lock
} from 'lucide-react';
import { SimStart, SimOverview } from './SimOverview';
import { simModelName } from './simRun';
import { SimPositionCards, SimClosedTrades, SimForecasts, AgentView } from './Simulation';
import Dashboard from './Dashboard';
import KiChat from './KiChat';
import { useAiOn } from './kiPanel';
import { useKiTarget } from './kiPoint';
import { useNarrow } from './Fold';
import { useAutoReveal, holdStill } from './anim';
import StructureAndDividends from './StructureAndDividends';
import { PositionsView, TradesView, ResearchView, StockDetailView } from './Views';
import { useFetchState } from './plugins/run';
import { SyncView } from './Sync';
import { SettingsView } from './Settings';
import { WIDGETS } from './widgets';
import { standard, prepared } from './dashboards.js';
import { useComparisons } from './comparisonList';
import { money, signedMoney, pct, tone } from './utils';
import { useAdvisor, AlertBell, AlertToasts, AlertsDrawer } from './Signals';
import WatchlistView from './Watchlists';
import { REFRESH_OPTIONS, useRefreshSetting, useLiveRefresh } from './live';
import { Freshness } from './Freshness';
import { DepotTag } from './depotKind';
import { refreshWidget } from './local/widget';
import { updateFavicon } from './favicon';
import { DialogHost } from './dialog';
import { ErrorBoundary } from './ErrorBoundary';
import { boardSaver } from './boardSaver';
import { SaveNotice } from './SaveNotice';
import { beforeLock, lock, lockState, subscribeLock } from './lock';
import { RecoveryCode } from './RecoveryCode';
import { DayBanner, DailyQuote } from './Surprise';
import { follow, getJson, load, loadTogether, peek, put, invalidate, useData, startOver, reloadAll as reloadCache } from './cache';
import { makePlaces } from './places';
import { EuroNote, MissingRate } from './CurrencyNotes';
import { Placeholder } from './Placeholder';
import { prefetchTabs, keepKiCards } from './prefetch';
import { APP, t } from './i18n';
import { pcCommand } from './pcCommand';
import { Rich, useLang } from './lang';

const TABS = [
  { id: 'dashboard', get label() { return t('tab.dashboard'); }, icon: LayoutDashboard },
  { id: 'positions', get label() { return t('tab.positions'); }, icon: Table2 },
  { id: 'trades', get label() { return t('tab.trades'); }, icon: ArrowLeftRight },
  { id: 'structure', get label() { return t('tab.structure'); }, icon: Layers },
  { id: 'watchlist', get label() { return t('tab.watchlist'); }, icon: Eye },
  { id: 'research', get label() { return t('tab.research'); }, icon: Search },
  { id: 'sync', get label() { return t('tab.sync'); }, icon: CloudDownload, real: true },
  { id: 'agent', get label() { return t('tab.agent'); }, icon: Bot, sim: true },
  // on the PC the gear at the top right, on the phone behind "Mehr"
  { id: 'settings', get label() { return t('common.settings'); }, icon: Settings, gear: true },
];
// tabs that show depot data; in the Sim account without a running simulation they show the start card
const DEPOT_TABS = ['dashboard', 'positions', 'trades', 'structure'];

// on the phone the bar at the bottom has room for four tabs, the others are behind "Mehr"
const PHONE_TABS = { real: ['dashboard', 'positions', 'trades', 'watchlist'], sim: ['dashboard', 'positions', 'trades', 'agent'] };

/** Some languages have longer tab names: where they do not fit beside the figures, only the open tab keeps its name. */
function useTabsFit() {
  const ref = useRef(null);
  const fit = useCallback(() => {
    const nav = ref.current;
    if (!nav) return;
    nav.removeAttribute('data-compact');
    if (nav.scrollWidth > nav.clientWidth) nav.setAttribute('data-compact', '');
  }, []);
  useLayoutEffect(fit);
  useEffect(() => {
    window.addEventListener('resize', fit);
    return () => window.removeEventListener('resize', fit);
  }, [fit]);
  return ref;
}

/** Which depot the app shows: the real one or Claude's Sim-Depot (on the phone read-only: data copied from the PC). */
function useAccount() {
  const [account, setAccount] = useState(() => {
    try { const a = localStorage.getItem('depot.account'); return a === 'sim' || a === 'regel' ? a : 'real'; } catch { return 'real'; }
  });
  const change = (a) => { setAccount(a); try { localStorage.setItem('depot.account', a === 'live' ? 'real' : a); } catch { /* private mode */ } };
  return [account, change];
}

const ACCOUNTS = [
  { id: 'real', get label() { return t('account.real'); }, get desc() { return t('account.real_desc'); }, icon: Wallet, cls: 'text-slate-100' },
  { id: 'sim', get label() { return t('account.sim'); }, get desc() { return t('account.sim_desc'); }, icon: Bot, cls: 'text-amber-200' },
  { id: 'regel', get label() { return t('account.rule'); }, get desc() { return t('account.rule_desc'); }, icon: Calculator, cls: 'text-teal-200' },
  { id: 'live', get label() { return t('account.live'); }, get desc() { return t('account.live_desc'); }, icon: Wallet, cls: 'text-rose-300' },
];
const bookOf = (a) => (a === 'regel' ? 'regel' : a === 'live' ? 'live' : 'ki');
const ACCOUNT_STYLE = {
  real: 'border-slate-800 bg-slate-900/70 text-slate-200 hover:bg-slate-800/70',
  sim: 'border-amber-500/40 bg-amber-500/10 text-amber-200 hover:bg-amber-500/15',
  regel: 'border-teal-500/40 bg-teal-500/10 text-teal-200 hover:bg-teal-500/15',
  live: 'border-rose-500/60 bg-rose-500/15 text-rose-200 hover:bg-rose-500/20',
};

/** Dropdown in the header to pick the account the whole app shows. */
function AccountMenu({ account, onChange, model, live, named }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const close = (e) => { if (!ref.current?.contains(e.target)) setOpen(false); };
    const esc = (e) => { if (e.key === 'Escape') setOpen(false); };
    document.addEventListener('mousedown', close);
    document.addEventListener('keydown', esc);
    return () => { document.removeEventListener('mousedown', close); document.removeEventListener('keydown', esc); };
  }, [open]);
  const cur = ACCOUNTS.find((a) => a.id === account) || ACCOUNTS[0];
  // depots of the AI and the algorithm only once they exist; users from before the list see all of them, as then
  const list = useComparisons();
  const all = !list || list.classic;
  const listed = ACCOUNTS.filter((a) => all || a.id === 'real' || a.id === account || list.books?.[bookOf(a.id)] || (a.id === 'live' && live));
  const none = !all && listed.every((a) => a.id === 'real');
  const CurIcon = cur.icon;
  return (
    <div ref={ref} className="relative shrink-0">
      <button onClick={() => setOpen((o) => !o)} title={t('header.switch_account')} aria-haspopup="listbox" aria-expanded={open}
        className={`flex items-center gap-1.5 pl-2.5 pr-2 py-1.5 rounded-xl border text-sm font-medium whitespace-nowrap transition ${ACCOUNT_STYLE[account]}`}>
        <CurIcon size={15} /><span className={named ? '' : 'hidden sm:inline'}>{cur.label}</span>{account !== 'real' && model && <span className="hidden 2xl:inline text-xs font-normal opacity-70">· {model}</span>}<ChevronDown size={14} className={`text-slate-400 transition-transform ${open ? 'rotate-180' : ''}`} />
      </button>
      {open && (
        <div role="listbox" className="fixed left-3 right-3 top-[4.5rem] sm:absolute sm:left-0 sm:right-auto sm:top-full sm:mt-2 sm:w-80 rounded-xl border border-slate-700 bg-slate-900 shadow-2xl shadow-black/50 p-1.5 z-50">
          <div className="px-2.5 pt-1.5 pb-1 text-[11px] uppercase tracking-wide text-slate-500">{t('header.choose_account')}</div>
          {listed.map(({ id, label, desc, icon: Icon, cls }) => (
            <button key={id} role="option" aria-selected={id === account} onClick={() => { setOpen(false); onChange(id); }}
              className={`w-full flex items-start gap-2.5 px-2.5 py-2 rounded-lg text-left transition ${id === account ? 'bg-slate-800' : 'hover:bg-slate-800/60'}`}>
              <Icon size={16} className={`mt-0.5 shrink-0 ${cls}`} />
              <span className="flex-1 min-w-0">
                <span className={`flex items-center gap-1.5 text-sm font-medium ${cls}`}>{label}<DepotTag id={id === 'sim' ? 'ki' : id} /></span>
                <span className="block text-xs text-slate-500">{id === 'real' && !list?.classic ? t('account.your_depot') : id === 'sim' && model ? t('account.sim_model', { model }) : id === 'live' ? (!live ? t('account.no_bank') : model ? t('account.live_model', { model }) : desc) : desc}</span>
              </span>
              {id === account && <Check size={15} className="mt-0.5 shrink-0 text-sky-400" />}
            </button>
          ))}
          {none && (
            <button onClick={() => { setOpen(false); onChange('sim'); }} className="w-full flex items-center gap-2.5 px-2.5 py-2 rounded-lg text-left text-xs text-slate-400 hover:bg-slate-800/60 hover:text-slate-200">
              <Bot size={16} className="shrink-0" />{t('header.setup_sim')}
            </button>
          )}
        </div>
      )}
    </div>
  );
}

/** Reload the prices now, or pick how often this happens by itself: one control, the interval is in its menu. */
function RefreshControl({ seconds, onSeconds, busy, onRefresh }) {
  const [open, setOpen] = useState(false);
  const ref = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const close = (e) => { if (!ref.current?.contains(e.target)) setOpen(false); };
    const esc = (e) => { if (e.key === 'Escape') setOpen(false); };
    document.addEventListener('mousedown', close);
    document.addEventListener('keydown', esc);
    return () => { document.removeEventListener('mousedown', close); document.removeEventListener('keydown', esc); };
  }, [open]);
  const label = REFRESH_OPTIONS.find(([v]) => v === seconds)?.[1];
  const btn = 'h-9 flex items-center text-slate-400 hover:text-slate-100 hover:bg-slate-800/70 transition';
  return (
    <div ref={ref} className="relative flex items-center shrink-0">
      <button title={t('header.refresh')} onClick={onRefresh} className={`${btn} w-9 justify-center rounded-l-xl`}>
        <RefreshCw size={16} className={busy ? 'animate-spin' : ''} />
      </button>
      <button title={seconds ? t('header.auto_on', { label }) : t('header.auto_off')} aria-haspopup="listbox" aria-expanded={open} onClick={() => setOpen((o) => !o)}
        className={`${btn} gap-1 pl-1 pr-1.5 rounded-r-xl text-xs tabular-nums`}>
        {seconds > 0 && <span className="hidden sm:inline">{label}</span>}<ChevronDown size={13} className={`transition-transform ${open ? 'rotate-180' : ''}`} />
      </button>
      {open && (
        <div role="listbox" className="absolute right-0 top-full mt-2 w-52 rounded-xl border border-slate-700 bg-slate-900 shadow-2xl shadow-black/50 p-1.5 z-50">
          <div className="px-2.5 pt-1.5 pb-1 text-[11px] uppercase tracking-wide text-slate-500">{t('header.auto')}</div>
          {REFRESH_OPTIONS.map(([v, l]) => (
            <button key={v} role="option" aria-selected={v === seconds} onClick={() => { onSeconds(v); setOpen(false); }}
              className={`w-full flex items-center justify-between px-2.5 py-2 rounded-lg text-sm tabular-nums ${v === seconds ? 'bg-slate-800 text-slate-100' : 'text-slate-300 hover:bg-slate-800/60'}`}>
              {v ? l : t(l)}{v === seconds && <Check size={15} className="text-sky-400" />}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

/** Red bar when the PC's data check (backups, sim ledger, golden replay) finds something. On the phone /api/health only carries the real-money connection state from the last sync. */
function useHealth() {
  const [h, setH] = useState(null);
  useEffect(() => {
    let alive = true;
    const load = () => fetch('/api/health').then((r) => (r.ok ? r.json() : null)).then((d) => alive && setH(d)).catch(() => {});
    load();
    const t = setInterval(load, 5 * 60 * 1000);
    return () => { alive = false; clearInterval(t); };
  }, []);
  return h;
}

// how the connection to the broker was tested; the PC of an older version does not say it
const adapterTest = (level) => (level === 'real' ? t('banner.tested_real') : level === 'simulation' ? t('banner.tested_simulation')
  : level === 'fake' ? t('banner.tested_fake') : t('banner.tested_no'));

function HealthBanner({ h }) {
  if (!h) return null;
  const live = h.live?.configured ? h.live : null;
  return (
    <>
      {h.demo && (
        <div className="bg-sky-950/90 border-b border-sky-500/50 text-sky-100 text-sm px-4 py-1.5 text-center font-medium" role="status">
          {t('banner.demo')}
        </div>
      )}
      {live && (
        <div className={`${live.dry_run ? 'bg-amber-950/90 border-amber-500/50 text-amber-100' : 'bg-rose-800 border-rose-400 text-white'} border-b text-sm px-4 py-1.5 text-center font-medium`} role="status">
          {live.dry_run
            ? t('banner.dry_run')
            : t(live.killed ? 'banner.live_killed' : 'banner.live')}
          {live.tested !== undefined && <>{' '}{adapterTest(live.tested)}</>}
        </div>
      )}
      {h.ok === false && (
        <div className="bg-rose-950/90 border-b border-rose-500/50 text-rose-100 text-sm px-4 py-2.5" role="alert">
          <div className="max-w-[1800px] mx-auto flex gap-3 items-start">
            <ShieldAlert size={18} className="shrink-0 mt-0.5 text-rose-300" />
            <div>
              <b>{t('banner.check_failed')}</b>{' '}{t('banner.check_paused')}
              <ul className="list-disc ml-5 mt-1 text-rose-200/90">{h.problems.map((p) => <li key={p}>{p}</li>)}</ul>
              <div className="text-xs text-rose-300/80 mt-1">{t('banner.check_backups')}{' '}<code>{pcCommand('check')}</code></div>
            </div>
          </div>
        </div>
      )}
    </>
  );
}

/** The real depot before anything has been synced or imported. */
function DepotEmpty({ onSync }) {
  const phone = !!window.__depotLocal;
  return (
    <div className="max-w-xl mx-auto mt-6 rounded-2xl border border-slate-800 bg-slate-900/60 p-6 text-center space-y-3">
      <Wallet size={28} className="mx-auto text-slate-500" />
      <h2 className="text-lg font-semibold text-slate-100">{t('depot_empty.title')}</h2>
      <p className="text-sm text-slate-400">{phone
        ? t('depot_empty.phone')
        : t('depot_empty.pc')}</p>
      {onSync && <button onClick={onSync} className="px-4 py-2 rounded-xl text-sm font-medium bg-sky-500 hover:bg-sky-400 text-slate-950"><CloudDownload size={14} className="inline mr-1.5" />{t('depot_empty.go')}</button>}
    </div>
  );
}

/** The real-money tab before a bank is connected: the view is there, the data comes with the connection. */
function LiveEmpty() {
  return (
    <div className="max-w-3xl mx-auto rounded-2xl border border-rose-500/30 bg-rose-500/[0.05] p-6 space-y-4">
      <div className="flex items-center gap-2.5">
        <Wallet size={20} className="text-rose-300" />
        <h2 className="text-lg font-semibold text-slate-100">{t('account.live')}</h2>
        <span className="text-xs px-2 py-0.5 rounded-md border border-slate-700 text-slate-400">{t('live_empty.badge')}</span>
      </div>
      <p className="text-sm text-slate-300">{t('live_empty.intro')}</p>
      <ul className="text-sm text-slate-400 space-y-1.5 list-disc pl-5">
        <li>{t('live_empty.own_run')}</li>
        <li>{t('live_empty.sim_unchanged')}</li>
        <li>{t('live_empty.same_view')}</li>
        <li>{t('live_empty.safety')}</li>
      </ul>
      {window.__depotLocal
        ? <p className="text-xs text-slate-500">{t('live_empty.phone')}</p>
        : <p className="text-xs text-slate-500"><Rich k="live_empty.connect" /></p>}
    </div>
  );
}

export default function App() {
  const [tab, setTab] = useState('dashboard'); // app always opens on the dashboard
  const [boardId, setBoardId] = useState(null); // open dashboard of the depot (null: the first)
  const narrow = useNarrow();
  const onPc = !narrow && !window.__depotLocal; // making AI cards needs the PC and its screen; every device shows them
  const aiOn = useAiOn();
  const [more, setMore] = useState(false);
  const [signalsOpen, setSignalsOpen] = useState(false);
  const [settingsPage, setSettingsPage] = useState('notify');
  const newVersion = !!useData('/api/update').data?.newer; // a dot on the way to the settings, never a window
  const versionDot = (at) => newVersion && <span data-update-dot role="img" aria-label={t('update.dot')} className={`w-2 h-2 rounded-full bg-sky-400 ${at}`} />;
  const [account, setAccountState] = useAccount();
  const isSim = account !== 'real';             // Sim-Depot of the AI agent or the control group without AI
  const book = bookOf(account);
  const health = useHealth();
  const liveReady = !!health?.live?.configured;
  const liveReadyRef = useRef(false);
  liveReadyRef.current = liveReady;
  const [sim, setSim] = useState(null); // Sim-Depot status (positions with stops, forecasts, ledger, rules, KI-Agent)
  const accountRef = useRef(account);
  accountRef.current = account;
  const simRunRef = useRef(null); // earlier run picked in the Sim account (null = the current one)
  const mainRef = useRef(null);
  const tabsRef = useTabsFit();
  useAutoReveal(mainRef);
  const [portfolio, setPortfolio] = useState({ summary: {}, positions: [] });
  const [tradeHistory, setTradeHistory] = useState({ summary: {}, closed_trades: [] });
  const [transactions, setTransactions] = useState([]);
  const [bookedNothing, setBookedNothing] = useState(false); // the server has answered: the real depot has no bookings
  const [analysis, setAnalysis] = useState(null);
  const [analytics, setAnalytics] = useState(null);
  const [history, setHistory] = useState([]);
  const [stats, setStats] = useState(null);
  const fetchStatus = useFetchState().status;
  const [settings, setSettings] = useState({});
  const [depots, setDepots] = useState(() => {   // depot -> its dashboards
    try { return JSON.parse(localStorage.getItem('depot.dashboards')) || {}; } catch { return {}; }
  });
  const [configReady, setConfigReady] = useState(false);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [quotesBusy, setQuotesBusy] = useState(false); // fetched by itself
  const [priced, setPriced] = useState(0); // price updates so far, for the banner
  const pricesCame = () => setPriced((n) => n + 1);
  const [stock, setStock] = useState(null);
  const advisor = useAdvisor();
  const [refreshSec, setRefreshSec] = useRefreshSetting();

  // What is cached shows in the first frame. What is missing is waited for, so that the parts of a depot appear together;
  // a slow one holds them back for a moment only: what is stored is there at once, the rest may need many Yahoo lookups.
  const loadData = useCallback(async () => {
    const acc = accountRef.current;
    if (acc === 'live' && !liveReadyRef.current) {   // no bank connected yet: the tab shows its empty state instead
      setSim(null); setPortfolio({ summary: {}, positions: [] }); setLoading(false);
      return;
    }
    const mine = (set) => (v) => { if (accountRef.current === acc) set(v); };
    if (acc !== 'real') {
      // one call delivers the Sim-Depot in the same shapes as the real endpoints; the structure follows separately
      const bk = bookOf(acc);
      const runQ = simRunRef.current ? `&run=${simRunRef.current}` : '';
      const depot = `/api/sim/account?book=${bk}${runQ}`;
      const structure = `/api/sim/account/analysis?book=${bk}${runQ}`;
      let first;
      await loadTogether([
        [depot, mine((d) => {
          setSim(d.sim ? { ...d.sim, compare: d.compare } : d.sim);
          setPortfolio(d.portfolio || { summary: {}, positions: [] });
          setTradeHistory(d.closed_trades || { summary: {}, closed_trades: [] });
          setTransactions(d.transactions || []);
          setHistory(d.history?.points || []);
          setStats(d.stats || null);
          setAnalytics(null);
          setLoading(false);
        }), mine(() => { setSim({ error: true }); setLoading(false); }), () => (first = load(depot))],
        // one after the other: both book due stops in the simulation
        [structure, mine(setAnalysis), null, () => first.catch(() => {}).then(() => load(structure))],
      ]);
      if (accountRef.current === acc) setLoading(false);
      refreshWidget();
      return;
    }
    await loadTogether([
      ['/api/portfolio', mine((v) => { setPortfolio(v); setLoading(false); refreshWidget(); })],
      ['/api/portfolio/closed-trades', mine(setTradeHistory)],
      ['/api/transactions?all=1', mine((v) => { setTransactions(v); setBookedNothing(!v.length); })],
      ['/api/portfolio/analysis', mine(setAnalysis)], ['/api/portfolio/analytics', mine(setAnalytics)],
      ['/api/portfolio/history', mine((v) => setHistory(v.points || []))], ['/api/portfolio/stats', mine(setStats)],
    ], 500);
    if (accountRef.current === acc) setLoading(false);
    refreshWidget();
  }, []);

  // answers that rested on stored prices are asked for once more by themselves (cache.js)
  useEffect(() => (account !== 'real' ? undefined : follow([
    ['/api/portfolio', setPortfolio], ['/api/portfolio/analysis', setAnalysis], ['/api/portfolio/analytics', setAnalytics],
    ['/api/portfolio/history', (v) => setHistory(v.points || [])], ['/api/portfolio/stats', setStats],
  ])), [account]);

  const loadSync = useCallback(async () => {
    try {
      setSettings(await getJson('/api/settings'));
    } catch { /* offline */ }
  }, []);

  const reloadAll = useCallback((withData = true) => { loadSync(); if (withData) loadData(); }, [loadData, loadSync]);

  useEffect(() => {
    loadData(); loadSync();
    let again;   // nothing is saved before the dashboards are there, so keep asking
    const loadDashboards = () => getJson('/api/dashboards').then((d) => { setDepots(d.depots); setConfigReady(true); })
      .catch(() => { again = setTimeout(loadDashboards, 3000); });
    loadDashboards();
    const t = setInterval(loadSync, 2500);
    return () => { clearInterval(t); clearTimeout(again); };
  }, [loadData, loadSync]);

  // another language or region: what the server put into words is fetched again, computed texts below are made again (key of the content)
  const lang = useLang();
  const shownLang = useRef(lang);
  useEffect(() => {
    if (shownLang.current === lang) return;
    shownLang.current = lang;
    reloadCache();
    reloadAll();
  }, [lang, reloadAll]);

  // reload data when a fetch just finished
  useEffect(() => { if (fetchStatus === 'done') loadData(); }, [fetchStatus, loadData]);

  // The dashboards of the depot. Changes go to the server (phone and PC share them) once typing pauses; only what the
  // user changed is sent. localStorage holds them for the first frame.
  useEffect(() => { localStorage.setItem('depot.dashboards', JSON.stringify(depots)); }, [depots]);
  const classic = useComparisons()?.classic;
  const standardBoard = () => standard(account, account !== 'real' || !!classic);
  const boards = depots[account]?.length ? depots[account] : [standardBoard()];
  const [boardSave, setBoardSave] = useState({ failing: false, refused: null });
  const [saver] = useState(() => boardSaver(setBoardSave));
  const saveTimer = useRef(null);
  const holding = useRef(null); // depot whose dashboards are being edited: stored when that ends
  const [editingBoards, setEditingBoards] = useState(false);
  const [previewing, setPreviewing] = useState(false); // a proposal of the AI has its bar at the bottom
  const saveBoards = useCallback(() => {
    clearTimeout(saveTimer.current);
    return saver.flush();
  }, [saver]);
  useEffect(() => { // closing the page stores what is still waiting, also from the middle of editing
    const all = () => { clearTimeout(saveTimer.current); return saver.flush(true); };
    window.addEventListener('pagehide', all);
    const forget = beforeLock(all);
    return () => { window.removeEventListener('pagehide', all); forget(); };
  }, [saver]);
  const holdBoards = (on) => {
    if (on) saveBoards(); // what waited from before goes first
    holding.current = on ? accountRef.current : null;
    saver.hold(holding.current);
    if (!on) saveBoards();
    setEditingBoards(on);
  };
  const setBoards = (update) => { // bound to the depot it was made for, also when an answer arrives later
    const depot = account, start = standardBoard(), ready = configReady;
    setDepots((all) => {
      const next = update(all[depot]?.length ? all[depot] : [start]);
      if (ready) {   // otherwise the server's own version is still on its way
        saver.change(depot, next);
        clearTimeout(saveTimer.current);
        if (holding.current !== depot) saveTimer.current = setTimeout(saveBoards, 600);
      }
      return { ...all, [depot]: next };
    });
  };
  const allBoards = Object.values(depots).flat();
  const kiCardsKey = JSON.stringify(allBoards.flatMap((b) => b.cards.filter((c) => c.type === 'ki').map((c) => c.ki)));
  useEffect(() => { if (!loading) keepKiCards(allBoards); }, [kiCardsKey, loading]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => { if (accountRef.current === 'live') loadData(); }, [liveReady, loadData]);

  // Each depot opens where it was left. The page can only be scrolled there once it is tall enough again.
  const places = useRef(null);
  places.current ||= makePlaces();
  const goal = useRef(null); // scroll position still to be restored
  useLayoutEffect(() => {
    const y = goal.current;
    if (y == null) return undefined;
    const waiting = loading && tab !== 'settings';
    window.scrollTo(0, waiting ? 0 : y);
    if (waiting) return undefined;
    let timer;
    const grown = new ResizeObserver(() => follow());
    const stop = () => { grown.disconnect(); clearTimeout(timer); goal.current = null; };
    const follow = () => {
      if (goal.current !== y) { grown.disconnect(); return; }
      window.scrollTo(0, y);
      if (Math.abs(window.scrollY - y) < 2) stop();
    };
    grown.observe(mainRef.current);
    timer = setTimeout(stop, 4000);
    follow();
    return () => { grown.disconnect(); clearTimeout(timer); };
  }, [account, loading]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { // whoever scrolls on their own stays where they are
    const own = () => { goal.current = null; };
    const types = ['wheel', 'touchmove'];
    types.forEach((x) => window.addEventListener(x, own, { passive: true }));
    return () => types.forEach((x) => window.removeEventListener(x, own));
  }, []);

  const empty = () => {
    setLoading(true);
    setPortfolio({ summary: {}, positions: [] }); setTradeHistory({ summary: {}, closed_trades: [] }); setTransactions([]);
    setHistory([]); setStats(null); setAnalysis(null); setAnalytics(null);
  };

  // Another currency (chosen here or on another device, or a rate that is there now): nothing of before stays.
  const chosen = useData('/api/currency').data?.currency;
  const depotIn = !isSim && portfolio.summary?.total_value != null ? portfolio.summary.currency || 'EUR' : undefined;
  const shownIn = useRef({});
  useEffect(() => {
    const was = shownIn.current;
    const other = (was.chosen && chosen && was.chosen !== chosen) || (was.depot && depotIn && was.depot !== depotIn);
    shownIn.current = { chosen: chosen || was.chosen, depot: other ? undefined : depotIn || was.depot };
    if (!other) return;
    startOver();
    empty();
    loadData();
  }, [chosen, depotIn]); // eslint-disable-line react-hooks/exhaustive-deps

  // switching the account: clear the shown depot and load the other one
  const setAccount = (a) => {
    if (a === account) return;
    const next = places.current.swap(account, { tab, y: goal.current ?? (stock ? 0 : window.scrollY), board: boardId }, a);
    goal.current = next.y;
    holdStill();
    setTab(next.tab);
    setBoardId(next.board ?? null);
    setSim(null);
    accountRef.current = a;
    simRunRef.current = null;
    setAccountState(a);
    setStock(null);
    empty();
    loadData();
  };

  // phone: the automatic sync brought new data
  useEffect(() => {
    const onSync = (e) => { if (e.detail?.imported) { invalidate(); reloadAll(); } else if (e.detail?.kiValues) invalidate(/^\/api\/ki\/data/); };
    window.addEventListener('depot:sync', onSync);
    return () => window.removeEventListener('depot:sync', onSync);
  }, [reloadAll]);

  // "Zeig mir" of the questions: switch to the depot, run and tab; the view itself and the frame follow (kiPoint)
  const kiTarget = useKiTarget();
  useEffect(() => {
    if (!kiTarget) return;
    const run = kiTarget.run || null;
    if (kiTarget.account !== accountRef.current) setAccount(kiTarget.account);
    if (kiTarget.account !== 'real' && simRunRef.current !== run) { simRunRef.current = run; loadData(); }
    setStock(null);
    goal.current = null; // the frame scrolls to its place itself
    setTab(kiTarget.tab);
    const [, type] = /^widget:(\w+)/.exec(kiTarget.key) || [];
    if (type) { // the card may sit on another dashboard than the open one
      const list = depots[kiTarget.account] || [];
      const has = (b) => b?.cards.some((c) => c.type === type);
      setBoardId((id) => (has(list.find((b) => b.id === id) || list[0]) ? id : list.find(has)?.id ?? null));
    }
  }, [kiTarget?.n]); // eslint-disable-line react-hooks/exhaustive-deps

  const refreshPrices = async () => {
    setRefreshing(true);
    try {
      if (!isSim) await fetch('/api/portfolio/refresh-prices', { method: 'POST' });
      await loadData();
      pricesCame();
    } finally { setRefreshing(false); }
  };

  // live mode: fresh quotes, then every number that depends on them (summary, analytics, chart, stats). Also once on opening
  // the app and on coming back to it, beside the stored figures that are shown meanwhile.
  useLiveRefresh(refreshSec, async (first) => {
    if (accountRef.current !== 'real') { if (!first) { await loadData(); pricesCame(); } return; }
    setQuotesBusy(true);
    const pf = await fetch('/api/portfolio/refresh-prices', { method: 'POST' }).then((r) => (r.ok ? r.json() : Promise.reject()))
      .finally(() => setQuotesBusy(false));
    if (accountRef.current !== 'real') return;
    setPortfolio(pf);
    put('/api/portfolio', pf);
    const [ay, hi, st] = await Promise.allSettled([load('/api/portfolio/analytics'), load('/api/portfolio/history'), load('/api/portfolio/stats')]);
    if (ay.status === 'fulfilled') setAnalytics(ay.value);
    if (hi.status === 'fulfilled') setHistory(hi.value.points || []);
    if (st.status === 'fulfilled') setStats(st.value);
    pricesCame();
    refreshWidget();
  }, { opening: true });

  // update browser tab title and dynamic favicon with live day change (refreshed in the chosen interval)
  useEffect(() => {
    const s = portfolio?.summary;
    const name = { real: APP, sim: `${APP} ${t('title.sim')}`, regel: `${APP} ${t('title.rule')}`, live: `${APP} ${t('title.live')}` }[account];
    if (!s || s.day_change_amount == null) {
      document.title = name;
      updateFavicon(null);
      return;
    }
    const dayAmount = signedMoney(s.day_change_amount, s.currency).replace(/\u00a0/g, ' ');
    const dayPct = s.day_change_percent != null ? ` (${pct(s.day_change_percent).replace(/\u00a0/g, ' ')})` : '';
    document.title = `${dayAmount}${dayPct} • ${name}`;
    updateFavicon(s.day_change_amount);
  }, [portfolio?.summary?.day_change_amount, portfolio?.summary?.day_change_percent, portfolio?.summary?.currency, account]);

  // fetch what the other tabs show while nobody is waiting for it; again after a change of account or holdings
  const holdings = (portfolio.positions || []).map((p) => p.isin || p.symbol).join(',');
  useEffect(() => {
    if (loading) return undefined;
    const cards = boards.flatMap((b) => b.cards.filter((c) => WIDGETS[c.type]).map((c) => prepared(c, WIDGETS)));
    const t = setTimeout(() => prefetchTabs({ account, live: liveReady, onPc, cards, history, positions: portfolio.positions || [], currency: portfolio.summary?.currency }), 400);
    return () => clearTimeout(t);
  }, [loading, account, liveReady, onPc, holdings, history.length, transactions.length]); // eslint-disable-line react-hooks/exhaustive-deps

  const showSignals = () => { setMore(false); setSignalsOpen(true); };
  const closeSignals = useCallback(() => setSignalsOpen(false), []);

  const simRun = isSim && sim?.run;
  const ctx = {
    summary: portfolio.summary || {}, currency: portfolio.summary?.currency, // nothing for euro
    positions: portfolio.positions || [], history, stats, tradeHistory, transactions,
    analysis, analytics, openStock: setStock, reloadData: loadData, advisor,
    // real depot: return without the effect of deposits (as in the chart); dividing by all purchases would count reinvested money again
    totalReturnPct: isSim ? portfolio.summary?.all_time_profit_percent : history[history.length - 1]?.twr,
    account: isSim ? 'sim' : 'real', book, // both Sim-Depots share the sim views
    // parts of the real depot that have not answered yet, so that cards do not claim there is no data
    pending: isSim ? null : { history: peek('/api/portfolio/history') === undefined, stats: peek('/api/portfolio/stats') === undefined },
    sim: simRun ? sim : null, openAgent: () => setTab('agent'),
    simPanel: simRun ? <SimOverview sim={sim} onOpenAgent={() => setTab('agent')} onSelectRun={(id) => { simRunRef.current = id; loadData(); }} /> : null,
    simTabs: simRun ? { simtrades: <SimClosedTrades sim={sim} />, ...(book === 'ki' ? { forecast: <SimForecasts sim={sim} /> } : {}) } : null,
  };
  const tabs = TABS.filter((t) => (isSim ? !t.real : !t.sim))
    .map((x) => (x.id === 'agent' && book === 'regel' ? { ...x, label: t('tab.rules'), icon: Calculator } : x));
  const barIds = PHONE_TABS[isSim ? 'sim' : 'real'];
  const barTabs = barIds.map((id) => tabs.find((t) => t.id === id)).filter(Boolean);
  const moreTabs = tabs.filter((t) => !barIds.includes(t.id));
  const go = (id) => { goal.current = null; setStock(null); setMore(false); setTab(id); window.scrollTo(0, 0); };
  const s = ctx.summary;
  const syncing = fetchStatus === 'busy';
  const lockOn = useSyncExternalStore(subscribeLock, lockState).on;

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 pb-24 md:pb-10">
      <div className="pointer-events-none fixed inset-x-0 top-0 h-72 bg-gradient-to-b from-sky-500/10 to-transparent" />
      <HealthBanner h={health} />
      <header className={`sticky top-0 z-40 backdrop-blur-xl bg-slate-950/80 border-b pt-[env(safe-area-inset-top)] ${{ real: 'border-slate-800/80', sim: 'border-amber-500/40', regel: 'border-teal-500/40', live: 'border-rose-500/60' }[account]}`}>
        <div className="max-w-[1800px] mx-auto px-4 sm:px-6 h-16 flex items-center gap-2 sm:gap-3">
          <div className="flex items-center gap-2 font-semibold tracking-tight">
            <img src="/icon.svg" alt="" className="w-8 h-8 rounded-[10px]" />
            <span className="hidden 2xl:inline">{APP}</span>
          </div>
          <AccountMenu account={account} onChange={setAccount} model={account === 'sim' || account === 'live' ? simModelName(sim) : account === 'regel' ? t('account.no_ai') : null} live={health?.live?.configured} named={tab === 'dashboard' && !stock} />
          <nav ref={tabsRef} className="group/tabs hidden md:flex gap-0.5 ml-2 min-w-0">
            {tabs.filter((x) => !x.gear).map(({ id, label, icon: Icon }) => (
              <button key={id} title={label} onClick={() => { goal.current = null; setStock(null); setTab(id); }} className={`flex items-center gap-1.5 2xl:gap-2 px-2.5 2xl:px-3 py-2 rounded-xl text-sm whitespace-nowrap transition ${tab === id && !stock ? 'bg-slate-800 text-white' : 'text-slate-400 hover:text-slate-200 hover:bg-slate-900'}`}>
                <Icon size={16} /><span className={`hidden xl:inline ${tab === id && !stock ? '' : 'group-data-compact/tabs:hidden'}`}>{label}</span>{id === 'sync' && syncing && <Loader2 size={12} className="animate-spin text-sky-400" />}
              </button>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-1.5 sm:gap-3 shrink-0">
            <div className={`text-right leading-tight whitespace-nowrap sm:min-w-[9.5rem] ${tab === 'dashboard' && !stock ? 'hidden md:block' : ''}`}>
              <div className="text-sm font-semibold tabular-nums">{money(s.total_value, s.currency)}</div>
              <div className={`text-xs tabular-nums ${tone(s.day_change_amount)}`}>{signedMoney(s.day_change_amount, s.currency)} · {pct(s.day_change_percent)}</div>
            </div>
            {!isSim && advisor.data?.bell && <AlertBell adv={advisor} onClick={showSignals} />}
            <RefreshControl seconds={refreshSec} onSeconds={setRefreshSec} busy={refreshing} onRefresh={refreshPrices} />
            {lockOn && <button type="button" onClick={() => lock(true)} title={t('lock.now')} aria-label={t('lock.now')} className="p-2 rounded-xl text-slate-400 hover:text-slate-200 hover:bg-slate-900"><Lock size={18} /></button>}
            <button type="button" data-settings onClick={() => go('settings')} title={t('common.settings')} aria-label={t('common.settings')} aria-current={tab === 'settings' && !stock ? 'page' : undefined}
              className={`hidden md:block relative p-2 rounded-xl ${tab === 'settings' && !stock ? 'bg-slate-800 text-white' : 'text-slate-400 hover:text-slate-200 hover:bg-slate-900'}`}><Settings size={18} />{versionDot('absolute top-1.5 right-1.5')}</button>
          </div>
        </div>
      </header>

      <main ref={mainRef} className={`relative max-w-[1800px] mx-auto px-3 sm:px-6 py-4 sm:py-6${onPc && aiOn ? ' !pb-20' : ''}`}>
        {!isSim && !loading && !stock && DEPOT_TABS.includes(tab) && <Freshness positions={portfolio.positions} seconds={refreshSec} busy={quotesBusy || refreshing} />}
        {!loading && !stock && (DEPOT_TABS.includes(tab) || tab === 'agent') && (isSim ? <EuroNote className="block mb-2" /> : <MissingRate />)}
        {/* keyed: nothing of one depot is carried over into another */}
        <Fragment key={`${lang} ${account}`}>
        <ErrorBoundary resetKey={`${tab} ${stock?.symbol || ''} ${settingsPage}`}>
        {/* a Sim-Depot only with its running simulation on screen, not with an earlier run */}
        {!loading && !stock && (account === 'real' || (sim?.book === bookOf(account) && sim.run?.active)) &&
          <DayBanner key={`${account}:${sim?.run?.run_id || ''}`} depot={account} run={account === 'real' ? null : sim.run.run_id}
            prices={priced} news={settings.surprise_news || ''} />}
        {tab === 'settings' && !stock ? (
          <SettingsView page={settingsPage} onPage={setSettingsPage} phone={settings.local_mode} />
        ) : loading ? (
          <Placeholder h="80vh"><Loader2 className="animate-spin text-slate-500" size={28} /></Placeholder>
        ) : stock ? (
          <StockDetailView stock={stock} onClose={() => setStock(null)} refreshSec={refreshSec} />
        ) : account === 'live' && !liveReady ? (
          <LiveEmpty />
        ) : !isSim && bookedNothing && !portfolio.positions?.length && DEPOT_TABS.includes(tab) && !(tab === 'dashboard' && boards.some((b) => b.cards.some((c) => c.type === 'ki'))) ? (
          <DepotEmpty onSync={() => setTab('sync')} />
        ) : (
          <>
            {isSim && sim?.error && (DEPOT_TABS.includes(tab) || tab === 'agent') ? (
              <div className="text-sm text-slate-400 py-16 text-center">{window.__depotLocal ? t('load.sim_phone') : (account === 'live' ? t('load.live_failed') : t('load.sim_failed'))}</div>
            ) : isSim && !simRun && (DEPOT_TABS.includes(tab) || tab === 'agent') ? (
              <SimStart sim={sim} reload={loadData} />
            ) : <>
              {tab === 'dashboard' && <Dashboard ctx={ctx} depot={account} onPreview={setPreviewing} boards={boards} boardId={boardId} onBoard={setBoardId} onChange={setBoards} standard={standardBoard} refreshSec={refreshSec} onPc={onPc} onEditing={holdBoards} onAiSettings={() => { setSettingsPage('ai'); go('settings'); }} />}
              {tab === 'dashboard' && <DailyQuote />}
              {tab === 'positions' && <div className="space-y-4" data-ki="view:positions"><PositionsView ctx={ctx} />{simRun && <SimPositionCards sim={sim} />}</div>}
              {tab === 'trades' && <div data-ki="view:trades"><TradesView key={account} ctx={ctx} /></div>}
              {tab === 'structure' && (
                <div data-ki="view:structure"><StructureAndDividends portfolio={portfolio} tradeHistory={tradeHistory} totalReturnPct={ctx.totalReturnPct} portfolioAnalysis={analysis} showDividends={!isSim}
                  onRefresh={loadData} loading={refreshing} openStockAnalysis={(sym) => setStock({ symbol: sym, name: sym })} /></div>
              )}
              {tab === 'agent' && simRun && <AgentView sim={sim} reload={loadData} />}
            </>}
            {tab === 'watchlist' && <div data-ki="view:watchlist"><WatchlistView openStock={setStock} refreshSec={refreshSec} /></div>}
            {tab === 'research' && <ResearchView ctx={ctx} />}
            {tab === 'sync' && !isSim && <SyncView settings={settings} setSettings={setSettings} reloadAll={reloadAll} />}
          </>
        )}
        </ErrorBoundary>
        </Fragment>
      </main>

      <nav className="md:hidden fixed bottom-0 inset-x-0 z-40 bg-slate-950/95 backdrop-blur-xl border-t border-slate-800 flex pb-[env(safe-area-inset-bottom)]">
        {barTabs.map(({ id, label, icon: Icon }) => (
          <button key={id} onClick={() => go(id)} className={`flex-auto flex flex-col items-center gap-1 py-2.5 text-[11px] ${tab === id && !stock && !more ? 'text-sky-400' : 'text-slate-400'}`}>
            <Icon size={20} />{label}
          </button>
        ))}
        <button onClick={() => setMore(!more)} aria-expanded={more} className={`flex-auto relative flex flex-col items-center gap-1 py-2.5 text-[11px] ${more || moreTabs.some((t) => t.id === tab) ? 'text-sky-400' : 'text-slate-400'}`}>
          {syncing ? <Loader2 size={20} className="animate-spin" /> : more ? <X size={20} /> : <Menu size={20} />}{t('header.more')}{versionDot('absolute top-2 right-[calc(50%-1rem)]')}
        </button>
      </nav>
      {more && (
        <div className="md:hidden fixed inset-0 z-[35] bg-black/60 flex items-end" onClick={() => setMore(false)}>
          <div className="w-full rounded-t-2xl border-t border-slate-700 bg-slate-900 p-3 pb-[calc(5rem+env(safe-area-inset-bottom))] space-y-1" onClick={(e) => e.stopPropagation()}>
            {moreTabs.map(({ id, label, icon: Icon }) => (
              <button key={id} data-nav onClick={() => go(id)} className={`w-full flex items-center gap-3 px-3 py-3.5 rounded-xl text-sm text-left ${tab === id ? 'bg-slate-800 text-white' : 'text-slate-200'}`}>
                <Icon size={19} className="text-slate-400" />{label}{id === 'settings' && versionDot('ml-auto')}{id === 'sync' && syncing && <span className="ml-auto text-xs text-sky-300">{t('header.running')}</span>}
              </button>
            ))}
          </div>
        </div>
      )}

      {advisor.data?.bell && <>
        {signalsOpen && <AlertsDrawer adv={advisor} onClose={closeSignals} openStock={(x) => { closeSignals(); setStock(x); }}
          onSettings={() => { closeSignals(); setSettingsPage('notify'); go('settings'); }} />}
        <AlertToasts adv={advisor} onOpen={showSignals} />
      </>}
      {/* stays mounted through a narrow window and a change of language: the talk and whether it is open stay */}
      {!window.__depotLocal && <KiChat account={account} tab={tab} aside={editingBoards || previewing} off={!onPc || !aiOn} />}
      <SaveNotice boards={boardSave} />
      <DialogHost />
      {!window.__depotLocal && <RecoveryCode />}
    </div>
  );
}
