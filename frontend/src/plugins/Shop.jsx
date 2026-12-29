import { useEffect, useRef, useState } from 'react';
import { ArrowDownToLine, ArrowLeft, BadgeCheck, Check, FileText, Globe, Layers, Loader2, PackageOpen, ReceiptText, RefreshCw, Search, ShieldAlert, Trash2, WifiOff, X } from 'lucide-react';
import { useData, load } from '../cache';
import { getLang, t } from '../i18n';
import { confirmDialog } from '../dialog';
import { installPlugin, removePlugin } from './run';

/* The plugin shop: opens from the tab "Sync", on the PC as a page of cards, on the phone as a list. */
const words = (map) => map?.[getLang()] || map?.en || '';
const PARTS = { positions: Layers, transactions: ReceiptText, documents: FileText };

/** The logo on a calm light surface (dark logos stay readable, whatever the theme), else the monogram. */
export function PluginIcon({ plugin, size = 48 }) {
  const [broken, setBroken] = useState(null);
  const box = { width: size, height: size, borderRadius: size * 0.28 };
  const logo = typeof plugin.icon === 'string' && plugin.icon.startsWith('data:image/png;base64,') && plugin.icon !== broken;
  if (logo) {
    return (
      <span aria-hidden className="grid place-items-center shrink-0 overflow-hidden border border-[#cbd5e1] bg-[#f8fafc]" style={{ ...box, padding: size * 0.12 }}>
        <img src={plugin.icon} alt="" onError={() => setBroken(plugin.icon)} className="h-full w-full min-h-0 object-contain" />
      </span>
    );
  }
  const color = /^#[0-9a-f]{6}$/i.test(plugin.color) ? plugin.color : '#0ea5e9';
  return (
    <span aria-hidden className="grid place-items-center shrink-0 font-semibold tracking-wide text-white ring-1 ring-inset ring-white/20"
      style={{ ...box, fontSize: size * (plugin.monogram.length > 2 ? 0.27 : 0.36), textShadow: '0 1px 2px rgb(2 6 23 / .45)',
        background: `radial-gradient(120% 90% at 25% 0%, rgb(255 255 255 / .28), transparent 60%), linear-gradient(145deg, ${color}, color-mix(in oklab, ${color} 55%, #020617))`,
        boxShadow: `0 8px 24px -10px ${color}` }}>
      {plugin.monogram}
    </span>
  );
}

export function Status({ plugin }) {
  return plugin.status === 'verified'
    ? <span className="inline-flex items-center gap-1 text-xs font-medium text-emerald-300"><BadgeCheck size={14} />{t('plug.verified')}</span>
    : <span className="inline-flex items-center gap-1 text-xs font-medium text-amber-300"><ShieldAlert size={14} />{t('plug.unverified')}</span>;
}

function InstallButton({ plugin, state, onInstall, wide }) {
  const look = state === 'installed' ? 'border border-slate-700 text-slate-300' : 'bg-sky-500 text-slate-950 hover:bg-sky-400';
  return (
    <button type="button" disabled={state === 'installed' || state === 'busy'} data-install={plugin.id}
      onClick={(e) => { e.stopPropagation(); onInstall(plugin); }}
      className={`relative z-10 inline-flex items-center justify-center gap-1.5 rounded-full px-4 h-9 text-sm font-semibold transition-colors ${look} ${wide ? 'w-full h-11' : ''}`}>
      {state === 'busy' ? <Loader2 size={15} className="animate-spin" /> : state === 'installed' ? <Check size={15} /> : state === 'update' ? <RefreshCw size={14} /> : <ArrowDownToLine size={15} />}
      {t({ busy: 'plug.installing', installed: 'plug.installed', update: 'plug.update' }[state] || 'plug.install')}
    </button>
  );
}

const Downloads = ({ n }) => (n == null ? null
  : <span className="inline-flex items-center gap-1 text-xs text-slate-400 tabular-nums"><ArrowDownToLine size={12} />{t('plug.downloads', { n })}</span>);

function PluginCard({ plugin, state, onOpen, onInstall, delay }) {
  return (
    <article className="fade-up group relative flex flex-col rounded-3xl border border-slate-800 bg-slate-900/70 p-4 sm:p-5 transition-colors hover:border-slate-600 focus-within:border-slate-600" style={{ animationDelay: `${delay}ms` }}>
      <div className="flex items-center gap-4">
        <PluginIcon plugin={plugin} size={56} />
        <div className="min-w-0 flex-1">
          <h3 className="truncate text-base font-semibold text-slate-50">
            <button type="button" onClick={() => onOpen(plugin.id)} className="outline-none after:absolute after:inset-0 after:rounded-3xl focus-visible:after:ring-2 focus-visible:after:ring-sky-400">{plugin.name}</button>
          </h3>
          <Status plugin={plugin} />
        </div>
      </div>
      <p className="mt-4 flex-1 text-sm leading-relaxed text-slate-300 line-clamp-3">{words(plugin.description)}</p>
      <div className="mt-5 flex items-center justify-between gap-3">
        <Downloads n={plugin.downloads} />
        <span className="ml-auto"><InstallButton plugin={plugin} state={state} onInstall={onInstall} /></span>
      </div>
    </article>
  );
}

