package io.github.migl06.foliowarden;

import android.annotation.SuppressLint;
import android.app.ActivityManager;
import android.content.Context;
import android.content.SharedPreferences;
import android.os.Handler;
import android.os.Looper;
import android.os.Process;
import android.os.SystemClock;
import android.webkit.CookieManager;
import android.webkit.WebStorage;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import androidx.webkit.ProcessGlobalConfig;
import androidx.webkit.ProfileStore;
import androidx.webkit.WebViewFeature;

import java.io.File;
import java.io.IOException;
import java.nio.file.Files;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.HashSet;
import java.util.Iterator;
import java.util.List;
import java.util.Locale;

/**
 * What the broker's pages store, and how it goes away. The window has a process and a WebView folder of its own; both are gone
 * after it: the app deletes the folder once the process has ended, at its own start, and before every new window.
 * Earlier versions kept that data in the WebView folder of the app, in a profile per window or (old WebView) among the app's own
 * data, which is in IndexedDB there: of these, start() removes the profiles, and once the cookies, cache and storage of the
 * visited hosts. Never call deleteAllData() on the shared WebStorage.
 */
final class BrokerData {
    private BrokerData() {}

    static final String SUFFIX = "broker";      // of the WebView folders, and the name of the process in the manifest
    private static final String PREFIX = "broker-";
    private static final String PREFS = "broker_data";
    private static boolean started;

    private static SharedPreferences prefs(Context ctx) { return ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE); }

    /** Once per process of the app, main thread: removes what earlier versions and a killed app left behind. */
    static void start(Context ctx) {
        if (started) return;
        started = true;
        BrokerLink.clean(ctx);
        if (WebViewFeature.isFeatureSupported(WebViewFeature.MULTI_PROFILE)) {
            for (String name : ProfileStore.getInstance().getAllProfileNames()) {
                if (!name.startsWith(PREFIX)) continue;
                try {
                    ProfileStore.getInstance().deleteProfile(name);
                } catch (IllegalStateException e) {
                    android.util.Log.w("BrokerData", "profile still in use");
                }
            }
        }
        if (prefs(ctx).getBoolean("pending", true)) cleanShared(ctx);
    }

    /** First call in the process of the window, before any other of WebView: no storage is shared with the app. */
    static void separate(Context ctx) {
        if (!delete(ctx)) throw new IllegalStateException("old data stays");
        if (!WebViewFeature.isStartupFeatureSupported(ctx, WebViewFeature.STARTUP_FEATURE_SET_DATA_DIRECTORY_SUFFIX)) throw new IllegalStateException("no folder of its own");
        ProcessGlobalConfig.apply(new ProcessGlobalConfig().setDataDirectorySuffix(ctx, SUFFIX));
    }

    /** Waits for the process of the window to end, after that time ends it, then deletes. In the process of the app, never on its main thread. */
    static boolean wipe(Context ctx, long patienceMs) {
        long end = SystemClock.elapsedRealtime() + patienceMs;
        for (int pid; (pid = process(ctx)) != 0; SystemClock.sleep(50)) {
            long late = SystemClock.elapsedRealtime() - end;
            if (late > 5000) return false;
            if (late >= 0) Process.killProcess(pid);
        }
        return delete(ctx);
    }

    /** The process of the window, 0: none. */
    static int process(Context ctx) {
        List<ActivityManager.RunningAppProcessInfo> all = ctx.getSystemService(ActivityManager.class).getRunningAppProcesses();
        if (all != null) for (ActivityManager.RunningAppProcessInfo p : all) if (p.processName.equals(ctx.getPackageName() + ":" + SUFFIX)) return p.pid;
        return 0;
    }

    /** The folders WebView makes for the window: app_webview_broker, and below cache/ a name that ends the same. */
    static List<File> folders(File data, File cache) {
        List<File> all = new ArrayList<>();
        for (File parent : new File[]{data, cache}) {
            File[] in = parent.listFiles((dir, name) -> name.toLowerCase(Locale.ROOT).contains("webview") && name.endsWith("_" + SUFFIX));
            if (in != null) all.addAll(Arrays.asList(in));
        }
        return all;
    }

    private static boolean delete(Context ctx) {
        boolean gone = true;
        for (File f : folders(ctx.getDataDir(), ctx.getCacheDir())) gone &= delete(f);
        return gone;
    }

    /** Links are removed, never followed. */
    static boolean delete(File f) {
        File[] in = Files.isSymbolicLink(f.toPath()) ? null : f.listFiles();
        if (in != null) for (File one : in) delete(one);
        try { Files.deleteIfExists(f.toPath()); return true; } catch (IOException e) { return false; }
    }

    /** Never the app's own origin (https://localhost), whatever a manifest names. */
    static boolean foreign(String host) {
        return host != null && host.matches("[A-Za-z0-9-]+(\\.[A-Za-z0-9-]+)+") && !host.toLowerCase(Locale.ROOT).endsWith(".localhost");
    }

    /** The app itself needs no cookies; those of the price sources are fetched again on demand. */
    @SuppressLint("SetJavaScriptEnabled")
    private static void cleanShared(Context context) {
        Context ctx = context.getApplicationContext();
        CookieManager.getInstance().removeAllCookies(null);
        CookieManager.getInstance().flush();
        List<String> origins = new ArrayList<>();
        for (String host : prefs(ctx).getStringSet("hosts", new HashSet<>())) if (foreign(host)) origins.add("https://" + host);
        for (String origin : origins) WebStorage.getInstance().deleteOrigin(origin);

        // deleteOrigin does not promise to cover localStorage: an empty page on each origin clears it
        WebView web = new WebView(ctx);
        web.clearCache(true);
        web.getSettings().setJavaScriptEnabled(true);
        web.getSettings().setDomStorageEnabled(true);
        web.getSettings().setBlockNetworkLoads(true);
        Handler main = new Handler(Looper.getMainLooper());
        Iterator<String> todo = origins.iterator();
        String[] now = {null};
        boolean[] over = {false};
        Runnable stop = () -> {
            if (over[0]) return;
            over[0] = true;
            web.destroy();
        };
        Runnable next = () -> {
            if (over[0]) return;
            if (!todo.hasNext()) {
                stop.run();
                prefs(ctx).edit().putBoolean("pending", false).remove("hosts").apply();
                return;
            }
            now[0] = todo.next();
            web.loadDataWithBaseURL(now[0] + "/", "<p></p>", "text/html", "utf-8", null);
        };
        web.setWebViewClient(new WebViewClient() {
            @Override public void onPageFinished(WebView v, String url) {
                if (over[0]) return;
                v.evaluateJavascript("(() => { if (self.origin === '" + now[0] + "') localStorage.clear(); return self.origin; })()", origin -> {
                    if (("\"" + now[0] + "\"").equals(origin)) main.post(next);
                });
            }
        });
        main.postDelayed(stop, 20000);      // unfinished work is done at the next start
        next.run();
    }
}
