import { useEffect, useState } from 'react';
import { AlertCircle, CheckCircle2, ChevronRight, Loader2, Lock, QrCode, RefreshCw, Smartphone, Upload } from 'lucide-react';
import { qrSvg as buildQr } from './qr';
import { load as fetchNow, useData } from './cache';
import { Card, inputCls, btnPrimary, btnGhost } from './Views';
import Notifications from './Notifications';
import { SurpriseSettings } from './Surprise';
import AiAccess from './AiAccess';
import AppCard from './AppCard';
import { BackupCard } from './LocalCards';
import { toDeDate, toIsoDate } from './utils';
import { Rich } from './lang';
import { t, date, getChoice, languages, offered, setLanguage } from './i18n';

/* Tab "Settings": broker accounts, devices, notifications, language */
const statusColor = { idle: 'text-slate-400', success: 'text-emerald-400', error: 'text-rose-400' };
const btnSmall = 'px-2.5 py-1.5 rounded-lg text-xs border border-slate-700 text-slate-300 hover:bg-slate-800';

// The time is stored as "dd.mm.yyyy hh:mm", or "Nie" as long as there was none
const when = (v) => (v && v !== 'Nie' ? date(v, 'full') : t('sync.never'));   // i18n-ok

// Rarely needed settings stay folded away until asked for.
function More({ label, children }) {
  return (
    <details className="group mt-3">
      <summary className="inline-flex items-center gap-1 cursor-pointer select-none list-none [&::-webkit-details-marker]:hidden text-xs text-slate-500 hover:text-slate-300">
        <ChevronRight size={13} className="transition-transform group-open:rotate-90" />{label}
      </summary>
      <div className="mt-3 pl-4 border-l border-slate-800 space-y-3">{children}</div>
    </details>
  );
}

function BrokerRow({ title, state, lastSync, action, children }) {
  const busy = ['connecting', 'waiting_for_2fa', 'fetching'].includes(state.status);
  return (
    <div className="py-4 first:pt-0 last:pb-0">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <div className="mr-auto">
          <div className="text-sm font-medium text-slate-100">{title}</div>
          <div className="text-xs text-slate-500 mt-0.5">{t('sync.last', { time: when(lastSync) })}</div>
        </div>
        {action}
      </div>
      {state.status !== 'idle' && state.message && (
        <div className={`flex items-start gap-2 mt-3 text-xs ${statusColor[state.status] || 'text-slate-300'}`}>
          {busy ? <Loader2 size={14} className="animate-spin text-sky-400 shrink-0" /> : state.status === 'error' ? <AlertCircle size={14} className="shrink-0" /> : <CheckCircle2 size={14} className="shrink-0" />}
          {state.message}
        </div>
      )}
      {busy && <div className="h-1 rounded-full bg-slate-800 mt-2 overflow-hidden"><div className="h-full bg-sky-400 transition-all" style={{ width: `${state.progress}%` }} /></div>}
      {children}
    </div>
  );
}

