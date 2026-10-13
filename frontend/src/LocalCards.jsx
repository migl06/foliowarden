import { useState } from 'react';
import { Database, Download, Upload, Loader2, MonitorSmartphone } from 'lucide-react';

const post = (url, body) => fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined }).then(async (r) => {
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.detail || d.message || `Fehler ${r.status}`);
  return d;
});

/** Phone version: data lives on the device – backup, restore and one-time import from the PC. */
export function BackupCard({ reloadAll }) {
  const [busy, setBusy] = useState(null);
  const [msg, setMsg] = useState(null);
  const [pcUrl, setPcUrl] = useState(() => localStorage.getItem('depot.pcUrl') || '');
  const run = async (key, fn) => {
    setBusy(key); setMsg(null);
    try { const r = await fn(); setMsg({ ok: true, text: r.message || 'Erledigt' }); reloadAll?.(); } catch (e) { setMsg({ ok: false, text: e.message }); } finally { setBusy(null); }
  };
  const importFile = (e) => {
    const f = e.target.files?.[0];
    if (!f) return;
    run('file', async () => post('/api/backup/import', JSON.parse(await f.text())));
    e.target.value = '';
  };
  const btn = 'inline-flex items-center gap-1.5 px-3 py-2 rounded-xl text-xs font-semibold border border-slate-700 text-slate-200 hover:bg-slate-800 disabled:opacity-50';
  return (
    <div className="rounded-2xl border border-slate-800 bg-slate-900/60 p-5 space-y-4">
      <h3 className="text-sm font-semibold text-slate-200 flex items-center gap-2"><Database size={16} className="text-sky-400" />Daten &amp; Sicherung</h3>
      <p className="text-[11px] text-slate-500 leading-relaxed">Alle Daten liegen nur auf diesem Handy – kein Server, kein PC nötig. Lege ab und zu eine Sicherung an (landet im Download-Ordner), damit beim Handywechsel nichts verloren geht.</p>
      <div className="flex flex-wrap gap-2">
        <button className={btn} disabled={!!busy} onClick={() => run('save', () => post('/api/backup/save-file'))}>{busy === 'save' ? <Loader2 size={13} className="animate-spin" /> : <Download size={13} />}Sicherung speichern</button>
        <input id="backup-file" type="file" accept=".json,application/json" className="hidden" onChange={importFile} />
        <label htmlFor="backup-file" className={`${btn} cursor-pointer`}>{busy === 'file' ? <Loader2 size={13} className="animate-spin" /> : <Upload size={13} />}Sicherung laden</label>
      </div>
      <div className="rounded-xl bg-slate-950/50 border border-slate-800 p-3 space-y-2">
        <div className="text-xs text-slate-300 font-medium flex items-center gap-1.5"><MonitorSmartphone size={13} />Einmalig vom PC übernehmen</div>
        <p className="text-[11px] text-slate-500">Nur nötig für den Umzug: PC-Version starten, Handy im selben WLAN, Adresse des PCs eintragen. Ersetzt die Daten auf dem Handy.</p>
        <div className="flex gap-2">
          <input className="bg-slate-800 border border-slate-700 rounded-lg px-2.5 py-1.5 text-sm text-slate-100 flex-1 min-w-0" placeholder="z. B. 192.168.178.20:8642" value={pcUrl} onChange={(e) => setPcUrl(e.target.value)} />
          <button className={btn} disabled={!!busy || !pcUrl.trim()} onClick={() => { localStorage.setItem('depot.pcUrl', pcUrl.trim()); run('pc', () => post('/api/backup/import-url', { url: pcUrl.trim() })); }}>
            {busy === 'pc' ? <Loader2 size={13} className="animate-spin" /> : <Download size={13} />}Übernehmen
          </button>
        </div>
      </div>
      {msg && <div className={`text-xs ${msg.ok ? 'text-emerald-300' : 'text-rose-300'}`}>{msg.text}</div>}
    </div>
  );
}
