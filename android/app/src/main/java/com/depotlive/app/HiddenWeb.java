package com.depotlive.app;

import android.annotation.SuppressLint;
import android.content.Context;
import android.os.Handler;
import android.os.Looper;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;

import org.json.JSONArray;

/**
 * Loads a URL as a top-level page in an invisible WebView and returns the page text.
 * Uses Chrome's network stack (some APIs reject non-browser clients) and needs no CORS.
 */
final class HiddenWeb {
    interface Callback { void done(int status, String body, String error); }

    private static final Handler MAIN = new Handler(Looper.getMainLooper());

    @SuppressLint("SetJavaScriptEnabled")
    static void get(Context ctx, String url, int timeoutMs, Callback cb) {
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
