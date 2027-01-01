// The small screen's simple way to edit a dashboard: the cards as a list, to be ordered, removed and added, also in groups.
import { Fragment, useEffect, useState } from 'react';
import { ChevronDown, ChevronUp, Pencil, Plus, Ungroup } from 'lucide-react';
import { WIDGETS } from './widgets';
import { CardTools, GROUP_COLORS, WidgetOptions, cardTitle, groupName } from './DashboardGrid';
import { t } from './i18n';

const btn = 'shrink-0 p-2 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800 disabled:opacity-25';

/** The heading of a group: move it as a whole, rename it, add a card to it, dissolve it. */
function GroupLine({ group, naming, canStep, onStep, onNaming, onRename, onAdd, onDissolve }) {
  const name = groupName(group);
  const act = (key, Icon, run, more) => <button type="button" onClick={run} title={t(key)} aria-label={`${t(key)}: ${name}`} className={btn} {...more}><Icon size={17} /></button>;
  return (
    <div id={`group-${group.id}`} data-flip={`group-${group.id}`} data-group-line={group.id} className="flex items-center gap-1 pt-2 pl-1 pr-1.5 scroll-mt-20 scroll-mb-44">
      {act('dash.forward', ChevronUp, () => onStep(-1), { disabled: !canStep(-1) })}
      {act('dash.back', ChevronDown, () => onStep(1), { disabled: !canStep(1) })}
      <span className={`shrink-0 w-2 h-2 rounded-full ${GROUP_COLORS[group.color]?.dot || 'bg-slate-500'}`} />
      {naming ? (
        <input autoFocus defaultValue={name} maxLength={40} aria-label={t('kidash.group_name')} onFocus={(e) => e.target.select()}
          onKeyDown={(e) => { if (e.key === 'Enter') e.target.blur(); if (e.key === 'Escape') { e.target.value = name; e.target.blur(); } }}
          onBlur={(e) => onRename(e.target.value.trim())} className="min-w-0 flex-1 min-h-10 px-2 rounded-lg text-base bg-slate-800 border border-sky-500/50 outline-none" />
      ) : <>
        <h3 className="min-w-0 flex-1 truncate text-sm font-medium text-slate-300">{name}</h3>
        {act('kidash.group_rename', Pencil, onNaming, { 'data-rename': true })}
        {act('dash.add_widget', Plus, onAdd)}
        {act('kidash.group_dissolve', Ungroup, onDissolve)}
      </>}
    </div>
  );
}

/** `sections` are those of cardLayout.segments. */
export default function PhoneEdit({ sections, ctx, fresh, naming, canStep, onStep, canStepGroup, onStepGroup, onUpdate, onRemove, onNaming, onRename, onAdd, onDissolve }) {
  const [open, setOpen] = useState(null); // card whose settings are shown
  useEffect(() => { if (fresh?.length === 1) setOpen(fresh[0]); }, [fresh]);
  return (
    <div className="space-y-2">
      {sections.map(({ group, cards: list }) => (
        <Fragment key={group?.id || list[0]?.id}>
          {group && (
            <GroupLine group={group} naming={naming === group.id} canStep={(by) => canStepGroup(group.id, by)} onStep={(by) => onStepGroup(group.id, by)}
              onNaming={() => onNaming(group.id)} onRename={(title) => onRename(group, title)} onAdd={() => onAdd(group.id)} onDissolve={() => onDissolve(group.id)} />
          )}
          {group && !list.length && <p className="ml-3 rounded-xl border border-dashed border-slate-700 px-3 py-3 text-xs text-slate-500">{t('phone.group_empty')}</p>}
          {list.map((c) => {
            const name = cardTitle(c, ctx);
            const gear = c.type !== 'ki' && WIDGETS[c.type].options.length > 0;
            return (
              <div key={c.id} data-flip={c.id} data-id={c.id} className={`rounded-xl border border-slate-800 bg-slate-900/60 ${group ? 'ml-3' : ''}`}>
                <div className="flex items-center gap-1 py-1 pl-1 pr-1.5">
                  <button type="button" data-up disabled={!canStep(c.id, -1)} onClick={() => onStep(c.id, -1)} title={t('dash.forward')} aria-label={`${t('dash.forward')}: ${name}`} className={btn}><ChevronUp size={17} /></button>
                  <button type="button" data-down disabled={!canStep(c.id, 1)} onClick={() => onStep(c.id, 1)} title={t('dash.back')} aria-label={`${t('dash.back')}: ${name}`} className={btn}><ChevronDown size={17} /></button>
                  <span className="min-w-0 flex-1 break-words pl-1 text-sm leading-snug">{name}</span>
                  <CardTools name={name} gear={gear} open={open === c.id} onGear={() => setOpen(open === c.id ? null : c.id)} onRemove={() => onRemove(c.id)} />
                </div>
                {gear && open === c.id && <div className="px-2"><WidgetOptions card={c} ctx={ctx} onUpdate={(part) => onUpdate(c.id, part)} /></div>}
              </div>
            );
          })}
        </Fragment>
      ))}
    </div>
  );
}
