// When a window asks for the next banner (Surprise.jsx): on opening, after every price update, as soon as a sync brought one, and else
// every five minutes. One question at a time, and none while a full-screen scene is still to be seen.
export const AGAIN = 5 * 60e3;

export const newState = () => ({ shown: null, asked: '', askedAt: 0, moment: false, busy: null, want: false });

/** `now`: there is something new, do not wait for the next turn. Resolves when the answer is in the state, null if nothing was asked.
 *  `send` resolves with the banner or null. */
export function askFor(s, send, { now = false, visible = true, today = '', time = Date.now() } = {}) {
  s.want ||= now;
  if (!visible) return null;
  if (s.asked !== today) Object.assign(s, { asked: today, askedAt: 0, shown: null, moment: false });
  if (s.busy) return s.busy; // `want` stays: asked again afterwards
  if (s.moment || !(s.want || time - s.askedAt >= AGAIN)) return null;
  Object.assign(s, { want: false, askedAt: time });
  s.busy = Promise.resolve().then(send).then((banner) => { if (banner) Object.assign(s, { shown: banner, moment: true }); }, () => { s.askedAt = 0; })
    .finally(() => { s.busy = null; });
  return s.busy;
}
