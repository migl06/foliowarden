// Moving cards while editing a dashboard: a copy follows the pointer, the others make room and show where it lands.
import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { EASE, holdStill } from './anim';
import { dragOrder } from './cardLayout';

const calm = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;
const MOVE_MS = 220;

/** Elements with data-flip="id" glide from where they were to where they are now. Call the returned function right
    before a change of the layout. */
export function useFlip(root) {
  const before = useRef(null);
  useLayoutEffect(() => {
    const old = before.current;
    if (!old || !root.current) return;
    before.current = null;
    const moved = new Map(); // element -> [x, y], to take off what its group already covers
    for (const el of root.current.querySelectorAll('[data-flip]')) { // groups come before their cards
      const was = old.get(el.dataset.flip);
      if (!was) {
        el.animate([{ opacity: 0, transform: 'scale(.97)' }, { opacity: 1, transform: 'none' }], { duration: MOVE_MS, easing: EASE });
        continue;
      }
      const now = el.getBoundingClientRect();
      const around = moved.get(el.parentElement.closest('[data-flip]')) || [0, 0];
      const x = was.left - now.left, y = was.top - now.top;
      moved.set(el, [x, y]);
      if (Math.abs(x - around[0]) > 1 || Math.abs(y - around[1]) > 1) {
        el.animate([{ transform: `translate(${x - around[0]}px, ${y - around[1]}px)` }, { transform: 'none' }], { duration: MOVE_MS, easing: EASE, id: 'flip' }); // i18n-ok
      }
    }
  });
  return () => {
    if (calm() || !root.current) return;
    before.current = new Map([...root.current.querySelectorAll('[data-flip]')].map((el) => [el.dataset.flip, el.getBoundingClientRect()]));
  };
}

/** The copy of a card or group that follows the pointer. */
function makeGhost(node) {
  const box = node.getBoundingClientRect();
  const ghost = node.cloneNode(true);
  for (const el of [ghost, ...ghost.querySelectorAll('[data-drop], [data-flip], [id]')]) {
    for (const name of ['data-drop', 'data-flip', 'data-ki', 'data-id']) el.removeAttribute(name);
    if (el.tagName !== 'clipPath') el.removeAttribute('id');
  }
  ghost.inert = true;
  ghost.classList.add('reveal', 'reveal-in', 'drag-ghost'); // "reveal": useAutoReveal leaves it alone
  Object.assign(ghost.style, { position: 'fixed', left: `${box.left}px`, top: `${box.top}px`, width: `${box.width}px`, height: `${box.height}px`, margin: '0' });
  node.closest('main').append(ghost);
  let at = 'none';
  return {
    move(x, y) { at = `translate(${x}px, ${y}px) scale(1.015)`; ghost.style.transform = at; }, // i18n-ok
    /** Glides into the place it has now and goes. */
    land(place) {
      if (!place || calm()) { ghost.remove(); return; }
      const to = place.getBoundingClientRect();
      ghost.animate([{ transform: at }, { transform: `translate(${to.left - box.left}px, ${to.top - box.top}px)` }], { duration: MOVE_MS, easing: EASE, fill: 'forwards' }) // i18n-ok
        .finished.finally(() => ghost.remove());
    },
    remove: () => ghost.remove(),
  };
}

/** What lies under the pointer, seen from the dragged card or group. null: nothing changes. */
function dropTarget(kind, id, x, y) {
  const own = document.querySelector(`[data-drop="${kind}"][data-id="${CSS.escape(id)}"]`);
  const home = kind === 'card' && own?.parentElement.closest('[data-drop="group"]');
  for (const el of document.elementsFromPoint(x, y)) {
    let hit = el.closest('[data-drop]');
    if (!hit) continue;
    if (own?.contains(hit)) return null;
    if (kind === 'group') hit = hit.closest('[data-drop="group"]') || hit; // a group goes around other groups, never into them
    if ([hit, ...(hit.parentElement.closest('[data-flip]') ? [hit.parentElement.closest('[data-flip]')] : [])].some((n) => n.getAnimations().some((a) => a.id === 'flip'))) return null;
    const { drop, id: over } = hit.dataset, box = hit.getBoundingClientRect();
    const full = box.width > hit.parentElement.clientWidth * 0.9; // nothing beside it: above or below
    const after = full || drop === 'group' ? y > box.top + box.height / 2 : x > box.left + box.width / 2;
    if (drop === 'card') return { key: over, to: { card: over, after } };
    if (drop === 'group') {
      if (kind === 'card' && hit === home) return null;
      return { key: over, to: kind === 'group' ? { group: over, after } : { group: over } };
    }
    if (kind === 'card') return { key: 'out', to: {} }; // the field for "out of the group"
  }
  if (!home) return null;
  // free space outside its group: out of it, above or below depending on where it is
  const box = home.getBoundingClientRect();
  return y >= box.top && y <= box.bottom ? null : { key: 'beside', to: { beside: home.dataset.id, after: y > box.bottom } };
}

/** Dragging cards and groups. Pointer events, so that it also works with a finger (there: at the header).
    Returns [drag {kind, id, cards: the order meanwhile}, handle(kind, id) for onPointerDown]. */
export function useSortDrag(cards, onDrop, snapshot) {
  const [drag, setDrag] = useState(null);
  const stop = useRef(null);
  useEffect(() => () => stop.current?.(false), []);
  const handle = (kind, id) => (e) => {
    if (e.button !== 0 || stop.current || e.target.closest('button:not([data-grip]), input, select, label, [data-nodrag]')) return;
    if (e.pointerType === 'touch' && !e.target.closest('header')) return; // elsewhere a finger scrolls
    const node = e.currentTarget.closest('[data-drop]'), x = e.clientX, y = e.clientY;
    let ghost = null, now = cards, last = null;
    const move = (ev) => {
      if (!ghost) {
        if (Math.hypot(ev.clientX - x, ev.clientY - y) < 6) return; // a click is not a drag
        ghost = makeGhost(node);
        holdStill(); // a card that changes its group is there at once
        setDrag({ kind, id, cards: now });
      }
      ghost.move(ev.clientX - x, ev.clientY - y);
      if (ev.clientY > window.innerHeight - 40) window.scrollBy(0, 16);
      else if (ev.clientY < 90) window.scrollBy(0, -16);
      const hit = dropTarget(kind, id, ev.clientX, ev.clientY);
      if (!hit) { last = null; return; }
      if (hit.key === last) return; // it already made room for this one
      last = hit.key;
      const next = dragOrder(now, kind, id, hit.to);
      if (next.every((c, i) => c.id === now[i].id && c.group === now[i].group)) return;
      snapshot();
      now = next;
      setDrag({ kind, id, cards: now });
    };
    const end = (keep) => {
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', up);
      window.removeEventListener('pointercancel', cancel);
      window.removeEventListener('keydown', esc);
      stop.current = null;
      if (!ghost) return;
      if (keep) onDrop(now);
      else snapshot();
      setDrag(null);
      const made = ghost;
      // after the next frame, when the card sits where it stays
      requestAnimationFrame(() => made.land(document.querySelector(`[data-drop="${kind}"][data-id="${CSS.escape(id)}"]`)));
    };
    const up = () => end(true), cancel = () => end(false), esc = (ev) => ev.key === 'Escape' && end(false);
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
    window.addEventListener('pointercancel', cancel);
    window.addEventListener('keydown', esc);
    stop.current = end;
    e.preventDefault(); // no text selection while pulling
  };
  return [drag, handle];
}
