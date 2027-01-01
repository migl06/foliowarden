package io.github.migl06.foliowarden;

import java.io.BufferedInputStream;
import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.net.Inet4Address;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.SecureRandom;
import java.util.Base64;
import java.util.Locale;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.RejectedExecutionException;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * The only way out of the broker's window (the PC's side: Proxy in backend/plugin_net.py). It passes encrypted connections on
 * untouched, and only to port 443 of the hosts PageHosts allows. Other apps of the phone can reach its port too, but without the
 * password of this one run it does nothing for them. It runs in the process of the app, because the window's looks up no
 * names (BrokerActivity.guard), and ends with the window (BrokerLink).
 */
final class BrokerProxy {
    interface Dialer { Socket dial(String host) throws IOException; }

    static volatile Dialer dialer = BrokerProxy::dial;      // only the tests in the emulator change it: src/debug

    static final String USER = "app";
    private static final int HEAD_BYTES = 65536, WAIT_MS = 20_000, ADDRESS_MS = 8_000, MOST = 400;
    private static final Pattern CONNECT = Pattern.compile("CONNECT ([A-Za-z0-9.-]+):443 HTTP/1\\.[01]");

    final String password = random(), realm = random();
    private final PageHosts named;
    private final ServerSocket server;
    private final Set<Socket> open = ConcurrentHashMap.newKeySet();
    private final ExecutorService threads = Executors.newCachedThreadPool(r -> {
        Thread t = new Thread(r, "broker-proxy");
        t.setDaemon(true);
        return t;
    });
    private final Thread listener = new Thread(this::accept, "broker-proxy-port");

    BrokerProxy(PageHosts named) throws IOException {
        this.named = named;
        server = new ServerSocket(0, 50, InetAddress.getByAddress(new byte[]{127, 0, 0, 1}));
        listener.setDaemon(true);
        listener.start();
    }

    int port() { return server.getLocalPort(); }

    /** Whether this proxy asks for its password, and not a server of the page. */
    boolean asks(String host, String realm) { return asks(host, realm, this.realm); }

    /** The same in the process of the window, which only knows the realm. */
    static boolean asks(String host, String realm, String own) { return "127.0.0.1".equals(host) && own != null && own.equals(realm); }

    void stop() {
        close(server);
        for (Socket s : open) close(s);
        threads.shutdownNow();
        // the port stays open until the thread waiting on it has left
        try { listener.join(1_000); } catch (InterruptedException e) { Thread.currentThread().interrupt(); }
    }

    private void accept() {
        while (!server.isClosed()) {
            Socket s;
            try { s = server.accept(); } catch (IOException e) {
                if (server.isClosed()) return;
                try { Thread.sleep(50); } catch (InterruptedException stop) { return; }      // too many open files
                continue;
            }
            try {
                if (open.size() >= MOST) close(s); else threads.execute(() -> serve(s));
            } catch (RejectedExecutionException e) { close(s); }
        }
    }

    private void serve(Socket client) {
        Socket out = null;
        open.add(client);
        try {
            client.setSoTimeout(WAIT_MS);
            client.setTcpNoDelay(true);
            InputStream in = new BufferedInputStream(client.getInputStream());
            String[] head = head(in).split("\r\n");
            Matcher m = CONNECT.matcher(head[0]);
            if (!head[0].startsWith("CONNECT ")) return;      // unencrypted: the page would take an answer for the other server's
            if (!known(head)) { answer(client, "407 Proxy Authentication Required\r\nProxy-Authenticate: Basic realm=\"" + realm + "\""); return; }
            if (!m.matches() || !named.part("https", m.group(1), 443, null)) { answer(client, "403 Forbidden"); return; }
            try { out = dialer.dial(m.group(1)); } catch (IOException e) { answer(client, "502 Bad Gateway"); return; }
            open.add(out);
            if (server.isClosed()) return;
            out.setTcpNoDelay(true);
            client.setSoTimeout(0);      // a WebSocket may be silent for long
            client.getOutputStream().write("HTTP/1.1 200 Connection established\r\n\r\n".getBytes(StandardCharsets.US_ASCII));
            Socket server = out;
            threads.execute(() -> pipe(in, server));
            pipe(out.getInputStream(), client);
        } catch (IOException | RejectedExecutionException ignored) { /* the connection ends */
        } finally {
            for (Socket s : new Socket[]{client, out}) if (s != null) { open.remove(s); close(s); }
        }
    }

