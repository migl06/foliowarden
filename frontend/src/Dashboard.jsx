import { useState } from 'react';
import {
  SlidersHorizontal, Check, Plus, X, ChevronLeft, ChevronRight, Settings2, Trash2, Copy, RotateCcw, GripVertical, Pencil,
} from 'lucide-react';
import { AlertsPanel } from './Signals';
import { WIDGETS, DEFAULT_CONFIG, newWidget } from './widgets';

const SPAN_CLASS = {
  1: '',
  2: 'md:col-span-2',
  3: 'md:col-span-2 xl:col-span-3',
  4: 'md:col-span-2 xl:col-span-4',
};
const SPAN_LABELS = { 1: 'Schmal', 2: 'Mittel', 3: 'Breit', 4: 'Voll' };

function OptionsEditor({ def, opts, onChange }) {
  if (!def.options.length) return <p className="text-xs text-slate-500">Dieses Widget hat keine Einstellungen.</p>;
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
              {opts[o.key] ? 'An' : 'Aus'}
            </button>
          )}
        </label>
      ))}
    </div>
  );
}

function WidgetCard({ w, ctx, editing, index, count, onUpdate, onMove, onRemove, drag }) {
  const def = WIDGETS[w.type];
  const [showOpts, setShowOpts] = useState(false);
  if (!def) return null;
  const Icon = def.icon;
  const Comp = def.Comp;
  return (
    <section
      draggable={editing}
      onDragStart={() => drag.set(index)}
      onDragOver={(e) => editing && e.preventDefault()}
      onDrop={() => { if (editing && drag.from != null) onMove(drag.from, index); drag.set(null); }}
      className={`min-w-0 rounded-2xl border bg-slate-900/60 backdrop-blur p-5 ${SPAN_CLASS[w.span]} ${editing ? 'border-sky-500/40 border-dashed' : 'border-slate-800'}`}
    >
      <header className="flex items-center gap-2 mb-4">
        {editing && <GripVertical size={16} className="text-slate-600 cursor-grab" />}
        <Icon size={16} className="text-sky-400" />
        <h3 className="text-sm font-semibold text-slate-200">{def.title}</h3>
        {editing && (
          <div className="ml-auto flex items-center gap-1">
            <button title="Nach vorn" disabled={index === 0} onClick={() => onMove(index, index - 1)} className="p-1.5 rounded-lg hover:bg-slate-800 disabled:opacity-30"><ChevronLeft size={15} /></button>
            <button title="Nach hinten" disabled={index === count - 1} onClick={() => onMove(index, index + 1)} className="p-1.5 rounded-lg hover:bg-slate-800 disabled:opacity-30"><ChevronRight size={15} /></button>
            <button title="Einstellungen" onClick={() => setShowOpts((v) => !v)} className={`p-1.5 rounded-lg hover:bg-slate-800 ${showOpts ? 'text-sky-300' : ''}`}><Settings2 size={15} /></button>
            <button title="Entfernen" onClick={onRemove} className="p-1.5 rounded-lg hover:bg-rose-500/20 text-rose-400"><Trash2 size={15} /></button>
          </div>
        )}
      </header>
      {editing && showOpts && (
        <div className="mb-4 p-3 rounded-xl bg-slate-950/60 border border-slate-800 space-y-3">
          <div>
            <div className="text-xs text-slate-400 mb-1.5">Breite</div>
            <div className="flex gap-1.5">
              {[1, 2, 3, 4].map((s) => (
                <button key={s} onClick={() => onUpdate({ ...w, span: s })}
                  className={`px-3 py-1 rounded-lg text-xs border ${w.span === s ? 'bg-sky-500/15 border-sky-500/40 text-sky-200' : 'border-slate-700 text-slate-400 hover:bg-slate-800'}`}>{SPAN_LABELS[s]}</button>
              ))}
            </div>
          </div>
          <OptionsEditor def={def} opts={w.opts} onChange={(opts) => onUpdate({ ...w, opts })} />
        </div>
      )}
      <Comp ctx={ctx} opts={w.opts} onOpts={(opts) => onUpdate({ ...w, opts })} />
    </section>
  );
}

