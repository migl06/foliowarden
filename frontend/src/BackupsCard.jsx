import { useEffect, useRef, useState } from 'react';
import { load, put, useData } from './cache';
import { btnPrimary, SecretField } from './PasswordFields';
import { Placeholder } from './Placeholder';
import { send } from './send';
import { date, number, t } from './i18n';

const URL = '/api/backups';
const SHOWN = 8;
const POLL_MS = 2000;
const btn = 'px-3 py-1.5 rounded-lg text-sm border border-slate-700 text-slate-200 hover:bg-slate-800 disabled:opacity-40';

// the names the server gives its backups
const REASONS = {
  auto: () => t('backups.reason_auto'), manuell: () => t('backups.reason_manuell'), 'vor-restore': () => t('backups.reason_restore'),
  'vor-sync': () => t('backups.reason_sync'), 'vor-loeschen': () => t('backups.reason_delete'), 'vor-runde': () => t('backups.reason_round'),
  'vor-sim-start': () => t('backups.reason_sim'), 'vor-sim-ende': () => t('backups.reason_sim'), 'vor-sim-regeln': () => t('backups.reason_sim'),
  'vor-umbau-positionen': () => t('backups.reason_update'), 'vor-verschluesselung': () => t('backups.reason_crypt'),
  'vor-entschluesselung': () => t('backups.reason_crypt'), verschluesselt: () => t('backups.reason_crypt'), entschluesselt: () => t('backups.reason_crypt'),
};
const reason = (b) => (Object.hasOwn(REASONS, b.reason) ? REASONS[b.reason]() : b.reason);
const size = (bytes) => (bytes < 1e6 ? `${number(Math.max(1, bytes / 1e3), 0)} KB` : `${number(bytes / 1e6, 1)} MB`);
const content = (n) => (n.transactions == null ? t('backups.unknown_count')
  : `${t('backups.bookings', { n: n.transactions })}, ${t('backups.positions', { n: n.positions })}`);

/** PC only: the backups of the database, putting one back, and a second place for copies. */
export default function BackupsCard({ Card }) {
  const { data, error } = useData(URL);
  const [all, setAll] = useState(false);
  const [busy, setBusy] = useState('');       // 'make', or the file being checked
  const [note, setNote] = useState(null);     // {file, ok, text}
  const [ask, setAsk] = useState(null);       // the checked backup to put back

  const running = !!data?.place?.running;
  useEffect(() => {
    if (!running) return undefined;
    const timer = setInterval(() => load(URL).catch(() => {}), POLL_MS);
    return () => clearInterval(timer);
  }, [running]);

  if (!data?.backups) return <Card title={t('backups.title')}>{error ? <p className="text-sm text-slate-500">{t('common.failed')}</p> : <Placeholder h={240} />}</Card>;

  const run = async (what, job) => {
    setBusy(what);
    setNote(null);
    try { await job(); } catch (e) { setNote({ file: what, text: e.message }); }
    setBusy('');
  };
  const make = () => run('make', async () => {
    put(URL, await send(URL));
    setNote({ file: 'make', ok: true, text: t('backups.made') });
  });
  // also before putting it back: the question then names what is really in it
  const check = (b, then) => run(b.file, async () => {
    const found = await send(`${URL}/check`, { file: b.file });
    if (found.problems.length) setNote({ file: b.file, text: found.problems.join(' ') });
    else if (then) then({ ...b, ...found });
    else setNote({ file: b.file, ok: true, text: `${t('backups.intact')} ${content(found)}` });
  });
  const shownNote = (file) => note?.file === file && (
    <p role={note.ok ? 'status' : 'alert'} className={`text-sm mt-2 break-words ${note.ok ? 'text-emerald-300' : 'text-rose-300'}`}>{note.text}</p>
  );

  return (
    <>
      <Card title={t('backups.title')}>
        <p className="text-sm text-slate-400">{t('backups.note')}</p>
        <button type="button" data-backup-make className={`mt-3 ${btnPrimary}`} disabled={!!busy} onClick={make}>{t(busy === 'make' ? 'backups.making' : 'backups.make')}</button>
        {shownNote('make')}
        {!data.backups.length && <p className="mt-3 text-sm text-slate-500">{t('backups.none')}</p>}
        <ul className="mt-3 divide-y divide-slate-800">
          {data.backups.slice(0, all ? undefined : SHOWN).map((b) => (
            <li key={b.file} data-backup={b.file} className="py-2.5">
              <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
                <div className="flex-1 min-w-[12rem]">
                  <p className="text-sm text-slate-200">{date(b.time, 'full')} <span className="text-slate-400">· {reason(b)}</span></p>
                  <p className="text-xs text-slate-500">{content(b)} · {size(b.size)}</p>
                  {b.suspect && <p className="text-xs text-amber-300">{t('backups.suspect')}</p>}
                </div>
                <div className="flex gap-2">
                  <button type="button" className={btn} disabled={!!busy} onClick={() => check(b)}>{t(busy === b.file ? 'backups.checking' : 'backups.check')}</button>
                  <button type="button" className={btn} disabled={!!busy} onClick={() => check(b, setAsk)}>{t('backups.put_back')}</button>
                </div>
              </div>
              {shownNote(b.file)}
            </li>
          ))}
        </ul>
        {data.backups.length > SHOWN && (
          <button type="button" className="mt-2 text-sm text-sky-300 hover:text-sky-200" onClick={() => setAll(!all)}>{t(all ? 'common.show_less' : 'common.show_more')} ({data.backups.length})</button>
        )}
      </Card>
      <PlaceCard Card={Card} place={data.place} />
      {ask && <RestoreDialog backup={ask} now={data.now} withPassword={data.password} onClose={() => { setAsk(null); load(URL).catch(() => {}); }} />}
    </>
  );
}

