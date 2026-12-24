import { useState } from 'react';
import {
  SlidersHorizontal, Check, Plus, X, ChevronLeft, ChevronRight, Settings2, Trash2, Copy, RotateCcw, GripVertical, Pencil,
} from 'lucide-react';
import { WIDGETS, DEFAULT_CONFIG, CLASSIC_CONFIG, newWidget } from './widgets';
import { useComparisons } from './comparisonList';
import { Reveal } from './anim';
import { useNarrow } from './Fold';
import { fillRows, useMedia } from './grid';
import { confirmDialog } from './dialog';
import { PhoneHome } from './Phone';
import { t, preset } from './i18n';

const SPAN_CLASS = {
  1: '',
  2: 'md:col-span-2',
  3: 'md:col-span-2 xl:col-span-3',
  4: 'md:col-span-2 xl:col-span-4',
};
const SPAN_LABELS = { 1: 'size.narrow', 2: 'size.medium', 3: 'size.wide', 4: 'size.full' };

function OptionsEditor({ def, opts, onChange }) {
  if (!def.options.length) return <p className="text-xs text-slate-500">{t('dash.no_options')}</p>;
  return (
    <div className="grid sm:grid-cols-2 gap-3">
      {def.options.map((o) => (
        <label key={o.key} className="text-xs text-slate-400 flex flex-col gap-1">
          {o.label}
          {o.type === 'select' && (
            <select value={opts[o.key]} onChange={(e) => onChange({ ...opts, [o.key]: e.target.value })}
              className="bg-slate-800 border border-slate-700 rounded-lg px-2 py-1.5 text-sm text-slate-100">
              {o.options.map((x) => <option key={x.v} value={x.v}>{x.l}</option>)}
            </select>
          )}
          {o.type === 'number' && (
            <input type="number" value={opts[o.key]} onChange={(e) => onChange({ ...opts, [o.key]: e.target.value })}
              className="bg-slate-800 border border-slate-700 rounded-lg px-2 py-1.5 text-sm text-slate-100" />
          )}
          {o.type === 'toggle' && (
            <button type="button" onClick={() => onChange({ ...opts, [o.key]: !opts[o.key] })}
              className={`rounded-lg px-2 py-1.5 text-sm border text-left ${opts[o.key] ? 'bg-sky-500/15 border-sky-500/40 text-sky-200' : 'bg-slate-800 border-slate-700 text-slate-400'}`}>
              {opts[o.key] ? t('common.on') : t('common.off')}
            </button>
          )}
        </label>
      ))}
    </div>
  );
}

