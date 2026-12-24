import { useState } from 'react';
import { AppWindow, Bell, Bot, Languages, PartyPopper } from 'lucide-react';
import { Card } from './Views';
import Notifications from './Notifications';
import { SurpriseSettings } from './Surprise';
import AiAccess from './AiAccess';
import AppCard from './AppCard';
import { t, getChoice, languages, offered, setLanguage } from './i18n';

/* Behind the gear: everything that is set once. Broker accounts and devices stay in the tab "Sync". */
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

// AI access and the address of the app exist on the PC only
const PAGES = [
  { id: 'notify', icon: Bell, get label() { return t('settings.tab_notify'); } },
  { id: 'surprise', icon: PartyPopper, get label() { return t('settings.tab_surprise'); } },
  { id: 'language', icon: Languages, get label() { return t('language.title'); } },
  { id: 'ai', icon: Bot, pc: true, get label() { return t('settings.tab_ai'); } },
  { id: 'app', icon: AppWindow, pc: true, get label() { return t('appcard.title'); } },
];

export function SettingsView({ page, onPage, phone }) {
  const pages = PAGES.filter((p) => !p.pc || !phone);
  const open = pages.some((p) => p.id === page) ? page : 'notify';
  return (
    <div className="max-w-5xl mx-auto">
      <h1 className="text-lg font-semibold mb-3 sm:mb-4 px-1">{t('common.settings')}</h1>
      <div className="flex flex-col md:flex-row md:items-start gap-4 md:gap-6">
        <div role="tablist" aria-orientation="vertical" className="md:w-56 md:shrink-0 md:sticky md:top-20 flex flex-col gap-0.5 rounded-2xl border border-slate-800 bg-slate-900/60 p-1.5">
          {pages.map(({ id, label, icon: Icon }) => (
            <button key={id} role="tab" aria-selected={open === id} onClick={() => onPage(id)}
              className={`flex items-center gap-3 px-3 py-2.5 rounded-xl text-sm text-left ${open === id ? 'bg-slate-800 text-white' : 'text-slate-400 hover:text-slate-200 hover:bg-slate-800/50'}`}>
              <Icon size={16} className={`shrink-0 ${open === id ? 'text-sky-400' : ''}`} />{label}
            </button>
          ))}
        </div>
        <div className="flex-1 min-w-0 max-w-3xl space-y-4">
          {open === 'notify' ? <Notifications phone={phone} />
            : open === 'surprise' ? <SurpriseSettings />
            : open === 'language' ? <LanguageCard />
            : open === 'ai' ? <AiAccess />
            : <AppCard Card={Card} />}
        </div>
      </div>
    </div>
  );
}
