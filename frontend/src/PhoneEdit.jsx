// The small screen's simple way to edit a dashboard: the cards as a list, to be ordered, removed and added.
import { Fragment, useEffect, useState } from 'react';
import { ChevronDown, ChevronUp } from 'lucide-react';
import { WIDGETS } from './widgets';
import { CardTools, GROUP_COLORS, WidgetOptions, cardTitle, groupName } from './DashboardGrid';
import { t } from './i18n';

const btn = 'p-2 rounded-lg text-slate-400 hover:text-slate-100 hover:bg-slate-800 disabled:opacity-25';

/** `sections` are those of cardLayout.segments. */
export default function PhoneEdit({ sections, ctx, fresh, onStep, onUpdate, onRemove }) {
  const [open, setOpen] = useState(null); // card whose settings are shown
  useEffect(() => { if (fresh?.length === 1) setOpen(fresh[0]); }, [fresh]);
  const cards = sections.flatMap((s) => s.cards);
  return (
    <div className="space-y-2">
      {sections.map(({ group, cards: list }) => (
        <Fragment key={group?.id || list[0].id}>
          {group && (
            <h3 className="flex items-center gap-2 px-1 pt-2 text-sm text-slate-400">
              <span className={`w-2 h-2 rounded-full ${GROUP_COLORS[group.color]?.dot || 'bg-slate-500'}`} />{groupName(group)}
            </h3>
          )}
          {list.map((c) => {
            const name = cardTitle(c, ctx), at = cards.indexOf(c);
            const gear = c.type !== 'ki' && WIDGETS[c.type].options.length > 0;
            return (
              <div key={c.id} data-flip={c.id} data-id={c.id} className={`rounded-xl border border-slate-800 bg-slate-900/60 ${group ? 'ml-3' : ''}`}>
                <div className="flex items-center gap-1 py-1 pl-1 pr-1.5">
                  <button type="button" data-up disabled={at === 0 && !c.group} onClick={() => onStep(c.id, -1)} title={t('dash.forward')} aria-label={`${t('dash.forward')}: ${name}`} className={btn}><ChevronUp size={17} /></button>
                  <button type="button" data-down disabled={at === cards.length - 1 && !c.group} onClick={() => onStep(c.id, 1)} title={t('dash.back')} aria-label={`${t('dash.back')}: ${name}`} className={btn}><ChevronDown size={17} /></button>
                  <span className="min-w-0 flex-1 truncate pl-1 text-sm">{name}</span>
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
