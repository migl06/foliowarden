package io.github.migl06.foliowarden;

import android.annotation.SuppressLint;
import android.content.Context;
import android.content.SharedPreferences;
import android.net.Uri;
import android.os.Handler;
import android.os.Looper;
import android.util.Log;
import android.webkit.JavascriptInterface;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import androidx.annotation.NonNull;
import androidx.webkit.WebViewAssetLoader;
import androidx.work.Constraints;
import androidx.work.ExistingPeriodicWorkPolicy;
import androidx.work.NetworkType;
import androidx.work.PeriodicWorkRequest;
import androidx.work.WorkManager;
import androidx.work.Worker;
import androidx.work.WorkerParameters;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;

/**
 * Background analysis: WorkManager wakes up every ~15 minutes; when the next scheduled analysis is due,
 * the app's own JavaScript engine runs in a headless WebView (same origin https://localhost, so it
 * shares the app's IndexedDB data) and posts Android notifications.
 */
public class BackgroundJob extends Worker {
    static final String PREFS = "depot_bg";
    static final String TAG = "DepotBg";
    private static final String WORK_NAME = "depot-analysis";

    public BackgroundJob(@NonNull Context ctx, @NonNull WorkerParameters params) { super(ctx, params); }

    static void schedule(Context ctx, boolean enabled, long nextRunAt) {
        ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putBoolean("enabled", enabled).putLong("nextRunAt", nextRunAt).apply();
        WorkManager wm = WorkManager.getInstance(ctx);
        if (enabled) {
            // without network there is nothing to fetch: don't even start the headless WebView
            Constraints c = new Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build();
            PeriodicWorkRequest req = new PeriodicWorkRequest.Builder(BackgroundJob.class, 15, TimeUnit.MINUTES).setConstraints(c).build();
            wm.enqueueUniquePeriodicWork(WORK_NAME, ExistingPeriodicWorkPolicy.UPDATE, req);
        } else {
            wm.cancelUniqueWork(WORK_NAME);
        }
    }

    @NonNull
    @Override
    public Result doWork() {
        Context ctx = getApplicationContext();
        SharedPreferences sp = ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        long next = sp.getLong("nextRunAt", 0);
        boolean force = getInputData().getBoolean("force", false);
        if (!force && (!sp.getBoolean("enabled", true) || next == 0 || System.currentTimeMillis() < next)) return Result.success();
        Log.i(TAG, "running scheduled analysis");
        CountDownLatch latch = new CountDownLatch(1);
        Runner runner = new Runner(ctx, latch);
        new Handler(Looper.getMainLooper()).post(runner::start);
        try {
            if (!latch.await(9, TimeUnit.MINUTES)) Log.w(TAG, "analysis timed out");
        } catch (InterruptedException ignored) {}
        new Handler(Looper.getMainLooper()).post(runner::destroy);
        return Result.success();
    }

    /** Headless WebView that runs index.html?bg=1 with a small JS bridge. */
    static final class Runner {
        private final Context ctx;
        private final CountDownLatch latch;
        private WebView wv;

        Runner(Context ctx, CountDownLatch latch) { this.ctx = ctx; this.latch = latch; }

        @SuppressLint({"SetJavaScriptEnabled", "AddJavascriptInterface"})
        void start() {
            WebViewAssetLoader.AssetsPathHandler assets = new WebViewAssetLoader.AssetsPathHandler(ctx);
            WebViewAssetLoader loader = new WebViewAssetLoader.Builder()
                    .setDomain("localhost")
                    .addPathHandler("/", path -> assets.handle("public/" + (path.isEmpty() ? "index.html" : path)))
                    .build();
            wv = new WebView(ctx);
            wv.getSettings().setJavaScriptEnabled(true);
            wv.getSettings().setDomStorageEnabled(true);
            wv.addJavascriptInterface(new Bridge(), "DepotBg");
            wv.setWebViewClient(new WebViewClient() {
                @Override public WebResourceResponse shouldInterceptRequest(WebView view, WebResourceRequest req) {
                    return loader.shouldInterceptRequest(req.getUrl());
                }
            });
            wv.loadUrl("https://localhost/index.html?bg=1");
        }

