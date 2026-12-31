// A change the server did not take: the text it answers with, and dashboards that are sent until they arrive.
import test from 'node:test';
import assert from 'node:assert/strict';
import { send, attempt, onSendError } from '../../frontend/src/send.js';
import { boardSaver } from '../../frontend/src/boardSaver.js';

const tick = () => new Promise((done) => setImmediate(done));
const reply = (status, body) => new Response(body, { status });

test('the status is checked and the server speaks', async () => {
  const cases = [[reply(400, '{"detail":"keep one"}'), 'keep one', 400], [reply(500, '<html>'), 'Error 500', 500],
    [reply(422, '{"detail":[{"msg":"x"}]}'), 'Error 422', 422], [reply(503, ''), 'Error 503', 503]];
  for (const [res, message, status] of cases) {
    globalThis.fetch = async () => res;
    await assert.rejects(send('/api/x', {}), { message, status });
  }
  globalThis.fetch = async () => reply(200, '');
  assert.deepEqual(await send('/api/x'), {});
  globalThis.fetch = async () => { throw new TypeError('offline'); };
  await assert.rejects(send('/api/x'), { status: 0 });
  const said = [];
  const off = onSendError((text) => said.push(text));
  assert.equal(await attempt(() => send('/api/x')), false);
  off();
  assert.equal(said.length, 1);
});

/** A saver whose requests are answered by hand. */
function saver() {
  const sent = [], states = [];
  const s = boardSaver((state) => states.push(state), (url, body, options) => new Promise((ok, no) => {
    sent.push({ ...JSON.parse(body), keepalive: options.keepalive, ok, no: (status) => no(Object.assign(new Error('said'), { status })) });
  }));
  return { s, sent, state: () => states.at(-1) };
}

test('a failed save is repeated with growing pauses until it arrives', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const { s, sent, state } = saver();
  s.change('real', ['a']);
  s.flush();
  for (const [i, pause] of [2, 5, 15].entries()) {
    sent[i].no(i ? 500 : 0);
    await tick();
    assert.equal(state().failing, true);
    t.mock.timers.tick(pause * 1000 - 1);
    assert.equal(sent.length, i + 1);
    t.mock.timers.tick(1);
    assert.deepEqual(sent[i + 1].dashboards, ['a']);
  }
  sent[3].ok();
  await tick();
  assert.deepEqual(state(), { failing: false, refused: null });
  assert.equal(s.waits('real'), false);
});

test('a newer change replaces the older one and never overtakes it', async () => {
  const { s, sent, state } = saver();
  s.change('real', ['old']);
  s.flush();
  s.change('real', ['newer']);
  s.flush();
  s.change('real', ['newest']);
  s.flush();
  assert.equal(sent.length, 1);
  sent[0].no(500);
  await tick();
  assert.deepEqual(sent.map((x) => x.dashboards), [['old'], ['newest']]);
  sent[1].ok();
  await tick();
  assert.equal(state().failing, false);
});

test('refused content is not sent again, the next change is', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const { s, sent, state } = saver();
  s.change('real', []);
  s.flush();
  sent[0].no(400);
  await tick();
  assert.deepEqual(state(), { failing: false, refused: 'said' });
  t.mock.timers.tick(1e7);
  s.flush();
  assert.equal(sent.length, 1);
  s.change('real', ['b']);
  s.flush();
  sent[1].ok();
  await tick();
  assert.equal(state().refused, null);
});

test('an edit waits for its end, closing and locking send everything', async (t) => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const { s, sent } = saver();
  s.hold('real');
  s.change('real', ['draft']);
  s.change('sim', ['other']);
  s.flush();
  assert.deepEqual(sent.map((x) => x.depot), ['sim']);
  s.flush(true);
  assert.deepEqual(sent.map((x) => x.depot), ['sim', 'real']);   // what is under way is not sent twice
  s.change('sim', ['other', 'more']);
  s.flush(true);
  assert.deepEqual(sent.at(-1).dashboards, ['other', 'more']);   // but a newer one goes out at once
  assert.equal(sent.length, 3);
});

test('a very large list goes without keepalive', () => {
  const { s, sent } = saver();
  s.change('real', ['x'.repeat(70000)]);
  s.change('sim', []);
  s.flush();
  assert.deepEqual(sent.map((x) => x.keepalive), [false, true]);
});
