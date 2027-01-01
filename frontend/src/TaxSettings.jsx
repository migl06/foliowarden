// What the tax calculation has to know from the user: country, allowance, church tax, and what kind of paper each one is.
import { useEffect, useState } from 'react';
import { put, useData } from './cache';
import { Fold } from './Fold';
import { attempt, send } from './send';
import { money } from './utils';
import { currencies, currencyName, EURO } from './currency';
import { useChosenCurrency } from './CurrencyNotes';
import { inEuroArea } from './euroArea';
import { currencySign, date, getLang, percent, readNumber, t, typedNumber } from './i18n';
import { WrapSelect } from './WrapSelect';
import { NumberInput } from './NumberInput';
import { isNative } from './local/net';

const ROOT = '/api/tax', URL = '/api/tax/settings';
const field = 'w-full min-h-10 px-3 py-2 text-xs rounded-xl bg-slate-800 border border-slate-700 text-white outline-none focus:border-sky-500';
const small = 'px-2.5 py-1 text-xs rounded-lg border border-slate-700 text-slate-300 hover:bg-slate-800';
const label = 'block text-[11px] font-semibold text-slate-400 mb-1.5';

/** Saves the changed answers; every tax figure on screen is asked for again (watchChanges in cache.js). */
export async function saveTax(changes) {
  let view;
  if (!await attempt(async () => { view = await send(URL, changes); })) return false;
  put(URL, view);
  return true;
}

/** A country by its code, in the language of the app: a loaded profile may be of one the texts do not know. */
export function countryName(code) {
  try { return new Intl.DisplayNames([getLang()], { type: 'region' }).of(code.toUpperCase()); } catch { return String(code).toUpperCase(); }
}

/** Why nothing is calculated. */
export function offText(d) {
  if (d.unknown_country) return t('tax.off_unknown', { country: countryName(d.unknown_country) });
  return t(d.chosen ? 'tax.off_chosen' : 'tax.off_hint');
}

/** The name of a kind; only some countries free gold and the like after some years (`after_years`). */
const plainKind = (id, after) => (id !== 'private_sale' ? t(`tax.kind_${id}`) : after === null ? t('tax.kind_gold') : t('tax.kind_private_sale', { n: after ?? 1 }));
function kindName(k) {
  const kind = plainKind(k.id, k.after_years);
  return k.free > 0 && k.free < 100 ? t('tax.kind_free', { kind, free: percent(k.free) }) : kind;
}

/** The kind of one paper: the app's suggestion, or what the user chose. */
export function KindSelect({ isin }) {
  const { data } = useData(URL);
  const paper = data?.papers?.find((p) => p.isin === isin);
  if (!paper) return null;
  const suggested = paper.by === 'user' ? t('tax.kind_auto') : paper.by === 'unclear' ? t('tax.kind_unclear') : t('tax.kind_suggested', { kind: plainKind(paper.kind, data.kinds.find((k) => k.id === paper.kind)?.after_years) });
  const own = paper.by === 'user' && data.kinds.find((k) => k.id === paper.kind);
  return (
    <WrapSelect text={own ? kindName(own) : suggested} aria-label={t('tax.kind_of', { name: paper.name })} value={paper.by === 'user' ? paper.kind : ''} onChange={(e) => saveTax({ kinds: { [isin]: e.target.value || null } })} className={field}>
      <option value="">{suggested}</option>
      {data.kinds.map((k) => <option key={k.id} value={k.id}>{kindName(k)}</option>)}
    </WrapSelect>
  );
}

function NumberField({ value, onSave, id }) {
  const [text, setText] = useState('');
  useEffect(() => setText(typedNumber(value)), [value]);
  const save = (typed) => {
    const v = readNumber(typed);
    if (v === null && typed.trim()) return;      // the field says so and keeps what was typed
    if (v !== null && v >= 0 && v !== value) onSave(v); else setText(typedNumber(value));
  };
  return <NumberInput id={id} value={text} onChange={setText} onBlur={save} onKeyDown={(e) => e.key === 'Enter' && e.target.blur()} className={field} />;
}

