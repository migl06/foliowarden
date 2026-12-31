// What the tax calculation has to know from the user: country, allowance, church tax, and what kind of paper each one is.
import { useEffect, useState } from 'react';
import { put, useData } from './cache';
import { Fold } from './Fold';
import { attempt, send } from './send';
import { eur } from './utils';
import { percent, t } from './i18n';

const URL = '/api/tax/settings';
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

const kindName = (k) => (k.free > 0 && k.free < 100 ? t('tax.kind_free', { kind: t(`tax.kind_${k.id}`), free: percent(k.free) }) : t(`tax.kind_${k.id}`));

/** The kind of one paper: the app's suggestion, or what the user chose. */
export function KindSelect({ isin }) {
  const { data } = useData(URL);
  const paper = data?.papers?.find((p) => p.isin === isin);
  if (!paper) return null;
  return (
    <select aria-label={t('tax.kind_of', { name: paper.name })} value={paper.by === 'user' ? paper.kind : ''} onChange={(e) => saveTax({ kinds: { [isin]: e.target.value || null } })} className={field}>
      <option value="">{paper.by === 'user' ? t('tax.kind_auto') : paper.by === 'unclear' ? t('tax.kind_unclear') : t('tax.kind_suggested', { kind: t(`tax.kind_${paper.kind}`) })}</option>
      {data.kinds.map((k) => <option key={k.id} value={k.id}>{kindName(k)}</option>)}
    </select>
  );
}

function NumberField({ value, onSave, id }) {
  const [text, setText] = useState('');
  useEffect(() => setText(value == null ? '' : String(value)), [value]);
  const save = () => {
    const v = parseFloat(text.replace(',', '.'));
    if (Number.isFinite(v) && v >= 0 && v !== value) onSave(v); else setText(value == null ? '' : String(value));
  };
  return <input id={id} inputMode="decimal" value={text} onChange={(e) => setText(e.target.value)} onBlur={save} onKeyDown={(e) => e.key === 'Enter' && e.target.blur()} className={field} />;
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
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          <div>
            <label htmlFor="tax-country" className={label}>{t('tax.country')}</label>
            <select id="tax-country" value={d.country} onChange={(e) => saveTax({ country: e.target.value })} className={field}>
              {d.countries.map((c) => <option key={c} value={c}>{t(`tax.country_${c}`)}</option>)}
            </select>
          </div>
          {asks('allowance') && (
            <div>
              <label htmlFor="tax-allowance" className={label}>{t('tax.allowance_year')}</label>
              <NumberField id="tax-allowance" value={d.allowance} onSave={(v) => saveTax({ allowance: v })} />
              {legal && (
                <div className="flex flex-wrap gap-1.5 mt-1.5">
                  <button className={small} onClick={() => saveTax({ allowance: legal.single })}>{t('tax.single', { amount: eur(legal.single, 0) })}</button>
                  <button className={small} onClick={() => saveTax({ allowance: legal.joint })}>{t('tax.joint', { amount: eur(legal.joint, 0) })}</button>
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
        <details className="text-[11px] text-slate-500">
          <summary className="cursor-pointer py-1">{t('tax.sources', { year: d.checked_until })}</summary>
          <ul className="mt-1 space-y-1">
            {d.sources.map((s) => <li key={s.url + s.title}><a href={s.url} target="_blank" rel="noreferrer" className="underline break-words">{s.title}</a></li>)}
          </ul>
        </details>
      </div>
    </Fold>
  );
}

/** Under every result: what may be wrong with this one, that it is an estimate, and what is never part of it. */
export function TaxNotes({ d, missing = d.missing, disclaimer = true }) {
  const now = d.year == null ? null : Number(d.year);
  const warnings = [
    d.tax_rate_percent === null || d.rate_percent === null ? t('tax.warn_rate') : null,
    d.unclear > 0 || d.kind_by === 'unclear' ? t('tax.warn_unclear', { n: d.unclear || 1 }) : null,
    d.no_cost > 0 ? t('tax.warn_no_cost', { n: d.no_cost }) : null,
    d.private_early > 0 ? t('tax.warn_private', { n: d.private_early }) : null,
    d.by_lots === false ? t('tax.warn_average') : null,
    now && d.rules_year && d.rules_year !== now ? t('tax.warn_rules', { rules: d.rules_year, year: now }) : null,
  ].filter(Boolean);
  return (
    <div className="space-y-1 text-[11px]">
      {warnings.map((w) => <p key={w} className="text-amber-300">{w}</p>)}
      {disclaimer && <p className="text-slate-500">{t('tax.not_advice', { list: (missing || []).map((k) => t(`tax.missing_${k}`)).join('; ') })}</p>}
    </div>
  );
}
