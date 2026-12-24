package com.depotlive.app;

import android.annotation.SuppressLint;
import android.app.Activity;
import android.graphics.Color;
import android.os.Bundle;
import android.view.Gravity;
import android.view.ViewGroup;
import android.webkit.WebChromeClient;
import android.webkit.WebSettings;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;
import android.widget.LinearLayout;
import android.widget.TextView;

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

    @SuppressLint("SetJavaScriptEnabled")
    @Override
    protected void onCreate(Bundle b) {
        super.onCreate(b);
        current = this;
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
        WebSettings s = web.getSettings();
        s.setJavaScriptEnabled(true);
        s.setDomStorageEnabled(true);
        s.setSupportMultipleWindows(false);
        web.setWebChromeClient(new WebChromeClient());
        web.setWebViewClient(new WebViewClient() {
            @Override public void onPageStarted(WebView v, String url, android.graphics.Bitmap f) { pageLoading = true; lastUrl = url; }
            @Override public void onPageFinished(WebView v, String url) { pageLoading = false; lastUrl = url; }
        });
        root.addView(web, new LinearLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, 0, 1));
        setContentView(root);
        web.loadUrl(getIntent().getStringExtra("url"));
    }

    void setStatus(String text) { runOnUiThread(() -> status.setText(text)); }

    @Override
    protected void onDestroy() {
        if (current == this) current = null;
        DepotNativePlugin.onBrokerClosed();
        if (web != null) web.destroy();
        super.onDestroy();
    }

    @Override
    public void onBackPressed() {
        if (web != null && web.canGoBack()) web.goBack(); else super.onBackPressed();
    }
}