export function TaxSettingsCard() {
  const { data: d, error } = useData(URL);
  if (!d?.papers) return error ? <p className="text-xs text-slate-500 px-1">{t('tax.settings_failed')}</p> : null;
  const asks = (q) => d.questions.includes(q), legal = d.legal_allowance;
  const unclear = d.papers.filter((p) => p.by === 'unclear').length;
  return (
    <Fold title={t('tax.settings')} hint={t('tax.settings_hint')}
      badge={unclear > 0 && <span className="shrink-0 text-[11px] text-amber-300">{t('tax.unclear_badge', { n: unclear })}</span>}>
      <div className="space-y-4">
        {!d.country && <p className="text-xs text-amber-300">{offText(d)}</p>}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          {/* only own rules are offered; a country chosen before there were own rules stays until it is changed */}
          {(d.country || Object.keys(d.names || {}).length > 0) && (
            <div>
              <label htmlFor="tax-country" className={label}>{t('tax.rules_choice')}</label>
              <select id="tax-country" value={d.country || ''} onChange={(e) => saveTax({ country: e.target.value || null })} className={field}>
                <option value="">{t('tax.country_none')}</option>
                {d.country && !d.names?.[d.country] && <option value={d.country}>{countryName(d.country)}</option>}
                {Object.entries(d.names || {}).map(([code, name]) => <option key={code} value={code}>{name}</option>)}
              </select>
            </div>
          )}
          {asks('allowance') && (
            <div>
              <label htmlFor="tax-allowance" className={label}>{t('tax.allowance_year', { sign: currencySign(d.currency) })}</label>
              <NumberField id="tax-allowance" value={d.allowance} onSave={(v) => saveTax({ allowance: v })} />
              {legal && (
                <div className="flex flex-wrap gap-1.5 mt-1.5">
                  <button className={small} onClick={() => saveTax({ allowance: legal.single })}>{t('tax.single', { amount: money(legal.single, d.currency, 0) })}</button>
                  <button className={small} onClick={() => saveTax({ allowance: legal.joint })}>{t('tax.joint', { amount: money(legal.joint, d.currency, 0) })}</button>
                </div>
              )}
            </div>
          )}
          {asks('church') && (
            <div>
              <label htmlFor="tax-church" className={label}>{t('tax.church')}</label>
              <select id="tax-church" value={d.church || ''} onChange={(e) => saveTax({ church: e.target.value || null })} className={field}>
                <option value="">{t('tax.church_none')}</option>
                {d.states.map((s) => <option key={s.id} value={s.id}>{t('tax.church_state', { state: s.name, rate: percent(s.percent) })}</option>)}
              </select>
            </div>
          )}
          {asks('rate') && (
            <div>
              <label htmlFor="tax-rate" className={label}>{t('tax.own_rate')}</label>
              <NumberField id="tax-rate" value={d.rate} onSave={(v) => saveTax({ rate: v })} />
            </div>
          )}
        </div>
        {(d.unknown_country || (d.country && !d.names?.[d.country])) && <TaxProfiles d={d} />}
        {d.currency_unsaid && !inEuroArea(d.names?.[d.country]) && <UnsaidCurrency d={d} />}
        {isNative ? <p className="text-[11px] text-slate-500">{t('tax.own_pc')}</p> : <OwnRules d={d} />}
        {d.papers.length > 0 && (
          <div>
            <h4 className="text-xs font-semibold text-slate-300">{t('tax.papers')}</h4>
            <p className="text-[11px] text-slate-500 mb-2">{t('tax.papers_hint')}</p>
            <ul className="max-h-96 overflow-y-auto divide-y divide-slate-800/60">
              {d.papers.map((p) => (
                <li key={p.isin} className="py-1.5 grid grid-cols-1 sm:grid-cols-2 gap-x-3 gap-y-1 items-center">
                  <span className={`text-xs break-words ${p.by === 'unclear' ? 'text-amber-300' : 'text-slate-300'}`}>{p.name || p.isin}</span>
                  <KindSelect isin={p.isin} />
                </li>
              ))}
            </ul>
          </div>
        )}
        {d.country && <details className="text-[11px] text-slate-500">
          <summary className="cursor-pointer py-1">{t('tax.sources', { year: d.checked_until })}</summary>
          <ul className="mt-1 space-y-1">
            {d.sources.map((s) => <li key={s.url + s.title}><a href={s.url} target="_blank" rel="noreferrer" className="underline break-words max-md:flex max-md:items-center max-md:min-h-10">{s.title}</a></li>)}
          </ul>
        </details>}
      </div>
    </Fold>
  );
}

