import { useId, useState } from 'react';
import { t } from './i18n';
import { pcCommand } from './pcCommand';

export const btnPrimary = 'px-4 py-2 rounded-xl text-sm font-medium bg-sky-500 hover:bg-sky-400 text-slate-950 disabled:opacity-40';

export function SecretField({ label, value, onChange, ...input }) {
  const id = useId();
  return (
    <div>
      <label htmlFor={id} className="block text-sm text-slate-300">{label}</label>
      <input id={id} type="password" value={value} onChange={(e) => onChange(e.target.value)} {...input}
        className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-800 px-3 py-2 text-sm text-slate-100 focus:border-sky-500 focus:outline-none" />
    </div>
  );
}

/** A new password, typed twice; withOld asks for the current one first. onSubmit(password, old) */
export function PasswordFields({ withOld, busy, label, onSubmit, children }) {
  const [old, setOld] = useState('');
  const [first, setFirst] = useState('');
  const [second, setSecond] = useState('');
  const differ = !!second && first !== second;
  return (
    <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); onSubmit(first, old); }}>
      {withOld && <SecretField label={t('lock.old')} value={old} onChange={setOld} autoComplete="current-password" autoFocus />}
      <SecretField label={t('lock.new')} value={first} onChange={setFirst} autoComplete="new-password" />
      <SecretField label={t('lock.repeat')} value={second} onChange={setSecond} autoComplete="new-password" />
      {differ && <p className="text-sm text-amber-300">{t('lock.differ')}</p>}
      <div className="flex gap-2"><button className={btnPrimary} disabled={busy || !first || first !== second || (withOld && !old)}>{label}</button>{children}</div>
    </form>
  );
}

const RESET = pcCommand('reset');

export const CommandLine = () => (
  <p className="rounded-lg border border-slate-700 bg-slate-800 px-3 py-2 font-mono text-xs text-slate-200 select-all">{RESET}</p>
);
