// "+ Karte": every card of the app and, on the PC, the ready-made AI cards, together by topic and searchable.
import { useEffect, useRef, useState } from 'react';
import { BarChart3, Check, ChartColumn, ChartPie, Hash, LayoutGrid, LineChart, Search, Table2, X } from 'lucide-react';
import DATA from './dashboards.json';
import { WIDGETS } from './widgets';
import { known, t } from './i18n';

const KINDS = { number: [Hash, 'dash.kind_number'], line: [LineChart, 'dash.kind_line'], bar: [BarChart3, 'dash.kind_bar'],
  column: [ChartColumn, 'dash.kind_column'], donut: [ChartPie, 'dash.kind_donut'], table: [Table2, 'dash.kind_table'] };
const plain = (s) => s.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();
const topicName = (key) => (key === 'Strategie' ? t('dash.topic_strategy') : known('kid', key)); // i18n-ok: keys, not texts

/** The entries by topic. `kit`: the ready-made AI cards (PC only), `have`: types that are on the dashboard already. */
function entries({ kit, bell, sim, have }) {
  const topics = new Map();
  const add = (topic, entry) => topics.set(topic, [...(topics.get(topic) || []), entry]);
  const by = Object.fromEntries((kit?.blocks || []).map((b) => [b.id, b]));
  for (const tpl of kit?.templates || []) {
    add('templates', { key: `tpl-${tpl.name}`, title: known('kid', tpl.name), text: t('dash.n_cards', { n: tpl.blocks.length }), Icon: LayoutGrid, // i18n-ok: keys
      cards: tpl.blocks.map((id) => by[id].card) }); // i18n-ok: keys
  }
  for (const [topic, types] of Object.entries(DATA.topics)) {
    for (const type of types) {
      const def = WIDGETS[type];
      if (!def || (type === 'signals' && !bell) || (sim && def.realOnly)) continue;
      add(topic, { key: type, type, title: (sim && def.simTitle) || def.title, text: def.desc, Icon: def.icon, there: have.has(type) });
    }
  }
  for (const block of kit?.blocks || []) {
    const [Icon, kind] = KINDS[block.kind] || KINDS.table;
    add(block.group, { key: `ki-${block.id}`, title: known('kid', block.title), text: t(kind), Icon, cards: [block.card] }); // i18n-ok: keys
  }
  return topics;
}

export default function CardPicker({ title, kit, bell, sim, have, onWidget, onBlocks, onClose }) {
  const box = useRef(null);
  const search = useRef(null);
  const [query, setQuery] = useState('');
  const [topic, setTopic] = useState(null);
  const [full, setFull] = useState(false);
  useEffect(() => { box.current.showModal(); search.current.focus(); }, []); // the dialog would focus its first button
  const topics = entries({ kit, bell, sim, have });
  const names = (key) => (key === 'templates' ? t('kidash.templates') : topicName(key));
  const words = plain(query).split(/\s+/).filter(Boolean);
  const found = [...topics].filter(([key]) => words.length || !topic || key === topic)
    .map(([key, list]) => [key, list.filter((e) => words.every((w) => plain(`${e.title} ${e.text} ${names(key)}`).includes(w)))])
    .filter(([, list]) => list.length);
  const take = (e) => {
    if (e.type) onWidget(e.type);
    else if (!onBlocks(e.cards)) setFull(true);
  };
  const chip = (on) => `shrink-0 max-md:min-w-11 px-3 py-1 rounded-full text-xs border focus-visible:outline-2 focus-visible:outline-sky-400 ${on ? 'border-sky-500/50 bg-sky-500/15 text-sky-200' : 'border-slate-700 text-slate-400 hover:text-slate-200'}`;
  return (
    <dialog ref={box} aria-label={title} onCancel={(e) => { e.preventDefault(); onClose(); }} onClick={(e) => { if (e.target === box.current) onClose(); }}
      className="fade-up m-auto w-[min(96vw,56rem)] h-[min(88vh,44rem)] rounded-[1.25rem] border border-slate-700 bg-slate-900 p-0 text-slate-100 shadow-2xl shadow-black/60 backdrop:bg-black/70">
      <div className="h-full flex flex-col">
        <div className="p-4 pb-3 space-y-3 border-b border-slate-800">
          <div className="flex items-center gap-3">
            <h3 className="min-w-0 truncate font-semibold">{title}</h3>
            <button type="button" className="ml-auto p-1.5 hover:bg-slate-800 rounded-lg text-slate-400" title={t('common.close')} aria-label={t('common.close')} onClick={onClose}><X size={18} /></button>
          </div>
          <form onSubmit={(e) => { e.preventDefault(); if (words.length && found.length) take(found[0][1][0]); }}
            className="flex items-center gap-2 rounded-xl border border-slate-700 bg-slate-950/60 px-3 focus-within:border-sky-500/60">
            <Search size={16} aria-hidden className="shrink-0 text-slate-500" />
            <input ref={search} type="search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder={t('dash.search')} aria-label={t('dash.search')}
              className="min-w-0 flex-1 bg-transparent py-2 text-sm outline-none placeholder:text-slate-500" />
          </form>
          <div className="flex gap-1.5 overflow-x-auto p-0.5">
            {[null, ...topics.keys()].map((key) => (
              <button key={key || 'all'} type="button" aria-pressed={!words.length && topic === key} onClick={() => { setTopic(key); setQuery(''); }}
                className={chip(!words.length && topic === key)}>{key ? names(key) : t('dash.all')}</button>
            ))}
          </div>
          {full && <p role="alert" className="text-xs text-amber-300">{t('kidash.too_many')}</p>}
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto p-4 space-y-5">
          {!found.length && <p className="py-10 text-center text-sm text-slate-500">{t('dash.no_match')}</p>}
          {found.map(([key, list]) => (
            <section key={key}>
              <h4 className="mb-2 text-[11px] font-semibold uppercase tracking-wider text-slate-500">{names(key)}</h4>
              <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                {list.map(({ key: id, ...e }) => (
                  <button key={id} type="button" data-pick={id} onClick={() => take(e)}
                    className="flex items-start gap-3 text-left p-3 rounded-xl border border-slate-800 hover:border-sky-500/50 hover:bg-slate-800/60 focus-visible:outline-2 focus-visible:outline-sky-400 transition-colors">
                    <span className="shrink-0 rounded-lg bg-slate-800 p-2 text-sky-300"><e.Icon size={16} aria-hidden /></span>
                    <span className="min-w-0 flex-1">
                      <span className="block text-sm font-medium">{e.title}</span>
                      <span className="block text-xs text-slate-500 mt-0.5 line-clamp-2">{e.text}</span>
                    </span>
                    {e.there && <Check size={14} className="shrink-0 text-emerald-400" aria-label={t('dash.already')} />}
                  </button>
                ))}
              </div>
            </section>
          ))}
        </div>
      </div>
    </dialog>
  );
}