export function PhoneSyncCard() {
  const { data: status } = useData('/api/sync/device/status');
  const [qrSvg, setQrSvg] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [since] = useState(() => Date.now() / 1000);

  const call = async (path, body) => {
    const res = await fetch(`/api/sync/device/${path}`, body === undefined ? undefined
      : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    if (!res.ok) throw new Error(t('sync.server_error', { status: res.status }));
    return res.json();
  };
  const refresh = () => fetchNow('/api/sync/device/status').catch(() => {});
  const act = (fn) => async () => {
    setBusy(true); setError('');
    try { await fn(); } catch (e) { setError(e.message); } finally { setBusy(false); refresh(); }
  };

  useEffect(() => {
    refresh();
    const interval = setInterval(refresh, 1500);
    return () => clearInterval(interval);
  }, []);

  const startPairing = act(async () => setQrSvg(buildQr((await call('pair', {})).qr_data)));
  const cancelPairing = act(async () => { await call('cancel', {}); setQrSvg(''); });
  const answer = (allow) => act(async () => { await call('confirm', { id: status.pending.id, allow }); setQrSvg(''); });
  const pending = status?.pending;
  const showQr = status?.pairing && qrSvg && !pending;
  const timeLeft = status?.expires_in || 0;

  return (
    <Card title={t('sync.phone')}>
      <div className="space-y-4">
        {pending ? (
          <div className="p-4 rounded-xl bg-sky-500/10 border border-sky-500/30 space-y-3">
            <div className="text-sm text-slate-200">
              <Rich k="sync.pair_ask" vars={{ name: pending.name }} />
            </div>
            <div className="text-[11px] text-slate-500 font-mono">{t('sync.device_id', { x: pending.id.slice(0, 10) })}</div>
            <div className="flex gap-2">
              <button onClick={answer(true)} disabled={busy} className={btnPrimary}>{t('sync.pair')}</button>
              <button onClick={answer(false)} disabled={busy} className={btnGhost}>{t('sync.reject')}</button>
            </div>
          </div>
        ) : showQr ? (
          <div className="flex flex-col items-center gap-3">
            <div role="img" aria-label={t('sync.qr_label')} className="w-64 h-64 [&>svg]:w-full [&>svg]:h-full"
              dangerouslySetInnerHTML={{ __html: qrSvg }} />
            <p className="text-xs text-slate-400 text-center">
              {t('sync.qr_hint', { time: `${Math.floor(timeLeft / 60)}:${String(timeLeft % 60).padStart(2, '0')}` })}
            </p>
            <button onClick={cancelPairing} disabled={busy} className={btnGhost}>{t('common.cancel')}</button>
          </div>
        ) : (
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
            <p className="text-sm text-slate-400">
              {status?.paired_at > since ? t('sync.paired')
                : t('sync.pair_note')}
            </p>
            <button onClick={startPairing} disabled={busy} className={`${btnGhost} inline-flex items-center justify-center gap-2 shrink-0`}>
              {busy ? <Loader2 size={15} className="animate-spin" /> : <QrCode size={15} />}
              {t('sync.pair_phone')}
            </button>
          </div>
        )}
        {error && <div className="text-xs text-rose-400">{error}</div>}
        {status?.devices.length > 0 && (
          <label className="flex items-start gap-2.5 cursor-pointer">
            <input type="checkbox" className="w-4 h-4 mt-0.5 accent-sky-500" checked={status.keep_running} disabled={busy}
              onChange={(e) => act(() => call('keep-running', { on: e.target.checked }))()} />
            <span>
              <span className="block text-sm text-slate-200">{t('sync.keep_running')}</span>
              <span className="block text-[11px] text-slate-500">
                {t('sync.keep_running_note')}
              </span>
            </span>
          </label>
        )}
        {status?.devices.length > 0 && (
          <div className="divide-y divide-slate-800 border-t border-slate-800">
            {status.devices.map((d) => (
              <div key={d.id} className="flex items-center gap-3 py-2.5">
                <Smartphone size={16} className="text-slate-500 shrink-0" />
                <div className="mr-auto">
                  <div className="text-sm text-slate-200">{d.name}</div>
                  <div className="text-[11px] text-slate-500">
                    {t('sync.last', { time: when(d.last_sync && d.last_sync * 1000) })}
                  </div>
                </div>
                <button onClick={act(() => call('remove', { id: d.id }))} disabled={busy} className={btnSmall}>{t('common.remove')}</button>
              </div>
            ))}
          </div>
        )}
      </div>
    </Card>
  );
}

/** Translated by a machine and not checked by a native speaker. */
const MACHINE = ['fr', 'es'];

/** The language of the interface, the notifications and the widget. Each device has its own choice; App.jsx reloads on a change. */
function LanguageCard() {
  const [choice, setChosen] = useState(getChoice);
  const [error, setError] = useState('');
  const own = languages().find(([code]) => code === offered(navigator.language))[1];
  const pick = async (code) => {
    setError('');
    try { await setLanguage(code); setChosen(code); } catch { setError(t('common.save_failed')); }
  };
  return (
    <Card title={t('language.title')}>
      <div className="space-y-2" role="radiogroup" aria-label={t('language.title')}>
        {[['auto', t('language.auto', { name: own })], ...languages()].map(([code, name]) => (
          <label key={code} className="flex items-center gap-2.5 text-sm text-slate-200 cursor-pointer">
            <input type="radio" name="language" className="w-4 h-4 accent-sky-500" checked={choice === code} onChange={() => pick(code)} />{name}
            {MACHINE.includes(code) && <span className="text-[11px] text-slate-500">{t('language.machine')}</span>}
          </label>
        ))}
      </div>
      <p className="text-[11px] text-slate-500 mt-3">{t('language.note')}</p>
      {error && <div className="text-xs text-rose-400 mt-2">{error}</div>}
    </Card>
  );
}

export function SyncView({ page, onPage, ...props }) {
  const phone = props.settings.local_mode;
  return (
    <div className={`${phone ? 'max-w-2xl' : 'max-w-3xl'} mx-auto space-y-4`}>
      <div className="flex flex-wrap gap-1.5" role="tablist">
        {[['depots', phone ? t('sync.tab_phone') : t('sync.tab_depots')], ['notify', t('sync.tab_notify')], ['surprise', t('sync.tab_surprise')], ['language', t('language.title')], ...(phone ? [] : [['ai', t('sync.tab_ai')]])].map(([id, label]) => (
          <button key={id} role="tab" aria-selected={page === id} onClick={() => onPage(id)}
            className={`px-3.5 py-1.5 rounded-full text-sm border ${page === id ? 'bg-sky-500/15 border-sky-500/40 text-sky-200' : 'border-slate-800 text-slate-400 hover:bg-slate-800'}`}>{label}</button>
        ))}
      </div>
      {page === 'notify' ? <Notifications phone={phone} />
        : page === 'surprise' ? <SurpriseSettings />
        : page === 'language' ? <LanguageCard />
        : page === 'ai' && !phone ? <AiAccess />
        : phone ? <BackupCard reloadAll={props.reloadAll} /> : <PcSyncView {...props} />}
    </div>
  );
}

function PcSyncView({ sync, settings, logs, reloadAll, setSettings }) {
  const [login, setLogin] = useState({ broker: null, user: '', pin: '' });
  const [postboxFrom, setPostboxFrom] = useState(toIsoDate(settings.mb_postbox_from || '01.01.2020'));
  const [code, setCode] = useState('');
  const [ingCode, setIngCode] = useState('');
  const [uploadingPdf, setUploadingPdf] = useState(false);
  const [pdfStatus, setPdfStatus] = useState(null);

  useEffect(() => { if (settings.mb_postbox_from) setPostboxFrom(toIsoDate(settings.mb_postbox_from)); }, [settings.mb_postbox_from]);

  const post = (url, body) => fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined });

  const handlePdfUpload = async (e) => {
    const files = e.target.files;
    if (!files || !files.length) return;
    setUploadingPdf(true);
    setPdfStatus(null);
    const fd = new FormData();
    for (let i = 0; i < files.length; i++) {
      fd.append('files', files[i]);
    }
    try {
      const res = await fetch('/api/transactions/upload-pdf', {
        method: 'POST',
        body: fd,
      });
      const data = await res.json();
      if (res.ok && data.success) {
        setPdfStatus({ type: 'success', text: data.message });
        reloadAll(false);
      } else {
        setPdfStatus({ type: 'error', text: data.message || t('sync.pdf_failed') });
      }
    } catch {
      setPdfStatus({ type: 'error', text: t('sync.pdf_network') });
    } finally {
      setUploadingPdf(false);
    }
  };

  const start = async (e) => {
    e.preventDefault();
    const { broker, user, pin } = login;
    if (!user.trim() || !pin.trim()) return;
    const body = { user: user.trim(), pin: pin.trim(), ...(broker === 'tp' ? { postbox_from: toDeDate(postboxFrom) } : {}) };
    setLogin({ broker: null, user: '', pin: '' });
    await post(broker === 'tp' ? '/api/sync/musterbroker/trigger' : '/api/sync/bank/trigger', body);
    reloadAll(false);
  };
  const preset = (iso) => setPostboxFrom(iso);
  const today = new Date();
  const iso = (d) => d.toISOString().slice(0, 10);
  const saveMode = async (mode) => {
    const next = { ...settings, sync_mode: mode };
    setSettings(next);
    await post('/api/settings', { sync_mode: mode });
  };

  return (
    <div className="space-y-4">
      <Card title={t('sync.depots')}>
      <div className="divide-y divide-slate-800">
      <BrokerRow title="musterbroker" state={sync.musterbroker} lastSync={settings.mb_last_sync}
        action={sync.musterbroker.status === 'connecting' ? (
          <button type="button" className={btnGhost} onClick={() => post('/api/sync/musterbroker/cancel')}>{t('common.cancel')}</button>
        ) : sync.musterbroker.status !== 'waiting_for_2fa' && (
          <button className={btnGhost} disabled={sync.musterbroker.status === 'fetching'}
            onClick={() => setLogin({ broker: 'tp', user: '', pin: '' })}>
            <RefreshCw size={14} className="inline mr-1.5" />{t('sync.start')}
          </button>
        )}>
        {sync.musterbroker.status === 'waiting_for_2fa' && (
          <form onSubmit={async (e) => { e.preventDefault(); if (!code) return; await post('/api/sync/musterbroker/submit-2fa', { code }); setCode(''); }} className="space-y-3 mt-3">
            <div className="text-sm text-slate-300">{sync.musterbroker.challenge_prompt}</div>
            <div className="flex flex-wrap gap-2"><input autoFocus className={`${inputCls} flex-1 tracking-widest`} inputMode="numeric" placeholder={t('sync.sms_tan')} value={code} onChange={(e) => setCode(e.target.value)} /><button className={btnPrimary}>{t('sync.confirm')}</button>
              <button type="button" className={btnGhost} onClick={() => post('/api/sync/musterbroker/cancel')}>{t('common.cancel')}</button></div>
          </form>
        )}
        <More label={t('sync.more')}>
          <div>
            <div className="text-xs text-slate-400 mb-2">{t('sync.postbox_from')}</div>
            <div className="flex flex-wrap gap-2 items-center">
              <input type="date" className={inputCls} value={postboxFrom} max={iso(today)} onChange={(e) => setPostboxFrom(e.target.value)} />
              {[[t('sync.days', { n: 30 }), 30], [t('sync.days', { n: 90 }), 90], [t('sync.year'), 365]].map(([l, d]) => (
                <button key={l} type="button" className={btnSmall} onClick={() => preset(iso(new Date(Date.now() - d * 864e5)))}>{l}</button>
              ))}
              <button type="button" className={btnSmall} onClick={() => preset('2020-01-01')}>{t('sync.everything')}</button>
            </div>
            <p className="text-[11px] text-slate-500 mt-2">{t('sync.postbox_note')}</p>
          </div>
        </More>
      </BrokerRow>

      <BrokerRow title={t('sync.bank_title')} state={sync.bank} lastSync={settings.bank_last_sync}
        action={sync.bank.status !== 'waiting_for_2fa' && (
          <button className={btnGhost} disabled={['connecting', 'fetching'].includes(sync.bank.status)}
            onClick={() => setLogin({ broker: 'bank', user: settings.bank_user || '', pin: '' })}>
            <RefreshCw size={14} className="inline mr-1.5" />{t('sync.start')}
          </button>
        )}>
        {sync.bank.status === 'waiting_for_2fa' && (
          <div className="mt-3">
          {
sync.bank.challenge_type === 'CODE_INPUT' ? (
            <form onSubmit={async (e) => { e.preventDefault(); if (!ingCode) return; await post('/api/sync/bank/submit-2fa', { code: ingCode }); setIngCode(''); reloadAll(false); }} className="space-y-3">
              <div className="text-sm text-slate-300">{sync.bank.challenge_prompt || t('sync.enter_tan')}</div>
              <div className="flex gap-2">
                <input autoFocus className={`${inputCls} flex-1 tracking-widest`} placeholder={t('sync.tan_code')} value={ingCode} onChange={(e) => setIngCode(e.target.value)} />
                <button className={btnPrimary}>{t('sync.confirm')}</button>
                <button type="button" className={btnGhost} onClick={async () => { await post('/api/sync/bank/cancel'); reloadAll(false); }}>{t('common.cancel')}</button>
              </div>
            </form>
          ) : (
            <div className="space-y-3">
              <div className="rounded-xl bg-sky-500/10 border border-sky-500/25 p-3.5 flex items-start gap-3">
                <Smartphone size={22} className="text-sky-400 shrink-0 mt-0.5 animate-pulse" />
                <div>
                  <div className="text-sm font-semibold text-sky-200">{t('sync.bank_approve')}</div>
                  <div className="text-xs text-sky-300/80 mt-1 leading-relaxed">
                    {sync.bank.challenge_prompt || t('sync.bank_approve_note')}
                  </div>
                </div>
              </div>
              <div className="flex gap-2">
                <button
                  type="button"
                  className={btnPrimary}
                  onClick={async () => { await post('/api/sync/bank/confirm-2fa'); reloadAll(false); }}
                >
                  <CheckCircle2 size={15} className="inline mr-1.5" />{t('sync.bank_approved')}
                </button>
                <button
                  type="button"
                  className={btnGhost}
                  onClick={async () => { await post('/api/sync/bank/cancel'); reloadAll(false); }}
                >
                  {t('common.cancel')}
                </button>
              </div>
            </div>
          )}
          </div>
        )}
        <More label={t('sync.bank_pdf')}>
          <p className="text-[11px] text-slate-500">{t('sync.bank_pdf_note')}</p>
              <div className="flex items-center gap-2">
                <input
                  type="file"
                  multiple
                  accept=".pdf,application/pdf"
                  className="hidden"
                  id="sync-bank-pdf-upload"
                  onChange={handlePdfUpload}
                />
                <label
                  htmlFor="sync-bank-pdf-upload"
                  className="cursor-pointer inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold border border-slate-700 text-slate-300 hover:bg-slate-800 transition-colors"
                >
                  {uploadingPdf ? <Loader2 size={13} className="animate-spin" /> : <Upload size={13} />}
                  {uploadingPdf ? t('sync.pdf_importing') : t('sync.pdf_upload')}
                </label>
              </div>
              {pdfStatus && (
                <div className={`mt-2.5 p-2 rounded-lg text-[11px] flex items-center gap-1.5 ${
                  pdfStatus.type === 'success' ? 'bg-emerald-500/15 text-emerald-300 border border-emerald-500/20' : 'bg-rose-500/15 text-rose-300 border border-rose-500/20'
                }`}>
                  {pdfStatus.type === 'success' ? <CheckCircle2 size={13} /> : <AlertCircle size={13} />}
                  <span>{pdfStatus.text}</span>
                </div>
              )}
        </More>
      </BrokerRow>

      </div>
      </Card>

      <PhoneSyncCard />

      <Card title={t('sync.prices')}>
        <div className="flex flex-wrap gap-2">
          {[['manual', t('sync.mode_manual')], ['15m', t('sync.mode_15m')], ['1h', t('sync.mode_1h')], ['4h', t('sync.mode_4h')]].map(([k, l]) => (
            <button key={k} onClick={() => saveMode(k)} className={`px-3 py-1.5 rounded-lg text-sm border ${settings.sync_mode === k ? 'bg-sky-500/15 border-sky-500/40 text-sky-200' : 'border-slate-700 text-slate-400 hover:bg-slate-800'}`}>{l}</button>
          ))}
        </div>
      </Card>

      <AppCard Card={Card} />

      {login.broker && (
        <div className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4 pt-[max(1rem,env(safe-area-inset-top))]" onClick={() => setLogin({ broker: null, user: '', pin: '' })}>
          <form onSubmit={start} onClick={(e) => e.stopPropagation()} className="w-full max-w-sm rounded-2xl bg-slate-900 border border-slate-700 p-6 space-y-4">
            <h3 className="font-semibold flex items-center gap-2"><Lock size={16} className="text-sky-400" />{t('sync.login', { broker: login.broker === 'tp' ? 'musterbroker' : 'Beispielbank' })}</h3>
            <label className="block text-xs text-slate-400">{login.broker === 'tp' ? t('sync.mobile') : t('sync.bank_user')}
              <input autoFocus autoComplete={login.broker === 'tp' ? 'tel' : 'username'} name={`${login.broker}-user`} className={`${inputCls} w-full mt-1`} placeholder={login.broker === 'tp' ? t('sync.phone_example') : t('sync.bank_user_example')} value={login.user} onChange={(e) => setLogin({ ...login, user: e.target.value })} /></label>
            <label className="block text-xs text-slate-400">{login.broker === 'tp' ? t('sync.pin') : t('sync.bank_pin')}
              <input type="password" className={`${inputCls} w-full mt-1`} placeholder="••••••" value={login.pin} onChange={(e) => setLogin({ ...login, pin: e.target.value })} /></label>
            <p className="text-[11px] text-slate-500">{login.broker === 'tp' ? t('sync.pin_note_tp') : t('sync.pin_note_ing')}</p>
            <div className="flex gap-2 justify-end"><button type="button" className={btnGhost} onClick={() => setLogin({ broker: null, user: '', pin: '' })}>{t('common.cancel')}</button><button className={btnPrimary}>{t('sync.begin')}</button></div>
          </form>
        </div>
      )}
    </div>
  );
}