    private static String head(InputStream in) throws IOException {
        ByteArrayOutputStream all = new ByteArrayOutputStream();
        long end = System.nanoTime() + WAIT_MS * 1_000_000L;
        for (int last = 0; last != 0x0d0a0d0a; ) {
            int b = in.read();
            if (b < 0 || all.size() >= HEAD_BYTES || System.nanoTime() > end) throw new IOException("head");
            all.write(b);
            last = last << 8 | b;
        }
        return new String(all.toByteArray(), StandardCharsets.ISO_8859_1);
    }

    private boolean known(String[] head) {
        byte[] right = ("Basic " + Base64.getEncoder().encodeToString((USER + ":" + password).getBytes(StandardCharsets.US_ASCII))).getBytes(StandardCharsets.US_ASCII);
        for (String line : head) {
            int at = line.indexOf(':');
            if (at > 0 && line.substring(0, at).toLowerCase(Locale.ROOT).equals("proxy-authorization"))
                return MessageDigest.isEqual(right, line.substring(at + 1).trim().getBytes(StandardCharsets.ISO_8859_1));
        }
        return false;
    }

    private static void answer(Socket client, String status) throws IOException {
        client.getOutputStream().write(("HTTP/1.1 " + status + "\r\nContent-Length: 0\r\nConnection: close\r\n\r\n").getBytes(StandardCharsets.US_ASCII));
        client.shutdownOutput();
    }

    private static void pipe(InputStream in, Socket to) {
        byte[] part = new byte[65536];
        try {
            OutputStream out = to.getOutputStream();
            for (int n; (n = in.read(part)) >= 0; ) out.write(part, 0, n);
            to.shutdownOutput();
        } catch (IOException e) {
            close(to);
        }
    }

    /** The address that was checked is the one that is connected: the name is not looked up a second time. */
    private static Socket dial(String host) throws IOException {
        IOException last = new IOException("no public address");
        for (InetAddress a : InetAddress.getAllByName(host)) {
            if (!isPublic(a)) continue;
            Socket s = new Socket();
            try {
                s.connect(new InetSocketAddress(a, 443), ADDRESS_MS);
                return s;
            } catch (IOException e) {
                close(s);
                last = e;
            }
        }
        throw last;
    }

    /** Never the phone itself, the home network or a server of the mobile operator. */
    static boolean isPublic(InetAddress a) {
        if (a.isAnyLocalAddress() || a.isLoopbackAddress() || a.isLinkLocalAddress() || a.isSiteLocalAddress() || a.isMulticastAddress()) return false;
        byte[] b = a.getAddress();
        int x = b[0] & 255, y = b[1] & 255, z = b[2] & 255;
        if (a instanceof Inet4Address) {
            return !(x == 0 || x == 100 && y >= 64 && y < 128 || x == 192 && y == 0 && z == 0 || x == 198 && (y == 18 || y == 19) || x >= 240);
        }
        try {
            if (x == 0 && y == 0x64 && z == 0xff) {      // 64:ff9b::/96, the way to IPv4 in many mobile networks; 64:ff9b:1::/48 is local
                for (int i = 4; i < 12; i++) if (b[i] != 0) return false;
                return (b[3] & 255) == 0x9b && isPublic(InetAddress.getByAddress(java.util.Arrays.copyOfRange(b, 12, 16)));
            }
            if (x == 0x20 && y == 0x02) return isPublic(InetAddress.getByAddress(java.util.Arrays.copyOfRange(b, 2, 6)));      // 6to4
        } catch (java.net.UnknownHostException e) {
            return false;
        }
        return x >> 5 == 1 && !(x == 0x20 && y == 1 && z == 0 && b[3] == 0);      // 2000::/3 without Teredo
    }

    private static String random() {
        byte[] b = new byte[24];
        new SecureRandom().nextBytes(b);
        return Base64.getUrlEncoder().encodeToString(b);
    }

    private static void close(java.io.Closeable c) {
        try { c.close(); } catch (IOException ignored) { /* closed is closed */ }
    }
}