export default function Dashboard({ ctx, config, onChange }) {
  const [editing, setEditing] = useState(false);
  const [picker, setPicker] = useState(false);
  const [dragFrom, setDragFrom] = useState(null);
  const [renaming, setRenaming] = useState(false);
  const view = config.views.find((v) => v.id === config.active) || config.views[0];

  const setView = (patch) => onChange({ ...config, views: config.views.map((v) => (v.id === view.id ? { ...v, ...patch } : v)) });
  const updateWidget = (id, w) => setView({ widgets: view.widgets.map((x) => (x.id === id ? w : x)) });
  const move = (from, to) => {
    if (to < 0 || to >= view.widgets.length || from === to) return;
    const arr = [...view.widgets];
    const [it] = arr.splice(from, 1);
    arr.splice(to, 0, it);
    setView({ widgets: arr });
  };
  const addView = () => {
    const id = `view-${Date.now().toString(36)}`;
    onChange({ active: id, views: [...config.views, { id, name: `Ansicht ${config.views.length + 1}`, widgets: ['kpis'].map(newWidget) }] });
    setEditing(true);
  };
  const duplicateView = () => {
    const id = `view-${Date.now().toString(36)}`;
    onChange({ active: id, views: [...config.views, { id, name: `${view.name} (Kopie)`, widgets: view.widgets.map((w) => ({ ...w, id: `${w.type}-${Math.random().toString(36).slice(2, 8)}`, opts: { ...w.opts } })) }] });
  };
  const deleteView = () => {
    if (config.views.length < 2 || !window.confirm(`Ansicht „${view.name}“ löschen?`)) return;
    const views = config.views.filter((v) => v.id !== view.id);
    onChange({ active: views[0].id, views });
  };
  const reset = () => {
    if (window.confirm('Alle Ansichten auf den Standard zurücksetzen?')) { onChange(DEFAULT_CONFIG); setEditing(false); }
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center gap-2">
        <div className="flex gap-1 overflow-x-auto rounded-xl bg-slate-900/70 border border-slate-800 p-1">
          {config.views.map((v) => (
            <button key={v.id} onClick={() => onChange({ ...config, active: v.id })}
              className={`px-3.5 py-1.5 rounded-lg text-sm whitespace-nowrap transition ${v.id === view.id ? 'bg-sky-500/15 text-sky-200 font-medium' : 'text-slate-400 hover:text-slate-200'}`}>{v.name}</button>
          ))}
        </div>
        <div className="ml-auto flex items-center gap-2">
          {editing && (
            <>
              <button onClick={() => setPicker(true)} className="flex items-center gap-1.5 px-3 py-2 rounded-xl text-sm bg-sky-500 hover:bg-sky-400 text-slate-950 font-medium"><Plus size={15} />Widget</button>
              <button onClick={addView} className="flex items-center gap-1.5 px-3 py-2 rounded-xl text-sm border border-slate-700 hover:bg-slate-800"><Plus size={15} />Ansicht</button>
            </>
          )}
          <button onClick={() => { setEditing((e) => !e); setRenaming(false); }}
            className={`flex items-center gap-1.5 px-3 py-2 rounded-xl text-sm border ${editing ? 'bg-emerald-500/15 border-emerald-500/40 text-emerald-300' : 'border-slate-700 hover:bg-slate-800 text-slate-300'}`}>
            {editing ? <><Check size={15} />Fertig</> : <><SlidersHorizontal size={15} />Anpassen</>}
          </button>
        </div>
      </div>

      {editing && (
        <div className="flex flex-wrap items-center gap-2 rounded-xl border border-slate-800 bg-slate-900/50 px-4 py-2.5 text-sm">
          {renaming ? (
            <input autoFocus value={view.name} onChange={(e) => setView({ name: e.target.value })} onBlur={() => setRenaming(false)} onKeyDown={(e) => e.key === 'Enter' && setRenaming(false)}
              className="bg-slate-800 border border-slate-700 rounded-lg px-2 py-1 text-sm" />
          ) : (
            <button onClick={() => setRenaming(true)} className="flex items-center gap-1.5 text-slate-300 hover:text-white"><Pencil size={14} />Umbenennen</button>
          )}
          <span className="text-slate-700">|</span>
          <button onClick={duplicateView} className="flex items-center gap-1.5 text-slate-300 hover:text-white"><Copy size={14} />Duplizieren</button>
          <button onClick={deleteView} disabled={config.views.length < 2} className="flex items-center gap-1.5 text-rose-400 hover:text-rose-300 disabled:opacity-30"><Trash2 size={14} />Löschen</button>
          <button onClick={reset} className="ml-auto flex items-center gap-1.5 text-slate-400 hover:text-slate-200"><RotateCcw size={14} />Standard</button>
          <span className="w-full text-xs text-slate-500">Karten per Drag &amp; Drop oder mit den Pfeilen verschieben. Das Zahnrad ändert Breite und Darstellung.</span>
        </div>
      )}

      {/* Automatische Analyse: Kauf-/Verkaufs-/Tausch-Hinweise */}
      <div id="signals-panel"><AlertsPanel ctx={ctx} /></div>

      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-4">
        {view.widgets.map((w, i) => (
          <WidgetCard key={w.id} w={w} ctx={ctx} editing={editing} index={i} count={view.widgets.length}
            onUpdate={(nw) => updateWidget(w.id, nw)} onMove={move}
            onRemove={() => setView({ widgets: view.widgets.filter((x) => x.id !== w.id) })}
            drag={{ from: dragFrom, set: setDragFrom }} />
        ))}
        {!view.widgets.length && (
          <div className="md:col-span-2 xl:col-span-4 text-center text-slate-500 py-16 border border-dashed border-slate-800 rounded-2xl">
            Diese Ansicht ist leer. Über „Anpassen“ → „Widget“ kannst du Karten hinzufügen.
          </div>
        )}
      </div>

      {picker && (
        <div className="fixed inset-0 z-50 bg-black/70 flex items-end sm:items-center justify-center p-4 pt-[max(1rem,env(safe-area-inset-top))] pb-[max(1rem,env(safe-area-inset-bottom))]" onClick={() => setPicker(false)}>
          <div className="w-full max-w-2xl max-h-[85vh] overflow-y-auto rounded-2xl bg-slate-900 border border-slate-700 p-5" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center mb-4"><h3 className="font-semibold">Widget hinzufügen</h3><button className="ml-auto p-1 hover:bg-slate-800 rounded-lg" onClick={() => setPicker(false)}><X size={18} /></button></div>
            <div className="grid sm:grid-cols-2 gap-3">
              {Object.entries(WIDGETS).map(([type, d]) => {
                const Icon = d.icon;
                return (
                  <button key={type} onClick={() => { setView({ widgets: [...view.widgets, newWidget(type)] }); setPicker(false); }}
                    className="text-left p-4 rounded-xl border border-slate-800 hover:border-sky-500/50 hover:bg-slate-800/50 transition">
                    <div className="flex items-center gap-2 font-medium text-sm"><Icon size={16} className="text-sky-400" />{d.title}</div>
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
