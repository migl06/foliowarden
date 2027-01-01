package io.github.migl06.foliowarden;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.content.ComponentName;
import android.content.Intent;
import android.content.ServiceConnection;
import android.graphics.Color;
import android.net.ConnectivityManager;
import android.net.Network;
import android.net.Uri;
import android.os.Bundle;
import android.os.Handler;
import android.os.IBinder;
import android.os.Looper;
import android.os.Message;
import android.os.Messenger;
import android.os.Parcel;
import android.os.ParcelFileDescriptor;
import android.os.Process;
import android.os.RemoteException;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.HttpAuthHandler;
import android.webkit.ServiceWorkerClient;
import android.webkit.ServiceWorkerController;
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
import androidx.webkit.ProxyConfig;
import androidx.webkit.ProxyController;
import androidx.webkit.WebViewCompat;
import androidx.webkit.WebViewFeature;

import org.json.JSONArray;

import java.io.BufferedReader;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.io.InputStreamReader;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.List;

/**
 * Visible in-app browser for the broker portals. The user logs in personally (PIN, SMS-TAN, app approval);
 * afterwards the app's JavaScript drives the page through DepotNativePlugin.brokerEval/brokerLoad.
 *
 * It runs in a process of its own (android:process), because the setting for the proxy counts for all WebViews of a process. The
 * process lives for one window and ends with it. The rest of the app is only reachable through BrokerLink: nothing static of
 * other classes is shared, the state of the lock is asked for there, and the key of the data is never opened here.
 */
public class BrokerActivity extends Activity {
    private static final long PROXY_MS = 15_000;
    private static final int NOWHERE = 51;
    private static final int URL_LENGTH = 4096;      // the app only looks at the host
    private static BrokerActivity current;
    private WebView web;
    private TextView status;
    private View root;
    private int port;      // of the proxy in the app, 0 until the app names it
    private String password, realm;
    private Messenger app;      // null until the app answers
    private boolean bound, failed;

    private volatile PageHosts named = new PageHosts(new ArrayList<>(), new ArrayList<>());

    boolean allowed(String url) {
        if (url == null || url.equals("about:blank")) return true;
        Uri u = Uri.parse(url);
        return named.page(u.getScheme(), u.getHost(), u.getPort(), u.getUserInfo());
    }

    /** Null lets a request pass, anything else is the answer instead of it. Android does not ask again for a redirect: page_guard.js. */
    private WebResourceResponse gate(WebResourceRequest r, boolean page) {
        Uri u = r.getUrl();
        boolean ok = page ? allowed(u.toString()) : named.part(u.getScheme(), u.getHost(), u.getPort(), u.getUserInfo());
        return ok ? null : refused();
    }

    private static WebResourceResponse refused() {
        return new WebResourceResponse("text/plain", "utf-8", 403, "Forbidden", new HashMap<>(), new ByteArrayInputStream(new byte[0]));
    }

    /** Service workers can outlive the window, the app has none itself: without a window they reach nothing. */
    private static void gateServiceWorkers() {
        ServiceWorkerController.getInstance().setServiceWorkerClient(new ServiceWorkerClient() {
            @Override public WebResourceResponse shouldInterceptRequest(WebResourceRequest r) {
                BrokerActivity a = current;
                return a == null ? refused() : a.gate(r, false);
            }
        });
    }

    /** The second layer inside the page (res/raw/page_guard.js). WebRTC is stopped only there: it does not use the proxy. */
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

    private List<String> extra(String key) { return list(getIntent(), key); }

    static List<String> list(Intent i, String key) {
        List<String> list = i.getStringArrayListExtra(key);
        return list == null ? new ArrayList<>() : list;
    }

    /* ---------------------------------------------------------------- the connection to the app (BrokerLink) */

    private final Messenger in = new Messenger(new Handler(Looper.getMainLooper()) {
        @Override public void handleMessage(Message m) { received(m); }
    });

    private final ServiceConnection link = new ServiceConnection() {
        @Override public void onServiceConnected(ComponentName n, IBinder b) {
            app = new Messenger(b);
            send(BrokerLink.HELLO, null);
        }
        @Override public void onServiceDisconnected(ComponentName n) { app = null; finish(); }      // the app was killed: nobody is left to read this page
        @Override public void onBindingDied(ComponentName n) { app = null; finish(); }
    };

    private void send(int what, Bundle data) {
        if (app == null) return;
        Bundle b = data == null ? new Bundle() : data;
        b.putString("token", getIntent().getStringExtra("token"));
        Message m = Message.obtain(null, what);
        m.setData(b);
        m.replyTo = in;
        try { app.send(m); } catch (RemoteException e) { finish(); }
    }

