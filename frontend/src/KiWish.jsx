// The wishes for AI cards and the ready-made ones (PC only). Claude only chooses the cards; every value comes from the data.
import { useEffect, useRef, useState } from 'react';
import { CircleAlert, CircleCheck, CircleHelp, Group, LayoutGrid, Loader2, Send, Sparkles, X } from 'lucide-react';
import { post } from './KiCards';
import { known, t } from './i18n';
import { Rich } from './lang';

const EXAMPLES = [
  'kidash.example_1',
  'kidash.example_2',
  'kidash.example_3',
  'kidash.example_4',
];
const STATUS = {
  done: { Icon: CircleCheck, cls: 'border-emerald-500/30 bg-emerald-500/[0.06]', icon: 'text-emerald-400' },
  partly: { Icon: CircleAlert, cls: 'border-amber-500/30 bg-amber-500/[0.06]', icon: 'text-amber-300' },
  impossible: { Icon: CircleAlert, cls: 'border-amber-500/30 bg-amber-500/[0.06]', icon: 'text-amber-300' },
  question: { Icon: CircleHelp, cls: 'border-sky-500/30 bg-sky-500/[0.06]', icon: 'text-sky-300' },
  error: { Icon: CircleAlert, cls: 'border-rose-500/30 bg-rose-500/[0.06]', icon: 'text-rose-300' },
};

/** Ready-made cards and whole templates: added at once, without the AI. */
function Blocks({ kit, onAdd }) {
  const groups = [...new Set(kit.blocks.map((b) => b.group))];
  const by = Object.fromEntries(kit.blocks.map((b) => [b.id, b]));
  const chip = 'px-3 py-1.5 rounded-lg border border-slate-800 bg-slate-900/60 text-sm text-slate-300 hover:border-sky-500/50 hover:text-sky-200';
  return (
    <div className="rounded-2xl border border-slate-800 bg-slate-900/40 p-4 space-y-3">
      <div className="flex flex-wrap items-center gap-2"><span className="w-24 text-xs text-slate-500">{t('kidash.templates')}</span>
        {kit.templates.map((tpl) => <button key={tpl.name} className={`${chip} font-medium !text-sky-200 !border-sky-500/30`} onClick={() => onAdd(tpl.blocks.map((id) => by[id].card))}>{known('kid', tpl.name)}</button>)}
      </div>
      {groups.map((g) => (
        <div key={g} className="flex items-start gap-2"><span className="w-24 shrink-0 pt-2 text-xs text-slate-500">{known('kid', g)}</span>
          <div className="flex flex-wrap gap-2">{kit.blocks.filter((b) => b.group === g).map((b) => <button key={b.id} className={chip} onClick={() => onAdd([b.card])}>{known('kid', b.title)}</button>)}</div>
        </div>
      ))}
    </div>
  );
}

/** `cards` are the dashboard's AI cards as the server names them, `empty` says it has no card at all. onDone(answer) takes
    over a new list, onGroup(question) sorts cards into a group, `earlier` holds the wishes made on this dashboard. */
