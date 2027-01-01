package io.github.migl06.foliowarden;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import org.junit.After;
import org.junit.Before;
import org.junit.Test;

import java.io.ByteArrayOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.net.SocketException;
import java.nio.charset.StandardCharsets;
import java.util.Base64;
import java.util.Collections;
import java.util.List;
import java.util.concurrent.CopyOnWriteArrayList;

public class BrokerProxyTest {
    private final BrokerProxy.Dialer real = BrokerProxy.dialer;
    private final List<String> dialed = new CopyOnWriteArrayList<>();
    private ServerSocket broker;
    private BrokerProxy proxy;

    /** The server answers with what it gets. */
    @Before
    public void start() throws Exception {
        broker = new ServerSocket(0, 50, InetAddress.getByName("127.0.0.1"));
        Thread t = new Thread(() -> {
            while (true) try (Socket s = broker.accept()) {
                byte[] part = new byte[1000];
                for (int n; (n = s.getInputStream().read(part)) > 0; ) s.getOutputStream().write(part, 0, n);
            } catch (IOException e) { if (broker.isClosed()) return; }
        });
        t.setDaemon(true);
        t.start();
        BrokerProxy.dialer = host -> { dialed.add(host); return new Socket("127.0.0.1", broker.getLocalPort()); };
        proxy = new BrokerProxy(new PageHosts(Collections.singletonList("broker.example"), Collections.singletonList("cdn.example")));
    }

    @After
    public void stop() throws Exception {
        proxy.stop();
        broker.close();
        BrokerProxy.dialer = real;
    }

    private String login() { return basic(BrokerProxy.USER + ":" + proxy.password); }

    private static String basic(String text) { return "Proxy-Authorization: Basic " + Base64.getEncoder().encodeToString(text.getBytes(StandardCharsets.UTF_8)); }

    /** Everything that comes back until the proxy hangs up. */
    private String send(String text) throws IOException {
        try (Socket s = new Socket("127.0.0.1", proxy.port())) {
            s.setSoTimeout(10_000);
            s.getOutputStream().write(text.getBytes(StandardCharsets.ISO_8859_1));
            s.shutdownOutput();
            ByteArrayOutputStream all = new ByteArrayOutputStream();
            InputStream in = s.getInputStream();
            try { for (int b; (b = in.read()) >= 0; ) all.write(b); } catch (SocketException reset) { /* hung up on the rest */ }
            return all.toString("ISO-8859-1");
        }
    }

    private String connect(String to, String... lines) throws IOException {
        return send("CONNECT " + to + " HTTP/1.1\r\nHost: " + to + "\r\n" + String.join("", java.util.Arrays.stream(lines).map(l -> l + "\r\n").toArray(String[]::new)) + "\r\nhello");
    }

    @Test
    public void passesOnlyTheNamedHostsOnPort443() throws Exception {
        for (String to : new String[]{"broker.example", "www.Broker.example", "a.cdn.example"}) assertEquals("HTTP/1.1 200 Connection established\r\n\r\nhello", connect(to + ":443", login()));
        assertEquals(3, dialed.size());
        for (String to : new String[]{"foreign.example:443", "broker.example:80", "broker.example:4430", "broker.example.foreign.example:443", "xbroker.example:443", "localhost:443",
                "127.0.0.1:443", "[::1]:443", "x@broker.example:443", "broker.example", ":443", "broker.example%00:443"}) assertTrue(to, connect(to, login()).startsWith("HTTP/1.1 403 "));
        assertEquals(3, dialed.size());
    }

    @Test
    public void doesNothingWithoutThePassword() throws Exception {
        for (String line : new String[]{"X: y", basic(BrokerProxy.USER + ":"), basic(BrokerProxy.USER + ":" + proxy.password + "x"), basic("x:" + proxy.password), "Proxy-Authorization:", "Proxy-Authorization: Basic %%%", "Authorization: " + login()}) {
            assertTrue(line, connect("broker.example:443", line).startsWith("HTTP/1.1 407 "));
        }
        assertTrue("says nothing about the hosts", connect("foreign.example:443").startsWith("HTTP/1.1 407 "));
        assertTrue(dialed.isEmpty());
        assertTrue(proxy.asks("127.0.0.1", proxy.realm));
        assertFalse("a server of the page", proxy.asks("broker.example", proxy.realm));
        assertFalse(proxy.asks("127.0.0.1", "x"));
        assertFalse("the window does not know the proxy yet", BrokerProxy.asks("127.0.0.1", null, null));
    }

    @Test
    public void survivesWhatIsNotARequest() throws Exception {
        for (String text : new String[]{"", "\r\n\r\n", "CONNECT broker.example:443", "GET http://broker.example/ HTTP/1.1\r\n" + login() + "\r\n\r\n", "\u0016\u0003\u0001 tls\r\n\r\n",
                String.join("", Collections.nCopies(70_000, "x"))}) assertEquals("", send(text));
        assertTrue(dialed.isEmpty());
        BrokerProxy.dialer = host -> { throw new IOException("no way"); };
        assertTrue(connect("broker.example:443", login()).startsWith("HTTP/1.1 502 "));
    }

    @Test
    public void endsOpenConnectionsWithTheWindow() throws Exception {
        try (Socket s = new Socket("127.0.0.1", proxy.port())) {
            s.setSoTimeout(10_000);
            s.getOutputStream().write(("CONNECT broker.example:443 HTTP/1.1\r\n" + login() + "\r\n\r\n").getBytes(StandardCharsets.US_ASCII));
            assertEquals('H', s.getInputStream().read());
            proxy.stop();
            try { while (s.getInputStream().read() >= 0) { /* what was on its way */ } } catch (SocketException closed) { /* as good */ }
        }
        org.junit.Assert.assertThrows(IOException.class, () -> new Socket("127.0.0.1", proxy.port()).close());
    }

    @Test
    public void onlyPublicAddresses() throws Exception {
        for (String a : new String[]{"0.0.0.0", "0.1.2.3", "127.0.0.1", "127.9.9.9", "10.0.2.2", "172.16.0.1", "172.31.255.255", "192.168.1.1", "169.254.1.1", "100.64.0.1", "100.127.0.1", "192.0.0.1",
                "198.18.0.1", "224.0.0.1", "240.0.0.1", "255.255.255.255", "::", "::1", "::ffff:127.0.0.1", "::ffff:10.0.0.1", "::7f00:1", "fe80::1", "fec0::1", "fc00::1", "fd12::1", "ff02::1",
                "64:ff9b::7f00:1", "64:ff9b::a00:1", "64:ff9b:1::808:808", "2002:7f00:1::", "2002:c0a8:101::1", "2001::1"}) assertFalse(a, BrokerProxy.isPublic(InetAddress.getByName(a)));
        for (String a : new String[]{"9.9.9.9", "172.32.0.1", "100.63.0.1", "100.128.0.1", "192.0.1.1", "2606:4700::1111", "64:ff9b::808:808", "2002:808:808::1", "2001:4860:4860::8888"})
            assertTrue(a, BrokerProxy.isPublic(InetAddress.getByName(a)));
        org.junit.Assert.assertThrows("the name of this computer itself", IOException.class, () -> real.dial("localhost"));
    }
}
