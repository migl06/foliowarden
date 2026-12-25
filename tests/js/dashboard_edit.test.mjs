// Editing a dashboard: order (dragging and keyboard), size at the corner, undo and cancel.
// Run by tests/test_dashboards.py, or: node --test tests/js/dashboard_edit.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { COLS, MAX_H, MIN_H, dragOrder, moveCard, snapHeight, snapSpan, stepCard, stepGroup } from '../../frontend/src/cardLayout.js';
import * as history from '../../frontend/src/editHistory.js';

const cards = (...list) => list.map((x) => { const [id, group] = x.split(':'); return { id, ...(group ? { group } : {}) }; });
const names = (list) => list.map((c) => (c.group ? `${c.id}:${c.group}` : c.id)).join(' ');
const groups = [{ id: 'g' }];

test('dragging between neighbors follows the way of travel', () => {
  const list = cards('a', 'b', 'c');
  assert.equal(names(dragOrder(list, 'card', 'a', { card: 'b', after: false })), 'b a c');
  assert.equal(names(dragOrder(list, 'card', 'c', { card: 'a', after: true })), 'c a b');
  assert.equal(dragOrder(list, 'card', 'a', { card: 'a', after: true }), list);
});

test('dragging into another group takes the half under the pointer', () => {
  const list = cards('a', 'b:g', 'c:g');
  assert.equal(names(dragOrder(list, 'card', 'a', { card: 'c', after: false })), 'b:g a:g c:g');
  assert.equal(names(dragOrder(list, 'card', 'a', { card: 'c', after: true })), 'b:g c:g a:g');
  assert.equal(names(dragOrder(list, 'card', 'c', { beside: 'g', after: true })), 'a b:g c');
});

test('a group is dragged as a whole', () => {
  const list = cards('a', 'b:g', 'c:g', 'd');
  assert.equal(names(dragOrder(list, 'group', 'g', { card: 'a', after: false })), 'b:g c:g a d');
  assert.equal(names(dragOrder(list, 'group', 'g', { card: 'd', after: false })), 'a d b:g c:g');
});

test('the arrow keys step through cards, into groups and out again', () => {
  let list = cards('a', 'b:g', 'c');
  const step = (id, by) => names(list = stepCard(list, groups, id, by));
  assert.equal(step('a', 1), 'a:g b:g c');
  assert.equal(step('a', 1), 'b:g a:g c');
  assert.equal(step('a', 1), 'b:g a c');
  assert.equal(step('a', -1), 'b:g a:g c');
  const ends = cards('a', 'b');
  assert.equal(stepCard(ends, [], 'a', -1), ends);
  assert.equal(stepCard(ends, [], 'b', 1), ends);
});

test('a group steps past what is beside it', () => {
  const list = cards('a', 'b:g', 'c');
  assert.equal(names(stepGroup(list, groups, 'g', -1)), 'b:g a c');
  assert.equal(names(stepGroup(list, groups, 'g', 1)), 'a c b:g');
  assert.equal(stepGroup(cards('b:g', 'a'), groups, 'g', -1).length, 2);
});

test('the width snaps to whole quarters, in a narrower window to halves', () => {
  const unit = 10, wide = COLS / 4, medium = COLS / 2;
  assert.equal(snapSpan(330, unit, wide, 2), 1);
  assert.equal(snapSpan(880, unit, wide, 1), 3);
  assert.equal(snapSpan(5000, unit, wide, 1), 4);
  assert.equal(snapSpan(590, unit, wide, 1.6), 2);
  assert.equal(snapSpan(1200, unit, medium, 4), 4);   // looks like 2 there, stays what it is
  assert.equal(snapSpan(650, unit, medium, 4), 1);
});

test('the height comes in steps; below the content it is automatic', () => {
  assert.equal(snapHeight(333), 320);
  assert.equal(snapHeight(10), MIN_H);
  assert.equal(snapHeight(9999), MAX_H);
  assert.equal(snapHeight(310, 300), 320);
  assert.equal(snapHeight(290, 300), 0);
});

const board = (...ids) => [{ id: 'overview', cards: ids.map((id) => ({ id })) }];

test('undo goes back step by step, and while editing not beyond its start', () => {
  let h = history.remember(history.noHistory, board('old'));
  h = history.begin(h, board('a'));
  assert.equal(history.undo(h)[0], null);
  h = history.remember(h, board('a'));
  h = history.remember(h, board('a', 'b'));
  let back;
  [back, h] = history.undo(h);
  assert.deepEqual(back, board('a', 'b'));
  [back, h] = history.undo(h);
  assert.deepEqual(back, board('a'));
  assert.equal(history.undo(h)[0], null);
});

test('cancel gives the state from before editing', () => {
  const before = board('a', 'b');
  let h = history.begin(history.noHistory, before);
  const moved = [{ ...before[0], cards: moveCard(before[0].cards, 'a', { card: 'b', after: true }) }];
  h = history.remember(h, before);
  const [state, rest] = history.cancel(h);
  assert.deepEqual(state, before);
  assert.notDeepEqual(moved, before);
  assert.deepEqual(rest.steps, []);
});

test('after editing, one undo takes all of it back', () => {
  let h = history.begin(history.noHistory, board('a'));
  h = history.remember(history.remember(h, board('a')), board('a', 'b'));
  const [back] = history.undo(history.done(h, board('a', 'b', 'c')));
  assert.deepEqual(back, board('a'));
  assert.deepEqual(history.done(history.begin(history.noHistory, board('a')), board('a')).steps, []);
});
