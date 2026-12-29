package io.github.migl06.foliowarden;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.view.Gravity;
import android.view.ViewGroup;
import android.webkit.ServiceWorkerClient;
import android.webkit.WebChromeClient;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;

import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.webkit.WebViewCompat;
import androidx.webkit.WebViewFeature;

import org.json.JSONArray;

import java.io.BufferedReader;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.List;

/**
 * Visible in-app browser for the broker portals. The user logs in personally (PIN, SMS-TAN, app approval);
 * afterwards the app's JavaScript drives the page through DepotNativePlugin.brokerEval/brokerLoad.
 */
public class BrokerActivity extends Activity {
    static BrokerActivity current;
    WebView web;
    TextView status;
    volatile String lastUrl = "";
    volatile boolean pageLoading = false;
    private volatile String profile;      // null: shares the app's storage (old WebView)

    private volatile PageHosts named = new PageHosts(new ArrayList<>(), new ArrayList<>());

    boolean allowed(String url) {
        if (url == null || url.equals("about:blank")) return true;
        Uri u = Uri.parse(url);
        return named.page(u.getScheme(), u.getHost(), u.getPort(), u.getUserInfo());
    }

    /** Null lets a request pass, anything else is the answer instead of it. Android does not ask again for a redirect: page_guard.js. */
    private WebResourceResponse gate(WebResourceRequest r, boolean page) {
        Uri u = r.getUrl();
        if (profile == null) BrokerData.visited(this, u.getHost());
        boolean ok = page ? allowed(u.toString()) : named.part(u.getScheme(), u.getHost(), u.getPort(), u.getUserInfo());
        return ok ? null : refused();
    }

    private static WebResourceResponse refused() {
        return new WebResourceResponse("text/plain", "utf-8", 403, "Forbidden", new HashMap<>(), new ByteArrayInputStream(new byte[0]));
    }

    /** Service workers can outlive the window, the app has none itself: without a window they reach nothing. */
    private static void gateServiceWorkers(String profile) {
        BrokerData.serviceWorkers(profile).setServiceWorkerClient(new ServiceWorkerClient() {
            @Override public WebResourceResponse shouldInterceptRequest(WebResourceRequest r) {
                BrokerActivity a = current;
                return a == null ? refused() : a.gate(r, false);
            }
        });
    }

    /** Redirects, WebSockets and WebRTC never reach gate(): res/raw/page_guard.js limits them inside the page. */
    private void guardPages(List<String> hosts, List<String> resources) {
        if (!WebViewFeature.isFeatureSupported(WebViewFeature.DOCUMENT_START_SCRIPT)) return;
        List<String> all = new ArrayList<>(hosts);
        all.addAll(resources);
        StringBuilder script = new StringBuilder();
        try (BufferedReader in = new BufferedReader(new InputStreamReader(getResources().openRawResource(R.raw.page_guard), StandardCharsets.UTF_8))) {
            for (String line; (line = in.readLine()) != null; ) script.append(line).append('\n');
        } catch (IOException e) {
            throw new IllegalStateException(e);
        }
        WebViewCompat.addDocumentStartJavaScript(web, script + "(" + new JSONArray(all) + ");", Collections.singleton("*"));
    }

    private List<String> extra(String key) {
        List<String> list = getIntent().getStringArrayListExtra(key);
        return list == null ? new ArrayList<>() : list;
    }

    /** The app was locked: its window for the broker must not stay open. */
    static void closeForLock() {
        BrokerActivity a = current;
        if (a != null) a.runOnUiThread(a::finish);
    }

    @Override
    public void onUserInteraction() {
        super.onUserInteraction();
        AppLock.of(this).used();
    }

    @Override
    protected void onStart() {
        super.onStart();
        if (AppLock.of(this).locked()) finish();
    }

    @SuppressLint("SetJavaScriptEnabled")
    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        MainActivity.keepSecret(this);
        List<String> hosts = extra("hosts"), resources = extra("resources");
        named = new PageHosts(hosts, resources);
        BrokerData.start(this);
        BrokerActivity before = current;
        current = this;
        if (before != null) before.finish();      // a second open() replaces the window, as on the PC
        LinearLayout root = new LinearLayout(this);
        root.setOrientation(LinearLayout.VERTICAL);
        root.setBackgroundColor(Color.parseColor("#020617"));

        LinearLayout bar = new LinearLayout(this);
        bar.setOrientation(LinearLayout.HORIZONTAL);
        bar.setGravity(Gravity.CENTER_VERTICAL);
        bar.setPadding(24, 48, 16, 16);
        status = new TextView(this);
        status.setTextColor(Color.parseColor("#e2e8f0"));
        status.setTextSize(14);
        status.setText(getIntent().getStringExtra("title"));
        bar.addView(status, new LinearLayout.LayoutParams(0, ViewGroup.LayoutParams.WRAP_CONTENT, 1));
        if (getIntent().getBooleanExtra("capture", false)) {
            Button capture = new Button(this);
            capture.setText(Texts.get(this, "capture", R.string.native_capture));
            capture.setOnClickListener(v -> DepotNativePlugin.onBrokerCapture());
            bar.addView(capture);
        }
        Button cancel = new Button(this);
        cancel.setText(Texts.get(this, "cancel", R.string.native_cancel));
        cancel.setOnClickListener(v -> finish());
        bar.addView(cancel);
        root.addView(bar);

        web = new WebView(this);
        profile = BrokerData.separate(web, hosts);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setSupportMultipleWindows(false);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        s.setSaveFormData(false);
        gateServiceWorkers(profile);
        guardPages(hosts, resources);
        web.setWebChromeClient(new WebChromeClient());
        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
                return r.isForMainFrame() && !allowed(r.getUrl().toString());
            }
            @Override public WebResourceResponse shouldInterceptRequest(WebView v, WebResourceRequest r) { return gate(r, r.isForMainFrame()); }
            @Override public void onPageStarted(WebView v, String url, android.graphics.Bitmap f) {
                if (!allowed(url)) { v.stopLoading(); v.loadUrl("about:blank"); return; }   // a form can lead away without being asked above
                pageLoading = true; lastUrl = url;
            }
            @Override public void onPageFinished(WebView v, String url) { pageLoading = false; lastUrl = url; }
        });
        root.addView(web, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1));
        // from Android 15 on the window reaches below the system bars and the keyboard; before, Android has already used these up
        ViewCompat.setOnApplyWindowInsetsListener(root, (v, all) -> {
            Insets in = all.getInsets(WindowInsetsCompat.Type.systemBars() | WindowInsetsCompat.Type.displayCutout() | WindowInsetsCompat.Type.ime());
            v.setPadding(in.left, in.top, in.right, in.bottom);
            return WindowInsetsCompat.CONSUMED;
        });
        setContentView(root);
        String first = getIntent().getStringExtra("url");
        if (allowed(first)) web.loadUrl(first); else finish();
    }

    void setStatus(String text) { runOnUiThread(() -> status.setText(text)); }

    @Override
    protected void onDestroy() {
        if (current == this) {
            current = null;
            DepotNativePlugin.onBrokerClosed();
        }
        if (web != null) {
            ((ViewGroup) web.getParent()).removeView(web);
            BrokerData.close(this, web, profile);
            web = null;
        }
        super.onDestroy();
    }

    @Override
    public void onBackPressed() {
        if (web != null && web.canGoBack()) web.goBack(); else super.onBackPressed();
    }
}