/** Names today's state and the one afterwards. Stays open while the server is busy, then the app loads anew. */
function RestoreDialog({ backup, now, withPassword, onClose }) {
  const [password, setPassword] = useState('');
  const [state, setState] = useState('');     // 'working' or 'done'
  const [error, setError] = useState('');
  const box = useRef(null);
  useEffect(() => { box.current.showModal(); }, []);

  const restore = async (e) => {
    e.preventDefault();
    setState('working');
    setError('');
    try {
      await send(`${URL}/restore`, { file: backup.file, ...(withPassword ? { password } : {}) });
      setState('done');
      setTimeout(() => location.reload(), 1200);
    } catch (err) {
      setError(err.message);
      setPassword('');
      setState('');
    }
  };
  const row = (label, when, numbers) => (
    <div className="flex gap-3"><dt className="w-20 shrink-0 text-slate-400">{label}</dt><dd>{when && <span className="block">{when}</span>}{content(numbers)}</dd></div>
  );
  return (
    <dialog ref={box} data-backup-ask onCancel={(e) => { e.preventDefault(); if (!state) onClose(); }} aria-label={t('backups.ask')}
      className="fade-up m-auto w-[min(92vw,28rem)] rounded-2xl border border-slate-700 bg-slate-900 p-5 text-slate-100 shadow-2xl shadow-black/60 backdrop:bg-black/70">
      <form onSubmit={restore}>
        <h2 className="text-base font-semibold">{t('backups.ask')}</h2>
        <dl className="mt-3 space-y-2 text-sm">
          {row(t('backups.ask_now'), '', now)}
          {row(t('backups.ask_then'), date(backup.time, 'full'), backup)}
        </dl>
        <p className="mt-3 text-sm leading-relaxed text-slate-300">{t('backups.ask_note')}</p>
        {now.sim > backup.sim && <p className="mt-3 text-sm text-amber-300">{t('backups.ask_sim', { now: now.sim, then: backup.sim })}</p>}
        {withPassword && <div className="mt-3"><SecretField label={t('lock.password')} value={password} onChange={setPassword} autoComplete="current-password" autoFocus /></div>}
        {error && <p role="alert" className="mt-3 text-sm text-rose-300 break-words">{error}</p>}
        {state && <p role="status" className={`mt-3 text-sm ${state === 'done' ? 'text-emerald-300' : 'text-sky-300'}`}>{t(`backups.${state}`)}</p>}
        <div className="mt-5 flex justify-end gap-2">
          <button type="button" disabled={!!state} onClick={onClose} className="px-4 py-2 rounded-xl text-sm border border-slate-700 text-slate-300 hover:bg-slate-800 disabled:opacity-40">{t('common.cancel')}</button>
          <button disabled={!!state || (withPassword && !password)} className="px-4 py-2 rounded-xl text-sm font-medium bg-rose-500 hover:bg-rose-400 text-white disabled:opacity-40">{t('backups.put_back')}</button>
        </div>
      </form>
    </dialog>
  );
}

const LACKS = { demo: () => t('backups.lacks_demo'), plain: () => t('backups.lacks_plain'), code: () => t('backups.lacks_code') };

function PlaceCard({ Card, place }) {
  const [folder, setFolder] = useState(place.folder || '');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const save = async (to) => {
    setBusy(true);
    setError('');
    try {
      const view = await send(`${URL}/place`, { folder: to });
      put(URL, view);
      setFolder(view.place.folder || '');
    } catch (e) { setError(e.message); }
    setBusy(false);
  };
  const warn = 'text-amber-300 break-words';
  return (
    <Card title={t('backups.place_title')}>
      <div className="space-y-3 text-sm text-slate-300">
        <p className="text-slate-400">{t('backups.place_note')}</p>
        {place.missing && <p data-place-missing={place.missing} className={warn}>{LACKS[place.missing]()}</p>}
        {(!place.missing || place.folder) && (
          <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); save(folder); }}>
            <label className="block">{t('backups.place_folder')}
              <input value={folder} onChange={(e) => setFolder(e.target.value)} disabled={!!place.missing} spellCheck={false} autoCapitalize="off"
                className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-800 px-3 py-2 text-sm text-slate-100 focus:border-sky-500 focus:outline-none disabled:opacity-50" />
            </label>
            <div className="flex flex-wrap gap-2">
              <button className={btnPrimary} disabled={busy || !!place.missing || !folder.trim() || folder.trim() === place.folder}>{t('common.save')}</button>
              {place.folder && <button type="button" className={btn} disabled={busy} onClick={() => save('')}>{t('backups.place_off')}</button>}
            </div>
          </form>
        )}
        {error && <p role="alert" className="text-rose-300 break-words">{error}</p>}
        {place.folder && <>
          <p data-place-last>{place.running ? t('backups.place_running') : place.last ? t('backups.place_last', { time: date(place.last, 'full') }) : t('backups.place_never')}</p>
          {place.problem && <p role="alert" className={warn}>{place.problem}</p>}
          {place.stale && <p role="alert" data-place-stale className={warn}>{t('backups.place_stale')}</p>}
          {place.same_disk && <p className={warn}>{t('backups.place_same')}</p>}
        </>}
        {!place.missing && <p className="text-xs text-slate-500">{t('backups.place_key')}</p>}
      </div>
    </Card>
  );
}
