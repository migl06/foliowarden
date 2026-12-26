// The wishes for AI cards and the ready-made ones (PC only). Claude only chooses the cards; every value comes from the data.
import { useEffect, useRef, useState } from 'react';
import { CircleAlert, CircleCheck, CircleHelp, LayoutGrid, Loader2, Send, X } from 'lucide-react';
import { known, t } from './i18n';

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
    <div className="@container rounded-2xl border border-slate-800 bg-slate-900/40 p-4 space-y-3">
      <div className="flex flex-wrap items-center gap-2"><span className="w-full @lg:w-24 text-xs text-slate-500">{t('kidash.templates')}</span>
        {kit.templates.map((tpl) => <button key={tpl.name} className={`${chip} font-medium !text-sky-200 !border-sky-500/30`} onClick={() => onAdd(tpl.blocks.map((id) => by[id].card))}>{known('kid', tpl.name)}</button>)}
      </div>
      {groups.map((g) => (
        <div key={g} className="flex flex-col gap-1.5 @lg:flex-row @lg:items-start @lg:gap-2"><span className="@lg:w-24 shrink-0 @lg:pt-2 text-xs text-slate-500">{known('kid', g)}</span>
          <div className="flex flex-wrap gap-2">{kit.blocks.filter((b) => b.group === g).map((b) => <button key={b.id} className={chip} onClick={() => onAdd([b.card])}>{known('kid', b.title)}</button>)}</div>
        </div>
      ))}
    </div>
  );
}

/** What an empty dashboard offers on the page itself: example wishes and the ready-made cards. */
export function KiStart({ busy, kit, onAsk, onAdd }) {
  return (
    <div className="max-w-5xl">
      <h2 className="text-lg font-semibold text-slate-100">{t('kidash.empty_title')}</h2>
      <p className="text-sm text-slate-400 mt-1.5 leading-relaxed">{t('kidash.empty_hint')}</p>
      <div className="flex flex-wrap gap-2 mt-4">
        {EXAMPLES.map((k) => t(k)).map((x) => <button key={x} disabled={busy} onClick={() => onAsk(x)} className="px-3 py-2 rounded-xl border border-slate-800 bg-slate-900/60 text-sm text-slate-300 hover:border-orange-400/50 hover:text-orange-100 disabled:opacity-50">{x}</button>)}
      </div>
      <h2 className="text-lg font-semibold text-slate-100 mt-8 mb-3">{t('kidash.ready')}</h2>
      {!busy && kit && <Blocks kit={kit} onAdd={onAdd} />}
    </div>
  );
}

/** The field for a wish about the open dashboard, shown in the KI window. `wish` is its entry in the store (proposal.js):
    the answer becomes a preview, nothing changes here. `focus` puts the cursor into the field each time it goes up. */
export default function KiWish({ wish, empty, kit, picked, focus, onAsk, onCancel, onDismiss, onUnpick, onAdd, onSettings }) {
  const [text, setText] = useState('');
  const [added, setAdded] = useState(null); // answer to a ready-made card that did not fit
  const [showKit, setShowKit] = useState(false);
  const input = useRef(null);
  const { busy, proposal } = wish;
  const answer = added || wish.answer;
  useEffect(() => { input.current?.focus({ preventScroll: true }); }, [picked?.id, focus]);

  const ask = async (words = text) => {
    if (!words.trim() || busy) return;
    setAdded(null); setText(words);
    if (await onAsk(words)) { setText(''); onUnpick(); }
  };
  const add = (list) => { setAdded(onAdd(list) ? null : { status: 'error', message: t('kidash.too_many') }); };
  const close = () => { setAdded(null); onDismiss(); };
  const S = answer && STATUS[answer.status];

  return (
    <div className="space-y-3">
      {!empty && !proposal && !busy && (
        <div className="flex flex-wrap gap-1.5">
          {EXAMPLES.slice(0, 2).map((e) => t(e)).map((x) => <button key={x} type="button" onClick={() => ask(x)} className="rounded-xl border border-slate-700 px-2.5 py-1 text-left text-xs text-slate-300 hover:border-orange-400/60 hover:text-orange-100">{x}</button>)}
        </div>
      )}
      <form onSubmit={(e) => { e.preventDefault(); ask(); }} className="rounded-2xl border border-orange-400/40 bg-slate-950/60 p-1.5 focus-within:border-orange-400 transition-colors">
        {picked && (
          <div className="flex items-center gap-1.5 text-xs text-sky-200 px-1.5 pb-2">{t('kidash.change')}{' '}<b className="font-semibold">{known('kid', picked.ki.title)}</b>
            <button type="button" onClick={onUnpick} title={t('kidash.not_only_this')} className="p-0.5 rounded hover:bg-slate-800"><X size={13} /></button></div>
        )}
        <div className="flex flex-wrap items-center justify-end gap-2">
          <textarea ref={input} rows={1} value={text} disabled={busy} maxLength={1000} onChange={(e) => setText(e.target.value)} aria-label={t('kidash.wish')}
            onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); ask(); } }}
            placeholder={picked || proposal ? t('kidash.wish_example') : t('kidash.wish_long')}
            className="basis-full min-w-0 resize-none bg-transparent outline-none py-1.5 pl-2 text-sm placeholder:text-slate-500 [field-sizing:content] max-h-40 disabled:opacity-60" />
          {!empty && !proposal && <button type="button" aria-expanded={showKit} disabled={busy} onClick={() => setShowKit(!showKit)} className={`flex items-center gap-1.5 px-2.5 py-2 rounded-xl text-sm hover:bg-slate-800 ${showKit ? 'text-sky-300' : 'text-slate-400'}`}><LayoutGrid size={15} />{t('kidash.blocks')}</button>}
          {busy && <button type="button" data-wish-cancel onClick={onCancel} className="px-3 py-2 rounded-xl text-sm text-slate-300 hover:bg-slate-800">{t('common.cancel')}</button>}
          <button disabled={busy || !text.trim()} className="flex items-center gap-2 px-4 py-2 rounded-xl bg-orange-400 hover:bg-orange-300 text-slate-950 text-sm font-medium disabled:opacity-40">
            {busy ? <Loader2 size={15} className="animate-spin" /> : <Send size={15} />}{busy ? t('kidash.building') : t('kidash.go')}
          </button>
        </div>
      </form>

      {showKit && !empty && !busy && !proposal && kit && <Blocks kit={kit} onAdd={add} />}

      {S && (answer.message || answer.cannot) && (
        <div role="status" className={`flex gap-3 rounded-xl border px-4 py-3 text-sm ${S.cls}`}>
          <S.Icon size={17} className={`shrink-0 mt-0.5 ${S.icon}`} />
          <div className="min-w-0 flex-1 space-y-1">
            {answer.message && <p className="text-slate-200">{answer.message}</p>}
            {answer.cannot && <p className="text-slate-300"><b className="font-semibold text-amber-200">{t('kidash.cannot')}</b> {answer.cannot}</p>}
            {answer.needs_values && onSettings && <button type="button" onClick={onSettings} className="text-sky-300 hover:text-sky-200 underline underline-offset-2">{t('values.open_settings')}</button>}
          </div>
          <button onClick={close} title={t('common.close')} className="p-0.5 h-fit rounded text-slate-500 hover:text-slate-200"><X size={15} /></button>
        </div>
      )}

    </div>
  );
}
