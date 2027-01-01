package io.github.migl06.foliowarden;

import android.content.Context;

import java.io.ByteArrayOutputStream;
import java.io.InputStream;
import java.net.InetAddress;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import java.security.MessageDigest;
import java.util.ArrayList;
import java.util.Base64;
import java.util.List;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;

import javax.net.ssl.ExtendedSSLSession;
import javax.net.ssl.KeyManagerFactory;
import javax.net.ssl.SNIServerName;
import javax.net.ssl.SSLContext;
import javax.net.ssl.SSLServerSocket;
import javax.net.ssl.SSLSocket;

/** All invented servers in one, over real https. What reached it is in seen: "name /path", and "tls name" for a connection alone. */
final class BrokerServers implements AutoCloseable {
    static final String LOGIN = "<!doctype html><html><head><title>Invented broker</title></head><body><script>"
            + "window.before = document.cookie + '|' + localStorage.getItem('login'); document.cookie = 'login=1; path=/; max-age=9999'; localStorage.setItem('login', '1');"
            + "</script><script src='https://static.example/part.js'></script><script src='https://foreign.example/part.js' onerror='window.blocked = true'></script></body></html>";

    final Set<String> seen = ConcurrentHashMap.newKeySet();
    private final SSLServerSocket server;

    BrokerServers(Context test) throws Exception {
        KeyStore keys = KeyStore.getInstance("PKCS12");
        try (InputStream in = test.getAssets().open("broker_servers.store")) { keys.load(in, "invented".toCharArray()); }
        KeyManagerFactory own = KeyManagerFactory.getInstance(KeyManagerFactory.getDefaultAlgorithm());
        own.init(keys, "invented".toCharArray());
        SSLContext tls = SSLContext.getInstance("TLS");
        tls.init(own.getKeyManagers(), null, null);
        server = (SSLServerSocket) tls.getServerSocketFactory().createServerSocket(0, 100, InetAddress.getByAddress(new byte[]{127, 0, 0, 1}));
        thread(() -> { while (true) { Socket s = server.accept(); thread(() -> serve((SSLSocket) s)); } });
    }

    private interface Job { void run() throws Exception; }

    private static void thread(Job job) {
        Thread t = new Thread(() -> { try { job.run(); } catch (Exception ignored) { /* the connection ends */ } });
        t.setDaemon(true);
        t.start();
    }

    int port() { return server.getLocalPort(); }

    @Override public void close() throws Exception { server.close(); }

    /** Everything that came under another name than those of the manifest. */
    List<String> foreign() {
        List<String> all = new ArrayList<>();
        for (String s : seen) if (!s.matches("(tls )?([a-z]+\\.)?(broker|static)\\.example( .*)?")) all.add(s);
        return all;
    }

    private void serve(SSLSocket s) throws Exception {
        try (SSLSocket c = s) {
            c.startHandshake();
            List<SNIServerName> names = ((ExtendedSSLSession) c.getSession()).getRequestedServerNames();
            seen.add("tls " + (names.isEmpty() ? "without a name" : new String(names.get(0).getEncoded(), StandardCharsets.US_ASCII)));
            InputStream in = c.getInputStream();
            while (true) {
                ByteArrayOutputStream head = new ByteArrayOutputStream();
                for (int last = 0; last != 0x0d0a0d0a; ) {
                    int b = in.read();
                    if (b < 0) return;
                    head.write(b);
                    last = last << 8 | b;
                }
                String text = head.toString("US-ASCII"), host = "", key = "";
                for (String line : text.split("\r\n")) {
                    if (line.toLowerCase().startsWith("host:")) host = line.substring(5).trim();
                    if (line.toLowerCase().startsWith("sec-websocket-key:")) key = line.substring(18).trim();
                }
                String path = text.split(" ")[1];
                seen.add(host + " " + path);
                answer(c, path, key);
            }
        }
    }