/** Everything one should know before installing. On the phone it comes up from the bottom. */
function Detail({ plugin, state, error, onInstall, onRemove, onClose }) {
  const box = useRef(null);
  useEffect(() => { box.current.showModal(); }, []);
  return (
    <dialog ref={box} onClose={onClose} onClick={(e) => { if (e.target === box.current) box.current.close(); }} aria-label={plugin.name}
      className="ki-rise m-auto mb-0 sm:mb-auto w-full sm:w-[30rem] max-w-full max-h-[90dvh] overflow-y-auto rounded-t-3xl sm:rounded-3xl border border-slate-700 bg-slate-900 text-slate-100 shadow-2xl shadow-black/60 backdrop:bg-slate-950/80">
      <div className="p-6 pb-[max(1.5rem,env(safe-area-inset-bottom))]">
        <div className="flex items-start gap-4">
          <PluginIcon plugin={plugin} size={72} />
          <div className="min-w-0 flex-1 pt-1">
            <h2 className="text-xl font-semibold text-slate-50">{plugin.name}</h2>
            <p className="mt-0.5 text-sm text-slate-400">{t('plug.by', { name: plugin.author })}</p>
            <div className="mt-1.5"><Status plugin={plugin} /></div>
          </div>
          <button type="button" onClick={() => box.current.close()} aria-label={t('common.close')} className="-mr-2 -mt-2 p-2 rounded-full text-slate-400 hover:bg-slate-800"><X size={18} /></button>
        </div>
        <p className="mt-5 text-sm leading-relaxed text-slate-200">{words(plugin.description)}</p>

        <h3 className="mt-6 text-sm font-semibold text-slate-100">{t('plug.reads')}</h3>
        <ul className="mt-2 space-y-2 text-sm text-slate-300">
          {(plugin.provides || []).filter((p) => PARTS[p]).map((p) => {
            const Icon = PARTS[p];
            return <li key={p} className="flex items-center gap-2.5"><Icon size={16} className="text-sky-400" />{t(`plug.part_${p}`)}</li>;
          })}
        </ul>
        <h3 className="mt-5 text-sm font-semibold text-slate-100">{t('plug.connects')}</h3>
        <ul className="mt-2 space-y-2 text-sm text-slate-300">
          {plugin.hosts.map((h) => <li key={h} className="flex items-center gap-2.5"><Globe size={16} className="text-sky-400" />{h}</li>)}
        </ul>
        {plugin.resources?.length > 0 && (
          <>
            <h3 className="mt-5 text-sm font-semibold text-slate-100">{t('plug.resources')}</h3>
            <ul data-resources className="mt-2 space-y-2 text-sm text-slate-300">
              {plugin.resources.map((h) => <li key={h} className="flex items-center gap-2.5"><Globe size={16} className="text-slate-500" />{h}</li>)}
            </ul>
          </>
        )}
        <p className="mt-5 rounded-2xl bg-slate-950/60 p-3.5 text-xs leading-relaxed text-slate-400">{t(plugin.status === 'verified' ? 'plug.verified_note' : 'plug.unverified_note')}</p>
        {error && <p role="alert" className="mt-4 text-sm text-rose-300">{error}</p>}
        <div className="mt-5"><InstallButton plugin={plugin} state={state} onInstall={onInstall} wide /></div>
        <div className="mt-4 flex items-center justify-between text-xs text-slate-500">
          <span>{t('plug.version', { x: plugin.version })}</span>
          {state === 'installed' || state === 'update'
            ? <button type="button" data-remove onClick={() => onRemove(plugin)} className="inline-flex items-center gap-1.5 py-1 text-slate-400 hover:text-rose-300"><Trash2 size={13} />{t('common.remove')}</button>
            : <Downloads n={plugin.downloads} />}
        </div>
      </div>
    </dialog>
  );
}

const Notice = ({ icon: Icon, title, text, children }) => (
  <div className="mt-16 flex flex-col items-center px-6 text-center">
    <span className="grid h-16 w-16 place-items-center rounded-3xl bg-slate-900 text-slate-400"><Icon size={28} /></span>
    <h3 className="mt-5 text-base font-semibold text-slate-100">{title}</h3>
    <p className="mt-1.5 max-w-sm text-sm leading-relaxed text-slate-400">{text}</p>
    {children}
  </div>
);