/** Own rules from before the currency was asked for count as euro; for a country outside the euro area somebody has to look. */
function UnsaidCurrency({ d }) {
  const say = (currency) => currency && attempt(async () => { put(URL, await send(`${ROOT}/own/currency`, { code: d.country, currency })); });
  return (
    <div data-tax-unsaid className="space-y-1.5 text-xs text-amber-300">
      <p>{t('tax.own_unsaid')}{isNative && ` ${t('tax.own_unsaid_pc')}`}</p>
      {!isNative && (
        <select aria-label={t('tax.own_unsaid_pick', { name: d.names[d.country] })} value="" onChange={(e) => say(e.target.value)} className={field}>
          <option value="">{t('tax.own_unsaid_pick', { name: d.names[d.country] })}</option>
          {currencies().map(([code, name]) => <option key={code} value={code}>{`${name} (${code})`}</option>)}
        </select>
      )}
    </div>
  );
}

/* ---------------------------------------------------------------- newer rules, only on request */

const PERCENT = /^(rate\.(income|surcharge|church\.|scale\.)|kinds\..*_free$|pots\..*others_percent$)/;
/** One value of a profile in words, amounts in the currency of the profile. Whatever comes from the file itself is shown as plain text. */
function valueText(path, v, ccy) {
  if (v === undefined || v === null) return t('tax.word_none');
  if (typeof v === 'boolean') return t(v ? 'common.yes' : 'common.no');
  if (path === 'missing') return v.map((k) => t(`tax.missing_${k}`)).join('; ') || t('tax.word_none');
  if (path === 'currency') return `${currencyName(v)} (${v})`;
  if (path.startsWith('allowance.')) return money(v, ccy, 0);
  if (typeof v === 'number') return PERCENT.test(path) ? percent(v) : String(v);
  if (path.endsWith('.pot')) return t(`tax.word_pot_${v}`);
  if (path.endsWith('losses_against') || path === 'sale_order' || v === 'ask') return t(`tax.word_${v}`);
  return v;
}

const PLAIN = { 'rate.income': 'income', 'rate.surcharge': 'surcharge', 'rate.church_lowers_income_tax': 'church_lowers', 'allowance.single': 'single',
  'allowance.joint': 'joint', loss_years: 'loss_years', fees_count: 'fees_count', bank_pots: 'bank_pots', 'dividends.pot': 'dividends_pot',
  sale_order: 'sale_order', currency: 'currency', checked_until: 'checked_until', missing: 'missing' };
const OF_KIND = { pot: 'pot', gains_free: 'gains_free', dividends_free: 'dividends_free', free_if_bought_before: 'free_before', free_after_years: 'free_after' };
function valueName({ path, name }, ccy) {
  const [group, part, field] = path.split('.');
  if (PLAIN[path]) return t(`tax.value_${PLAIN[path]}`);
  if (group === 'kinds') return t(`tax.value_${OF_KIND[field]}`, { kind: plainKind(part, null) });
  if (group === 'pots') return t(`tax.value_${field}`, { pot: t(`tax.word_pot_${part}`) });
  if (path.startsWith('rate.scale.')) return t('tax.value_scale', { amount: money(Number(field), ccy, 0) });
  if (path.startsWith('rate.church.')) return t('tax.value_church', { state: name });
  return t('tax.value_sources');
}

/** The currency of the old values: another one only where it changes itself. */
const before = (f) => { const c = f.changes.find((x) => x.path === 'currency'); return c && 'old' in c ? c.old : f.currency; };

const Checked = ({ checked }) => <span className={checked ? 'text-emerald-400' : 'text-amber-300'}>{t(checked ? 'tax.checked' : 'tax.not_checked')}</span>;

