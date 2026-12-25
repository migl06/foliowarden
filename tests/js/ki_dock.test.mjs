import { test } from 'node:test';
import assert from 'node:assert/strict';
import { keyAction, modeOf, readAiOn, shapeOf, storeAiOn, windowHeight } from '../../frontend/src/kiDock.js';

const strgK = { key: 'k', ctrlKey: true };
const esc = { key: 'Escape' };
const closed = { open: false, showing: false };
const wide = { open: true, showing: false };
const shown = { open: true, showing: true };

test('Strg+K opens from every small form and closes the window, wherever the focus is', () => {
  assert.equal(keyAction(strgK, closed), 'open');
  assert.equal(keyAction(strgK, shown), 'open');
  assert.equal(keyAction(strgK, wide), 'close');
  assert.equal(keyAction({ key: 'K', metaKey: true }, wide), 'close');
});

test('Escape closes and never opens', () => {
  assert.equal(keyAction(esc, wide), 'close');
  assert.equal(keyAction(esc, shown), 'close');
  assert.equal(keyAction(esc, closed), null);
});

test('a modal dialog, a held key and other keys do nothing', () => {
  assert.equal(keyAction(strgK, { ...closed, modal: true }), null);
  assert.equal(keyAction(esc, { ...wide, modal: true }), null);
  assert.equal(keyAction({ ...strgK, repeat: true }, wide), null);
  assert.equal(keyAction({ key: 'k' }, closed), null);
  assert.equal(keyAction({ ...strgK, shiftKey: true }, closed), null);
});

test('one form for each state', () => {
  assert.equal(shapeOf({ open: false }), 'field');
  assert.equal(shapeOf({ open: false, round: true }), 'dot');
  assert.equal(shapeOf({ open: true, showing: true, pinned: true }), 'show');
  assert.equal(shapeOf({ open: true, pinned: true }), 'pinned');
  assert.equal(shapeOf({ open: true, round: true }), 'window');
});

test('changing needs an open dashboard, questions work everywhere', () => {
  assert.equal(modeOf('edit', { name: 'A' }), 'edit');
  assert.equal(modeOf('edit', null), 'ask');
  assert.equal(modeOf('ask', { name: 'A' }), 'ask');
});

test('the window is small until there is a conversation, whatever the mode', () => {
  assert.deepEqual(windowHeight(null, false, '80vh'), { height: 'auto', minHeight: 'min(20rem, 80vh)', maxHeight: 'min(34rem, 80vh)' });
  assert.equal(windowHeight(null, true, '80vh').height, '34rem');
  assert.deepEqual(windowHeight(600, false, '80vh'), { height: 600, maxHeight: '80vh' });
});

test('the AI is on by default and stays off once switched off', () => {
  const data = new Map();
  const store = { getItem: (k) => data.get(k) ?? null, setItem: (k, v) => data.set(k, v), removeItem: (k) => data.delete(k) };
  assert.equal(readAiOn(store), true);
  storeAiOn(store, false);
  assert.equal(readAiOn(store), false);
  storeAiOn(store, true);
  assert.equal(readAiOn(store), true);
  assert.equal(readAiOn(undefined), true);
});