function WidgetCard({ w, width, ctx, editing, index, count, onUpdate, onMove, onRemove, drag }) {
  const def = WIDGETS[w.type];
  const [showOpts, setShowOpts] = useState(false);
  if (!def) return null;
  const Comp = def.Comp;
  return (
    <Reveal as="section" delay={(index % 2) * 90} data-ki={`widget:${w.type}`}
      draggable={editing}
      onDragStart={() => drag.set(index)}
      onDragOver={(e) => editing && e.preventDefault()}
      onDrop={() => { if (editing && drag.from != null) onMove(drag.from, index); drag.set(null); }}
      style={width ? { gridColumn: `span ${width}` } : undefined}
      className={`@container min-w-0 rounded-2xl border bg-slate-900/60 backdrop-blur p-4 ${SPAN_CLASS[w.span]} ${editing ? 'border-sky-500/40 border-dashed' : 'border-slate-800'}`}
    >
      <header className="flex items-center gap-2 mb-3">
        {editing && <GripVertical size={16} className="text-slate-600 cursor-grab" />}
        <h3 className="text-[13px] font-semibold uppercase tracking-wider text-slate-400">{(ctx.book === 'live' && def.liveTitle) || (ctx.account === 'sim' && def.simTitle) || def.title}</h3>
        {editing && (
          <div className="ml-auto flex items-center gap-1">
            <button title={t('dash.forward')} disabled={index === 0} onClick={() => onMove(index, index - 1)} className="p-1.5 rounded-lg hover:bg-slate-800 disabled:opacity-30"><ChevronLeft size={15} /></button>
            <button title={t('dash.back')} disabled={index === count - 1} onClick={() => onMove(index, index + 1)} className="p-1.5 rounded-lg hover:bg-slate-800 disabled:opacity-30"><ChevronRight size={15} /></button>
            <button title={t('common.settings')} onClick={() => setShowOpts((v) => !v)} className={`p-1.5 rounded-lg hover:bg-slate-800 ${showOpts ? 'text-sky-300' : ''}`}><Settings2 size={15} /></button>
            <button title={t('common.remove')} onClick={onRemove} className="p-1.5 rounded-lg hover:bg-rose-500/20 text-rose-400"><Trash2 size={15} /></button>
          </div>
        )}
      </header>
      {editing && showOpts && (
        <div className="mb-4 p-3 rounded-xl bg-slate-950/60 border border-slate-800 space-y-3">
          <div>
            <div className="text-xs text-slate-400 mb-1.5">{t('dash.width')}</div>
            <div className="flex gap-1.5">
              {[1, 2, 3, 4].map((s) => (
                <button key={s} onClick={() => onUpdate({ ...w, span: s })}
                  className={`px-3 py-1 rounded-lg text-xs border ${w.span === s ? 'bg-sky-500/15 border-sky-500/40 text-sky-200' : 'border-slate-700 text-slate-400 hover:bg-slate-800'}`}>{t(SPAN_LABELS[s])}</button>
              ))}
            </div>
          </div>
          <OptionsEditor def={def} opts={w.opts} onChange={(opts) => onUpdate({ ...w, opts })} />
        </div>
      )}
      {w.type === 'signals' && !ctx.advisor?.data?.bell
        ? <p className="text-sm text-slate-500 py-6 text-center">{t('dash.hidden_notify')}</p>
        : ctx.account === 'sim' && def.realOnly
        ? <p className="text-sm text-slate-500 py-6 text-center">{t('dash.hidden_broker')}</p>
        : <Comp ctx={ctx} opts={w.opts} onOpts={(opts) => onUpdate({ ...w, opts })} />}
    </Reveal>
  );
}

const SECTION_HINTS = ['overview', 'trading', 'signals'];
const viewName = (v) => preset(`view.${v.id}`, v.name);   // the preset ones, unless renamed

// Widgets already shown earlier on the page (same type and settings) are skipped; the full signal list is
// left out because it is behind the bell in the header.
const visibleWidgets = (views, sim, bell) => {
  const seen = new Set();
  return Object.fromEntries(views.map((v) => [v.id, v.widgets.filter((w) => {
    if (w.type === 'signals' && (!bell || (w.opts?.filter || 'all') === 'all')) return false;
    if (sim && WIDGETS[w.type]?.realOnly) return false; // advisor, dividends, savings goal belong to the real depot
    const key = `${w.type}:${JSON.stringify(w.opts)}`;
    if (seen.has(key)) return false;
    seen.add(key);
    return true;
  })]));
};

