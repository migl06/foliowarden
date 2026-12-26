import { useEffect, useState, useSyncExternalStore } from 'react';
import { askLock, lock, lockState, postLock, subscribeLock } from './lock';
import { btnPrimary, CommandLine, PasswordFields, SecretField } from './PasswordFields';
import { t } from './i18n';

/** The optional password of the app. Each device has its own. */
export default function SecurityCard({ Card }) {
  const { on, minutes, choices = [], code, phone, biometric, biometric_possible: possible } = useSyncExternalStore(subscribeLock, lockState);
  const [form, setForm] = useState(null);      // on, off or password
  const [password, setPassword] = useState('');
  const [note, setNote] = useState(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { askLock(); }, []);         // the recovery code may be new
  const show = (name) => { setForm(name); setPassword(''); setNote(null); };
  const run = async (path, body, done) => {
    setBusy(true);
    setNote(null);
    try {
      await postLock(path, body);
      show(null);
      if (done) setNote({ ok: true, text: done });
    } catch (e) {
      setPassword('');
      setNote({ text: e.message || t('common.failed') });
    } finally { setBusy(false); }
  };
  const setBiometric = async (use) => {
    setBusy(true);
    setNote(null);
    try {
      const { answer } = await postLock('biometric', { use });
      if (answer === 'no') setNote({ text: t('lock.biometric_failed') });
    } catch (e) { setNote({ text: e.message || t('common.failed') }); } finally { setBusy(false); }
  };
  const btn = 'px-4 py-2 rounded-xl text-sm border border-slate-700 text-slate-200 hover:bg-slate-800';
  const cancel = <button type="button" className={btn} onClick={() => show(null)}>{t('common.cancel')}</button>;

  return (
    <Card title={t('settings.tab_security')}>
      <div className="space-y-4 text-sm text-slate-300">
        <label className="flex items-start gap-2.5 cursor-pointer">
          <input type="checkbox" data-lock-switch className="w-4 h-4 mt-0.5 accent-sky-500" checked={on} disabled={busy} onChange={() => show(form ? null : on ? 'off' : 'on')} />
          <span>
            <span className="block text-slate-200">{t('lock.require')}</span>
            <span className="block text-[11px] text-slate-500">{t('lock.require_note')}</span>
          </span>
        </label>
        {form === 'on' && <PasswordFields busy={busy} label={t('lock.turn_on')} onSubmit={(next) => run('on', { password: next })}>{cancel}</PasswordFields>}
        {form === 'password' && <PasswordFields withOld busy={busy} label={t('lock.change')} onSubmit={(next, old) => run('password', { old, password: next }, t('lock.changed'))}>{cancel}</PasswordFields>}
        {form === 'off' && (
          <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); run('off', { password }); }}>
            <SecretField label={t('lock.old')} value={password} onChange={setPassword} autoComplete="current-password" autoFocus />
            <div className="flex gap-2"><button className={btnPrimary} disabled={busy || !password}>{t('lock.turn_off')}</button>{cancel}</div>
          </form>
        )}
        {note && <p role={note.ok ? 'status' : 'alert'} className={note.ok ? 'text-emerald-300' : 'text-rose-300'}>{note.text}</p>}
        {on && !form && <>
          <label className="flex flex-wrap items-center gap-3 text-slate-200">{t('lock.after')}
            <select value={minutes} disabled={busy} onChange={(e) => run('minutes', { minutes: Number(e.target.value) })}
              className="bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-sm text-slate-100 focus:outline-none focus:border-sky-500">
              {choices.map((n) => <option key={n} value={n}>{n ? t('lock.minutes', { n }) : t('lock.only_start')}</option>)}
            </select>
          </label>
          <p className="text-[11px] text-slate-500">{t(phone ? 'lock.phone_after_note' : 'lock.after_note')}</p>
          {phone && possible && (
            <label className="flex items-start gap-2.5 cursor-pointer">
              <input type="checkbox" data-lock-biometric className="w-4 h-4 mt-0.5 accent-sky-500" checked={!!biometric} disabled={busy} onChange={() => setBiometric(!biometric)} />
              <span>
                <span className="block text-slate-200">{t('lock.biometric')}</span>
                <span className="block text-[11px] text-slate-500">{t('lock.biometric_note')}</span>
              </span>
            </label>
          )}
          <div className="flex flex-wrap gap-2">
            <button type="button" data-lock-now className={btnPrimary} onClick={() => lock(true)}>{t('lock.now')}</button>
            <button type="button" className={btn} onClick={() => show('password')}>{t('lock.change')}</button>
          </div>
        </>}
        {(on || form === 'on') && (phone ? <p className="text-amber-200/90">{t('lock.phone_forgotten')}</p> : code ? <p>{t('lock.code_there')}</p> : <div className="space-y-2"><p className="text-amber-200/90">{t('lock.code_missing')}</p><CommandLine /></div>)}
        <p className="text-slate-400">{t(phone ? 'lock.phone_honest' : 'lock.honest')}</p>
        <p className="text-slate-400">{t(phone ? 'lock.phone_goes_on' : 'lock.goes_on')}</p>
      </div>
    </Card>
  );
}
