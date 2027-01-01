import { useState } from 'react';
import { put, useData } from './cache';
import { confirmDialog } from './dialog';
import { Placeholder } from './Placeholder';
import { t, date } from './i18n';
import { Check, Copy, KeyRound, ShieldAlert } from 'lucide-react';

const box = 'rounded-2xl border border-slate-800 bg-slate-900/60 p-4 sm:p-5 space-y-3';
const heading = 'text-[13px] font-semibold uppercase tracking-wider text-slate-400';
const inp = 'bg-slate-800 border border-slate-700 rounded-lg px-3 py-2 text-sm text-slate-100 focus:outline-none focus:border-sky-500';
const primary = 'px-4 py-2 rounded-xl text-sm font-medium bg-sky-500 hover:bg-sky-400 text-slate-950 disabled:opacity-40';
const ghost = 'px-3 py-1.5 rounded-xl text-sm border border-slate-700 text-slate-300 hover:bg-slate-800';
const chip = (on) => `px-3 py-1.5 rounded-lg text-sm border ${on ? 'bg-sky-500/15 border-sky-500/40 text-sky-200' : 'border-slate-700 text-slate-400 hover:bg-slate-800'}`;
const KEY = '/api/mcp';
const STATES = { active: '', get expired() { return t('ai.expired'); }, get revoked() { return t('ai.revoked'); } };
const OUTCOMES = { ok: '', get refused() { return t('ai.refused'); }, get error() { return t('common.error'); }, get expired() { return t('ai.access_expired'); }, get revoked() { return t('ai.access_revoked'); } };
const TERMS = [[7, 'week', 1], [30, 'month', 1], [90, 'month', 3], [365, 'year', 1], [0, 'none']];   // days, text

