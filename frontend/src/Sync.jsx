import { useEffect, useState, useSyncExternalStore } from 'react';
import { FileText, Loader2, QrCode, Smartphone, Tablet } from 'lucide-react';
import { qrSvg as buildQr } from './qr';
import { load as fetchNow, useData } from './cache';
import { Card, Switch, btnPrimary, btnGhost } from './Views';
import { BrokersCard } from './plugins/Brokers';
import { Shop } from './plugins/Shop';
import { BackupCard } from './LocalCards';
import { Rich } from './lang';
import { lockState, subscribeLock } from './lock';
import { attempt, send } from './send';
import { t, date } from './i18n';

/* Tab "Sync": broker accounts, the phone or backups, and how often prices are fetched */
const btnSmall = 'px-2.5 py-1.5 rounded-lg text-xs border border-slate-700 text-slate-300 hover:bg-slate-800';

// The time is stored as "dd.mm.yyyy hh:mm", or "Nie" as long as there was none
const when = (v) => (v && v !== 'Nie' ? date(v, 'full') : t('sync.never'));   // i18n-ok

const OS = { android: 'Android', ios: 'iOS', ipados: 'iPadOS' };   // i18n-ok
// Older app versions send neither name nor system
const deviceName = (d) => `${d.name || t('sync.device')}${OS[d.os] ? ` (${OS[d.os]})` : ''}`;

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
              <Rich k="sync.pair_ask" vars={{ name: deviceName(pending) }} />
            </div>
            <div className="text-[11px] text-slate-500 font-mono">{t('sync.device_id', { x: pending.id.slice(0, 10) })}</div>
            <div className="flex gap-2">
              <button onClick={answer(true)} disabled={busy} className={btnPrimary}>{t('sync.pair')}</button>
              <button onClick={answer(false)} disabled={busy} className={btnGhost}>{t('sync.reject')}</button>
            </div>
          </div>
        ) : showQr ? (
          <div className="flex flex-col items-center gap-3">
            <div role="img" aria-label={t('sync.qr_label')} className="w-72 h-72 [&>svg]:w-full [&>svg]:h-full"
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
          <div className="flex items-center justify-between gap-4">
            <div>
              <div className="text-sm text-slate-200">{t('sync.keep_running')}</div>
              <div className="text-[11px] text-slate-500">{t('sync.keep_running_note')}</div>
            </div>
            <Switch on={status.keep_running} disabled={busy} label={t('sync.keep_running')}
              onClick={act(() => call('keep-running', { on: !status.keep_running }))} />
          </div>
        )}
        {status?.devices.length > 0 && (
          <div className="divide-y divide-slate-800 border-t border-slate-800">
            {status.devices.map((d) => {
              const Icon = d.form === 'tablet' ? Tablet : Smartphone;
              return (
              <div key={d.id} className="flex items-center gap-3 py-2.5">
                <Icon size={16} className="text-slate-500 shrink-0" />
                <div className="mr-auto">
                  <div className="text-sm text-slate-200">{deviceName(d)}</div>
                  <div className="text-[11px] text-slate-500">
                    {t('sync.last', { time: when(d.last_sync && d.last_sync * 1000) })}
                  </div>
                </div>
                <button onClick={act(() => call('remove', { id: d.id }))} disabled={busy} className={btnSmall}>{t('common.remove')}</button>
              </div>
              );
            })}
          </div>
        )}
      </div>
    </Card>
  );
}

/** PC only, the phone keeps no copy of the PDFs. The server opens encrypted ones, the file itself would not show anything. */
function DocumentsCard() {
  const { data } = useData('/api/documents');
  const [all, setAll] = useState(false);
  const [shown, setShown] = useState(null);
  // with a password the PDF opens inside the app: a tab of its own would stay open when the app locks
  const locks = useSyncExternalStore(subscribeLock, lockState).on;
  const Open = locks ? 'button' : 'a';
  const address = (name) => `/api/documents/open?name=${encodeURIComponent(name)}`;
  const list = data?.documents || [];
  if (!list.length) return null;
  return (
    <Card title={t('docs.title')}>
      <p className="text-xs text-slate-400 mb-3">{t('docs.note')}</p>
      <ul className="divide-y divide-slate-800">
        {(all ? list : list.slice(0, 5)).map((d) => (
          <li key={d.name}>
            <Open {...(locks ? { type: 'button', onClick: () => setShown(d.name) } : { href: address(d.name), target: '_blank', rel: 'noreferrer' })} data-document
              className="w-full text-left flex items-center gap-3 py-2.5 text-sm text-slate-200 hover:text-sky-300">
              <FileText size={16} className="shrink-0 text-slate-500" />
              <span className="mr-auto min-w-0 break-words">{d.name.split('/').pop()}</span>
              <span className="shrink-0 text-[11px] text-slate-500">{date(d.time * 1000, 'full')}</span>
            </Open>
          </li>
        ))}
      </ul>
      {list.length > 5 && <button type="button" onClick={() => setAll(!all)} className={`${btnSmall} mt-3`}>{all ? t('common.less') : t('common.show_more')}</button>}
      {shown && (
        <dialog ref={(el) => { if (el && !el.open) el.showModal(); }} onClose={() => setShown(null)} aria-label={shown}
          className="m-auto h-[92vh] w-[min(94vw,64rem)] rounded-2xl border border-slate-700 bg-slate-900 p-3 text-slate-100 backdrop:bg-black/70">
          <div className="flex h-full flex-col gap-3">
            <div className="flex items-center gap-3 text-sm"><span className="mr-auto min-w-0 truncate">{shown.split('/').pop()}</span>
              <button type="button" onClick={() => setShown(null)} className={btnSmall}>{t('common.close')}</button></div>
            <iframe title={shown} src={address(shown)} className="min-h-0 w-full flex-1 rounded-lg bg-white" />
          </div>
        </dialog>
      )}
    </Card>
  );
}

export function SyncView(props) {
  const [shop, setShop] = useState(false);
  const phone = props.settings.local_mode;
  if (shop) return <Shop onClose={() => setShop(false)} />;
  return (
    <div className={`${phone ? 'max-w-2xl' : 'max-w-3xl'} mx-auto space-y-4`}>
      <BrokersCard onShop={() => setShop(true)} />
      {phone ? <BackupCard reloadAll={props.reloadAll} /> : <><DocumentsCard /><PhoneSyncCard /><PricesCard {...props} /></>}
    </div>
  );
}

function PricesCard({ settings, setSettings }) {
  const saveMode = async (mode) => {
    const before = settings.sync_mode;
    setSettings((s) => ({ ...s, sync_mode: mode }));
    if (await attempt(() => send('/api/settings', { sync_mode: mode }))) return;
    const real = await send('/api/settings', undefined, { method: 'GET' }).catch(() => ({ sync_mode: before }));
    setSettings((s) => ({ ...s, ...real }));
  };
  return (
    <Card title={t('sync.prices')}>
      <p className="text-xs text-slate-400 mb-3">{t('sync.prices_note')}</p>
      <div className="flex flex-wrap gap-2">
        {[['manual', t('sync.mode_manual')], ['15m', t('sync.mode_15m')], ['1h', t('sync.mode_1h')], ['4h', t('sync.mode_4h')]].map(([k, l]) => (
          <button key={k} onClick={() => saveMode(k)} className={`px-3 py-1.5 rounded-lg text-sm border ${settings.sync_mode === k ? 'bg-sky-500/15 border-sky-500/40 text-sky-200' : 'border-slate-700 text-slate-400 hover:bg-slate-800'}`}>{l}</button>
        ))}
      </div>
    </Card>
  );
}