        void destroy() {
            if (wv != null) { wv.destroy(); wv = null; }
            HiddenWeb.release();
        }

        final class Bridge {
            @JavascriptInterface
            public void webGet(int id, String url, int timeoutMs) {
                HiddenWeb.get(ctx, url, timeoutMs, (status, body, error) -> new Handler(Looper.getMainLooper()).post(() -> {
                    if (wv == null) return;
                    String js = "window.__depotBgCb(" + id + "," + status + "," + JSONObject.quote(body == null ? "" : body) + ","
                            + (error == null ? "null" : JSONObject.quote(error)) + ")";
                    wv.evaluateJavascript(js, null);
                }));
            }

            /** Plain HTTP GET (Tradegate quotes), answered through the same callback as webGet. */
            @JavascriptInterface
            public void httpGet(int id, String url, int timeoutMs) {
                new Thread(() -> {
                    int status = 0; String body = null, error = null;
                    try {
                        Map<String, String> h = new HashMap<>();
                        h.put("User-Agent", "Mozilla/5.0");
                        Net.Result r = Net.get(url, h, timeoutMs);
                        status = r.status; body = r.body;
                    } catch (Exception e) { error = String.valueOf(e.getMessage()); }
                    final int st = status; final String b = body, err = error;
                    new Handler(Looper.getMainLooper()).post(() -> {
                        if (wv == null) return;
                        wv.evaluateJavascript("window.__depotBgCb(" + id + "," + st + "," + JSONObject.quote(b == null ? "" : b) + ","
                                + (err == null ? "null" : JSONObject.quote(err)) + ")", null);
                    });
                }).start();
            }

            /** Sync with the paired PC (see IrohSync.kt); args as for the pcSync plugin call. */
            @JavascriptInterface
            public void pcSync(int id, String args) {
                new Thread(() -> {
                    String body = null, error = null;
                    try {
                        JSONObject a = new JSONObject(args);
                        List<String> addrs = new ArrayList<>();
                        JSONArray list = a.optJSONArray("addrs");
                        for (int i = 0; list != null && i < list.length(); i++) addrs.add(list.optString(i));
                        body = IrohSync.exchange(ctx, a.getString("id"), a.optString("relay", ""), addrs, a.getString("request"));
                    } catch (Exception e) { error = String.valueOf(e.getMessage()); }
                    final String b = body, err = error;
                    new Handler(Looper.getMainLooper()).post(() -> {
                        if (wv == null) return;
                        wv.evaluateJavascript("window.__depotBgCb(" + id + ",200," + JSONObject.quote(b == null ? "" : b) + ","
                                + (err == null ? "null" : JSONObject.quote(err)) + ")", null);
                    });
                }).start();
            }

            /** As the plugin call of the same name. */
            @JavascriptInterface
            public String dataKey() { return DepotNativePlugin.keyAnswer(ctx).toString(); }

            /** Whether the app has a password: then notifications name no amounts. */
            @JavascriptInterface
            public boolean lockOn() { return AppLock.of(ctx).on(); }

            @JavascriptInterface
            public void notify(int id, String title, String body, boolean important) {
                Notifier.show(ctx, id, title, body, important);
            }

            @JavascriptInterface
            public void log(String msg) { Log.i(TAG, msg); }

            @JavascriptInterface
            public void updateWidget(String json) { DepotWidget.save(ctx, json); }

            @JavascriptInterface
            public void done(double nextRunAt) {
                ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit()
                        .putLong("nextRunAt", (long) nextRunAt).putLong("lastRun", System.currentTimeMillis()).apply();
                latch.countDown();
            }
        }
    }
}
