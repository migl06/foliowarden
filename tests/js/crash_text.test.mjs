import test from 'node:test';
import assert from 'node:assert/strict';
import { crashText } from '../../frontend/src/crashText.js';

test('amounts and quoted data are masked', () => {
  const text = crashText(new SyntaxError('Unexpected token in "{"value": 4711.50}" at position 12, balance 1.234,56 €'));
  assert.equal(text, 'SyntaxError: Unexpected token in "…" at position #, balance # €');
  assert.equal(crashText(new Error('Minified React error #418; 7 left')), 'Error: Minified React error #418; # left');
});

test('only the names of components are taken from the stack', () => {
  const chrome = '\n    at LatestWidget (http://localhost:1/assets/a.js:1:2)\n    at div (<anonymous>)\n    at http://localhost:1/a.js:3:4\n    at Card';
  assert.equal(crashText(new TypeError('x'), chrome), 'TypeError: x\nLatestWidget < Card');
  assert.equal(crashText(new TypeError('x'), 'Card@http://h/a.js:1:1\ndiv@x\nApp@y'), 'TypeError: x\nCard < App');
});

test('whatever was thrown gives a short text', () => {
  assert.equal(crashText(null), 'Error: null');
  assert.equal(crashText(undefined, undefined), 'Error: undefined');
  assert.equal(crashText('broken 12'), 'Error: broken #');
  assert.equal(crashText({}), 'Error: [object Object]');
  assert.ok(crashText(new Error('a'.repeat(1e5))).length < 320);
});
