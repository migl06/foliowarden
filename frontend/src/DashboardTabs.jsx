// The narrow row of a depot's dashboards: a chip for each, its menu, and "+" for a new one.
import { useEffect, useRef, useState } from 'react';
import { ArrowLeft, ArrowRight, Copy, LayoutGrid, MoreVertical, Pencil, Plus, RotateCcw, Sparkles, Square, Trash2 } from 'lucide-react';
import { known, preset, t } from './i18n';

export const boardName = (b) => known('kid', preset(`view.${b.id}`, b.name)); // preset names stay translated until renamed

/** A button that opens a short list of actions. */
function Menu({ label, icon: Icon, items, open, onOpen, className }) {
  const ref = useRef(null);
  const [left, setLeft] = useState(false);
  useEffect(() => {
    if (!open) return undefined;
    setLeft(ref.current.getBoundingClientRect().left + 230 > window.innerWidth); // no room to the right: open to the left
    const close = (e) => { if (!ref.current?.contains(e.target)) onOpen(false); };
    const esc = (e) => { if (e.key === 'Escape') onOpen(false); };
    document.addEventListener('mousedown', close);
    document.addEventListener('keydown', esc);
    return () => { document.removeEventListener('mousedown', close); document.removeEventListener('keydown', esc); };
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div ref={ref} className="relative flex">
      <button type="button" title={label} aria-label={label} aria-haspopup="menu" aria-expanded={open} onClick={() => onOpen(!open)} className={className}><Icon size={15} /></button>
      {open && (
        <div role="menu" className={`absolute top-full mt-1.5 w-52 rounded-xl border border-slate-700 bg-slate-900 shadow-2xl shadow-black/50 p-1.5 z-30 ${left ? 'right-0' : 'left-0'}`}>
          {items.map(({ text, icon: ItemIcon, run, off, danger }) => (
            <button key={text} type="button" role="menuitem" disabled={off} onClick={() => { onOpen(false); run(); }}
              className={`w-full flex items-center gap-2.5 px-2.5 py-2 rounded-lg text-sm text-left disabled:opacity-30 ${danger ? 'text-rose-300 hover:bg-rose-500/15' : 'text-slate-200 hover:bg-slate-800'}`}>
              <ItemIcon size={15} className="shrink-0" />{text}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

/** `manage` shows the menus and "+" (the phone only offers them while editing). The pencil at the end starts and ends
    editing. With onWish (PC) the button beside it opens the field for the AI; `waiting` are the dashboards with a proposal. */
export default function DashboardTabs({ boards, board, manage, editing, onEdit, wishing, onWish, waiting, previewing, onChoose, onRename, onDuplicate, onShift, onDelete, onNew }) {
  const [open, setOpen] = useState(null); // id of the dashboard whose menu is open, or 'new'
  const [renaming, setRenaming] = useState(null);
  const at = boards.indexOf(board);
  const single = boards.length === 1;
  const items = [
    { text: t('dash.rename'), icon: Pencil, run: () => setRenaming(board.id) },
    { text: t('dash.duplicate'), icon: Copy, run: () => onDuplicate(board) },
    { text: t('dash.move_left'), icon: ArrowLeft, run: () => onShift(board, -1), off: at === 0 },
    { text: t('dash.move_right'), icon: ArrowRight, run: () => onShift(board, 1), off: at === boards.length - 1 },
    { text: t('common.delete'), icon: Trash2, run: () => onDelete(board), off: single, danger: true },
  ];
  const fresh = [
    { text: t('dash.new_empty'), icon: Square, run: () => onNew('empty') },
    { text: t('dash.new_standard'), icon: RotateCcw, run: () => onNew('standard') },
    { text: t('dash.new_copy'), icon: LayoutGrid, run: () => onNew('copy') },
    ...(onWish ? [{ text: t('dash.new_wish'), icon: Sparkles, run: () => onNew('wish') }] : []),
  ];
  return (
    <div className="flex flex-wrap items-center gap-1.5 min-w-0">
      {boards.map((b) => {
        const active = b === board;
        if (renaming === b.id) {
          return (
            <input key={b.id} autoFocus defaultValue={boardName(b)} maxLength={40} aria-label={t('kidash.board_name')} onFocus={(e) => e.target.select()}
              onKeyDown={(e) => { if (e.key === 'Enter') e.target.blur(); if (e.key === 'Escape') { e.target.value = boardName(b); e.target.blur(); } }}
              onBlur={(e) => { setRenaming(null); const name = e.target.value.trim(); if (name && name !== boardName(b)) onRename(b, name); }}
              className="px-3 py-1.5 rounded-full text-sm bg-slate-800 border border-sky-500/50 outline-none w-44" />
          );
        }
        const tint = single ? 'border-transparent text-slate-400' : active ? 'border-sky-500/50 bg-sky-500/10 text-sky-200' : 'border-slate-800 bg-slate-900/60 text-slate-300 hover:border-slate-600';
        return (
          <div key={b.id} className={`flex items-center rounded-full border transition ${tint}`}>
            <button type="button" data-board={b.id} aria-current={active ? 'true' : undefined} onClick={() => onChoose(b.id)}
              onContextMenu={manage ? (e) => { e.preventDefault(); onChoose(b.id); setOpen(b.id); } : undefined}
              className={`py-1.5 pl-3.5 text-sm whitespace-nowrap max-w-56 truncate ${active && manage ? 'pr-1' : 'pr-3.5'}`}>{boardName(b)}
              {waiting?.has(b.id) && <span data-waiting title={t('kidash.preview')} className="inline-block ml-1.5 mb-px w-2 h-2 rounded-full bg-sky-400" />}</button>
            {active && manage && <Menu label={t('dash.board_menu', { name: boardName(b) })} icon={MoreVertical} items={items} open={open === b.id} onOpen={(v) => setOpen(v ? b.id : null)}
              className="mr-1 p-1 rounded-full text-slate-500 hover:text-slate-200 hover:bg-slate-800" />}
          </div>
        );
      })}
      {manage && <Menu label={t('kidash.new_board')} icon={Plus} items={fresh} open={open === 'new'} onOpen={(v) => setOpen(v ? 'new' : null)}
        className={`p-2 rounded-full border text-slate-400 hover:text-slate-200 ${single ? 'border-transparent hover:border-slate-800' : 'border-slate-800 hover:border-slate-600'}`} />}
      <button type="button" data-edit disabled={previewing} onClick={onEdit} aria-pressed={editing} title={t('dash.edit')} aria-label={t('dash.edit')}
        className={`p-2 rounded-full border disabled:opacity-30 focus-visible:outline-2 focus-visible:outline-sky-400 ${editing ? 'border-sky-500/50 bg-sky-500/15 text-sky-200' : 'border-transparent text-slate-500 hover:text-slate-200 hover:border-slate-700'}`}><Pencil size={15} /></button>
      {onWish && (
        <button type="button" data-wish onClick={onWish} aria-expanded={wishing} title={t('dash.ai_wish')} aria-label={t('dash.ai_wish')}
          className={`p-2 rounded-full border focus-visible:outline-2 focus-visible:outline-sky-400 ${wishing ? 'border-sky-500/50 bg-sky-500/15 text-sky-200' : 'border-transparent text-slate-500 hover:text-sky-300 hover:border-slate-700'}`}><Sparkles size={15} /></button>
      )}
    </div>
  );
}