export function Shop({ onClose }) {
  const { data: shop, error } = useData('/api/plugins/shop');
  const mine = useData('/api/plugins').data?.installed || [];
  const [query, setQuery] = useState('');
  const [sort, setSort] = useState('downloads');
  const [open, setOpen] = useState(null);
  const [busy, setBusy] = useState(null);
  const [problem, setProblem] = useState(null);    // { id, text }
  useEffect(() => { window.scrollTo(0, 0); }, []);

  const stateOf = (p) => {
    if (busy === p.id) return 'busy';
    const have = mine.find((m) => m.id === p.id);
    return !have ? 'new' : have.version === p.version ? 'installed' : 'update';
  };
  const install = async (p) => {
    setBusy(p.id); setProblem(null);
    try { await installPlugin(p.id); } catch (e) { setProblem({ id: p.id, text: e.message }); setOpen(p.id); } finally { setBusy(null); }
  };
  const remove = async (p) => {
    if (!(await confirmDialog(t('plug.remove_ask', { name: p.name }), { confirmLabel: t('common.remove'), danger: true }))) return;
    try { await removePlugin(p.id); } catch (e) { setProblem({ id: p.id, text: e.message }); }
  };

  const all = shop?.plugins || [];
  const wanted = query.trim().toLowerCase();
  const byName = (a, b) => a.name.localeCompare(b.name, getLang());
  const shown = all.filter((p) => !wanted || `${p.name} ${p.author} ${words(p.description)}`.toLowerCase().includes(wanted))
    .sort((a, b) => (sort === 'name' ? 0 : (b.downloads ?? -1) - (a.downloads ?? -1)) || byName(a, b));
  const detail = all.find((p) => p.id === open);

  return (
    <div data-shop className="mx-auto max-w-5xl">
      <button type="button" onClick={onClose} className="inline-flex items-center gap-1.5 py-2 pr-3 text-sm text-slate-400 hover:text-slate-100"><ArrowLeft size={16} />{t('plug.back')}</button>
      <header className="mt-2 sm:mt-4 flex flex-col gap-5 lg:flex-row lg:items-end lg:justify-between">
        <div>
          <h2 className="text-3xl sm:text-4xl font-semibold tracking-tight text-slate-50">{t('plug.title')}</h2>
          <p className="mt-2 max-w-md text-sm sm:text-base leading-relaxed text-slate-400">{t('plug.intro')}</p>
        </div>
        {all.length > 0 && (
          <div className="flex flex-col sm:flex-row gap-3">
            <label className="relative block">
              <Search size={16} className="pointer-events-none absolute left-4 top-1/2 -translate-y-1/2 text-slate-500" />
              <input type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder={t('plug.search')} aria-label={t('plug.search')}
                className="h-11 w-full sm:w-64 rounded-full border border-slate-700 bg-slate-900 pl-11 pr-4 text-sm text-slate-100 placeholder-slate-500 outline-none focus:border-sky-500" />
            </label>
            <div role="group" aria-label={t('plug.sort')} className="grid grid-cols-2 h-11 rounded-full bg-slate-900 p-1 text-sm ring-1 ring-inset ring-slate-800">
              {[['downloads', t('plug.sort_downloads')], ['name', t('plug.sort_name')]].map(([k, label]) => (
                <button key={k} type="button" aria-pressed={sort === k} onClick={() => setSort(k)}
                  className={`rounded-full px-4 transition-colors ${sort === k ? 'bg-slate-700 text-slate-50 font-medium' : 'text-slate-400 hover:text-slate-200'}`}>{label}</button>
              ))}
            </div>
          </div>
        )}
      </header>

      {!shop && !error && <div className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">{[0, 1, 2].map((i) => <div key={i} className="h-52 animate-pulse rounded-3xl bg-slate-900/70" />)}</div>}
      {!shop && error && (
        <Notice icon={WifiOff} title={t('plug.offline')} text={t('plug.unreachable')}>
          <button type="button" onClick={() => load('/api/plugins/shop').catch(() => {})} className="mt-5 h-10 rounded-full border border-slate-700 px-5 text-sm text-slate-200 hover:bg-slate-800">{t('plug.retry')}</button>
        </Notice>
      )}
      {shop && !all.length && <Notice icon={PackageOpen} title={t('plug.none')} text={t(shop.configured ? 'plug.none_note' : 'plug.closed_note')} />}
      {all.length > 0 && !shown.length && <Notice icon={Search} title={t('plug.no_hit')} text={t('plug.no_hit_note', { x: query.trim() })} />}
      <div className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {shown.map((p, i) => <PluginCard key={p.id} plugin={p} state={stateOf(p)} onOpen={(id) => { setProblem(null); setOpen(id); }} onInstall={install} delay={Math.min(i, 8) * 40} />)}
      </div>
      {detail && <Detail key={detail.id} plugin={detail} state={stateOf(detail)} error={problem?.id === detail.id ? problem.text : null}
        onInstall={install} onRemove={remove} onClose={() => setOpen(null)} />}
    </div>
  );
}
