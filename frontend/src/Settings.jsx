import { useState } from 'react';
import { Native, isNative } from './local/net';
import { AppWindow, Bell, Bot, Coins, Languages, LayoutGrid, Lock, PartyPopper, Scale, ShieldCheck, Tags } from 'lucide-react';
import { Card } from './Views';
import Notifications from './Notifications';
import { SurpriseSettings } from './Surprise';
import AiAccess from './AiAccess';
import AiModels from './AiModels';
import { setAiOn, useAiOn } from './kiPanel';
import AppCard from './AppCard';
import BackupsCard from './BackupsCard';
import UpdateCard from './UpdateCard';
import { put, useData } from './cache';
import EncryptionCard from './EncryptionCard';
import SecurityCard from './SecurityCard';
import Licenses from './Licenses';
import { saveMarks, useDepotMarks } from './depotKind';
import { DEPOTS, KINDS, kindOf } from './depots';
import { useComparisons } from './comparisonList';
import { WrapSelect } from './WrapSelect';
import { t, date, deviceRegion, getChoice, getLang, getRegion, languageRegion, languages, money, offered, regions, setLanguage, setRegion } from './i18n';
import { EURO, SWITCH, countryName, currencies, currencyName, suggested } from './currency';

/* Behind the gear: everything that is set once. Broker accounts and devices stay in the tab "Sync". */
/** Translated by a machine and not checked by a native speaker. */
const MACHINE = ['fr', 'es'];

/** How numbers, amounts, dates and times are written: of the device, or chosen. Who used the app before sees the form of the language until then. */
function RegionChoice() {
  const [chosen, setChosen] = useState(getRegion);
  const [error, setError] = useState('');
  const pick = async (code) => {
    setError('');
    try { await setRegion(code); setChosen(code); } catch { setError(t('common.save_failed')); }
  };
  const own = deviceRegion(), names = regions().map((code) => [code, countryName(code)]).sort((a, b) => a[1].localeCompare(b[1], getLang()));
  const before = t('formats.as_before', { name: countryName(languageRegion()) }), auto = own ? t('formats.auto', { name: countryName(own) }) : t('formats.auto_unknown');
  return (
    <div className="mt-5 pt-4 border-t border-slate-800">
      <label htmlFor="region" className="block text-sm font-medium text-slate-200 mb-2">{t('formats.title')}</label>
      <WrapSelect id="region" value={chosen} onChange={(e) => pick(e.target.value)} className="w-full max-w-sm bg-slate-800 border border-slate-700 rounded-lg px-2.5 py-2 text-sm text-slate-100"
        text={chosen === '' ? before : chosen === 'auto' ? auto : countryName(chosen)}>
        {chosen === '' && <option value="">{before}</option>}
        <option value="auto">{auto}</option>
        {names.map(([code, name]) => <option key={code} value={code}>{name}</option>)}
      </WrapSelect>
      <p data-region-example className="text-xs text-slate-300 mt-2 tabular-nums">{t('formats.example', { example: `${money(-1234567.5, 'EUR')} · ${date('2026-11-05 14:05', 'full')}` })}</p>
      <p className="text-[11px] text-slate-500 mt-2">{t('formats.note')}</p>
      {error && <div className="text-xs text-rose-400 mt-2">{error}</div>}
    </div>
  );
}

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
      <RegionChoice />
    </Card>
  );
}

