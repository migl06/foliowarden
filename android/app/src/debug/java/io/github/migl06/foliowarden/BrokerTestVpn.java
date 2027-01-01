package io.github.migl06.foliowarden;

import android.content.Intent;
import android.net.VpnService;
import android.os.ParcelFileDescriptor;
import android.system.ErrnoException;
import android.system.Os;
import android.system.OsConstants;
import android.system.StructPollfd;

import java.io.FileDescriptor;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.util.Locale;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;

/**
 * Debug builds only: everything this app sends to a network ends here, is noted and never answered. So a test sees which names the
 * app looks up, without a server. In seen: "dns name", and "udp address" for what goes to another port.
 */
public class BrokerTestVpn extends VpnService {
    static final Set<String> seen = ConcurrentHashMap.newKeySet();
    private static volatile boolean over;

    @Override public int onStartCommand(Intent i, int flags, int id) {
        over = false;
        try {
            // allowBypass: a VPN without it forbids the window what BrokerActivity.cutOff() does
            ParcelFileDescriptor tun = new Builder().addAddress("10.111.222.1", 32).addRoute("0.0.0.0", 0).addDnsServer("192.0.2.53")
                    .addAllowedApplication(getPackageName()).allowBypass().establish();
            if (tun == null) throw new IllegalStateException("not allowed to be a VPN");
            new Thread(() -> read(tun), "test-vpn").start();
        } catch (android.content.pm.PackageManager.NameNotFoundException e) {
            throw new IllegalStateException(e);
        }
        return START_NOT_STICKY;
    }

    /** Android itself holds on to the service as long as the VPN is on: stopping the service alone does not end it. */
    static void end() { over = true; }

    private void read(ParcelFileDescriptor tun) {
        byte[] packet = new byte[65536];
        try (ParcelFileDescriptor open = tun) {
            FileDescriptor fd = open.getFileDescriptor();
            StructPollfd wait = new StructPollfd();
            wait.fd = fd;
            wait.events = (short) OsConstants.POLLIN;
            while (!over) if (Os.poll(new StructPollfd[]{wait}, 200) > 0) note(packet, Os.read(fd, packet, 0, packet.length));
        } catch (IOException | ErrnoException e) {
            android.util.Log.w("BrokerTestVpn", "ended", e);
        }
    }

    private static void note(byte[] p, int length) {
        int head = (p[0] & 15) * 4;
        if (length < head + 8 || (p[0] & 0xf0) != 0x40 || p[9] != OsConstants.IPPROTO_UDP) return;
        if (((p[head + 2] & 255) << 8 | p[head + 3] & 255) != 53) {
            seen.add("udp " + (p[16] & 255) + "." + (p[17] & 255) + "." + (p[18] & 255) + "." + (p[19] & 255));
            return;
        }
        StringBuilder name = new StringBuilder();
        for (int at = head + 20, n; at < length && (n = p[at] & 255) > 0 && at + n < length; at += n + 1) {
            name.append(name.length() == 0 ? "" : ".").append(new String(p, at + 1, n, StandardCharsets.US_ASCII));
        }
        seen.add("dns " + name.toString().toLowerCase(Locale.ROOT));
    }
}
