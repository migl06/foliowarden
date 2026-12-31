import { useEffect, useRef, useState } from 'react';
import { AlertCircle, CheckCircle2, Loader2, Plus, RefreshCw, Store, Upload } from 'lucide-react';
import { useData, invalidate } from '../cache';
import { Card, inputCls, btnPrimary, btnGhost } from '../Views';
import { t, date } from '../i18n';
import { PluginIcon, Status } from './Shop';
import { cancelFetch, fetchDepot, statusText, useFetchState } from './run';

/* The installed plugins in the tab "Sync": fetch a depot, or read statements into it. */

/** What a plugin asks for (login, TAN). The values go to the plugin and are not kept. */
function AskDialog({ form, name }) {
  const box = useRef(null);
  useEffect(() => { box.current.showModal(); }, []);
  const send = (e) => { e.preventDefault(); form.answer(Object.fromEntries(new FormData(e.target))); };
  const auto = { tel: 'tel', password: 'current-password', code: 'one-time-code', text: 'username' };  // i18n-ok: values of autocomplete
  return (
    <dialog ref={box} onCancel={(e) => { e.preventDefault(); cancelFetch(); }} aria-label={form.title || name}
      className="ki-rise m-auto mb-0 sm:mb-auto w-full sm:w-[25rem] max-w-full rounded-t-3xl sm:rounded-3xl border border-slate-700 bg-slate-900 text-slate-100 shadow-2xl shadow-black/60 backdrop:bg-slate-950/80">
      <form onSubmit={send} data-ask className="space-y-4 p-6 pb-[max(1.5rem,env(safe-area-inset-bottom))]">
        <h3 className="text-lg font-semibold">{form.title || name}</h3>
        {form.fields.map((f, i) => (
          <label key={f.name} className="block text-sm text-slate-300">{f.label}
            <input required name={f.name} autoFocus={i === 0} defaultValue={f.value} placeholder={f.hint} autoComplete={auto[f.type]}
              type={f.type === 'code' ? 'text' : f.type} inputMode={f.type === 'code' ? 'numeric' : undefined}
              className={`${inputCls} mt-1.5 w-full h-11 ${f.type === 'code' ? 'text-center text-lg tracking-[.3em]' : ''}`} />
          </label>
        ))}
        {form.note && <p className="text-xs leading-relaxed text-slate-400">{form.note}</p>}
        <div className="flex justify-end gap-2 pt-1">
          <button type="button" onClick={cancelFetch} className={btnGhost}>{t('common.cancel')}</button>
          <button className={btnPrimary}>{t('plug.continue')}</button>
        </div>
      </form>
    </dialog>
  );
}

function PdfButton({ plugin }) {
  const [state, setState] = useState(null);    // busy, or { ok, text }
  const upload = async (e) => {
    const files = [...e.target.files];
    e.target.value = '';
    if (!files.length) return;
    setState('busy');
    const form = new FormData();
    files.forEach((f) => form.append('files', f));
    form.append('broker', plugin.name);
    try {
      const d = await (await fetch('/api/transactions/upload-pdf', { method: 'POST', body: form })).json();
      const refused = (d.results || []).filter((r) => !r.success).map((r) => r.message);
      setState({ ok: d.success && !refused.length, text: [d.message, ...refused].filter(Boolean).join(' ') || t('sync.pdf_failed') });
      if (d.success) invalidate();
    } catch { setState({ ok: false, text: t('sync.pdf_network') }); }
  };
  return (
    <>
      <label className={`inline-flex cursor-pointer items-center gap-1.5 text-xs text-slate-400 hover:text-slate-200 focus-within:text-slate-100`}>
        {state === 'busy' ? <Loader2 size={13} className="animate-spin" /> : <Upload size={13} />}{t(state === 'busy' ? 'sync.pdf_importing' : 'plug.statements')}
        <input type="file" multiple accept=".pdf,application/pdf" className="sr-only" onChange={upload} />
      </label>
      {state?.text && <p role="status" className={`mt-2 text-xs ${state.ok ? 'text-emerald-300' : 'text-rose-300'}`}>{state.text}</p>}
    </>
  );
}

function Row({ plugin, run }) {
  const active = run.id === plugin.id;
  const busy = active && run.status === 'busy';
  return (
    <div className="flex gap-4 py-4 first:pt-0 last:pb-0" data-broker={plugin.id}>
      <PluginIcon plugin={plugin} size={44} />
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
          <div className="mr-auto">
            <div className="text-sm font-medium text-slate-100">{plugin.name}</div>
            {plugin.status !== 'verified' && <Status plugin={plugin} />}
            <div className="mt-0.5 text-xs text-slate-500">{t('sync.last', { time: plugin.last_sync ? date(plugin.last_sync, 'full') : t('sync.never') })}</div>
          </div>
          {busy ? <button type="button" className={btnGhost} onClick={cancelFetch}>{t('common.cancel')}</button>
            : <button type="button" className={btnGhost} disabled={run.status === 'busy'} onClick={() => fetchDepot(plugin)}><RefreshCw size={14} className="mr-1.5 inline" />{t('sync.start')}</button>}
        </div>
        {active && run.message && (
          <div role="status" className={`mt-3 flex items-start gap-2 text-xs ${{ done: 'text-emerald-400', error: 'text-rose-400' }[run.status] || 'text-slate-300'}`}>
            {busy ? <Loader2 size={14} className="shrink-0 animate-spin text-sky-400" /> : run.status === 'error' ? <AlertCircle size={14} className="shrink-0" /> : <CheckCircle2 size={14} className="shrink-0" />}
            {statusText(run.message)}
          </div>
        )}
        {busy && <div className="mt-2 h-1 overflow-hidden rounded-full bg-slate-800"><div className="h-full bg-sky-400 transition-all" style={{ width: `${run.progress}%` }} /></div>}
        {plugin.statements && <div className="mt-2.5"><PdfButton plugin={plugin} /></div>}
      </div>
    </div>
  );
}

export function BrokersCard({ onShop }) {
  const { data } = useData('/api/plugins');
  const run = useFetchState();
  const list = data?.installed || [];
  return (
    <Card title={t('plug.title')}>
      {list.length > 0 ? (
        <>
          <div className="divide-y divide-slate-800">{list.map((p) => <Row key={p.id} plugin={p} run={run} />)}</div>
          <button type="button" data-shop-open onClick={onShop} className="mt-4 inline-flex items-center gap-1.5 text-sm font-medium text-sky-400 hover:text-sky-300"><Plus size={15} />{t('plug.open')}</button>
        </>
      ) : (
        <div className="flex flex-col items-center py-6 text-center">
          <span className="grid h-14 w-14 place-items-center rounded-2xl bg-sky-500/10 text-sky-300"><Store size={24} /></span>
          <p className="mt-4 max-w-xs text-sm leading-relaxed text-slate-300">{t('plug.intro')}</p>
          <button type="button" data-shop-open onClick={onShop} className="mt-4 h-11 rounded-full bg-sky-500 px-6 text-sm font-semibold text-slate-950 hover:bg-sky-400">{t('plug.open')}</button>
        </div>
      )}
      {run.form && <AskDialog key={run.form.title + run.form.fields.map((f) => f.name).join()} form={run.form} name={run.name} />}
    </Card>
  );
}