/** The currency amounts are shown in, the same on PC and phone. What is stored stays in euro. */
function CurrencyCard() {
  const chosen = useData('/api/currency').data;
  const code = chosen?.currency;
  const rate = useData(code && code !== EURO ? '/api/currency/rate' : '').data;
  const [error, setError] = useState('');
  const hint = chosen && !chosen.updated_at && suggested();
  const pick = async (currency) => {
    setError('');
    try {
      const res = await fetch('/api/currency', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ currency }) });
      if (!res.ok) throw new Error(res.statusText);
      put('/api/currency', await res.json());
    } catch { setError(t('common.save_failed')); }
  };
  return (
    <Card title={t('currency.title')}>
      <select data-currency aria-label={t('currency.title')} value={code || EURO} disabled={!chosen} onChange={(e) => pick(e.target.value)}
        className="w-full min-h-10 px-3 py-2 text-sm rounded-xl bg-slate-800 border border-slate-700 text-white outline-none focus:border-sky-500">
        {currencies().map(([c, name]) => <option key={c} value={c}>{name} ({c})</option>)}
      </select>
      {hint && (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-2 mt-3 text-sm text-slate-300">
          <span>{t('currency.device', { name: currencyName(hint) })}</span>
          <button data-currency-hint onClick={() => pick(hint)}
            className="px-3 py-2.5 rounded-xl text-sm font-medium bg-sky-500/15 text-sky-300 border border-sky-500/30 hover:bg-sky-500/25">{t('currency.use', { code: hint })}</button>
        </div>
      )}
      {rate && rate.currency === code && code !== EURO && (
        <p className="text-sm text-slate-300 mt-3">{rate.rate ? t('currency.rate', { rate: money(rate.rate, code, 4), day: { date: rate.day } }) : t('currency.no_rate')}</p>
      )}
      <p className="text-[11px] text-slate-500 mt-3">{t('currency.note')}</p>
      <p className="text-[11px] text-slate-500 mt-1">{t('currency.stays')}</p>
      {error && <div className="text-xs text-rose-400 mt-2">{error}</div>}
    </Card>
  );
}

/** Which sign each depot carries. Only the sign: nothing else in the app depends on it. */
function DepotKindCard() {
  const marks = useDepotMarks();
  const books = useComparisons()?.books;
  const [error, setError] = useState('');
  const pick = async (id, kind) => {
    setError('');
    try { await saveMarks({ ...marks, [id]: kind }); } catch { setError(t('common.save_failed')); }
  };
  return (
    <Card title={t('depot_kind.title')}>
      <div className="space-y-2">
        {DEPOTS.filter((d) => d.id === 'real' || books?.[d.id]).map((d) => (
          <div key={d.id} className="flex items-center justify-between gap-3" role="radiogroup" aria-label={t(d.label)} data-depot={d.id}>
            <span className="text-sm text-slate-200 min-w-0">{t(d.label)}</span>
            <span className="flex gap-1 p-1 rounded-xl bg-slate-950/50 border border-slate-800 shrink-0">
              {KINDS.map((k) => (
                <button key={k} role="radio" aria-checked={kindOf(marks, d.id) === k} disabled={!marks} onClick={() => pick(d.id, k)}
                  className={`px-3 py-1 rounded-lg text-xs transition ${kindOf(marks, d.id) === k ? 'bg-slate-800 text-white' : 'text-slate-400 hover:text-slate-200'}`}>{t(`depot_kind.${k}`)}</button>
              ))}
            </span>
          </div>
        ))}
      </div>
      <p className="text-[11px] text-slate-500 mt-3">{t('depot_kind.note')}</p>
      {error && <div className="text-xs text-rose-400 mt-2">{error}</div>}
    </Card>
  );
}

/** Hides the AI of this app; access for other AIs and the simulation have their own settings. */
function AiSwitchCard() {
  const on = useAiOn();
  return (
    <Card title={t('settings.tab_ai')}>
      <label className="flex items-start gap-2.5 cursor-pointer">
        <input type="checkbox" data-ai-switch className="w-4 h-4 mt-0.5 accent-sky-500" checked={on} onChange={(e) => setAiOn(e.target.checked)} />
        <span>
          <span className="block text-sm text-slate-200">{t('settings.ai_show')}</span>
          <span className="block text-[11px] text-slate-500">{t('settings.ai_show_note')}</span>
        </span>
      </label>
    </Card>
  );
}