    private void received(Message m) {
        Bundle b = m.getData();
        int what = m.what, id = b.getInt("id");
        switch (what) {
            case BrokerLink.SHOW:
                root.setVisibility(View.VISIBLE);
                if (port == 0 && !isFinishing()) cutOff(b);
                break;
            case BrokerLink.CLOSE: finish(); break;
            case BrokerLink.STATUS: status.setText(b.getString("text")); break;
            case BrokerLink.EVAL:
            case BrokerLink.LOAD:
                ParcelFileDescriptor pipe = b.getParcelable("pipe");
                PipeText.IO.execute(() -> {
                    String[] text = {null};
                    try { text[0] = PipeText.read(pipe); } catch (IOException | OutOfMemoryError e) { /* stays null */ }
                    runOnUiThread(() -> run(what, id, text[0]));
                });
                break;
            default: break;
        }
    }

    private void run(int what, int id, String text) {
        if (text == null) { answer(id, null, "failed"); return; }
        if (web == null) { answer(id, null, "closed"); return; }
        if (!allowed(what == BrokerLink.LOAD ? text : web.getUrl())) { answer(id, null, "host"); return; }
        if (what == BrokerLink.LOAD) {
            state(null, true);
            web.loadUrl(text);
            answer(id, "", null);
        } else {
            web.evaluateJavascript(text, v -> answer(id, String.valueOf(v), null));
        }
    }

    private void answer(int id, String value, String error) {
        Bundle b = new Bundle();
        b.putInt("id", id);
        ParcelFileDescriptor pipe = null;
        try {
            if (value != null) b.putParcelable("pipe", pipe = PipeText.write(value)); else b.putString("error", error);
        } catch (IOException e) {
            b.putString("error", "failed");
        }
        send(BrokerLink.ANSWER, b);
        PipeText.close(pipe);
    }

    private String lastUrl = "";

    private void state(String url, boolean loading) {
        if (url != null) lastUrl = url.substring(0, Math.min(url.length(), URL_LENGTH));
        Bundle b = new Bundle();
        b.putString("url", lastUrl);
        b.putBoolean("loading", loading);
        send(BrokerLink.STATE, b);
    }

    /** The window does not open. no_guard: nothing would keep the plugin to its servers. */
    private void fail(String error) {
        if (failed) return;
        failed = true;
        Bundle b = new Bundle();
        b.putString("error", error);
        send(BrokerLink.FAILED, b);
        finish();
    }

    @Override
    public void onUserInteraction() {
        super.onUserInteraction();
        send(BrokerLink.USED, null);
    }

    /** The lock lives in the app: until it has answered, a page that was open before stays hidden. */
    @Override
    protected void onStart() {
        super.onStart();
        send(BrokerLink.STARTED, null);
    }

    @Override
    protected void onStop() {
        super.onStop();
        if (AppLock.of(this).on()) root.setVisibility(View.INVISIBLE);
    }