/** Which rules count, and newer ones from GitHub: searched by a press of the button, shown value by value, then taken over by another. */
function TaxProfiles({ d }) {
  const [state, setState] = useState({}); // busy, problem, found, refused, done
  const run = async (step) => {
    setState((s) => ({ ...s, busy: true, problem: '' }));
    try { setState(await step()); } catch (e) { setState({ problem: e.message }); }
  };
  const search = () => run(async () => {
    const { found, refused } = await send(`${ROOT}/profiles/check`, {});
    return { found, refused };
  });
  const take = () => run(async () => {
    put(URL, await send(`${ROOT}/profiles/apply`, { files: state.found.map((f) => f.sha256) }));
    return { done: true };
  });
  const { found = [], refused = [] } = state;
  return (
    <div data-tax-profiles className="space-y-2 text-xs">
      {d.unknown_country && d.country && <p className="text-amber-300">{t('tax.warn_country', { country: countryName(d.unknown_country), used: countryName(d.country) })}</p>}
      {d.profile && (
        <p className="text-slate-400">
          {t('tax.profile', { country: d.names?.[d.country] || countryName(d.country), year: d.profile.year, version: d.profile.version })}{' · '}<Checked checked={d.profile.checked} />
        </p>
      )}
      <button type="button" disabled={state.busy} onClick={search} className={`${small} min-h-10 disabled:opacity-50`}>{t(state.busy ? 'tax.profiles_searching' : 'tax.profiles_search')}</button>
      <p className="text-[11px] text-slate-500">{t('tax.profiles_note')}</p>
      <div role="status" className="space-y-1">
        {state.problem && <p className="text-rose-300">{state.problem}</p>}
        {state.done && <p className="text-emerald-400">{t('tax.profiles_done')}</p>}
        {state.found && !found.length && !refused.length && <p className="text-slate-300">{t('tax.profiles_current')}</p>}
        {refused.map((r) => <p key={r.country + r.year} className="text-amber-300">{t('tax.profiles_refused', { country: countryName(r.country), year: r.year, reason: t(`tax.refused_${r.reason}`) })}</p>)}
      </div>
      {found.map((f) => (
        <div key={f.sha256} data-tax-found className="rounded-xl border border-slate-800 p-3 space-y-1.5">
          <p className="text-slate-300">{t('tax.profile', { country: countryName(f.country), year: f.year, version: f.version })}{' · '}<Checked checked={f.checked} /></p>
          <h5 className="text-slate-500">{t('tax.profiles_changes')}</h5>
          <ul className="max-h-72 overflow-y-auto divide-y divide-slate-800/60">
            {f.changes.map((c) => (
              <li key={c.path} className="py-1 flex flex-wrap justify-between gap-x-3">
                <span className="text-slate-400">{valueName(c, 'new' in c ? f.currency : before(f))}</span>
                <span className="text-slate-200 break-words min-w-0">{'old' in c && <><s className="text-slate-500">{valueText(c.path, c.old, before(f))}</s>{' → '}</>}{valueText(c.path, c.new, f.currency)}</span>
              </li>
            ))}
          </ul>
        </div>
      ))}
      {found.length > 0 && (
        <div className="flex gap-2">
          <button type="button" disabled={state.busy} onClick={take} className="px-4 py-2.5 rounded-xl font-medium bg-sky-500/15 text-sky-300 border border-sky-500/30 hover:bg-sky-500/25 disabled:opacity-50">{t('tax.profiles_use')}</button>
          <button type="button" disabled={state.busy} onClick={() => setState({})} className={small}>{t('common.cancel')}</button>
        </div>
      )}
    </div>
  );
}

const base64 = (file) => new Promise((done, failed) => {
  const reader = new FileReader();
  reader.onload = () => done(String(reader.result).split(',')[1] || '');
  reader.onerror = () => failed(new Error(t('tax.own_unreadable')));
  reader.readAsDataURL(file);
});

