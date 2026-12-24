import { useState } from 'react';
import { put, useData } from './cache';
import { confirmDialog } from './dialog';
import { Placeholder } from './Placeholder';
import { Check, Copy, KeyRound, ShieldAlert } from 'lucide-react';

const box = 'rounded-2xl border border-slate-800 bg-slate-900/60 p-4 sm:p-5 space-y-3';
const heading = 'text-[13px] font-semibold uppercase tracking-wider text-slate-400';
const inp = 'bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-sm text-slate-100 focus:outline-none focus:border-sky-500';
const primary = 'px-4 py-2 rounded-xl text-sm font-medium bg-sky-500 hover:bg-sky-400 text-slate-950 disabled:opacity-40';
const ghost = 'px-3 py-1.5 rounded-xl text-sm border border-slate-700 text-slate-300 hover:bg-slate-800';
const chip = (on) => `px-3 py-1.5 rounded-lg text-sm border ${on ? 'bg-sky-500/15 border-sky-500/40 text-sky-200' : 'border-slate-700 text-slate-400 hover:bg-slate-800'}`;
const KEY = '/api/mcp';
const HIDDEN_TOKEN = 'DEIN_TOKEN';
const STATES = { active: '', expired: 'abgelaufen', revoked: 'widerrufen' };
const OUTCOMES = { ok: '', refused: 'nicht freigegeben', error: 'Fehler', expired: 'Zugang abgelaufen', revoked: 'Zugang widerrufen' };
const TERMS = [[7, '1 Woche'], [30, '1 Monat'], [90, '3 Monate'], [365, '1 Jahr'], [0, 'Ohne Ablauf']];

const day = (iso) => iso.slice(0, 10).split('-').reverse().join('.');
const dayAndTime = (iso) => `${day(iso)}, ${iso.slice(11, 16)} Uhr`;
const inDays = (n) => { const d = new Date(); d.setDate(d.getDate() + n); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };

async function send(url, method, body) {
  const res = await fetch(url, { method, headers: { 'Content-Type': 'application/json' }, body: body && JSON.stringify(body) });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : 'Das ging nicht.');
  return data;
}

function CopyBox({ label, text }) {
  const [done, setDone] = useState(false);
  const copy = async () => {
    try { await navigator.clipboard.writeText(text); } catch { return; } // the text can still be selected by hand
    setDone(true);
    setTimeout(() => setDone(false), 1500);
  };
  return (
    <div className="rounded-xl border border-slate-800 bg-slate-950 min-w-0">
      <div className="flex items-center gap-2 px-3 py-1.5 border-b border-slate-800">
        <span className="text-[11px] text-slate-500 min-w-0 truncate">{label}</span>
        <button type="button" onClick={copy} aria-label={`${label} kopieren`} className="ml-auto shrink-0 flex items-center gap-1 text-xs text-sky-300 hover:text-sky-200">
          {done ? <Check size={13} /> : <Copy size={13} />}{done ? 'Kopiert' : 'Kopieren'}
        </button>
      </div>
      <pre className="px-3 py-2 text-xs text-slate-300 whitespace-pre-wrap break-all select-all">{text}</pre>
    </div>
  );
}

// ---------------------------------------------------------------- what to paste where

const sh = (v) => (/^[\w@%+=:,./-]+$/.test(v) ? v : `'${v.replaceAll("'", "'\\''")}'`);
const json = (v) => JSON.stringify(v, null, 2);

function guides(c, token) {
  const env = { [c.token_env]: token, ...c.env };
  const vars = Object.entries(env);
  const local = { command: c.command, args: c.args, env };
  const run = [c.command, ...c.args].map(sh).join(' ');
  return [
    ['Claude Code', [
      ['Im Terminal ausführen. Gilt dann in allen deinen Projekten.', `claude mcp add --scope user ${vars.map(([k, v]) => `--env ${sh(`${k}=${v}`)}`).join(' ')} --transport stdio ${c.name} -- ${run}`],
      ['Oder über HTTP, solange die App läuft', `claude mcp add --scope user --transport http ${c.name} ${c.url} --header "Authorization: Bearer ${token}"`],
    ], 'Prüfen: In Claude Code /mcp eingeben.'],
    ['Claude Desktop', [
      ['Einstellungen → Developer → Edit Config. In claude_desktop_config.json eintragen', json({ mcpServers: { [c.name]: local } })],
    ], 'Stehen dort schon andere Server, nur den inneren Teil bei „mcpServers“ ergänzen. Danach Claude Desktop ganz beenden und neu starten.'],
    ['Codex', [
      ['In ~/.codex/config.toml ergänzen', `[mcp_servers.${c.name}]\ncommand = ${JSON.stringify(c.command)}\nargs = ${JSON.stringify(c.args)}\n\n[mcp_servers.${c.name}.env]\n${vars.map(([k, v]) => `${k} = ${JSON.stringify(v)}`).join('\n')}`],
      ['Oder über HTTP, solange die App läuft', `[mcp_servers.${c.name}]\nurl = "${c.url}"\nhttp_headers = { "Authorization" = "Bearer ${token}" }`],
    ], 'Prüfen: codex mcp list'],
    ['Andere', [
      ['Programm starten (stdio)', json(local)],
      ['Oder Adresse (Streamable HTTP), solange die App läuft', `URL: ${c.url}\nHeader: Authorization: Bearer ${token}`],
    ], 'Der Weg über das Programm (stdio) geht auch, wenn die App zu ist. Kurse sind dann so alt wie beim letzten Abruf.'],
  ];
}

