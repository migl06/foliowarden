import { useState, useRef, useEffect } from 'react';
import { Database, Download, Upload, Loader2, RefreshCw, QrCode, X, KeyRound, CheckCircle2, AlertCircle } from 'lucide-react';
import jsQR from 'jsqr';
import { Native, isNative } from './local/net';

const post = (url, body) => fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined }).then(async (r) => {
  const d = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(d.detail || d.message || `Fehler ${r.status}`);
  return d;
});

function QrScannerModal({ onScan, onClose }) {
  const videoRef = useRef(null);
  const canvasRef = useRef(null);
  const [error, setError] = useState(null);
  // the parent re-renders every few seconds (sync polling); keep the latest callback
  // in a ref so those re-renders don't tear down and restart the camera
  const onScanRef = useRef(onScan);
  useEffect(() => { onScanRef.current = onScan; });

  useEffect(() => {
    let stream = null;
    let animId = null;
    let stopped = false;

    async function startCamera() {
      try {
        if (isNative) {
          try {
            await Native.requestCameraPermission();
          } catch (e) {
            console.warn('Native camera permission request failed:', e);
          }
        }
        let streamObj = null;
        try {
          streamObj = await navigator.mediaDevices.getUserMedia({
            video: { facingMode: { ideal: 'environment' }, width: { ideal: 1280 }, height: { ideal: 720 } },
            audio: false,
          });
        } catch {
          // Fallback if environment constraint fails
          streamObj = await navigator.mediaDevices.getUserMedia({
            video: true,
            audio: false,
          });
        }
        stream = streamObj;
        if (stopped) {
          stream.getTracks().forEach((t) => t.stop());
          return;
        }
        if (videoRef.current) {
          videoRef.current.srcObject = stream;
          await videoRef.current.play().catch(() => {});
          requestAnimationFrame(scanLoop);
        }
      } catch (err) {
        console.error('Camera open error:', err);
        setError('Kamera konnte nicht geöffnet werden (' + (err.name || err.message || 'Berechtigung verweigert') + '). Bitte nutze die PIN-Eingabe.');
      }
    }

    let lastScan = 0;
    function scanLoop(now) {
      if (stopped) return;
      const video = videoRef.current;
      const canvas = canvasRef.current;
      // ~6 decodes per second on a downscaled frame keeps slow phones responsive
      if (now - lastScan > 150 && video && canvas && video.readyState >= 2 && video.videoWidth > 0) {
        lastScan = now;
        const scale = Math.min(1, 800 / Math.max(video.videoWidth, video.videoHeight));
        canvas.width = Math.round(video.videoWidth * scale);
        canvas.height = Math.round(video.videoHeight * scale);
        const ctx = canvas.getContext('2d', { willReadFrequently: true });
        ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
        const imageData = ctx.getImageData(0, 0, canvas.width, canvas.height);
        const code = jsQR(imageData.data, imageData.width, imageData.height, {
          inversionAttempts: 'attemptBoth',
        });
        if (code?.data) {
          stopped = true;
          if (stream) stream.getTracks().forEach((t) => t.stop());
          onScanRef.current(code.data);
          return;
        }
      }
      animId = requestAnimationFrame(scanLoop);
    }

    startCamera();

    return () => {
      stopped = true;
      if (animId) cancelAnimationFrame(animId);
      if (stream) stream.getTracks().forEach((t) => t.stop());
    };
  }, []);

  return (
    <div className="fixed inset-0 z-50 bg-black/85 backdrop-blur flex flex-col items-center justify-center p-4 pt-[max(1rem,env(safe-area-inset-top))]">
      <div className="relative w-full max-w-sm rounded-2xl bg-slate-900 border border-slate-800 overflow-hidden shadow-2xl p-4 flex flex-col items-center">
        <button
          onClick={onClose}
          className="absolute top-3 right-3 p-1.5 rounded-full bg-slate-800 text-slate-300 hover:bg-slate-700 z-10"
        >
          <X size={18} />
        </button>
        <h4 className="text-sm font-semibold text-slate-200 mb-1">PC-QR-Code scannen</h4>
        <p className="text-xs text-slate-400 text-center mb-4">
          Halte die Kamera auf den QR-Code auf deinem PC-Bildschirm.
        </p>

        {error ? (
          <div className="p-4 rounded-xl bg-rose-500/15 border border-rose-500/30 text-rose-300 text-xs text-center space-y-3">
            <p>{error}</p>
            <button
              onClick={onClose}
              className="px-4 py-2 rounded-lg bg-sky-500 text-slate-950 text-xs font-semibold"
            >
              PIN manuell eingeben
            </button>
          </div>
        ) : (
          <div className="relative w-64 h-64 rounded-xl overflow-hidden bg-black flex items-center justify-center border border-slate-700">
            <video ref={videoRef} playsInline muted className="w-full h-full object-cover" />
            <canvas ref={canvasRef} className="hidden" />
            <div className="absolute inset-6 border-2 border-sky-400/80 rounded-lg pointer-events-none animate-pulse" />
          </div>
        )}
      </div>
    </div>
  );
}