/** Rules in the user's own words or files. The AI's draft is shown value by value and counts only after a second press. */
function OwnRules({ d }) {
  const [text, setText] = useState('');
  const [pdf, setPdf] = useState('');
  const [country, setCountry] = useState('');
  const [state, setState] = useState({}); // busy, problem, draft, asked, copied
  const run = async (step) => {
    setState((s) => ({ ...s, busy: true, problem: '' }));
    try { setState(await step()); } catch (e) { setState({ problem: e.message }); }
  };
  const read = async (file) => {
    if (!file) return;
    if (file.name.toLowerCase().endsWith('.pdf')) setPdf(await base64(file));
    else { const more = await file.text(); setText((t0) => (t0 ? `${t0}\n\n${more}` : more)); }
  };
  const research = () => run(async () => {
    const found = (await send(`${ROOT}/own/research`, { country })).text;
    setText(found);
    return {};
  });
  const copy = () => run(async () => {
    const { prompt } = await send(`${ROOT}/own/prompt`, { country });
    try { await navigator.clipboard.writeText(prompt); } catch { return { asked: prompt }; } // to be copied by hand
    return { copied: true };
  });
  const make = () => run(async () => ({ draft: await send(`${ROOT}/own/draft`, { text, pdf }) }));
  const use = () => run(async () => { put(URL, await send(`${ROOT}/own/save`, { code: state.draft.code })); setText(''); setPdf(''); return {}; });
  const remove = (code) => run(async () => { put(URL, await send(`${ROOT}/own/delete`, { code })); return {}; });
  const { draft } = state;
  const leftOut = draft ? [...(draft.values.find((c) => c.path === 'missing')?.new || []).map((k) => t(`tax.missing_${k}`)), ...draft.not_covered] : [];
  return (
    <div data-tax-own className="space-y-2 text-xs">
      <label htmlFor="tax-own-text" className={label}>{t('tax.own_title')}</label>
      <label htmlFor="tax-own-country" className="block text-[11px] text-slate-500">{t('tax.own_country')}</label>
      <input id="tax-own-country" value={country} maxLength={60} onChange={(e) => setCountry(e.target.value)} className={field} />
      <div className="flex flex-wrap gap-2">
        <button type="button" disabled={state.busy || country.trim().length < 2} onClick={research} className={`${small} min-h-10 disabled:opacity-50`}>{t(state.busy ? 'tax.own_working' : 'tax.own_research')}</button>
        <button type="button" disabled={state.busy || country.trim().length < 2} onClick={copy} className={`${small} min-h-10 disabled:opacity-50`}>{t(state.copied ? 'common.copied' : 'tax.own_copy')}</button>
      </div>
      {state.asked && <textarea readOnly rows={4} value={state.asked} aria-label={t('tax.own_copy')} onFocus={(e) => e.target.select()} className={field} />}
      <p className="text-[11px] text-slate-500">{t('tax.own_intro')}</p>
      <textarea id="tax-own-text" rows={5} value={text} onChange={(e) => setText(e.target.value)} className={field} />
      <input type="file" aria-label={t('tax.own_file')} accept=".txt,.md,.pdf,text/plain,text/markdown,application/pdf" onChange={(e) => read(e.target.files[0])} className="block max-w-full text-slate-400" />
      <button type="button" disabled={state.busy || !(text.trim() || pdf)} onClick={make} className={`${small} min-h-10 disabled:opacity-50`}>{t(state.busy ? 'tax.own_working' : 'tax.own_make')}</button>
      <div role="status">{state.problem && <p className="text-rose-300">{state.problem}</p>}</div>
      {draft && (
        <div data-tax-draft className="rounded-xl border border-slate-800 p-3 space-y-1.5">
          <p className="text-slate-300">{draft.name}{' · '}<Checked checked={false} /></p>
          <ul className="max-h-72 overflow-y-auto divide-y divide-slate-800/60">
            {draft.values.filter((c) => !c.path.startsWith('sources.') && c.path !== 'checked_until' && c.path !== 'missing').map((c) => (
              <li key={c.path} className="py-1 flex flex-wrap justify-between gap-x-3">
                <span className="text-slate-400">{valueName(c, draft.currency)}</span>
                <span className={`break-words min-w-0 ${c.path === 'currency' ? 'font-semibold text-white' : 'text-slate-200'}`}>{valueText(c.path, c.new, draft.currency)}</span>
              </li>
            ))}
          </ul>
          {leftOut.length > 0 && (
            <div className="text-amber-300">
              <p>{t('tax.own_left_out')}</p>
              <ul className="list-disc pl-4">{leftOut.map((s) => <li key={s}>{s}</li>)}</ul>
            </div>
          )}
          <div className="flex gap-2">
            <button type="button" disabled={state.busy} onClick={use} className="px-4 py-2.5 rounded-xl font-medium bg-sky-500/15 text-sky-300 border border-sky-500/30 hover:bg-sky-500/25 disabled:opacity-50">{t('tax.own_use')}</button>
            <button type="button" disabled={state.busy} onClick={() => setState({})} className={small}>{t('common.cancel')}</button>
          </div>
        </div>
      )}
      {Object.entries(d.names || {}).map(([code, name]) => (
        <button key={code} type="button" disabled={state.busy} onClick={() => remove(code)} className={`${small} block`}>{t('tax.own_delete', { name })}</button>
      ))}
    </div>
  );
}

