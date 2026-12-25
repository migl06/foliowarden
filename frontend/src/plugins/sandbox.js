// Runs a plugin shut off from the app: a worker inside a frame of its own without an origin. It has no network, no storage, no
// page and no way to lead a page elsewhere; all it can do is ask for a step by message. host.js decides about every request.
// docs/plugins.md describes the same from the side of a plugin.

const POLICY = "default-src 'none'; script-src 'unsafe-inline' blob:; worker-src blob:";

// the frame only passes messages on; the plugin never runs in it, because a frame could navigate
const FRAME = /* i18n-ok */ `<!doctype html><meta http-equiv="Content-Security-Policy" content="${POLICY}"><script>
addEventListener('message', (e) => {
  const port = e.ports[0];
  const worker = new Worker(URL.createObjectURL(new Blob([e.data], { type: 'text/javascript' })));
  worker.onmessage = (m) => port.postMessage(m.data);
  worker.onerror = (x) => { x.preventDefault(); port.postMessage({ fatal: String(x.message || 'error') }); };
  port.onmessage = (m) => worker.postMessage(m.data);
}, { once: true });
</script>`;

/* What the plugin sees, runs in the worker. */
function boot() {
  const waiting = new Map();
  let next = 0, plugin = null;
  const ask = (step, ...args) => new Promise((resolve, reject) => {
    waiting.set(++next, [resolve, reject]);
    self.postMessage({ id: next, step, args });
  });
  const text = (map) => (typeof map === 'string' ? map : map[fw.lang] || map.en || Object.values(map)[0]);
  const fw = {
    lang: 'en', platform: 'pc', text,
    sleep: (ms) => new Promise((r) => setTimeout(r, ms)),
    status: (words, progress) => ask('status', text(words), progress),
    ask: (form) => ask('ask', form),
    fints: (query) => ask('fints', query),
    page: {
      open: (url, options) => ask('open', url, options),
      load: (url) => ask('load', url),
      run: (fn, ...args) => ask('eval', `(${typeof fn === 'function' ? fn : `() => (${fn})`})(${args.map((a) => JSON.stringify(a)).join(', ')})`),
      fill: (selector, value) => ask('fill', selector, value),
      click: (selector) => ask('click', selector),
      find: (selector) => ask('find', selector),
      document: (url, name) => ask('document', url, name),
      pressed: () => ask('pressed'),
    },
  };
  self.definePlugin = (p) => { plugin = p; };
  self.onmessage = async ({ data }) => {
    if (data.start) {
      Object.assign(fw, data.start);
      try {
        if (typeof plugin?.fetch !== 'function') throw new Error('definePlugin({ fetch }) is missing');  // i18n-ok: for authors
        self.postMessage({ done: (await plugin.fetch(fw)) || {} });
      } catch (e) { self.postMessage({ failed: String(e?.message || e) }); }
      return;
    }
    const [resolve, reject] = waiting.get(data.id) || [];
    waiting.delete(data.id);
    if (data.error) reject?.(new Error(data.error)); else resolve?.(data.value);
  };
}

/** Runs the plugin until it is done. `steps` are the functions it may ask for; `signal` ends it at once. */
export function runPlugin(code, { lang, platform }, steps, signal) {
  return new Promise((resolve, reject) => {
    const frame = document.createElement('iframe');
    frame.setAttribute('sandbox', 'allow-scripts');
    frame.style.display = 'none';
    frame.srcdoc = FRAME;
    const { port1: port, port2 } = new MessageChannel();
    const end = (fn, value) => { frame.remove(); port.close(); fn(value); };
    signal?.addEventListener('abort', () => end(reject, new Error('cancelled')), { once: true });
    port.onmessage = async ({ data }) => {
      if (data.fatal) return end(reject, new Error(data.fatal));
      if (data.done) return end(resolve, data.done);
      if (data.failed) return end(reject, new Error(data.failed));
      const answer = { id: data.id };
      try {
        if (!Object.hasOwn(steps, data.step)) throw new Error(`unknown step ${data.step}`);  // i18n-ok: for authors
        answer.value = await steps[data.step](...(data.args || []));
      } catch (e) { answer.error = e?.message || String(e); }
      if (!signal?.aborted) port.postMessage(answer);
      return undefined;
    };
    frame.onload = () => {
      frame.contentWindow.postMessage(`(${boot})();\n${code}`, '*', [port2]);
      port.postMessage({ start: { lang, platform } });
    };
    document.body.append(frame);
  });
}
