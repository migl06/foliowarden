package io.github.migl06.foliowarden;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import android.content.Intent;
import android.graphics.Bitmap;
import android.net.Uri;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.CookieManager;
import android.webkit.WebResourceRequest;
import android.webkit.WebResourceResponse;
import android.webkit.WebView;
import android.webkit.WebViewClient;
import android.widget.Button;

import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.test.core.app.ActivityScenario;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.webkit.ProfileStore;
import androidx.webkit.WebViewFeature;

import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;

import java.io.ByteArrayInputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.List;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;

/** The pages come from the test itself, behind the window's own check: nothing asks a server. */
@RunWith(AndroidJUnit4.class)
public class BrokerWindowTest {
    private static final String HOME = "https://broker.example/", PART = "https://static.example/part.js", FOREIGN = "https://foreign.example/";
    private static final String PAGE = "<!doctype html><html><head><title>Invented broker</title></head><body><script>"
            + "window.before = document.cookie + '|' + localStorage.getItem('login'); document.cookie = 'login=1; path=/; max-age=9999'; localStorage.setItem('login', '1');"
            + "</script><script src='" + PART + "'></script><script src='" + FOREIGN + "part.js' onerror='window.blocked = true'></script></body></html>";

    /** Asks the window's own client first. What that lets through is answered here and written down. */
    private static final class Local extends WebViewClient {
        final WebViewClient own;
        final Set<String> passed = ConcurrentHashMap.newKeySet(), refused = ConcurrentHashMap.newKeySet(), kept = ConcurrentHashMap.newKeySet();
        Local(WebViewClient own) { this.own = own; }

        @Override public boolean shouldOverrideUrlLoading(WebView v, WebResourceRequest r) {
            boolean stop = own.shouldOverrideUrlLoading(v, r);
            if (stop) kept.add(String.valueOf(r.getUrl().getHost()));
            return stop;
        }
        @Override public WebResourceResponse shouldInterceptRequest(WebView v, WebResourceRequest r) {
            Uri u = r.getUrl();
            WebResourceResponse no = own.shouldInterceptRequest(v, r);
            (no == null ? passed : refused).add(String.valueOf(u.getHost()));
            if (no != null) return no;
            boolean part = u.toString().equals(PART);
            String text = part ? "window.part = true" : u.toString().equals(HOME) ? PAGE : "";
            return new WebResourceResponse(part ? "text/javascript" : "text/html", "utf-8", new ByteArrayInputStream(text.getBytes(StandardCharsets.UTF_8)));
        }
        @Override public void onPageStarted(WebView v, String url, Bitmap f) { own.onPageStarted(v, url, f); }
        @Override public void onPageFinished(WebView v, String url) { own.onPageFinished(v, url); }
    }

    @Before public void fresh() { Phone.fresh(); }

    private static BrokerActivity open(ActivityScenario<MainActivity> app, String url) throws Exception {
        app.onActivity(a -> a.startActivity(new Intent(a, BrokerActivity.class).putExtra("url", url).putExtra("title", "Invented broker")
                .putStringArrayListExtra("hosts", new ArrayList<>(Collections.singletonList("broker.example")))
                .putStringArrayListExtra("resources", new ArrayList<>(Collections.singletonList("static.example")))));
        Phone.until("the window opens", () -> Phone.onMain(() -> BrokerActivity.current != null && BrokerActivity.current.web != null
                && "about:blank".equals(BrokerActivity.current.lastUrl) && !BrokerActivity.current.pageLoading));
        return BrokerActivity.current;
    }

    private static Local load(BrokerActivity a) throws Exception {
        Local pages = Phone.onMain(() -> {
            Local l = new Local(a.web.getWebViewClient());
            a.web.setWebViewClient(l);
            a.web.loadUrl(HOME);
            return l;
        });
        Phone.until("the page is loaded", () -> a.lastUrl.equals(HOME) && !a.pageLoading);
        return pages;
    }

    private static void close(BrokerActivity a) throws Exception {
        Phone.onMain(() -> { a.finish(); return null; });
        Phone.until("the window is closed", () -> Phone.onMain(() -> BrokerActivity.current == null && a.web == null));
        Phone.until("the shared storage is cleaned", () -> !Phone.ctx().getSharedPreferences("broker_data", 0).getBoolean("pending", true));
    }

    /** The cookies of the page, wherever this WebView keeps them. */
    private static String cookies() throws Exception {
        return Phone.onMain(() -> {
            List<String> all = new ArrayList<>();
            all.add(CookieManager.getInstance().getCookie(HOME));
            if (WebViewFeature.isFeatureSupported(WebViewFeature.MULTI_PROFILE)) {
                ProfileStore store = ProfileStore.getInstance();
                for (String name : store.getAllProfileNames()) if (name.startsWith("broker-")) all.add(store.getProfile(name).getCookieManager().getCookie(HOME));
            }
            all.removeAll(Arrays.asList(null, ""));
            return all.toString();
        });
    }

