// Runs in every frame of the broker's window before the page does, called with the hosts and resources of the manifest.
// Android shows the app neither WebSockets nor WebRTC, so they are limited here. Workers have their own WebSocket and are not reached.
(function (hosts) {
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
