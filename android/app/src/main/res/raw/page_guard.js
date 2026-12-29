// Runs in every frame of the broker's window before the page does, called with the hosts and resources of the manifest.
// The second layer behind BrokerProxy.java. Only this one stops WebRTC, which does not use the proxy.
(function (hosts) {
  // The browser itself enforces this policy: also after a redirect, and in frames and workers the page makes from its own text.
  // It allows what BrokerActivity.gate() allows, so a page loses nothing but the redirects to other servers.
  const from = hosts.flatMap((h) => ['https', 'wss'].flatMap((s) => [`${s}://${h}`, `${s}://*.${h}`])).join(' ');
  const limit = () => {
    const root = document.documentElement;
    if (!root) return false;
    const meta = document.createElement('meta');
    meta.httpEquiv = 'Content-Security-Policy';
    meta.content = `default-src ${from} data: blob: 'unsafe-inline' 'unsafe-eval'; form-action ${from}`;
    const own = document.head ? null : root.insertBefore(document.createElement('head'), root.firstChild);     // counts only inside a head
    (own || document.head).append(meta);
    (own || meta).remove();      // the policy stays, the page finds its document unchanged
    return true;
  };
  if (!limit()) new MutationObserver((_, o) => { if (limit()) o.disconnect(); }).observe(document, { childList: true });

  const named = (url) => {
    try {
      const u = new URL(url, location.href);
      return (u.protocol === 'wss:' || u.protocol === 'https:') && !u.port && hosts.some((h) => u.hostname === h || u.hostname.endsWith('.' + h));
    } catch { return false; }
  };
  const Socket = window.WebSocket;
  const Guarded = new Proxy(Socket, {
    construct(target, args, self) {
      const url = String(args[0]);      // read once: an object could answer differently the second time
      if (!named(url)) throw new DOMException('Host not named by the plugin', 'SecurityError');
      return Reflect.construct(target, [url, ...args.slice(1)], self);
    },
  });
  const fix = (o, key, value) => Object.defineProperty(o, key, { value, writable: false, configurable: false, enumerable: false });
  fix(Socket.prototype, 'constructor', Guarded);
  fix(window, 'WebSocket', Guarded);
  for (const name of ['RTCPeerConnection', 'webkitRTCPeerConnection', 'WebTransport']) fix(window, name, undefined);
  if (window.ServiceWorkerContainer) fix(ServiceWorkerContainer.prototype, 'register', () => Promise.reject(new DOMException('Not available', 'SecurityError')));
})