    @Test
    public void keepsToItsHostsAndForgetsThePageButNotTheApp() throws Exception {
        try (ActivityScenario<MainActivity> app = ActivityScenario.launch(MainActivity.class)) {
            WebView own = Phone.page(app);
            Phone.untilJs(own, Phone.OPEN);
            assertEquals("200", Phone.async(own, "localStorage.setItem('test.kept', 'yes'); return (await fetch('/api/watchlists', { method: 'POST', body: '{\"name\":\"Invented and kept\"}' })).status;"));

            BrokerActivity a = open(app, "about:blank");
            Local pages = load(a);
            assertEquals("\"Invented broker\"", Phone.js(a.web, "document.title"));
            assertEquals("the part of a named server", "true", Phone.js(a.web, "window.part === true"));
            Phone.untilJs(a.web, "window.blocked === true");
            assertEquals("\"|null\"", Phone.js(a.web, "window.before"));
            Phone.until("the page has its cookie", () -> cookies().equals("[login=1]"));

            Phone.js(a.web, "location.href = '" + FOREIGN + "'");      // a link
            Phone.until("the link is stopped", () -> pages.kept.contains("foreign.example"));
            assertEquals("\"" + HOME + "\"", Phone.js(a.web, "location.href"));
            Phone.onMain(() -> { a.web.loadUrl(FOREIGN); return null; });      // a way without the question above
            Phone.until("the page is stopped", () -> pages.refused.contains("foreign.example") && "about:blank".equals(Phone.onMain(() -> a.web.getUrl())));
            assertFalse(pages.passed.toString(), pages.passed.contains("foreign.example"));

            close(a);
            Phone.until("the cookies are gone", () -> cookies().equals("[]"));

            BrokerActivity again = open(app, "about:blank");
            load(again);
            assertEquals("a new window starts logged out", "\"|null\"", Phone.js(again.web, "window.before"));
            close(again);

            String kept = Phone.async(own, "return localStorage.getItem('test.kept') + JSON.stringify(await (await fetch('/api/watchlists')).json());");
            assertTrue(kept, kept.startsWith("yes") && kept.contains("Invented and kept"));
        }
    }

    @Test
    public void doesNotOpenAForeignFirstPage() throws Exception {
        try (ActivityScenario<MainActivity> app = ActivityScenario.launch(MainActivity.class)) {
            for (String url : new String[]{FOREIGN, "http://broker.example/", "file:///data/local/tmp/x", ""}) {
                android.app.Instrumentation.ActivityMonitor seen = new android.app.Instrumentation.ActivityMonitor(BrokerActivity.class.getName(), null, false);
                android.app.Instrumentation in = androidx.test.platform.app.InstrumentationRegistry.getInstrumentation();
                in.addMonitor(seen);
                app.onActivity(a -> a.startActivity(new Intent(a, BrokerActivity.class).putExtra("url", url)
                        .putStringArrayListExtra("hosts", new ArrayList<>(Collections.singletonList("broker.example")))));
                Phone.until("a window for " + url, () -> seen.getHits() > 0);
                in.removeMonitor(seen);
                Phone.until("no window for " + url, () -> Phone.onMain(() -> BrokerActivity.current == null));
            }
        }
    }

    /** From Android 15 on the window reaches below the bars. */
    @Test
    public void itsButtonsAreNotBelowTheStatusBar() throws Exception {
        try (ActivityScenario<MainActivity> app = ActivityScenario.launch(MainActivity.class)) {
            BrokerActivity a = open(app, "about:blank");
            int[] top = {0}, bar = {0};
            Phone.until("the button is laid out", () -> Phone.onMain(() -> {
                Button b = button(a.getWindow().getDecorView());
                WindowInsetsCompat all = ViewCompat.getRootWindowInsets(a.getWindow().getDecorView());
                if (b == null || b.getHeight() == 0 || all == null) return false;
                Insets in = all.getInsets(WindowInsetsCompat.Type.statusBars() | WindowInsetsCompat.Type.displayCutout());
                int[] at = new int[2];
                b.getLocationInWindow(at);
                top[0] = at[1];
                bar[0] = in.top;
                return in.top > 0;
            }));
            assertTrue(top[0] + " is above " + bar[0], top[0] >= bar[0]);
            close(a);
        }
    }

    private static Button button(View v) {
        if (v instanceof Button) return (Button) v;
        for (int i = 0; v instanceof ViewGroup && i < ((ViewGroup) v).getChildCount(); i++) {
            Button b = button(((ViewGroup) v).getChildAt(i));
            if (b != null) return b;
        }
        return null;
    }
}