export default function Dashboard({ ctx, config, onChange }) {
  const [editing, setEditing] = useState(false);
  const [picker, setPicker] = useState(null); // section id the widget is added to
  const [dragFrom, setDragFrom] = useState(null);
  const [renaming, setRenaming] = useState(null);
  const sim = ctx.account === 'sim';
  const classic = useComparisons()?.classic;
  const narrow = useNarrow();
  const wide = useMedia('(min-width: 1280px)'), medium = useMedia('(min-width: 768px)');
  const columns = wide ? 4 : medium ? 2 : 1;
  const bell = !!ctx.advisor?.data?.bell; // no notifications in the app: the card of the hints is gone
  const shown = visibleWidgets(config.views, sim, bell);

  const setView = (id, patch) => onChange({ ...config, views: config.views.map((v) => (v.id === id ? { ...v, ...patch } : v)) });
  const updateWidget = (view, id, w) => setView(view.id, { widgets: view.widgets.map((x) => (x.id === id ? w : x)) });
  const move = (view, from, to) => {
    if (to < 0 || to >= view.widgets.length || from === to) return;
    const arr = [...view.widgets];
    const [it] = arr.splice(from, 1);
    arr.splice(to, 0, it);
    setView(view.id, { widgets: arr });
  };
  const addView = () => {
    const id = `view-${Date.now().toString(36)}`;
    onChange({ ...config, active: id, views: [...config.views, { id, name: t('dash.section_n', { x: config.views.length + 1 }), widgets: ['kpis'].map(newWidget) }] });
    setEditing(true);
  };
  const duplicateView = (view) => {
    const id = `view-${Date.now().toString(36)}`;
    onChange({ ...config, views: [...config.views, { id, name: t('dash.copy_name', { view: viewName(view) }), widgets: view.widgets.map((w) => ({ ...w, id: `${w.type}-${Math.random().toString(36).slice(2, 8)}`, opts: { ...w.opts } })) }] });
  };
  const deleteView = async (view) => {
    if (config.views.length < 2 || !(await confirmDialog(t('dash.delete_section', { view: viewName(view) }), { confirmLabel: t('common.delete'), danger: true }))) return;
    const views = config.views.filter((v) => v.id !== view.id);
    onChange({ ...config, active: views[0].id, views });
  };
  const reset = async () => {
    if (await confirmDialog(t('dash.reset_ask'), { confirmLabel: t('common.reset'), danger: true })) { onChange(classic ? CLASSIC_CONFIG : DEFAULT_CONFIG); setEditing(false); }
  };
  const jump = (id) => document.getElementById(`sec-${id}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  const sections = config.views.filter((v) => editing || shown[v.id].length);
  const pickerView = config.views.find((v) => v.id === picker);

  if (narrow && !editing) {
    const viewOf = (id) => config.views.find((v) => v.widgets.some((w) => w.id === id));
    return (
      <div className="space-y-4">
        <PhoneHome ctx={ctx} widgets={config.views.flatMap((v) => shown[v.id])}
          onOpts={(id, opts) => { const v = viewOf(id); updateWidget(v, id, { ...v.widgets.find((w) => w.id === id), opts }); }} />
        <button onClick={() => setEditing(true)} className="w-full flex items-center justify-center gap-2 py-3 rounded-xl text-sm border border-slate-800 text-slate-300"><SlidersHorizontal size={15} />{t('dash.customize_cards')}</button>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-2">
        <div className="flex gap-1.5 overflow-x-auto">
          {sections.map((v) => (
            <button key={v.id} onClick={() => jump(v.id)}
              className="px-3.5 py-1.5 rounded-full text-sm whitespace-nowrap border border-slate-800 bg-slate-900/60 text-slate-300 hover:border-sky-500/40 hover:text-sky-200 transition">{viewName(v)}</button>
          ))}
        </div>
        <div className="ml-auto flex items-center gap-2">
          {editing && <button onClick={addView} className="flex items-center gap-1.5 px-3 py-2 rounded-xl text-sm border border-slate-700 hover:bg-slate-800"><Plus size={15} />{t('dash.section')}</button>}
          <button onClick={() => { setEditing((e) => !e); setRenaming(null); }}
            className={`flex items-center gap-1.5 px-3 py-2 rounded-xl text-sm border ${editing ? 'bg-emerald-500/15 border-emerald-500/40 text-emerald-300' : 'border-slate-700 hover:bg-slate-800 text-slate-300'}`}>
            {editing ? <><Check size={15} />{t('common.done')}</> : <><SlidersHorizontal size={15} />{t('dash.customize')}</>}
          </button>
        </div>
      </div>

      {editing && (
        <div className="flex flex-wrap items-center gap-2 rounded-xl border border-slate-800 bg-slate-900/50 px-4 py-2.5 text-sm">
          <span className="text-xs text-slate-500">{t('dash.customize_hint')}</span>
          <button onClick={reset} className="ml-auto flex items-center gap-1.5 text-slate-400 hover:text-slate-200"><RotateCcw size={14} />{t('dash.default')}</button>
        </div>
      )}

      {sim && ctx.simPanel}

      {sections.map((view, i) => {
        // outside of editing no row keeps a hole, whatever cards and widths are chosen
        const list = editing ? view.widgets : shown[view.id];
        const widths = editing ? [] : fillRows(list.map((w) => w.span), columns);
        return (
        <section key={view.id} id={`sec-${view.id}`} className="space-y-4 scroll-mt-20">
          {(editing || i > 0) && <Reveal className="flex flex-wrap items-center gap-3">
            <div className="min-w-0">
              {renaming === view.id ? (
                <input autoFocus value={viewName(view)} onChange={(e) => setView(view.id, { name: e.target.value })} onBlur={() => setRenaming(null)} onKeyDown={(e) => e.key === 'Enter' && setRenaming(null)}
                  className="bg-slate-800 border border-slate-700 rounded-lg px-2 py-1 text-lg font-semibold" />
              ) : (
                <h2 className="text-lg font-semibold text-slate-100 tracking-tight">{viewName(view)}</h2>
              )}
              {SECTION_HINTS.includes(view.id) && <div className="text-xs text-slate-500">{t(`view.${view.id}_hint`)}</div>}
            </div>
            <div className="h-px flex-1 min-w-8 bg-gradient-to-r from-slate-700/80 to-transparent" />
            {editing && (
              <div className="flex items-center gap-1 text-sm">
                <button onClick={() => setPicker(view.id)} className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-sky-500 hover:bg-sky-400 text-slate-950 font-medium"><Plus size={14} />{t('dash.widget')}</button>
                <button title={t('dash.rename')} onClick={() => setRenaming(view.id)} className="p-1.5 rounded-lg hover:bg-slate-800 text-slate-300"><Pencil size={14} /></button>
                <button title={t('dash.duplicate')} onClick={() => duplicateView(view)} className="p-1.5 rounded-lg hover:bg-slate-800 text-slate-300"><Copy size={14} /></button>
                <button title={t('common.delete')} onClick={() => deleteView(view)} disabled={config.views.length < 2} className="p-1.5 rounded-lg hover:bg-rose-500/20 text-rose-400 disabled:opacity-30"><Trash2 size={14} /></button>
              </div>
            )}
          </Reveal>}

          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-3">
            {list.map((w, i) => (
              <WidgetCard key={w.id} w={w} width={widths[i]} ctx={ctx} editing={editing} index={i} count={view.widgets.length}
                onUpdate={(nw) => updateWidget(view, w.id, nw)} onMove={(from, to) => move(view, from, to)}
                onRemove={() => setView(view.id, { widgets: view.widgets.filter((x) => x.id !== w.id) })}
                drag={{ from: dragFrom, set: setDragFrom }} />
            ))}
            {!view.widgets.length && (
              <div className="md:col-span-2 xl:col-span-4 text-center text-slate-500 py-12 border border-dashed border-slate-800 rounded-2xl">
                {t('dash.section_empty')}
              </div>
            )}
          </div>
        </section>
        );
      })}

      {pickerView && (
        <div className="fixed inset-0 z-50 bg-black/70 flex items-end sm:items-center justify-center p-4 pt-[max(1rem,env(safe-area-inset-top))] pb-[max(1rem,env(safe-area-inset-bottom))]" onClick={() => setPicker(null)}>
          <div className="w-full max-w-2xl max-h-[85vh] overflow-y-auto rounded-2xl bg-slate-900 border border-slate-700 p-5" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center mb-4"><h3 className="font-semibold">{t('dash.add_to', { pickerView: viewName(pickerView) })}</h3><button className="ml-auto p-1 hover:bg-slate-800 rounded-lg" onClick={() => setPicker(null)}><X size={18} /></button></div>
            <div className="grid sm:grid-cols-2 gap-3">
              {Object.entries(WIDGETS).filter(([type]) => bell || type !== 'signals').map(([type, d]) => {
                return (
                  <button key={type} onClick={() => { setView(pickerView.id, { widgets: [...pickerView.widgets, newWidget(type)] }); setPicker(null); }}
                    className="text-left p-4 rounded-xl border border-slate-800 hover:border-sky-500/50 hover:bg-slate-800/50 transition">
                    <div className="font-medium text-sm">{d.title}</div>
                    <div className="text-xs text-slate-500 mt-1">{d.desc}</div>
                  </button>
                );
              })}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