/** Phone version: data lives on the device – sync with PC over LAN and offline backup. */
export function BackupCard({ reloadAll }) {
  const [busy, setBusy] = useState(null);
  const [msg, setMsg] = useState(null);
  const [pcUrl, setPcUrl] = useState(() => localStorage.getItem('depot.pcUrl') || '198.51.100.20:8642');
  const [pin, setPin] = useState('');
  const [showManual, setShowManual] = useState(true);
  const [scanning, setScanning] = useState(false);

  const run = async (key, fn) => {
    setBusy(key); setMsg(null);
    try {
      const r = await fn();
      setMsg({ ok: true, text: r.message || 'Erledigt' });
      reloadAll?.();
    } catch (e) {
      setMsg({ ok: false, text: e.message });
    } finally {
      setBusy(null);
    }
  };

  const handleScan = (scannedData) => {
    setScanning(false);
    run('sync', async () => {
      let payload = { url: pcUrl, pin: '' };
      try {
        if (scannedData.startsWith('{')) {
          const parsed = JSON.parse(scannedData);
          payload.url = parsed.url || pcUrl;
          payload.pin = parsed.pin || '';
          payload.token = parsed.token || '';
        } else if (scannedData.includes('?')) {
          const u = new URL(scannedData.startsWith('http') ? scannedData : `http://${scannedData}`);
          payload.url = `${u.protocol}//${u.host}`;
          payload.pin = u.searchParams.get('pin') || '';
          payload.token = u.searchParams.get('token') || '';
        } else {
          payload.url = scannedData;
        }
      } catch {
        payload.url = scannedData;
      }
      if (payload.url) {
        setPcUrl(payload.url);
        localStorage.setItem('depot.pcUrl', payload.url);
      }
      return post('/api/backup/import-url', payload);
    });
  };

  const handleManualSync = () => {
    if (!pcUrl.trim()) return;
    localStorage.setItem('depot.pcUrl', pcUrl.trim());
    run('sync', () => post('/api/backup/import-url', { url: pcUrl.trim(), pin: pin.trim() }));
  };

  const importFile = (e) => {
    const f = e.target.files?.[0];
    if (!f) return;
    run('file', async () => post('/api/backup/import', JSON.parse(await f.text())));
    e.target.value = '';
  };

  const btn = 'inline-flex items-center gap-1.5 px-3 py-2 rounded-xl text-xs font-semibold border border-slate-700 text-slate-200 hover:bg-slate-800 disabled:opacity-50';

  return (
    <div className="rounded-2xl border border-slate-800 bg-slate-900/60 p-5 space-y-5">
      <div className="rounded-xl bg-slate-950/70 border border-slate-800 p-4 space-y-3">
        <div className="flex items-center justify-between">
          <div className="text-sm font-semibold text-slate-100 flex items-center gap-2">
            <RefreshCw size={16} className="text-sky-400" />
            Mit PC synchronisieren (WLAN)
          </div>
          <span className="text-[10px] px-2 py-0.5 rounded-full bg-sky-500/10 border border-sky-500/20 text-sky-300">
            Lokal &amp; Sicher
          </span>
        </div>
        <p className="text-xs text-slate-400 leading-relaxed">
          Aktualisiere deine Depotdaten direkt von deinem PC im selben Heimnetzwerk. Keine Daten verlassen dein Zuhause.
        </p>

        <div className="flex flex-wrap gap-2 pt-1">
          <button
            type="button"
            className="inline-flex items-center gap-2 px-3.5 py-2.5 rounded-xl text-xs font-semibold bg-sky-500 hover:bg-sky-400 text-slate-950 transition"
            disabled={!!busy}
            onClick={() => setScanning(true)}
          >
            <QrCode size={15} />
            QR-Code am PC scannen
          </button>

          <button
            type="button"
            className={btn}
            onClick={() => setShowManual((v) => !v)}
          >
            <KeyRound size={13} />
            {showManual ? 'PIN ausblenden' : 'Mit PIN verbinden'}
          </button>
        </div>

        {showManual && (
          <div className="pt-2 border-t border-slate-800/80 space-y-2.5">
            <div className="text-[11px] text-slate-400">
              Gib die Adresse deines PCs und den auf dem PC angezeigten 6-stelligen Code ein:
            </div>
            <div className="grid sm:grid-cols-2 gap-2">
              <input
                className="bg-slate-800 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-slate-100 min-w-0"
                placeholder="PC-Adresse z. B. 192.168.178.20:8642"
                value={pcUrl}
                onChange={(e) => setPcUrl(e.target.value)}
              />
              <input
                className="bg-slate-800 border border-slate-700 rounded-lg px-2.5 py-1.5 text-xs text-slate-100 tracking-widest font-mono text-center"
                placeholder="6-stelliger PIN"
                maxLength={6}
                value={pin}
                onChange={(e) => setPin(e.target.value)}
              />
            </div>
            <button
              className="w-full inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-xl text-xs font-semibold bg-slate-800 hover:bg-slate-700 text-slate-100 border border-slate-700 disabled:opacity-40"
              disabled={!!busy || !pcUrl.trim() || !pin.trim()}
              onClick={handleManualSync}
            >
              {busy === 'sync' ? <Loader2 size={13} className="animate-spin" /> : <RefreshCw size={13} />}
              Jetzt abgleichen
            </button>
          </div>
        )}

        {msg && (
          <div className={`p-3 rounded-xl border text-xs flex items-center gap-2 ${msg.ok ? 'bg-emerald-500/15 border-emerald-500/30 text-emerald-300' : 'bg-rose-500/15 border-rose-500/30 text-rose-300'}`}>
            {msg.ok ? <CheckCircle2 size={15} className="shrink-0" /> : <AlertCircle size={15} className="shrink-0" />}
            <span>{msg.text}</span>
          </div>
        )}
      </div>

      <div className="space-y-3">
        <h4 className="text-xs font-semibold text-slate-400 uppercase tracking-wider flex items-center gap-1.5">
          <Database size={13} className="text-slate-500" />
          Offline-Sicherung (JSON)
        </h4>
        <div className="flex flex-wrap gap-2">
          <button className={btn} disabled={!!busy} onClick={() => run('save', () => post('/api/backup/save-file'))}>
            {busy === 'save' ? <Loader2 size={13} className="animate-spin" /> : <Download size={13} />}
            Sicherung speichern
          </button>
          <input id="backup-file" type="file" accept=".json,application/json" className="hidden" onChange={importFile} />
          <label htmlFor="backup-file" className={`${btn} cursor-pointer`}>
            {busy === 'file' ? <Loader2 size={13} className="animate-spin" /> : <Upload size={13} />}
            Sicherung laden
          </label>
        </div>
      </div>

      {scanning && <QrScannerModal onScan={handleScan} onClose={() => setScanning(false)} />}
    </div>
  );
}
