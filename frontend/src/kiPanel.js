// What the dashboard and the one KI window (KiChat) tell each other (PC only).
import { useSyncExternalStore } from 'react';
import { readAiOn, storeAiOn } from './kiDock';

// board: the open dashboard, null elsewhere; news: it has an answer or is being built; slot: where its field goes;
// editing: the window shows that field; request: something asked the window to open (mode null: to close)
let state = { board: null, news: false, slot: null, editing: false, request: { n: 0, mode: 'ask' } };
const listeners = new Set();
const subscribe = (f) => { listeners.add(f); return () => listeners.delete(f); };

export const kiPanel = {
  set(part) {
    if (Object.keys(part).every((k) => Object.is(state[k], part[k]))) return;
    state = { ...state, ...part };
    listeners.forEach((f) => f());
  },
  open(mode) { kiPanel.set({ request: { n: state.request.n + 1, mode } }); },
  close() { kiPanel.open(null); },
};
export const useKiPanel = () => useSyncExternalStore(subscribe, () => state);

const aiListeners = new Set();
const aiSubscribe = (f) => { aiListeners.add(f); return () => aiListeners.delete(f); };
export const setAiOn = (on) => { storeAiOn(localStorage, on); aiListeners.forEach((f) => f()); };
export const useAiOn = () => useSyncExternalStore(aiSubscribe, () => readAiOn(localStorage));
