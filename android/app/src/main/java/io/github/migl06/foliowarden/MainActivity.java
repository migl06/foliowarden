package io.github.migl06.foliowarden;

import android.app.Activity;
import android.graphics.Color;
import android.os.Bundle;
import android.view.View;
import android.view.ViewGroup;
import android.view.WindowManager;
import android.webkit.WebView;

import androidx.activity.EdgeToEdge;
import androidx.activity.SystemBarStyle;

import com.getcapacitor.BridgeActivity;
import com.getcapacitor.WebViewListener;

public class MainActivity extends BridgeActivity {
    private static final long PAGE_MS = 3000;
    private static final String BACKGROUND = "#020617";
    private View cover;

    @Override
    public void onCreate(Bundle savedInstanceState) {
        registerPlugin(DepotNativePlugin.class);
        AppLock.of(this).lock();      // opening the app asks, also when its process was still there
        AppLock.of(this).pageShows(false);
        keepSecret(this);
        bridgeBuilder.addWebViewListener(new WebViewListener() {
            @Override public void onPageStarted(WebView web) { AppLock.of(MainActivity.this).pageShows(false); }
            @Override public void onPageLoaded(WebView web) { uncover(); }
        });
        super.onCreate(savedInstanceState);
        // Capacitor's SystemBars needs the window edge to edge on every version. The app is always dark, also behind the bars.
        EdgeToEdge.enable(this, SystemBarStyle.dark(Color.TRANSPARENT), SystemBarStyle.dark(Color.TRANSPARENT));
        getWindow().getDecorView().setBackgroundColor(Color.parseColor(BACKGROUND));
        BrokerData.start(this);
    }

    /** While a password is set: nothing of the app in the list of recent apps, no pictures of the screen. */
    static void keepSecret(Activity a) {
        if (AppLock.of(a).on()) a.getWindow().addFlags(WindowManager.LayoutParams.FLAG_SECURE);
        else a.getWindow().clearFlags(WindowManager.LayoutParams.FLAG_SECURE);
    }

    @Override
    public void onUserInteraction() {
        super.onUserInteraction();
        AppLock.of(this).used();
    }

    /** The time ran out in the background: the page notices a moment later, until then nobody sees it. */
    @Override
    public void onStart() {
        super.onStart();
        if (cover != null || bridge == null || !AppLock.of(this).mustCover()) return;
        cover = new View(this);
        cover.setBackgroundColor(Color.parseColor(BACKGROUND));
        cover.setClickable(true);
        addContentView(cover, new ViewGroup.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        View mine = cover;
        cover.postDelayed(() -> { if (cover == mine) bridge.getWebView().reload(); }, PAGE_MS);      // normally the page reloads itself (frontend/src/lock.js)
    }

    /** Once a page without data has taken the place of the old one. */
    void uncover() {
        if (cover == null || AppLock.of(this).mustCover()) return;
        ((ViewGroup) cover.getParent()).removeView(cover);
        cover = null;
    }
}