/** The phone's own screen: before Android 12 a home screen offers it only while a widget is being added. */
function WidgetsCard() {
  return (
    <Card title={t('widgets.title')}>
      <p className="text-sm text-slate-300">{t('widgets.note')}</p>
      <button data-widget-settings onClick={() => Native.widgetSettings()}
        className="mt-3 px-4 py-2.5 rounded-xl text-sm font-medium bg-sky-500/15 text-sky-300 border border-sky-500/30 hover:bg-sky-500/25">{t('widgets.open')}</button>
    </Card>
  );
}

// AI access, encryption and backups and the address of the app exist on the PC only; of the page "app" the phone shows the version
const PAGES = [
  { id: 'notify', icon: Bell, get label() { return t('settings.tab_notify'); } },
  { id: 'surprise', icon: PartyPopper, get label() { return t('settings.tab_surprise'); } },
  { id: 'depots', icon: Tags, get label() { return t('depot_kind.title'); } },
  { id: 'widgets', icon: LayoutGrid, native: true, get label() { return t('widgets.title'); } },
  { id: 'language', icon: Languages, get label() { return t('language.title'); } },
  { id: 'currency', icon: Coins, get off() { return !SWITCH.ready; }, get label() { return t('currency.title'); } },
  { id: 'ai', icon: Bot, pc: true, get label() { return t('settings.tab_ai'); } },
  { id: 'data', icon: Lock, pc: true, get label() { return t('settings.tab_data'); } },
  { id: 'security', icon: ShieldCheck, lock: true, get label() { return t('settings.tab_security'); } },
  { id: 'app', icon: AppWindow, get label() { return t('settings.tab_app'); } },
  { id: 'licenses', icon: Scale, get label() { return t('licenses.title'); } },
];

export function SettingsView({ page, onPage, phone }) {
  const pages = PAGES.filter((p) => (!p.pc || !phone) && (!p.lock || !phone || isNative) && (!p.native || isNative) && !p.off);
  const open = pages.some((p) => p.id === page) ? page : 'notify';
  const newer = !!useData('/api/update').data?.newer;
  return (
    <div className="max-w-5xl mx-auto">
      <h1 className="text-lg font-semibold mb-3 sm:mb-4 px-1">{t('common.settings')}</h1>
      <div className="flex flex-col md:flex-row md:items-start gap-4 md:gap-6">
        <div role="tablist" aria-orientation="vertical" className="md:w-56 md:shrink-0 md:sticky md:top-20 flex flex-col gap-0.5 rounded-2xl border border-slate-800 bg-slate-900/60 p-1.5">
          {pages.map(({ id, label, icon: Icon }) => (
            <button key={id} role="tab" aria-selected={open === id} onClick={() => onPage(id)}
              className={`flex items-center gap-3 px-3 py-2.5 rounded-xl text-sm text-left ${open === id ? 'bg-slate-800 text-white' : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/50'}`}>
              <Icon size={16} className={`shrink-0 ${open === id ? 'text-sky-400' : ''}`} />{label}
              {id === 'app' && newer && <span role="img" aria-label={t('update.dot')} className="ml-auto w-2 h-2 rounded-full bg-sky-400" />}
            </button>
          ))}
        </div>
        <div className="flex-1 min-w-0 max-w-3xl space-y-4">
          {open === 'notify' ? <Notifications phone={phone} />
            : open === 'surprise' ? <SurpriseSettings />
            : open === 'depots' ? <DepotKindCard />
            : open === 'widgets' ? <WidgetsCard />
            : open === 'language' ? <LanguageCard />
            : open === 'currency' ? <CurrencyCard />
            : open === 'ai' ? <><AiSwitchCard /><AiModels /><AiAccess /></>
            : open === 'data' ? <><EncryptionCard Card={Card} /><BackupsCard Card={Card} /></>
            : open === 'security' ? <SecurityCard Card={Card} />
            : open === 'licenses' ? <Licenses Card={Card} />
            : <><UpdateCard Card={Card} />{!phone && <AppCard Card={Card} />}</>}
        </div>
      </div>
    </div>
  );
}
