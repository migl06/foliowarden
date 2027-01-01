import { useEffect, useRef, useState } from 'react';
import { readNumber, t } from './i18n';
import { NumberInput } from './NumberInput';

// Questions in the app's own design instead of the system's confirm() and prompt() windows.
let show = null; // set by the mounted <DialogHost />

const open = (props) => new Promise((resolve) => show({ ...props, resolve }));
/** Resolves to true or false. `danger` marks the button of an action that deletes something. */
export const confirmDialog = (message, { confirmLabel = 'OK', danger = false } = {}) => open({ message, confirmLabel, danger });
/** Like prompt(): resolves to the typed text, or null when cancelled. */
export const promptDialog = (message) => open({ message, confirmLabel: 'OK', input: true });
/** The same for a number, shown as it is read while typing: resolves to it, or null. */
export const numberDialog = async (message) => readNumber(await open({ message, confirmLabel: 'OK', input: true, number: true }));

function Typed({ number, ...props }) {
  const [text, setText] = useState('');
  return number ? <NumberInput {...props} value={text} onChange={setText} /> : <input {...props} />;
}

/** Rendered once in the app. A modal <dialog> keeps the focus inside and closes with Escape. */
export function DialogHost() {
  const [ask, setAsk] = useState(null);
  const box = useRef(null);
  useEffect(() => {
    show = setAsk;
    return () => { show = null; };
  }, []);
  useEffect(() => { if (ask) box.current.showModal(); }, [ask]);
  if (!ask) return null;

  const done = (ok) => {
    const value = box.current.querySelector('input')?.value;
    ask.resolve(ask.input ? (ok ? value : null) : ok);
    setAsk(null);
  };
  const btn = 'px-4 py-2 rounded-xl text-sm';
  return (
    <dialog ref={box} onCancel={(e) => { e.preventDefault(); done(false); }} aria-label={ask.message}
      className="fade-up m-auto w-[min(92vw,26rem)] rounded-2xl border border-slate-700 bg-slate-900 p-5 text-slate-100 shadow-2xl shadow-black/60 backdrop:bg-black/70">
      <form onSubmit={(e) => { e.preventDefault(); done(true); }}>
        <p className="text-sm leading-relaxed whitespace-pre-line text-slate-200">{ask.message}</p>
        {ask.input && <Typed number={ask.number} autoFocus className="mt-3 w-full rounded-lg border border-slate-700 bg-slate-800 px-3 py-2 text-sm outline-none focus:border-sky-500" />}
        <div className="mt-5 flex justify-end gap-2">
          <button type="button" onClick={() => done(false)} className={`${btn} border border-slate-700 text-slate-300 hover:bg-slate-800`}>{t('common.cancel')}</button>
          <button autoFocus={!ask.input} className={`${btn} font-medium ${ask.danger ? 'bg-rose-500 hover:bg-rose-400 text-white' : 'bg-sky-500 hover:bg-sky-400 text-slate-950'}`}>{ask.confirmLabel}</button>
        </div>
      </form>
    </dialog>
  );
}
