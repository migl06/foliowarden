/* When the window of the questions opens and closes: only a click or a key does it, never the app itself. */

/** The one element in its current form. `round`: collapsed, or something else needs the bottom of the page. */
export const shapeOf = ({ open, showing, round, pinned }) => {
  if (!open) return round ? 'dot' : 'field';
  if (showing) return 'show';
  return pinned ? 'pinned' : 'window';
};

/** The switch in the settings: the AI is shown unless this browser stored that it was turned off. */
export const AI_OFF = 'depot.aiOff';
export const readAiOn = (store) => { try { return store.getItem(AI_OFF) !== '1'; } catch { return true; } };
export const storeAiOn = (store, on) => { try { if (on) store.removeItem(AI_OFF); else store.setItem(AI_OFF, '1'); } catch { /* private mode */ } };

/** 'open', 'close' or null. Strg+K closes the window and opens it from every small form; Escape closes. */
export function keyAction(e, { open, showing, modal }) {
  if (modal || e.repeat || e.isComposing) return null;
  if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && e.key.toLowerCase() === 'k') return open && !showing ? 'close' : 'open';
  return e.key === 'Escape' && open ? 'close' : null;
}

/** The dashboard can only be changed where one is open; the choice itself stays for the way back. */
export const modeOf = (wanted, board) => (board && wanted === 'edit' ? 'edit' : 'ask');

/** The floating window is small and as high for asking as for changing, so that the switch does not move. It grows with a
    conversation, and for more than fits (the building blocks). `h`: dragged by the user. */
export const windowHeight = (h, talk, room) => {
  if (h) return { height: h, maxHeight: room };
  return { height: talk ? '34rem' : 'auto', minHeight: `min(20rem, ${room})`, maxHeight: `min(34rem, ${room})` };
};