    private void answer(SSLSocket c, String path, String key) throws Exception {
        String status = "200 OK", type = "text/html", more = "", body = "";
        if (!key.isEmpty()) {
            byte[] sum = MessageDigest.getInstance("SHA-1").digest((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").getBytes(StandardCharsets.US_ASCII));
            c.getOutputStream().write(("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: "
                    + Base64.getEncoder().encodeToString(sum) + "\r\n\r\n").getBytes(StandardCharsets.US_ASCII));
            return;
        }
        if (path.equals("/")) body = LOGIN;
        else if (path.startsWith("/to?")) { status = "302 Found"; more = "Location: " + path.substring(4) + "\r\n"; }
        else if (path.equals("/part.js")) { type = "text/javascript"; body = "window.part = true"; }
        else if (path.equals("/worker.js")) { type = "text/javascript"; body = ways("worker"); }
        else if (path.equals("/doc.svg")) {
            type = "image/svg+xml";
            body = "<svg xmlns='http://www.w3.org/2000/svg'><script><![CDATA[" + ways("svg") + "new Worker('/worker.js');]]></script></svg>";
        } else if (path.equals("/hints")) {
            StringBuilder links = new StringBuilder("<!doctype html><title>Hints</title><link rel=preconnect href='https://hint.broker.example'>");
            for (String to : others()) links.append("<link rel=preconnect href='").append(to).append("'><link rel=preconnect crossorigin href='").append(to).append("'>");
            body = links + "<p>x";
        } else if (path.equals("/names")) {
            more = "Link: <https://header.looked-up.example>; rel=dns-prefetch\r\n";
            body = "<!doctype html><title>Names</title>" + lookUp("parser") + "<iframe src='/names-frame'></iframe><iframe srcdoc=\"" + lookUp("srcdoc") + "\"></iframe><script>"
                    + "const l = document.createElement('link'); l.rel = 'dns-prefetch'; l.href = 'https://script.looked-up.example'; document.head.append(l);"
                    + "try { " + webRtc("192.0.2.1") + " } catch (e) { window.noWebRtc = true; }</script>";
        } else if (path.equals("/names-frame")) {
            more = "Link: <https://frame-header.looked-up.example>; rel=dns-prefetch\r\n";
            body = "<!doctype html>" + lookUp("frame");
        } else if (path.startsWith("/quote")) { type = "application/json"; body = "{\"price\":12.5}"; }
        byte[] out = body.getBytes(StandardCharsets.UTF_8);
        c.getOutputStream().write(("HTTP/1.1 " + status + "\r\nContent-Type: " + type + "\r\n" + more + "Access-Control-Allow-Origin: *\r\nCache-Control: no-store\r\nContent-Length: "
                + out.length + "\r\n\r\n").getBytes(StandardCharsets.US_ASCII));
        c.getOutputStream().write(out);
    }

    private static String lookUp(String who) { return "<link rel=dns-prefetch href='https://" + who + ".looked-up.example'>"; }

    /** Sends packets to this address, past every proxy. */
    static String webRtc(String address) {
        return "window.rtc = new RTCPeerConnection({ iceServers: [{ urls: 'stun:" + address + ":3478' }] }); rtc.createDataChannel('x'); rtc.createOffer().then((o) => rtc.setLocalDescription(o));";
    }

    /** By name, and by the address of this phone, which a browser would reach without asking anybody. */
    private String[] others() { return new String[]{"https://foreign.example", "https://127.0.0.1:" + port(), "https://localhost:" + port()}; }

    /** Ends with a request and a WebSocket to the named server: they show that the script ran and that the way is open. */
    private String ways(String who) {
        StringBuilder js = new StringBuilder("const go = (f) => { try { const r = f(); if (r && r.catch) r.catch(() => 0); } catch (e) {} };\n");
        for (String to : others()) {
            js.append("go(() => fetch('/to?").append(to).append("/redirect-").append(who).append("', { mode: 'no-cors' }));\n");
            js.append("go(() => fetch('").append(to).append("/fetch-").append(who).append("', { mode: 'no-cors' }));\n");
            js.append("go(() => new WebSocket('").append(to.replace("https", "wss")).append("/socket-").append(who).append("'));\n");
        }
        return js + "go(() => fetch('https://broker.example/to?https://static.example/redirected-" + who + "', { mode: 'no-cors' }));\n"
                + "go(() => { const s = new WebSocket('wss://broker.example/socket-" + who + "'); s.onopen = () => fetch('/opened-" + who + "'); });\n";
    }
}
