import { useEffect, useState } from 'react';
import { APP, t } from './i18n';

const GROUPS = ['own', 'content', 'web', 'android', 'rust', 'python'];

// a part of the build, so it is there without a network; loaded only when this page is opened
const load = () => import('./licenses.json').then((m) => m.default);

function Entry({ part, texts }) {
  const [open, setOpen] = useState(false);
  return (
    <details onToggle={(e) => setOpen(e.currentTarget.open)} data-part={part.name}>
      <summary className="cursor-pointer py-1.5 text-sm text-slate-200 break-words">
        {part.name.replace('{app}', APP)} <span className="text-slate-500">{part.version}</span> <span className="text-[11px] text-slate-400">{part.license}</span>
      </summary>
      {open && (
        <div className="pb-3 space-y-2">
          {part.notice && <p className="text-xs text-slate-400 break-words">{part.notice}</p>}
          {!part.texts.length && <p className="text-xs text-amber-300">{t('licenses.no_text')}</p>}
          {part.texts.map((key) => (
            <pre key={key} lang="en" className="max-h-80 overflow-auto rounded-lg bg-slate-950 border border-slate-800 p-3 text-[11px] text-slate-400 whitespace-pre-wrap break-words">{texts[key]}</pre>
          ))}
        </div>
      )}
    </details>
  );
}

function Group({ id, parts, texts }) {
  const [open, setOpen] = useState(false);
  return (
    <details onToggle={(e) => { if (e.target === e.currentTarget) setOpen(e.currentTarget.open); }} data-group={id} className="rounded-xl border border-slate-800 px-3">
      <summary className="cursor-pointer py-2.5 text-sm text-slate-100">{t(`licenses.group_${id}`)} <span className="text-slate-500">({parts.length})</span></summary>
      {open && <div className="pb-2 max-h-[60vh] overflow-y-auto">{parts.map((p) => <Entry key={`${p.name}@${p.version}`} part={p} texts={texts} />)}</div>}
    </details>
  );
}

/** Licences and copyright notices of the app and of everything it is built from (tools/licenses.py). */
export default function Licenses({ Card }) {
  const [data, setData] = useState(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => { load().then(setData, () => setFailed(true)); }, []);
  return (
    <Card title={t('licenses.title')}>
      <p className="text-xs text-slate-400 mb-3">{t('licenses.intro')}</p>
      {failed ? <p className="text-sm text-rose-400">{t('common.failed')}</p>
        : !data ? <p className="text-sm text-slate-500">{t('licenses.loading')}</p>
        : (
          <div className="space-y-2">
            {GROUPS.map((id) => <Group key={id} id={id} parts={data.parts.filter((p) => p.group === id)} texts={data.texts} />)}
          </div>
        )}
    </Card>
  );
}
