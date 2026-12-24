import { useState } from 'react';
import { put, useData } from './cache';
import { Card } from './Views';
import { Placeholder } from './Placeholder';
import { t } from './i18n';

/** Which model answers which task in the app. The simulation's agent is fixed and not offered here. */
export default function AiModels() {
  const { data, error } = useData('/api/ai-models');
  const [problem, setProblem] = useState(false);
  const save = async (task, model) => {
    setProblem(false);
    const res = await fetch('/api/ai-models', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ task, model }) }).catch(() => null);
    if (!res?.ok) return setProblem(true);
    put('/api/ai-models', await res.json());
  };

  if (!data && error) return null;
  return (
    <Card title={t('models.title')}>
      {!data ? <Placeholder h={80} /> : (
        <div className="space-y-2">
          {[['dashboard', t('models.dashboard')], ['chat', t('models.chat')]].map(([task, label]) => (
            <label key={task} className="flex items-center justify-between gap-3 text-sm text-slate-200">
              {label}
              <select value={data.tasks[task]} onChange={(e) => save(task, e.target.value)} className="rounded-lg bg-slate-950 border border-slate-700 px-3 py-1.5">
                {data.choices.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
              </select>
            </label>
          ))}
        </div>
      )}
      <p className="text-[11px] text-slate-500 mt-3">{t('models.note')}</p>
      {problem && <div className="text-xs text-rose-400 mt-2">{t('common.save_failed')}</div>}
    </Card>
  );
}
