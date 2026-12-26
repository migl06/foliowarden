// Instead of the app while it is locked with a password (lock.js). Knows nothing of the depot.
import { useCallback, useEffect, useRef, useState } from 'react';
import { Fingerprint, Lock } from 'lucide-react';
import { lockState, postLock } from './lock';
import { btnPrimary, CommandLine, PasswordFields, SecretField } from './PasswordFields';
import { t } from './i18n';

const plain = 'w-full rounded-xl px-4 py-3 text-sm font-semibold bg-slate-800 text-slate-200 disabled:opacity-50';

/** The phone has no recovery code: the PC has the data. */
function PhoneForgot({ onError }) {
  const [asked, setAsked] = useState(false);
  const [busy, setBusy] = useState(false);
  const forget = async () => {
    setBusy(true);
    try { await postLock('forget'); } catch { onError(t('phone_key.failed')); setBusy(false); }      // Android ends the app when it is done
  };
  return (
    <div className="space-y-3">
      <p className="text-sm text-slate-300">{t('lock.phone_forgot')}</p>
      {!asked ? <button type="button" className={plain} onClick={() => setAsked(true)}>{t('phone_key.start_over')}</button> : (
        <div className="rounded-xl border border-rose-500/40 p-4 space-y-3">
          <p className="text-sm text-slate-300">{t('lock.phone_forgot_confirm')}</p>
          <button type="button" className={`${plain} !bg-rose-600 !text-white`} disabled={busy} onClick={forget}>{t('phone_key.confirm_button')}</button>
          <button type="button" className={plain} disabled={busy} onClick={() => setAsked(false)}>{t('common.cancel')}</button>
        </div>
      )}
    </div>
  );
}

export default function LockScreen({ onOpen }) {
  const { phone, biometric } = lockState();
  const [password, setPassword] = useState('');
  const [forgot, setForgot] = useState(false);
  const [code, setCode] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const run = async (path, body) => {
    setBusy(true);
    setError('');
    try {
      await postLock(path, body);
      onOpen();
    } catch (e) {
      setError(e.message || t('common.failed'));
      setPassword('');
      setBusy(false);
    }
  };
  const asking = useRef(false), wanted = useRef(!!biometric);
  const recognise = useCallback(async () => {
    if (asking.current) return;
    asking.current = true;
    setError('');
    try {
      const { answer } = await postLock('biometric');
      if (answer === 'ok') onOpen();
      else if (answer !== 'interrupted') wanted.current = false;      // the user wants the password: do not ask again on our own
    } catch (e) {
      wanted.current = false;
      setError(e.message || t('common.failed'));
    }
    asking.current = false;
  }, [onOpen]);
  useEffect(() => {      // the app may have locked in the background, where Android shows no such window
    const ask = () => { if (wanted.current && document.visibilityState === 'visible') recognise(); };
    ask();
    document.addEventListener('visibilitychange', ask);
    return () => document.removeEventListener('visibilitychange', ask);
  }, [recognise]);
  return (
    <main data-locked className="min-h-screen flex items-center justify-center p-6">
      <div className="w-full max-w-sm space-y-4 rounded-2xl border border-slate-800 bg-slate-900/60 p-6">
        <h1 className="flex items-center gap-2.5 text-lg font-semibold"><Lock size={18} className="text-sky-400" />{t('lock.title')}</h1>
        {!forgot ? (
          <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); run('login', { password }); }}>
            <SecretField label={t('lock.password')} value={password} onChange={setPassword} autoComplete="current-password" autoFocus={!biometric} />
            <button className={btnPrimary} disabled={busy || !password}>{t('lock.open')}</button>
            {biometric && <button type="button" onClick={recognise} className={`${plain} flex items-center justify-center gap-2`}><Fingerprint size={18} />{t('lock.biometric')}</button>}
          </form>
        ) : phone ? <PhoneForgot onError={setError} /> : lockState().code ? (
          <div className="space-y-4">
            <p className="text-sm text-slate-300">{t('lock.forgot_code')}</p>
            <label className="block text-sm text-slate-300">{t('key.code_label')}
              <input value={code} onChange={(e) => setCode(e.target.value)} autoComplete="off" spellCheck={false} autoFocus
                className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-800 px-3 py-2 font-mono text-sm text-slate-100 focus:border-sky-500 focus:outline-none" />
            </label>
            <PasswordFields busy={busy || !code} label={t('lock.reset')} onSubmit={(next) => run('reset', { code, password: next })} />
          </div>
        ) : <><p className="text-sm text-slate-300">{t('lock.forgot_command')}</p><CommandLine /></>}
        {error && <p role="alert" className="text-sm text-rose-300">{error}</p>}
        <button type="button" onClick={() => { setForgot(!forgot); setError(''); }} className="text-sm text-slate-400 hover:text-slate-200">
          {forgot ? t('common.back') : t('lock.forgot')}
        </button>
      </div>
    </main>
  );
}