export default function KiWish({ cards, groups, empty, kit, picked, onUnpick, earlier, onAdd, onDone, onGroup }) {
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const [answer, setAnswer] = useState(null); // {status, message, cannot, asked}
  const [suggest, setSuggest] = useState([]); // the AI's questions: put these cards into that group?
  const [showKit, setShowKit] = useState(false);
  const input = useRef(null);
  useEffect(() => { if (picked) { input.current?.focus(); input.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' }); } }, [picked?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const question = suggest.map((q) => ({ ...q, found: cards.filter((c) => q.cards.includes(c.id) && c.group !== q.group.id) })).find((q) => q.found.length);
  const reply = (yes) => {
    setSuggest((list) => list.filter((q) => q.group.id !== question.group.id));
    if (yes) onGroup(question);
  };
  const ask = async (wish = text) => {
    if (!wish.trim() || busy) return;
    setBusy(true); setAnswer(null); setSuggest([]);
    try {
      const res = await post('/api/ki/ask', { text: wish, cards, card_id: picked?.id || null, groups, earlier: earlier.get() });
      earlier.add(wish);
      if (res.status === 'done' || res.status === 'partly') { onDone(res); setSuggest(res.suggest); setText(''); onUnpick(); }
      setAnswer({ ...res, asked: wish });
    } catch (e) {
      setAnswer({ status: 'error', message: e.message, asked: wish });
    }
    setBusy(false);
  };
  const add = (list) => { setAnswer(onAdd(list) ? null : { status: 'error', message: t('kidash.too_many') }); };
  const S = answer && STATUS[answer.status];

  return (
    <div className="space-y-3">
      <form onSubmit={(e) => { e.preventDefault(); ask(); }} className="rounded-2xl border border-slate-700 bg-slate-900/80 p-2.5 focus-within:border-sky-500/60 transition-colors">
        {picked && (
          <div className="flex items-center gap-1.5 text-xs text-sky-200 px-1.5 pb-2">{t('kidash.change')}{' '}<b className="font-semibold">{known('kid', picked.ki.title)}</b>
            <button type="button" onClick={onUnpick} title={t('kidash.not_only_this')} className="p-0.5 rounded hover:bg-slate-800"><X size={13} /></button></div>
        )}
        <div className="flex items-end gap-2">
          <Sparkles size={18} className="shrink-0 mb-2.5 ml-1.5 text-sky-300" />
          <textarea ref={input} rows={1} value={text} disabled={busy} maxLength={1000} onChange={(e) => setText(e.target.value)} aria-label={t('kidash.wish')}
            onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); ask(); } }}
            placeholder={picked ? t('kidash.wish_example') : t('kidash.wish_long')}
            className="flex-1 min-w-0 resize-none bg-transparent outline-none py-2 text-[15px] placeholder:text-slate-500 [field-sizing:content] max-h-40 disabled:opacity-60" />
          {!empty && <button type="button" aria-expanded={showKit} disabled={busy} onClick={() => setShowKit(!showKit)} className={`flex items-center gap-1.5 px-2.5 py-2 rounded-xl text-sm hover:bg-slate-800 ${showKit ? 'text-sky-300' : 'text-slate-400'}`}><LayoutGrid size={15} />{t('kidash.blocks')}</button>}
          <button disabled={busy || !text.trim()} className="flex items-center gap-2 px-4 py-2 rounded-xl bg-sky-500 hover:bg-sky-400 text-slate-950 text-sm font-medium disabled:opacity-40">
            {busy ? <Loader2 size={15} className="animate-spin" /> : <Send size={15} />}{busy ? t('kidash.building') : t('kidash.go')}
          </button>
        </div>
      </form>

      {showKit && !empty && !busy && kit && <Blocks kit={kit} onAdd={add} />}

      {S && (
        <div role="status" className={`flex gap-3 rounded-xl border px-4 py-3 text-sm ${S.cls}`}>
          <S.Icon size={17} className={`shrink-0 mt-0.5 ${S.icon}`} />
          <div className="min-w-0 flex-1 space-y-1">
            {answer.message && <p className="text-slate-200">{answer.message}</p>}
            {answer.cannot && <p className="text-slate-300"><b className="font-semibold text-amber-200">{t('kidash.cannot')}</b> {answer.cannot}</p>}
          </div>
          <button onClick={() => setAnswer(null)} title={t('common.close')} className="p-0.5 h-fit rounded text-slate-500 hover:text-slate-200"><X size={15} /></button>
        </div>
      )}

      {question && !busy && (
        <div role="status" className="flex flex-wrap items-center gap-3 rounded-xl border border-violet-500/30 bg-violet-500/[0.07] px-4 py-3 text-sm">
          <Group size={17} className="shrink-0 text-violet-300" />
          <p className="min-w-0 flex-1 text-slate-200"><Rich k="kidash.into_group" vars={{ group: known('kid', question.group.title), cards: question.found.map((c) => known('kid', c.title)).join(', ') }} /></p>
          <button onClick={() => reply(true)} className="px-4 py-1.5 rounded-lg bg-sky-500 hover:bg-sky-400 text-slate-950 font-medium">{t('common.yes')}</button>
          <button onClick={() => reply(false)} className="px-4 py-1.5 rounded-lg border border-slate-700 text-slate-300 hover:bg-slate-800">{t('common.no')}</button>
        </div>
      )}

      {empty && (
        <div className="max-w-5xl">
          <h2 className="text-lg font-semibold text-slate-100">{t('kidash.empty_title')}</h2>
          <p className="text-sm text-slate-400 mt-1.5 leading-relaxed">{t('kidash.empty_hint')}</p>
          <div className="flex flex-wrap gap-2 mt-4">
            {EXAMPLES.map((k) => t(k)).map((x) => <button key={x} disabled={busy} onClick={() => { setText(x); ask(x); }} className="px-3 py-2 rounded-xl border border-slate-800 bg-slate-900/60 text-sm text-slate-300 hover:border-sky-500/50 hover:text-sky-200 disabled:opacity-50">{x}</button>)}
          </div>
          <h2 className="text-lg font-semibold text-slate-100 mt-8 mb-3">{t('kidash.ready')}</h2>
          {!busy && kit && <Blocks kit={kit} onAdd={add} />}
        </div>
      )}
    </div>
  );
}
