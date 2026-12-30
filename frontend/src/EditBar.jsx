// The floating bar while a dashboard is edited. The field for questions makes room for it.
import { Check, Group, Plus, RotateCcw, Trash2, Undo2, X } from 'lucide-react';
import { t } from './i18n';
import { EditMark } from './KiMark';

const btn = 'shrink-0 flex items-center gap-2 h-10 px-2.5 max-sm:px-1.5 max-sm:text-xs sm:px-3 rounded-full text-sm whitespace-nowrap text-slate-300 hover:text-slate-100 hover:bg-slate-800 disabled:opacity-30 disabled:hover:bg-transparent focus-visible:outline-2 focus-visible:outline-sky-400';
const line = <span aria-hidden className="shrink-0 w-px h-5 mx-0.5 bg-slate-700" />;

export default function EditBar({ canUndo, onAdd, onGroup, groupsFull, onUndo, onReset, onCancel, onDone }) {
  return (
    <div role="toolbar" aria-label={t('dash.edit')}
      className="ki-rise fixed inset-x-0 mx-auto w-fit max-w-[calc(100vw-0.75rem)] bottom-[calc(4.25rem+env(safe-area-inset-bottom))] md:bottom-4 z-[36] flex items-center gap-0.5 sm:gap-1 rounded-full border border-slate-700 bg-slate-900/95 backdrop-blur-xl shadow-2xl shadow-black/70 p-1.5 max-sm:p-1">
      <button type="button" onClick={onAdd} className={`${btn} !bg-sky-500 hover:!bg-sky-400 !text-slate-950 font-medium`}><Plus size={16} />{t('dash.card')}</button>
      <button type="button" data-group disabled={groupsFull} onClick={onGroup} title={t('kidash.new_group')} className={btn}><Group size={16} /><span className="hidden lg:inline">{t('dash.group')}</span><span className="sr-only lg:hidden">{t('dash.group')}</span></button>
      {line}
      <button type="button" disabled={!canUndo} onClick={onUndo} title={t('kidash.undo')} aria-label={t('kidash.undo')} className={btn}><Undo2 size={16} /><span className="hidden lg:inline">{t('kidash.undo')}</span></button>
      <button type="button" onClick={onReset} title={t('dash.restore')} aria-label={t('dash.restore')} className={btn}><RotateCcw size={15} /><span className="hidden lg:inline">{t('dash.restore')}</span></button>
      {line}
      <button type="button" data-cancel onClick={onCancel} title={t('common.cancel')} className={btn}><X size={16} className="sm:hidden" /><span className="max-sm:sr-only">{t('common.cancel')}</span></button>
      <button type="button" data-done onClick={onDone} className={`${btn} !bg-emerald-500 hover:!bg-emerald-400 !text-slate-950 font-medium`}><Check size={16} className="max-sm:hidden" />{t('common.done')}</button>
    </div>
  );
}

/** The floating bar while a proposal of the AI is shown. */
export function ProposalBar({ busy, onAccept, onMore, onDiscard }) {
  return (
    <div role="toolbar" aria-label={t('kidash.preview')}
      className="ki-rise fixed inset-x-0 mx-auto w-fit max-w-[calc(100vw-0.75rem)] bottom-4 z-[36] flex items-center gap-1 rounded-full border border-sky-500/40 bg-slate-900/95 backdrop-blur-xl shadow-2xl shadow-black/70 p-1.5">
      <span className="flex items-center gap-2 px-3 text-sm font-medium text-sky-200 whitespace-nowrap"><EditMark size={18} />{t('kidash.preview')}</span>
      {line}
      <button type="button" data-discard onClick={onDiscard} className={btn}><Trash2 size={15} />{t('kidash.discard')}</button>
      <button type="button" data-more disabled={busy} onClick={onMore} className={btn}>{t('kidash.more')}</button>
      <button type="button" data-accept disabled={busy} onClick={onAccept} className={`${btn} !bg-emerald-500 hover:!bg-emerald-400 !text-slate-950 font-medium`}><Check size={16} />{t('kidash.accept')}</button>
    </div>
  );
}