const day = (iso) => date(iso.slice(0, 10));
const dayAndTime = (iso) => `${day(iso)}, ${t('common.clock', { time: date(iso.slice(11, 16), 'time') })}`;
const inDays = (n) => { const d = new Date(); d.setDate(d.getDate() + n); return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`; };

async function send(url, method, body) {
  const res = await fetch(url, { method, headers: { 'Content-Type': 'application/json' }, body: body && JSON.stringify(body) });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof data.detail === 'string' ? data.detail : t('common.failed'));
  return data;
}

export function CopyBox({ label, text }) {
  const [done, setDone] = useState(false);
  const copy = async () => {
    try { await navigator.clipboard.writeText(text); } catch { return; } // the text can still be selected by hand
    setDone(true);
    setTimeout(() => setDone(false), 1500);
  };
  return (
    <div className="rounded-xl border border-slate-800 bg-slate-950 min-w-0">
      <div className="flex items-center gap-2 px-3 py-1.5 border-b border-slate-800">
        <span className="text-[11px] text-slate-500 min-w-0 truncate max-sm:whitespace-normal">{label}</span>
        <button type="button" onClick={copy} aria-label={t('ai.copy', { label })} className="ml-auto shrink-0 flex items-center gap-1 text-xs text-sky-300 hover:text-sky-200">
          {done ? <Check size={13} /> : <Copy size={13} />}{done ? t('common.copied') : t('common.copy')}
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
      [t('ai.guide_terminal'), `claude mcp add --scope user ${vars.map(([k, v]) => `--env ${sh(`${k}=${v}`)}`).join(' ')} --transport stdio ${c.name} -- ${run}`],
      [t('ai.guide_http'), `claude mcp add --scope user --transport http ${c.name} ${c.url} --header "Authorization: Bearer ${token}"`],
    ], t('ai.guide_check_cc')],
    ['Claude Desktop', [
      [t('ai.guide_desktop'), json({ mcpServers: { [c.name]: local } })],
    ], t('ai.guide_desktop_note')],
    ['Codex', [
      [t('ai.guide_codex'), `[mcp_servers.${c.name}]\ncommand = ${JSON.stringify(c.command)}\nargs = ${JSON.stringify(c.args)}\n\n[mcp_servers.${c.name}.env]\n${vars.map(([k, v]) => `${k} = ${JSON.stringify(v)}`).join('\n')}`],
      [t('ai.guide_http'), `[mcp_servers.${c.name}]\nurl = "${c.url}"\nhttp_headers = { "Authorization" = "Bearer ${token}" }`],
    ], t('ai.guide_check_codex')],
    [t('ai.others'), [
      [t('ai.guide_program'), json(local)],
      [t('ai.guide_address'), `URL: ${c.url}\nHeader: Authorization: Bearer ${token}`],
    ], t('ai.guide_note')],
  ];
}

function Guide({ connect, token }) {
  const [open, setOpen] = useState(0);
  const all = guides(connect, token || t('ai.token_placeholder'));
  const [, blocks, note] = all[open];
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-1.5">
        {all.map(([name], i) => <button key={name} type="button" aria-pressed={i === open} onClick={() => setOpen(i)} className={chip(i === open)}>{name}</button>)}
      </div>
      {!token && <p className="text-xs text-slate-500">{t('ai.replace_token', { x: t('ai.token_placeholder') })}</p>}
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
      <label className="block text-xs text-slate-400">{t('ai.name')}
        <input autoFocus maxLength={40} className={`${inp} w-full mt-1`} placeholder={t('ai.name_eg')} value={form.name} onChange={(e) => set({ name: e.target.value })} />
      </label>
      <fieldset>
        <legend className="text-xs text-slate-400 mb-1">{t('ai.may_see')}</legend>
        <div className="grid sm:grid-cols-2 gap-x-4">
          {scopes.map((s) => (
            <label key={s.id} className="flex items-start gap-2 py-1.5 cursor-pointer">
              <input type="checkbox" className="accent-sky-500 mt-1" checked={form.scopes.includes(s.id)} onChange={() => toggle(s.id)} />
              <span><span className="block text-sm text-slate-200">{t(`mcp.scope_${s.id}`)}</span><span className="block text-[11px] text-slate-500 leading-snug">{t(`mcp.scope_${s.id}_desc`)}</span></span>
            </label>
          ))}
        </div>
      </fieldset>
      <fieldset>
        <legend className="text-xs text-slate-400 mb-1.5">{t('ai.amounts')}</legend>
        <div className="flex flex-wrap gap-1.5">
          <button type="button" aria-pressed={!form.amounts} onClick={() => set({ amounts: false })} className={chip(!form.amounts)}>{t('ai.only_pct')}</button>
          <button type="button" aria-pressed={form.amounts} onClick={() => set({ amounts: true })} className={chip(form.amounts)}>{t('ai.with_amounts')}</button>
        </div>
        <p className="text-[11px] text-slate-500 mt-1.5 leading-relaxed">
          {form.amounts ? t('ai.amounts_yes') : t('ai.amounts_no')}
        </p>
      </fieldset>
      <fieldset>
        <legend className="text-xs text-slate-400 mb-1.5">{t('ai.valid_until')}</legend>
        <div className="flex flex-wrap items-center gap-1.5">
          {TERMS.map(([n, unit, count]) => { const v = n ? inDays(n) : ''; return <button key={n} type="button" aria-pressed={form.expires_on === v} onClick={() => set({ expires_on: v })} className={chip(form.expires_on === v)}>{t(`ai.term_${unit}`, { n: count })}</button>; })}
          <input type="date" aria-label={t('ai.last_day')} className={inp} min={inDays(0)} value={form.expires_on} onChange={(e) => set({ expires_on: e.target.value })} />
        </div>
      </fieldset>
      {problem && <p role="alert" className="text-sm text-rose-300">{problem}</p>}
      <div className="flex gap-2">
        <button disabled={busy || !form.name.trim() || !form.scopes.length} className={primary}>{share ? t('common.save') : t('ai.create')}</button>
        <button type="button" onClick={onCancel} className={ghost}>{t('common.cancel')}</button>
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
          {share.scopes.map((id) => t(`mcp.scope_${id}`)).join(', ')} · {share.amounts ? t('ai.with_amounts_lc') : t('ai.only_pct_lc')}<br />
          {share.expires_on ? t('ai.valid_until_day', { expires_on: day(share.expires_on) }) : t('ai.term_none')} · {share.last_used ? t('ai.last_used', { when: dayAndTime(share.last_used) }) : t('ai.never_used')}
        </div>
      </div>
      <div className="flex gap-1.5">
        {active || share.state === 'expired' ? (
          <>
            <button type="button" onClick={onEdit} className={ghost}>{t('common.change')}</button>
            <button type="button" onClick={onRevoke} className={`${ghost} text-rose-300`}>{t('ai.revoke')}</button>
          </>
        ) : <button type="button" onClick={onRemove} className={ghost}>{t('common.remove')}</button>}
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

  if (!data) return <Placeholder h={520} pending={!error} className={box}>{error ? t('ai.load_failed') : t('ai.loading')}</Placeholder>;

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
    if (await confirmDialog(t('ai.revoke_ask', { name: s.name }), { confirmLabel: t('ai.revoke'), danger: true })) act(`/api/mcp/shares/${s.id}/revoke`, 'POST');
  };
  const rules = folders.flatMap((f) => [`Read(/${f}/**)`, `Edit(/${f}/**)`]);
  const shown = allCalls ? calls : calls.slice(0, 10);

  return (
    <div className="space-y-4">
      <p className="text-xs text-slate-400 leading-relaxed">
        {t('ai.intro')}
      </p>

      {fresh && (
        <section className={`${box} border-sky-500/40`}>
          <h3 className={heading}>{t('ai.token_for', { name: fresh.name })}</h3>
          <p className="text-sm text-slate-300">{t('ai.token_once')}</p>
          <CopyBox label="Token" text={fresh.token} />
          <Guide connect={connect} token={fresh.token} />
          <button type="button" onClick={() => setFresh(null)} className={ghost}>{t('ai.token_hide')}</button>
        </section>
      )}

      <section className={box}>
        <h3 className={heading}>{t('ai.shares')}</h3>
        {!shares.length && editing !== 'new' && <p className="text-sm text-slate-500">{t('ai.none')}</p>}
        {shares.length > 0 && (
          <ul className="divide-y divide-slate-800">
            {shares.map((s) => (editing === s.id ? <li key={s.id} className="py-3"><ShareForm scopes={scopes} share={s} onSave={save} onCancel={() => setEditing(null)} /></li>
              : <ShareRow key={s.id} share={s} scopes={scopes} onEdit={() => setEditing(s.id)} onRevoke={() => revoke(s)} onRemove={() => act(`/api/mcp/shares/${s.id}`, 'DELETE')} />))}
          </ul>
        )}
        {problem && <p role="alert" className="text-sm text-rose-300">{problem}</p>}
        {editing === 'new' ? <ShareForm scopes={scopes} onSave={save} onCancel={() => setEditing(null)} />
          : <button type="button" onClick={() => { setFresh(null); setEditing('new'); }} className={`${primary} flex items-center gap-1.5`}><KeyRound size={14} />{t('ai.new')}</button>}
      </section>

      {!fresh && shares.some((s) => s.state === 'active') && (
        <section className={box}>
          <h3 className={heading}>{t('ai.connect')}</h3>
          <Guide connect={connect} />
        </section>
      )}

      <section className={box}>
        <h3 className={heading}>{t('ai.calls')}</h3>
        {!calls.length ? <p className="text-sm text-slate-500">{t('ai.no_calls')}</p> : (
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
            {calls.length > 10 && <button type="button" onClick={() => setAllCalls(!allCalls)} className={ghost}>{allCalls ? t('common.less') : t('common.show_more')}</button>}
          </>
        )}
      </section>

      <section className={box}>
        <h3 className={`${heading} flex items-center gap-1.5`}><ShieldAlert size={15} className="text-amber-300" />{t('ai.limits')}</h3>
        <div className="text-sm text-slate-300 leading-relaxed space-y-2">
          <p>
            {t('ai.limits_text')}
          </p>
          <p>{t('ai.limits_folder')}</p>
        </div>
        <CopyBox label={t('ai.block_files')} text={json({ permissions: { deny: rules } })} />
        <p className="text-xs text-slate-500 leading-relaxed">
          {t('ai.block_files_note')}
        </p>
        <CopyBox label={t('ai.block_sandbox')}
          text={json({ permissions: { deny: [...rules, ...hosts.map((h) => `WebFetch(domain:${h})`)] }, sandbox: { enabled: true, allowUnsandboxedCommands: false } })} />
        <p className="text-xs text-slate-500 leading-relaxed">
          {t('ai.block_sandbox_note')}
          <br /><b className="text-slate-400">{t('ai.sim_running')}</b>{' '}{t('ai.sim_running_note')}
        </p>
      </section>

      <p className="text-xs text-slate-500 leading-relaxed">
        {t('ai.local_only')}
      </p>
    </div>
  );
}
