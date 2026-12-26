package io.github.migl06.foliowarden;

import android.annotation.SuppressLint;
import android.content.Context;
import android.net.Uri;
import android.os.Handler;
import android.os.Looper;
import android.webkit.JavascriptInterface;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import org.json.JSONArray;
import org.json.JSONObject;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.atomic.AtomicInteger;

/**
 * Browser-grade HTTP for APIs that reject non-browser clients (Yahoo): uses Chrome's network stack, cookies, no CORS.
 *
 * All WebViews of the app share one renderer thread with the visible UI. Loading every JSON response as a page
 * made the renderer lay out hundreds of KB of text per request and froze the app on slower phones. So each origin
 * gets one invisible WebView that stays on that origin and runs fetch() from there: the response text goes
 * straight to Java without ever being rendered. Only cookie warm-up URLs (path "/") are still loaded as pages.
 */
final class HiddenWeb {
    interface Callback { void done(int status, String body, String error); }

    private static final Handler MAIN = new Handler(Looper.getMainLooper());
    private static final AtomicInteger SEQ = new AtomicInteger();
    private static final Map<Integer, Callback> PENDING = new HashMap<>();
    private static final Map<String, Fetcher> FETCHERS = new HashMap<>();

    static void get(Context ctx, String url, int timeoutMs, Callback cb) {
        Uri u = Uri.parse(url);
        String path = u.getPath();
        if (u.getScheme() == null || u.getHost() == null || path == null || path.isEmpty() || path.equals("/")) {
            loadAsPage(ctx, url, timeoutMs, cb);
            return;
        }
        String origin = u.getScheme() + "://" + u.getHost() + (u.getPort() > 0 ? ":" + u.getPort() : "");
        MAIN.post(() -> {
            Fetcher f = FETCHERS.get(origin);
            if (f == null || f.dead) {
                f = new Fetcher(ctx.getApplicationContext(), origin);
                FETCHERS.put(origin, f);
            }
            f.fetch(url, timeoutMs, cb);
        });
    }

    /** Frees the parked WebViews (after a background run; the app recreates them on demand). */
    static void release() {
        MAIN.post(() -> {
            // only idle ones: the open app may share this process and still be waiting for an answer
            java.util.Iterator<Fetcher> it = FETCHERS.values().iterator();
            while (it.hasNext()) {
                Fetcher f = it.next();
                if (f.busy()) continue;
                f.dead = true;
                f.wv.destroy();
                it.remove();
            }
        });
    }

    /** Completes a request exactly once (fetch result, timeout or fallback). */
    private static Callback take(int id) {
        synchronized (PENDING) { return PENDING.remove(id); }
    }

    /** One invisible WebView parked on an origin; requests run as same-origin fetch() inside it. */
    private static final class Fetcher {
        final WebView wv;
        final Context ctx;
        boolean ready = false, dead = false;
        final java.util.Set<Integer> ids = new java.util.HashSet<>();

        boolean busy() {
            synchronized (PENDING) {
                ids.retainAll(PENDING.keySet());
                return !ids.isEmpty();
            }
        }
        final List<Runnable> queue = new ArrayList<>();

        @SuppressLint({"SetJavaScriptEnabled", "AddJavascriptInterface"})
        Fetcher(Context ctx, String origin) {
            this.ctx = ctx;
            wv = new WebView(ctx);
            WebSettings s = wv.getSettings();
            s.setJavaScriptEnabled(true);
            s.setDomStorageEnabled(true);
            s.setBlockNetworkImage(true);
            wv.addJavascriptInterface(new Object() {
                @JavascriptInterface
                public void done(int id, int status, String body) {
                    Callback cb = take(id);
                    if (cb != null) cb.done(status, body == null ? "" : body, status == 0 ? (body == null ? "fetch failed" : body) : null);
                }
            }, "DepotFetch");
            wv.setWebViewClient(new WebViewClient() {
                @Override public void onPageFinished(WebView view, String u) {
                    if (ready || dead) return;
                    ready = true;
                    for (Runnable r : queue) r.run();
                    queue.clear();
                }
            });
            // any small page on the origin will do (a 404 is fine): it only provides the same-origin context
            wv.loadUrl(origin + "/robots.txt");
            MAIN.postDelayed(() -> {
                if (!ready) { dead = true; for (Runnable r : queue) r.run(); queue.clear(); wv.destroy(); }
            }, 20000);
        }

        void fetch(String url, int timeoutMs, Callback cb) {
            int id = SEQ.incrementAndGet();
            synchronized (PENDING) { PENDING.put(id, cb); ids.add(id); }
            MAIN.postDelayed(() -> {
                Callback c = take(id);
                if (c != null) c.done(0, "", "timeout");
            }, timeoutMs);
            Runnable run = () -> {
                if (dead) {  // origin page never loaded: fall back to the old page load
                    Callback c = take(id);
                    if (c != null) loadAsPage(ctx, url, timeoutMs, c);
                    return;
                }
                String js = "fetch(" + JSONObject.quote(url) + ",{credentials:'include'})"
                        + ".then(function(r){return r.text().then(function(t){DepotFetch.done(" + id + ",r.status,t)})})"
                        + ".catch(function(e){DepotFetch.done(" + id + ",0,String(e))})";
                wv.evaluateJavascript(js, null);
            };
            if (ready || dead) run.run(); else queue.add(run);
        }
    }

    /** Old path: load the URL as a top-level page and read its text (used for cookie warm-up pages). */
    @SuppressLint("SetJavaScriptEnabled")
    private static void loadAsPage(Context ctx, String url, int timeoutMs, Callback cb) {
        MAIN.post(() -> {
            final WebView wv = new WebView(ctx.getApplicationContext());
            final boolean[] finished = {false};
            final int[] status = {200};
            WebSettings s = wv.getSettings();
            s.setJavaScriptEnabled(true);
            s.setDomStorageEnabled(true);
            s.setBlockNetworkImage(true);
            final Runnable timeout = () -> {
                if (finished[0]) return;
                finished[0] = true;
                wv.stopLoading();
                wv.destroy();
                cb.done(0, "", "timeout");
            };
            wv.setWebViewClient(new WebViewClient() {
                @Override public void onReceivedHttpError(WebView view, WebResourceRequest req, WebResourceResponse resp) {
                    if (req.isForMainFrame()) status[0] = resp.getStatusCode();
                }
                @Override public void onPageFinished(WebView view, String u) {
                    if (finished[0]) return;
                    view.evaluateJavascript("(function(){return document.body ? document.body.innerText : ''})()", v -> {
                        if (finished[0]) return;
                        finished[0] = true;
                        MAIN.removeCallbacks(timeout);
                        String body = "";
                        try { body = new JSONArray("[" + v + "]").getString(0); } catch (Exception ignored) {}
                        view.destroy();
                        cb.done(status[0], body, null);
                    });
                }
            });
            MAIN.postDelayed(timeout, timeoutMs);
            wv.loadUrl(url);
        });
    }
}
