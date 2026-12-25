/* When the window of the questions opens and closes: only a click or a key does it, never the app itself. */

/** The one element in its current form. `round`: collapsed, or something else needs the bottom of the page. */
export const shapeOf = ({ open, showing, round, pinned }) => {
  if (!open) return round ? 'dot' : 'field';
  if (showing) return 'show';
  return pinned ? 'pinned' : 'window';
};

/** 'open', 'close' or null. Strg+K closes the window and opens it from every small form; Escape closes. */
export function keyAction(e, { open, showing, modal }) {
  if (modal || e.repeat || e.isComposing) return null;
  if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase() === 'k') return open && !showing ? 'close' : 'open';
  return e.key === 'Escape' && open ? 'close' : null;
}

/** The dashboard can only be changed where one is open; the choice itself stays for the way back. */
export const modeOf = (wanted, board) => (board && wanted === 'edit' ? 'edit' : 'ask');

/** One height for asking and changing, whatever the content: the switch must not move. `h`: dragged by the user. */
export const windowHeight = (h, room) => ({ height: h || '34rem', maxHeight: room });
