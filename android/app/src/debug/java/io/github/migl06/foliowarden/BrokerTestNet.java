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
import java.net.InetAddress;
import java.net.Socket;
import java.nio.charset.StandardCharsets;

/**
 * Debug builds only: the tests cannot reach into the process of the broker's window. Android creates this there before the window.
 * A file of the test then leads every host the proxy lets through to a server of the test. Without the file nothing changes.
 */
public class BrokerTestNet extends ContentProvider {
    static final String FILE = "broker.test", NO_FOLDER = "no folder";

    @Override public boolean onCreate() {
        File f = new File(getContext().getNoBackupFilesDir(), FILE);
        if (!f.exists()) return true;
        try {
            String text = new String(DataKey.read(f), StandardCharsets.UTF_8);
            if (text.equals(NO_FOLDER)) {      // WebView is already running: the window can no longer give it a folder of its own
                WebView.setDataDirectorySuffix(BrokerData.SUFFIX);
                CookieManager.getInstance();
            } else {
                int port = Integer.parseInt(text);
                BrokerProxy.dialer = host -> new Socket(InetAddress.getByAddress(new byte[]{127, 0, 0, 1}), port);
            }
            return true;
        } catch (java.io.IOException e) {
            throw new IllegalStateException(e);
        }
    }

    /** Whether this process has opened the key of the app's data. "hang" stops the window from doing anything for a minute. */
    @Override public Bundle call(String method, String arg, Bundle extras) {
        if (method.equals("hang")) new Handler(Looper.getMainLooper()).post(() -> SystemClock.sleep(60_000));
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

    @Override public Cursor query(Uri u, String[] p, String s, String[] a, String o) { return null; }
    @Override public String getType(Uri u) { return null; }
    @Override public Uri insert(Uri u, ContentValues v) { return null; }
    @Override public int delete(Uri u, String s, String[] a) { return 0; }
    @Override public int update(Uri u, ContentValues v, String s, String[] a) { return 0; }
}