    /* ---------------------------------------------------------------- the window */

    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        MainActivity.keepSecret(this);
        // one process is one window. b: Android brings back a window whose process was ended; the fetch it belonged to is over
        if (b != null || current != null) { root = new View(this); finish(); return; }
        current = this;
        named = new PageHosts(extra("hosts"), extra("resources"));
        LinearLayout all = new LinearLayout(this);
        root = all;
        all.setOrientation(LinearLayout.VERTICAL);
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
            capture.setText(getIntent().getStringExtra("read"));
            capture.setOnClickListener(v -> send(BrokerLink.CAPTURE, null));
            bar.addView(capture);
        }
        Button cancel = new Button(this);
        cancel.setText(getIntent().getStringExtra("cancel"));
        cancel.setOnClickListener(v -> finish());
        bar.addView(cancel);
        all.addView(bar);

        // from Android 15 on the window reaches below the system bars and the keyboard; before, Android has already used these up
        ViewCompat.setOnApplyWindowInsetsListener(root, (v, insets) -> {
            Insets in = insets.getInsets(WindowInsetsCompat.Type.systemBars() | WindowInsetsCompat.Type.displayCutout() | WindowInsetsCompat.Type.ime());
            v.setPadding(in.left, in.top, in.right, in.bottom);
            return WindowInsetsCompat.CONSUMED;
        });
        root.setVisibility(View.INVISIBLE);
        setContentView(root);
        bound = true;
        if (!bindService(new Intent(this, BrokerLink.class), link, BIND_AUTO_CREATE)) finish();
    }

    /**
     * Binds this process to the network Android keeps to drop packets (netd: DUMMY_NET_ID, the same in Android 8 to 16). It has no DNS
     * server and no route, so a name the page looks up past the proxy (dns-prefetch) never leaves the phone; 127.0.0.1 stays in
     * reach. Android refuses it while a VPN that allows no way around it is on. Then, or if the proxy is not in reach any more, the
     * window works as without it: docs/plugins.md.
     */
    private void cutOff(Bundle way) {
        port = way.getInt("port");
        password = way.getString("password");
        realm = way.getString("realm");
        PipeText.IO.execute(() -> {
            ConnectivityManager net = getSystemService(ConnectivityManager.class);
            Parcel p = Parcel.obtain();
            try {
                p.writeInt(NOWHERE);
                p.setDataPosition(0);
                Network nowhere = Network.CREATOR.createFromParcel(p);      // Network.fromNetworkHandle only came with Android 9
                if (!nowhere.toString().equals(String.valueOf(NOWHERE)) || !net.bindProcessToNetwork(nowhere)) throw new IOException("refused");
                try (Socket s = new Socket()) { s.connect(new InetSocketAddress(InetAddress.getByAddress(new byte[]{127, 0, 0, 1}), port), 5_000); }
            } catch (IOException | RuntimeException e) {
                android.util.Log.w("BrokerActivity", "names can still be looked up", e);
                net.bindProcessToNetwork(null);
            } finally {
                p.recycle();
            }
            runOnUiThread(() -> { if (!isFinishing()) guard(); });
        });
    }

    /** Before the first page: a WebView folder of its own and the proxy. Without both the window does not open. */
    private void guard() {
        try {
            BrokerData.separate(this);
            if (!WebViewFeature.isFeatureSupported(WebViewFeature.PROXY_OVERRIDE)) { fail("no_guard"); return; }
            // without the implicit rules also what runs on this phone (localhost) is asked for at the proxy, which refuses it
            ProxyConfig only = new ProxyConfig.Builder().addProxyRule("http://127.0.0.1:" + port).removeImplicitRules().build();
            Handler main = new Handler(Looper.getMainLooper());
            ProxyController.getInstance().setProxyOverride(only, main::post, this::openPage);
            main.postDelayed(() -> { if (web == null && !isFinishing()) fail("no_guard"); }, PROXY_MS);
        } catch (RuntimeException e) {
            android.util.Log.w("BrokerActivity", "no guard", e);
            fail("no_guard");
        }
    }

    @SuppressLint("SetJavaScriptEnabled")
    private void openPage() {
        if (web != null || failed || isFinishing()) return;
        String first = getIntent().getStringExtra("url");
        if (first == null || first.isEmpty() || !allowed(first)) { fail("host"); return; }
        web = new WebView(this);
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setSupportMultipleWindows(false);
        s.setAllowFileAccess(false);
        s.setAllowContentAccess(false);
        s.setSaveFormData(false);
        gateServiceWorkers();
        guardPages(extra("hosts"), extra("resources"));
        web.setWebChromeClient(new WebChromeClient());
        web.setWebViewClient(new WebViewClient() {
            @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
                return r.isForMainFrame() && !allowed(r.getUrl().toString());
            }
            @Override public WebResourceResponse shouldInterceptRequest(WebView v, WebResourceRequest r) { return gate(r, r.isForMainFrame()); }
            @Override public void onPageStarted(WebView v, String url, android.graphics.Bitmap f) {
                if (!allowed(url)) { v.stopLoading(); v.loadUrl("about:blank"); return; }   // a form can lead away without being asked above
                state(url, true);
            }
            @Override public void onPageFinished(WebView v, String url) { state(url, false); }
            /** Only the proxy gets its password, once: a second question means that it was wrong. */
            @Override public void onReceivedHttpAuthRequest(WebView v, HttpAuthHandler h, String host, String realm) {
                if (BrokerProxy.asks(host, realm, BrokerActivity.this.realm) && h.useHttpAuthUsernamePassword()) h.proceed(BrokerProxy.USER, password); else h.cancel();
            }
        });
        ((LinearLayout) root).addView(web, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1));
        web.loadUrl(first);
        send(BrokerLink.READY, null);
    }

    @Override
    protected void onDestroy() {
        send(BrokerLink.CLOSED, null);
        if (bound) unbindService(link);
        app = null;
        if (web != null) {
            ((ViewGroup) web.getParent()).removeView(web);
            web.stopLoading();
            web.destroy();
            web = null;
        }
        super.onDestroy();
        // the proxy setting and the pages in memory end with the process; the app then deletes the folder (BrokerData.wipe)
        if (current == this || current == null) new Handler(Looper.getMainLooper()).post(() -> Process.killProcess(Process.myPid()));
    }

    @Override
    public void onBackPressed() {
        if (web != null && web.canGoBack()) web.goBack(); else super.onBackPressed();
    }
}