function Guide({ connect, token }) {
  const [open, setOpen] = useState(0);
  const all = guides(connect, token || HIDDEN_TOKEN);
  const [, blocks, note] = all[open];
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-1.5">
        {all.map(([name], i) => <button key={name} type="button" aria-pressed={i === open} onClick={() => setOpen(i)} className={chip(i === open)}>{name}</button>)}
      </div>
      {!token && <p className="text-xs text-slate-500">Ersetze {HIDDEN_TOKEN} durch das Token, das du beim Anlegen kopiert hast.</p>}
      {blocks.map(([label, text]) => <CopyBox key={label} label={label} text={text} />)}
      <p className="text-xs text-slate-500">{note}</p>
    </div>
  );
}

// ---------------------------------------------------------------- one share

function ShareForm({ scopes, share, onSave, onCancel }) {
  const [form, setForm] = useState(() => (share ? { name: share.name, scopes: share.scopes, amounts: share.amounts, expires_on: share.expires_on || '' }
    : { name: '', scopes: [], amounts: false, expires_on: inDays(90) }));
  const [problem, setProblem] = useState('');
  const [busy, setBusy] = useState(false);
  const set = (patch) => setForm((f) => ({ ...f, ...patch }));
  const toggle = (id) => set({ scopes: form.scopes.includes(id) ? form.scopes.filter((s) => s !== id) : [...form.scopes, id] });
  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setProblem('');
    try { await onSave({ ...form, expires_on: form.expires_on || null }); } catch (err) { setProblem(err.message); setBusy(false); }
  };

  return (
    <form onSubmit={submit} className="space-y-4">
      <label className="block text-xs text-slate-400">Name der KI
        <input autoFocus maxLength={40} className={`${inp} w-full mt-1`} placeholder="z. B. Claude Desktop" value={form.name} onChange={(e) => set({ name: e.target.value })} />
      </label>
      <fieldset>
        <legend className="text-xs text-slate-400 mb-1">Was sie sehen darf</legend>
        <div className="grid sm:grid-cols-2 gap-x-4">
          {scopes.map((s) => (
            <label key={s.id} className="flex items-start gap-2 py-1.5 cursor-pointer">
              <input type="checkbox" className="accent-sky-500 mt-1" checked={form.scopes.includes(s.id)} onChange={() => toggle(s.id)} />
              <span><span className="block text-sm text-slate-200">{s.label}</span><span className="block text-[11px] text-slate-500 leading-snug">{s.hint}</span></span>
            </label>
          ))}
        </div>
      </fieldset>
      <fieldset>
        <legend className="text-xs text-slate-400 mb-1.5">Beträge</legend>
        <div className="flex flex-wrap gap-1.5">
          <button type="button" aria-pressed={!form.amounts} onClick={() => set({ amounts: false })} className={chip(!form.amounts)}>Nur Prozente</button>
          <button type="button" aria-pressed={form.amounts} onClick={() => set({ amounts: true })} className={chip(form.amounts)}>Mit Beträgen</button>
        </div>
        <p className="text-[11px] text-slate-500 mt-1.5 leading-relaxed">
          {form.amounts ? 'Die KI sieht Euro-Beträge, Stückzahlen, Kurse und Notizen.' : 'Ohne Euro-Beträge, Stückzahlen, Kurse, Notizen und Begründungen. Bei Steuern bleibt dann nur die Zahl der Verkäufe.'}
        </p>
      </fieldset>
      <fieldset>
        <legend className="text-xs text-slate-400 mb-1.5">Gültig bis</legend>
        <div className="flex flex-wrap items-center gap-1.5">
          {TERMS.map(([n, label]) => { const v = n ? inDays(n) : ''; return <button key={n} type="button" aria-pressed={form.expires_on === v} onClick={() => set({ expires_on: v })} className={chip(form.expires_on === v)}>{label}</button>; })}
          <input type="date" aria-label="Letzter Tag" className={inp} min={inDays(0)} value={form.expires_on} onChange={(e) => set({ expires_on: e.target.value })} />
        </div>
      </fieldset>
      {problem && <p role="alert" className="text-sm text-rose-300">{problem}</p>}
      <div className="flex gap-2">
        <button disabled={busy || !form.name.trim() || !form.scopes.length} className={primary}>{share ? 'Speichern' : 'Zugang anlegen'}</button>
        <button type="button" onClick={onCancel} className={ghost}>Abbrechen</button>
      </div>
    </form>
  );
}

