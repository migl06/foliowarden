// The pairing code the PC draws must be readable by the phone's scanner.
import test from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { qrSvg } from '../../frontend/src/qr.js';

const jsQR = createRequire(new URL('../../frontend/package.json', import.meta.url))('jsqr');

test('pairing code is black on white with a quiet zone and decodes', () => {
  const text = JSON.stringify({ app: 'DepotLive', v: 2, id: 'a1'.repeat(32), relay: 'https://relay.example./',
    addrs: ['192.168.1.20:51234'], pair: 'x'.repeat(43) });
  const svg = qrSvg(text);
  assert.match(svg, /<rect [^>]*fill="#fff"\/><path fill="#000"/);
  const full = Number(svg.match(/viewBox="0 0 (\d+)/)[1]);
  const modules = [...svg.matchAll(/M(\d+) (\d+)h1v1h-1z/g)].map((m) => [Number(m[1]), Number(m[2])]);
  assert.ok(modules.every(([x, y]) => x >= 4 && y >= 4 && x < full - 4 && y < full - 4));
  for (const scale of [3, 5, 8]) {
    const width = full * scale;
    const img = new Uint8ClampedArray(width * width * 4).fill(255);
    for (const [x, y] of modules) {
      for (let j = y * scale; j < (y + 1) * scale; j++) {
        for (let i = x * scale; i < (x + 1) * scale; i++) img.fill(0, (j * width + i) * 4, (j * width + i) * 4 + 3);
      }
    }
    assert.equal(jsQR(img, width, width)?.data, text, `scale ${scale}`);
  }
});