/** How the country calculates, as one short paragraph. */
export function TaxBasis({ d }) {
  const b = d.basis;
  if (!b || b.bank_pots) return <p className="text-[11px] text-slate-500">{t('tax.estimate', { rate: d.rate_percent == null ? '–' : percent(d.rate_percent) })}</p>;
  const lines = [
    b.rate_to != null ? t('tax.basis_scale', { from: percent(d.rate_percent), to: percent(b.rate_to) }) : d.rate_percent == null ? null : t('tax.basis_rate', { rate: percent(d.rate_percent) }),
    ...(b.gains_free ? [t('tax.basis_gains_free')] : [
      t(b.order === 'average' ? 'tax.basis_average' : 'tax.basis_fifo'),
      b.fees ? null : t('tax.basis_no_fees'),
      b.loss_years == null ? null : b.loss_years === 0 ? t('tax.basis_same_year') : t('tax.basis_loss_years', { n: b.loss_years }),
    ]),
  ];
  return <p className="text-[11px] text-slate-500">{lines.filter(Boolean).join(' ')}</p>;
}

/** Said where the tax is in another currency than the one the user chose for the app. */
export function TaxCurrency({ d }) {
  const chosen = useChosenCurrency(), ccy = d.currency || EURO;
  return chosen === ccy ? null : <p data-tax-currency className="text-xs text-slate-500">{t('tax.currency_note', { name: currencyName(ccy) })}</p>;
}

/** "Musterwerke AG (02.03.2026), …": the first few of what could not be converted. */
const named = (rows) => rows.slice(0, 5).map((r) => (r.date ? `${r.name || '?'} (${date(r.date)})` : r.name || '?')).join(', ') + (rows.length > 5 ? ', …' : '');

/** Under every result: what may be wrong with this one, that it is an estimate, and what is never part of it. */
export function TaxNotes({ d, missing = d.missing, disclaimer = true }) {
  const now = d.year == null ? null : Number(d.year);
  const warnings = [
    disclaimer && d.unknown_country && d.country ? t('tax.warn_country', { country: countryName(d.unknown_country), used: countryName(d.country) }) : null,
    d.tax_rate_percent === null || d.rate_percent === null ? t('tax.warn_rate') : null,
    d.unclear > 0 || d.kind_by === 'unclear' ? t('tax.warn_unclear', { n: d.unclear || 1 }) : null,
    d.no_cost > 0 ? t('tax.warn_no_cost', { n: d.no_cost }) : null,
    d.currency && !d.ecb ? t('tax.no_rates', { name: currencyName(d.currency) }) : d.no_rate?.length ? t('tax.warn_no_rate', { n: d.no_rate.length, list: named(d.no_rate) }) : null,
    d.private_early > 0 ? t('tax.warn_private', { n: d.private_early }) : null,
    d.by_lots === false ? t('tax.warn_average') : null,
    now && d.rules_year && d.rules_year !== now ? t('tax.warn_rules', { rules: d.rules_year, year: now }) : null,
  ].filter(Boolean);
  return (
    <div className="space-y-1 text-[11px]">
      {warnings.map((w) => <p key={w} className="text-amber-300">{w}</p>)}
      {disclaimer && d.ecb && <p data-tax-rates className="text-slate-500">{t('tax.rates_used', { day: date(d.ecb.day), rate: money(d.ecb.rate, d.currency, 4) })}</p>}
      {disclaimer && <p className="text-slate-500">{t('tax.not_advice', { list: (missing || []).map((k) => t(`tax.missing_${k}`)).join('; ') })}{d.checked === false && ` ${t('tax.not_checked')}`}</p>}
    </div>
  );
}