function ShareRow({ share, scopes, onEdit, onRevoke, onRemove }) {
  const active = share.state === 'active';
  return (
    <li className="py-3 flex flex-wrap items-start gap-x-4 gap-y-2">
      <div className="min-w-0 flex-1 basis-60">
        <div className={`text-sm ${active ? 'text-slate-200' : 'text-slate-500'}`}>{share.name}{!active && <span className="ml-2 text-xs text-amber-300">{STATES[share.state]}</span>}</div>
        <div className="text-xs text-slate-500 leading-relaxed">
          {share.scopes.map((id) => scopes.find((s) => s.id === id)?.label).join(', ')} · {share.amounts ? 'mit Beträgen' : 'nur Prozente'}<br />
          {share.expires_on ? `Gültig bis ${day(share.expires_on)}` : 'Ohne Ablauf'} · {share.last_used ? `zuletzt ${dayAndTime(share.last_used)}` : 'noch nie benutzt'}
        </div>
      </div>
      <div className="flex gap-1.5">
        {active || share.state === 'expired' ? (
          <>
            <button type="button" onClick={onEdit} className={ghost}>Ändern</button>
            <button type="button" onClick={onRevoke} className={`${ghost} text-rose-300`}>Widerrufen</button>
          </>
        ) : <button type="button" onClick={onRemove} className={ghost}>Entfernen</button>}
      </div>
    </li>
  );
}

// ---------------------------------------------------------------- the page

