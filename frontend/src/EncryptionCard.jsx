import { useState } from 'react';
import { load as fetchNow, useData } from './cache';
import { confirmDialog } from './dialog';
import { CopyBox } from './AiAccess';
import { Placeholder } from './Placeholder';
import { postKey, RecoveryDialog } from './RecoveryCode';
import { date, t, WINDOWS } from './i18n';

const STATE = '/api/encryption/state';

/** PC only: is the data encrypted, how to change that, the recovery code and what is left unencrypted. The change itself is a
 * command, because the server must not run meanwhile. */
export default function EncryptionCard({ Card }) {
  const { data, error } = useData(STATE);
  const [renew, setRenew] = useState(false);
  const [note, setNote] = useState(null);
  if (!data) return <Card title={t('crypt.title')}>{error ? <p className="text-sm text-slate-500">{t('common.failed')}</p> : <Placeholder h={160} />}</Card>;

  const { kind, copies, elsewhere } = data;
  const text = { demo: t('crypt.is_demo'), plain: t('crypt.is_plain'), partly: t('crypt.is_partly'), encrypted: t('crypt.is_encrypted') }[kind];
  const todo = kind === 'plain' || kind === 'partly';
  const remove = async () => {
    if (!await confirmDialog(t('crypt.delete_sure', { n: copies.length }), { confirmLabel: t('common.delete'), danger: true })) return;
    try {
      const { deleted } = await postKey('delete-plain', { files: copies.map((c) => c.file) });
      setNote({ ok: true, text: t('crypt.deleted', { n: deleted }) });
    } catch (e) { setNote({ text: e.message }); }
    fetchNow(STATE).catch(() => {});
  };
  const btn = 'px-3 py-1.5 rounded-lg text-sm border border-slate-700 text-slate-200 hover:bg-slate-800';
  const small = 'text-xs text-slate-500';

  return (
    <>
      <Card title={t('crypt.title')}>
        <div className="space-y-3 text-sm text-slate-300">
          <p data-encryption={kind} className={kind === 'encrypted' ? 'text-emerald-300' : kind === 'partly' ? 'text-amber-300' : 'text-slate-200'}>{text}</p>
          {data.open_folder && <p role="alert" className="text-amber-300 break-words">{t('crypt.folder_open', { folder: data.open_folder })}</p>}
          {todo && WINDOWS && <p className="text-slate-400">{t('crypt.step2')}</p>}      {/* no conversion there yet */}
          {todo && !WINDOWS && <>
            <p className="text-slate-400">{t('crypt.why')}</p>
            <ol className="list-decimal pl-5 space-y-2">
              <li>{t('crypt.step1')}</li>
              <li><p className="mb-2">{t('crypt.step2')}</p><CopyBox label={t('crypt.title')} text={data.commands.encrypt} /></li>
              <li>{t('crypt.step3')}</li>
              <li>{t('crypt.step4')}</li>
            </ol>
          </>}
          {kind === 'encrypted' && <>
            <p>{data.recovery ? t('crypt.has_code') : t('crypt.lacks_code')}</p>
            <button type="button" className={btn} onClick={() => setRenew(true)}>{t('crypt.new_code')}</button>
            {data.recovery && <p className={small}>{t('crypt.new_code_note')}</p>}
          </>}
          {kind !== 'demo' && <p className={small}>{t('crypt.others')}</p>}
          {(kind === 'encrypted' || kind === 'partly') && (
            <details>
              <summary className="cursor-pointer text-slate-400 hover:text-slate-200">{t('crypt.undo')}</summary>
              <p className="my-2">{t('crypt.undo_note')}</p>
              {!WINDOWS && <CopyBox label={t('crypt.undo')} text={data.commands.decrypt} />}
            </details>
          )}
        </div>
      </Card>
      {kind === 'encrypted' && (
        <Card title={t('crypt.copies_title')}>
          <div className="space-y-3 text-sm text-slate-300">
            {copies.length > 0 && <>
              <p className="text-slate-400">{t('crypt.copies_note')}</p>
              <ul className="max-h-60 overflow-y-auto space-y-1 text-xs">
                {copies.map((c) => <li key={c.file} className="flex justify-between gap-3"><span className="min-w-0 break-all">{c.file}</span><span className="shrink-0 text-slate-500">{date(c.time, 'full')}</span></li>)}
              </ul>
              <button type="button" onClick={remove} className="px-3 py-1.5 rounded-lg text-sm border border-rose-500/40 text-rose-300 hover:bg-rose-500/10">{t('crypt.delete')}</button>
            </>}
            {note && <p role="status" className={note.ok ? 'text-emerald-300' : 'text-rose-300'}>{note.text}</p>}
            {elsewhere.length > 0 && <div><p>{t('crypt.elsewhere')}</p>{elsewhere.map((p) => <p key={p} className="text-xs break-all text-slate-400">{p}</p>)}</div>}
            <p className="text-amber-200/90">{t('crypt.foreign')}</p>
          </div>
        </Card>
      )}
      {renew && <RecoveryDialog renew={data.recovery} onClose={() => { setRenew(false); fetchNow(STATE).catch(() => {}); }} />}
    </>
  );
}
