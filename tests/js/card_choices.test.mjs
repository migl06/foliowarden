import test from 'node:test';
import assert from 'node:assert/strict';
import { current, offered, toggled } from '../../frontend/src/cardChoices.js';

const ALL = ['a', 'b', 'c', 'd'];

test('nothing chosen keeps the standard', () => {
  assert.deepEqual(offered(ALL), ALL);
  assert.deepEqual(offered(ALL, undefined, 4, ['b', 'c']), ['b', 'c']);
  assert.deepEqual(offered(ALL, ['gone'], 4, ['b']), ['b']);
});

test('order and limit come from the list', () => {
  assert.deepEqual(offered(ALL, ['d', 'a']), ['a', 'd']);
  assert.deepEqual(offered(ALL, ALL, 2), ['a', 'b']);
});

test('at least one and at most max stay', () => {
  assert.deepEqual(toggled(ALL, ['a'], 'a'), ['a']);
  assert.deepEqual(toggled(ALL, ['a', 'b'], 'c', 2), ['a', 'b']);
  assert.deepEqual(toggled(ALL, ['c'], 'a', 2), ['a', 'c']);
});

test('a switch leaves only a value the user took out', () => {
  assert.equal(current('a', ['b'], ['b']), 'b');
  assert.equal(current('a', ['b'], undefined), 'a');
});