/** Settings: which AI may read what through the app's MCP server (backend/mcp_share.py). */
export default function AiAccess() {
  const { data, error } = useData(KEY);
  const [editing, setEditing] = useState(null); // 'new' or the id of a share
  const [fresh, setFresh] = useState(null);     // { name, token } right after creating, gone with the page
  const [problem, setProblem] = useState('');
  const [allCalls, setAllCalls] = useState(false);

  if (!data) return <Placeholder h={520} pending={!error} className={box}>{error ? 'Die Zugänge konnten nicht geladen werden.' : 'Lade Zugänge …'}</Placeholder>;

  const { scopes, shares, calls, connect, private_folders: folders, hosts } = data;
  const act = async (url, method) => {
    setProblem('');
    try { put(KEY, await send(url, method)); } catch (e) { setProblem(e.message); }
  };
  const save = async (form) => {
    if (editing === 'new') {
      const res = await send('/api/mcp/shares', 'POST', form);
      put(KEY, res.view);
      setFresh({ name: res.share.name, token: res.token });
    } else put(KEY, await send(`/api/mcp/shares/${editing}`, 'POST', form));
    setEditing(null);
  };
  const revoke = async (s) => {
    if (await confirmDialog(`Zugang „${s.name}“ widerrufen? Die KI bekommt sofort nichts mehr. Das lässt sich nicht zurücknehmen.`, { confirmLabel: 'Widerrufen', danger: true })) act(`/api/mcp/shares/${s.id}/revoke`, 'POST');
  };
  const rules = folders.flatMap((f) => [`Read(/${f}/**)`, `Edit(/${f}/**)`]);
  const shown = allCalls ? calls : calls.slice(0, 10);

  return (
    <div className="space-y-4">
      <p className="text-xs text-slate-400 leading-relaxed">
        Hier gibst du anderen KIs Einblick in dein Depot, über die Schnittstelle MCP. Sie können nur lesen, nie handeln oder etwas ändern.
        Von Haus aus hat keine KI Zugang. Als privat markierte Watchlisten bleiben immer verborgen. Was eine KI abruft, geht an ihren Anbieter.
      </p>

      {fresh && (
        <section className={`${box} border-sky-500/40`}>
          <h3 className={heading}>Token für „{fresh.name}“</h3>
          <p className="text-sm text-slate-300">Kopiere es jetzt oder nimm gleich die fertige Anleitung unten. Es wird nur dieses eine Mal gezeigt.</p>
          <CopyBox label="Token" text={fresh.token} />
          <Guide connect={connect} token={fresh.token} />
          <button type="button" onClick={() => setFresh(null)} className={ghost}>Fertig, Token ausblenden</button>
        </section>
      )}

      <section className={box}>
        <h3 className={heading}>Zugänge</h3>
        {!shares.length && editing !== 'new' && <p className="text-sm text-slate-500">Noch kein Zugang. Keine KI kann über MCP etwas abrufen.</p>}
        {shares.length > 0 && (
          <ul className="divide-y divide-slate-800">
            {shares.map((s) => (editing === s.id ? <li key={s.id} className="py-3"><ShareForm scopes={scopes} share={s} onSave={save} onCancel={() => setEditing(null)} /></li>
              : <ShareRow key={s.id} share={s} scopes={scopes} onEdit={() => setEditing(s.id)} onRevoke={() => revoke(s)} onRemove={() => act(`/api/mcp/shares/${s.id}`, 'DELETE')} />))}
          </ul>
        )}
        {problem && <p role="alert" className="text-sm text-rose-300">{problem}</p>}
        {editing === 'new' ? <ShareForm scopes={scopes} onSave={save} onCancel={() => setEditing(null)} />
          : <button type="button" onClick={() => { setFresh(null); setEditing('new'); }} className={`${primary} flex items-center gap-1.5`}><KeyRound size={14} />Neuer Zugang</button>}
      </section>

      {!fresh && shares.some((s) => s.state === 'active') && (
        <section className={box}>
          <h3 className={heading}>KI verbinden</h3>
          <Guide connect={connect} />
        </section>
      )}

      <section className={box}>
        <h3 className={heading}>Letzte Abfragen</h3>
        {!calls.length ? <p className="text-sm text-slate-500">Noch keine. Hier steht, welche KI wann welches Werkzeug benutzt hat. Inhalte werden nicht gespeichert.</p> : (
          <>
            <ul className="divide-y divide-slate-800/70 text-xs">
              {shown.map((c, i) => (
                <li key={i} className="py-1.5 flex flex-wrap gap-x-3">
                  <span className="text-slate-500 tabular-nums">{dayAndTime(c.ts)}</span>
                  <span className="text-slate-300">{c.name}</span>
                  <span className="text-slate-400">{c.tool}</span>
                  {OUTCOMES[c.outcome] && <span className="text-amber-300">{OUTCOMES[c.outcome]}</span>}
                </li>
              ))}
            </ul>
            {calls.length > 10 && <button type="button" onClick={() => setAllCalls(!allCalls)} className={ghost}>{allCalls ? 'Weniger' : 'Mehr zeigen'}</button>}
          </>
        )}
      </section>

      <section className={box}>
        <h3 className={`${heading} flex items-center gap-1.5`}><ShieldAlert size={15} className="text-amber-300" />Was das nicht schützt</h3>
        <div className="text-sm text-slate-300 leading-relaxed space-y-2">
          <p>
            Die Freigaben gelten nur für diesen Zugang. Deine Datenbank ist noch nicht verschlüsselt. Eine KI, die auf diesem Rechner Dateien
            lesen oder Befehle ausführen darf (z. B. Claude Code oder Codex), kommt auch ohne Freigabe an alles heran: über die Dateien oder,
            solange die App läuft, über ihre Adresse.
          </p>
          <p>Bis die Verschlüsselung da ist, hilft nur, solchen KIs den Ordner zu sperren. Die App trägt nichts selbst ein.</p>
        </div>
        <CopyBox label="Claude Code: in ~/.claude/settings.json ergänzen" text={json({ permissions: { deny: rules } })} />
        <p className="text-xs text-slate-500 leading-relaxed">
          Das sperrt die Datei-Werkzeuge und einfache Befehle wie cat. Ein selbst geschriebenes Skript kommt daran vorbei. Strenger ist es
          zusammen mit der Sandbox. Sie sperrt auch die Adresse der App, damit aber alles andere unter localhost. Ein vollständiger Schutz ist auch das nicht.
        </p>
        <CopyBox label="Strenger, mit Sandbox (unter Linux braucht sie bubblewrap und socat)"
          text={json({ permissions: { deny: [...rules, ...hosts.map((h) => `WebFetch(domain:${h})`)] }, sandbox: { enabled: true, allowUnsandboxedCommands: false } })} />
        <p className="text-xs text-slate-500 leading-relaxed">
          Ob die Sandbox wirklich läuft, zeigt /sandbox in Claude Code. Kopien und Sicherungen an anderen Orten musst du selbst mit sperren.
          <br /><b className="text-slate-400">Läuft eine Simulation?</b> Diese Datei gilt auch für die KI der Simulation. Soll sich an ihr nichts ändern, trag die Regeln
          stattdessen in den Projekten ein, in denen du Claude Code benutzt (.claude/settings.local.json). Sie gelten dann nur dort.
        </p>
      </section>

      <p className="text-xs text-slate-500 leading-relaxed">
        Der Zugang geht nur auf diesem Rechner. KI-Dienste im Internet (z. B. ChatGPT oder claude.ai im Browser) können ihn nicht erreichen.
        Dafür fehlen noch eine Anmeldung in der App und ein Server mit verschlüsselter Verbindung.
      </p>
    </div>
  );
}
