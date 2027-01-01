package io.github.migl06.foliowarden;

import android.content.ContentProvider;
import android.content.ContentValues;
import android.database.Cursor;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.Looper;
import android.os.SystemClock;
import android.webkit.CookieManager;
import android.webkit.WebView;

import java.io.File;
import java.io.IOException;
import java.net.DatagramPacket;
import java.net.DatagramSocket;
import java.net.InetAddress;

/**
 * Debug builds only: the tests cannot reach into the process of the broker's window. Android creates this there before the window.
 * With the file of a test the window finds no folder of its own. Without the file nothing changes.
 */
public class BrokerTestNet extends ContentProvider {
    static final String FILE = "broker.test";

    @Override public boolean onCreate() {
        if (!new File(getContext().getNoBackupFilesDir(), FILE).exists()) return true;
        WebView.setDataDirectorySuffix(BrokerData.SUFFIX);      // WebView is already running: the window can no longer give it a folder of its own
        CookieManager.getInstance();
        return true;
    }

    /**
     * Whether this process has opened the key of the app's data. "hang" stops the window from doing anything for a minute, "send" sends
     * a packet to an address, as WebRTC would.
     */
    @Override public Bundle call(String method, String arg, Bundle extras) {
        if (method.equals("hang")) new Handler(Looper.getMainLooper()).post(() -> SystemClock.sleep(60_000));
        if (method.equals("send")) send(arg);
        Bundle b = new Bundle();
        b.putInt("pid", android.os.Process.myPid());
        try {
            java.lang.reflect.Field one = DataKey.class.getDeclaredField("instance");
            one.setAccessible(true);
            b.putBoolean("key", one.get(null) != null);
        } catch (ReflectiveOperationException e) {
            throw new IllegalStateException(e);
        }
        return b;
    }

    static void send(String address) {
        try (DatagramSocket s = new DatagramSocket()) {
            s.send(new DatagramPacket(new byte[]{1}, 1, InetAddress.getByName(address), 9));
        } catch (IOException e) {
            android.util.Log.i("BrokerTestNet", "no way to " + address, e);
        }
    }

    @Override public Cursor query(Uri u, String[] p, String s, String[] a, String o) { return null; }
    @Override public String getType(Uri u) { return null; }
    @Override public Uri insert(Uri u, ContentValues v) { return null; }
    @Override public int delete(Uri u, String s, String[] a) { return 0; }
    @Override public int update(Uri u, ContentValues v, String s, String[] a) { return 0; }
}
