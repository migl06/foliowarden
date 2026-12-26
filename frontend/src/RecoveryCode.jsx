import { useEffect, useRef, useState } from 'react';
import { t } from './i18n';

export const postKey = async (path, body) => {
  const res = await fetch(`/api/encryption/${path}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : t('common.failed'));
  return data;
};

/** PC only: asks for as long as the encrypted data has no confirmed recovery code. The code is never kept, only shown. */
export function RecoveryCode() {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    fetch('/api/encryption').then((r) => r.json()).then((d) => setOpen(!!d.encrypted && !d.recovery)).catch(() => {});
  }, []);
  return open ? <RecoveryDialog onClose={() => setOpen(false)} /> : null;
}

/** Shows a new code once. renew: there is a confirmed one, which stays valid until this one is confirmed. */
export function RecoveryDialog({ renew = false, onClose }) {
  const [code, setCode] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const box = useRef(null);
  useEffect(() => { box.current.showModal(); }, []);

  const close = () => { setCode(''); onClose(); };
  const run = async (job) => {
    setBusy(true);
    setError('');
    try { await job(); } catch (e) { setError(e.message); } finally { setBusy(false); }
  };
  const next = () => run(async () => {
    if (!code) return setCode((await postKey('recovery-code', { renew })).code);
    await postKey('recovery-code/confirm', { code });
    close();
  });
  const btn = 'px-4 py-2 rounded-xl text-sm';
  return (
    <dialog ref={box} onCancel={(e) => { e.preventDefault(); if (!code) close(); }} aria-label={t('key.code_title')}
      className="fade-up m-auto w-[min(92vw,28rem)] rounded-2xl border border-slate-700 bg-slate-900 p-5 text-slate-100 shadow-2xl shadow-black/60 backdrop:bg-black/70">
      <h2 className="text-base font-semibold">{t('key.code_title')}</h2>
      <p className="mt-2 text-sm leading-relaxed text-slate-300">{t('key.code_why')}</p>
      {code && <>
        <p className="mt-4 rounded-lg border border-slate-700 bg-slate-800 p-3 text-center font-mono text-sm sm:text-base whitespace-nowrap select-all">{code}</p>
        <p className="mt-2 text-sm text-slate-400">{t('key.code_once')}</p>
      </>}
      {error && <p role="alert" className="mt-3 text-sm text-rose-300">{error}</p>}
      <div className="mt-5 flex justify-end gap-2">
        <button type="button" onClick={close} className={`${btn} border border-slate-700 text-slate-300 hover:bg-slate-800`}>{t('key.later')}</button>
        <button type="button" disabled={busy} onClick={next} className={`${btn} bg-sky-500 font-medium text-slate-950 hover:bg-sky-400 disabled:opacity-50`}>
          {code ? t('key.code_noted') : t('key.code_show')}
        </button>
      </div>
    </dialog>
  );
}
