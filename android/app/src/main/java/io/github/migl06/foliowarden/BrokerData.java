package io.github.migl06.foliowarden;

import android.annotation.SuppressLint;
import android.content.Context;
import android.content.SharedPreferences;
import android.os.Handler;
import android.os.Looper;
import android.webkit.CookieManager;
import android.webkit.ServiceWorkerController;
import android.webkit.WebStorage;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.webkit.WebViewDatabase;

import androidx.webkit.Profile;
import androidx.webkit.ProfileStore;
import androidx.webkit.WebStorageCompat;
import androidx.webkit.WebViewCompat;
import androidx.webkit.WebViewFeature;

import java.util.ArrayList;
import java.util.Collection;
import java.util.HashSet;
import java.util.Iterator;
import java.util.List;
import java.util.Set;
import java.util.UUID;

/**
 * What the broker's pages store, and how it goes away. Each window gets a WebView profile of its own: emptied on close, deleted
 * at the next start (a profile cannot be deleted in the process that used it). An old WebView without profiles shares its storage
 * with the app, whose data is in IndexedDB there: then only cookies, cache and the storage of the visited hosts are removed.
 * Never call deleteAllData() on the shared WebStorage. Main thread only, except visited().
 */
final class BrokerData {
    private BrokerData() {}

    private static final String PREFIX = "broker-";
    private static final String PREFS = "broker_data";
    private static boolean started;

    private static boolean profiles() { return WebViewFeature.isFeatureSupported(WebViewFeature.MULTI_PROFILE); }

    private static SharedPreferences prefs(Context ctx) { return ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE); }

    /** Once per process: removes what a killed app left behind, and once the cookies of versions without profiles. */
    static void start(Context ctx) {
        if (started) return;
        started = true;
        if (profiles()) {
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

    /** Must be the first call on a new WebView. Returns the name of its profile, null if it shares the app's storage. */
    static String separate(WebView web, Collection<String> hosts) {
        if (profiles()) {
            String name = PREFIX + UUID.randomUUID();
            WebViewCompat.setProfile(web, name);
            return name;
        }
        prefs(web.getContext()).edit().putBoolean("pending", true).apply();
        for (String host : hosts) visited(web.getContext(), host);
        return null;
    }

    static ServiceWorkerController serviceWorkers(String profile) {
        return profile == null ? ServiceWorkerController.getInstance() : ProfileStore.getInstance().getOrCreateProfile(profile).getServiceWorkerController();
    }

    /** Remembers a host for the cleaning of the shared storage, also over a crash. Any thread. */
    static synchronized void visited(Context ctx, String host) {
        if (!foreign(host)) return;
        Set<String> known = prefs(ctx).getStringSet("hosts", new HashSet<>());
        if (known.contains(host)) return;
        Set<String> more = new HashSet<>(known);
        more.add(host);
        prefs(ctx).edit().putStringSet("hosts", more).apply();
    }

    /** Never the app's own origin (https://localhost), whatever a manifest names. */
    static boolean foreign(String host) {
        return host != null && host.matches("[A-Za-z0-9-]+(\\.[A-Za-z0-9-]+)+") && !host.toLowerCase(java.util.Locale.ROOT).endsWith(".localhost");
    }

    /** Destroys the WebView of a closing window and removes what its pages stored. */
    static void close(Context ctx, WebView web, String profile) {
        web.stopLoading();
        web.clearHistory();
        web.clearFormData();
        web.clearCache(true);
        web.destroy();
        WebViewDatabase.getInstance(ctx).clearFormData();
        if (profile == null) {
            if (BrokerActivity.current == null) cleanShared(ctx);      // otherwise the next window is already open and cleans up for both
            return;
        }
        if (!profile.startsWith(PREFIX)) throw new IllegalArgumentException(profile);
        Profile own = ProfileStore.getInstance().getProfile(profile);
        if (own == null) return;
        own.getCookieManager().removeAllCookies(null);
        own.getCookieManager().flush();
        own.getWebStorage().deleteAllData();
        if (WebViewFeature.isFeatureSupported(WebViewFeature.DELETE_BROWSING_DATA)) WebStorageCompat.deleteBrowsingData(own.getWebStorage(), () -> { });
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
            if (BrokerActivity.current != null) { stop.run(); return; }     // the list stays for the close of that window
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
