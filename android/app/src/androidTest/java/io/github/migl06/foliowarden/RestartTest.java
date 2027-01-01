package io.github.migl06.foliowarden;

import static org.junit.Assert.assertArrayEquals;
import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotEquals;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

import android.content.Context;
import android.content.SharedPreferences;
import android.os.Process;
import android.webkit.CookieManager;
import android.webkit.WebView;

import androidx.test.core.app.ActivityScenario;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.webkit.ProfileStore;
import androidx.webkit.WebViewFeature;

import org.junit.Before;
import org.junit.FixMethodOrder;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.junit.runners.MethodSorters;

import java.io.File;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;
import java.util.Collections;
import java.util.List;

/** Written in one process, read in the next: the orchestrator starts a new one for every test. The order of the names counts. */
@RunWith(AndroidJUnit4.class)
@FixMethodOrder(MethodSorters.NAME_ASCENDING)
public class RestartTest {
    private static final String LIST = "Invented list", WIDGET = "{\"holdings\":[{\"name\":\"Invented Corp\"}]}";
    /** The names in the encrypted list, or how the values lie in the database. */
    private static final String READ = "return JSON.stringify((await (await fetch('/api/watchlists')).json()));";
    private static final String STORED = "const db = await new Promise((ok, no) => { const r = indexedDB.open('depotlive', 1); r.onsuccess = () => ok(r.result); r.onerror = () => no(r.error); });"
            + "const v = await new Promise((ok, no) => { const r = db.transaction('kv').objectStore('kv').get('watchlists'); r.onsuccess = () => ok(r.result); r.onerror = () => no(r.error); });"
            + "db.close(); return v.fw_sealed + ' ' + (v.data instanceof ArrayBuffer) + ' ' + new TextDecoder().decode(v.data).includes('" + LIST + "');";

    private final Context ctx = Phone.ctx();

    @Before public void fresh() throws Exception { Phone.fresh(); }

    private SharedPreferences notes() { return ctx.getSharedPreferences("restart_test", Context.MODE_PRIVATE); }

    @Test
    public void a_isWrittenEncrypted() throws Exception {
        byte[] key = DataKey.of(ctx).getNow();
        KeyStore ks = KeyStore.getInstance("AndroidKeyStore");
        ks.load(null);
        assertEquals("a real key gives nothing away", null, ks.getKey("foliowarden-data", null).getEncoded());
        String file = new String(DataKey.read(new File(ctx.getNoBackupFilesDir(), "data.key")), StandardCharsets.ISO_8859_1);
        assertFalse(file.contains(new String(key, StandardCharsets.ISO_8859_1)));

        try (ActivityScenario<MainActivity> app = ActivityScenario.launch(MainActivity.class)) {
            WebView web = Phone.page(app);
            Phone.untilJs(web, Phone.OPEN);
            assertEquals("200", Phone.async(web, "return (await fetch('/api/watchlists', { method: 'POST', body: JSON.stringify({ name: '" + LIST + "' }) })).status;"));
            assertEquals("1 true false", Phone.async(web, STORED));
        }
        // after the app: while it is open it writes the data of its own widget here
        WidgetData.write(ctx, WIDGET);
        SharedPreferences widget = ctx.getSharedPreferences(DepotWidget.PREFS, Context.MODE_PRIVATE);
        assertTrue(widget.contains("sealed"));
        assertFalse(widget.getAll().toString().contains("Invented"));
        assertTrue(widget.edit().commit());      // write() saves in the background, and this process ends soon
        assertTrue(notes().edit().putLong("started", Process.getStartElapsedRealtime()).putString("key", DataKey.id(key)).commit());
    }

    @Test
    public void b_isReadAfterARestart() throws Exception {
        assertNotEquals("run a_ first", 0, notes().getLong("started", 0));
        assertNotEquals("the same process: the orchestrator is missing", notes().getLong("started", 0), Process.getStartElapsedRealtime());
        assertEquals(notes().getString("key", ""), DataKey.id(DataKey.of(ctx).getNow()));
        assertEquals(WIDGET, WidgetData.read(ctx));
        try (ActivityScenario<MainActivity> app = ActivityScenario.launch(MainActivity.class)) {
            WebView web = Phone.page(app);
            Phone.untilJs(web, Phone.OPEN);
            String lists = Phone.async(web, READ);
            assertTrue(lists, lists.contains(LIST));
        }
    }

    @Test
    public void c_aDamagedKeyIsReportedAndNotReplaced() throws Exception {
        File file = new File(ctx.getNoBackupFilesDir(), "data.key");
        DataKey.of(ctx).getNow();
        byte[] good = DataKey.read(file), bad = good.clone();
        bad[bad.length - 1] ^= 1;
        java.lang.reflect.Field one = DataKey.class.getDeclaredField("instance");
        one.setAccessible(true);
        try {
            DataKey.replace(file, bad);
            one.set(null, null);      // forgets the opened key
            assertEquals("lost", DepotNativePlugin.keyAnswer(ctx).getString("problem"));
            assertArrayEquals(bad, DataKey.read(file));
        } finally {
            DataKey.replace(file, good);
            one.set(null, null);
        }
        assertEquals(DataKey.id(DataKey.of(ctx).getNow()), DepotNativePlugin.keyAnswer(ctx).getString("id"));
    }

    /** What the broker's window of earlier versions left: a profile of its own, or (old WebView) data among that of the app. */
    @Test
    public void d_leavesDataAsEarlierVersionsDid() throws Exception {
        assertTrue(ctx.getSharedPreferences("broker_data", 0).edit().putBoolean("pending", true).putStringSet("hosts", Collections.singleton("old.example")).commit());
        assertTrue(new File(ctx.getDataDir(), "app_webview_broker/Default").mkdirs());
        assertEquals("\"old\"", old("localStorage.setItem('login', 'old'); document.cookie = 'login=old; max-age=9999'; localStorage.getItem('login')"));
        Phone.onMain(() -> {
            CookieManager.getInstance().setCookie(OLD, "login=old; max-age=9999");
            CookieManager.getInstance().flush();
            if (WebViewFeature.isFeatureSupported(WebViewFeature.MULTI_PROFILE)) ProfileStore.getInstance().getOrCreateProfile("broker-old").getCookieManager().setCookie(OLD, "login=old");
            return null;
        });
        Phone.until("WebView has written the storage of the page", () -> written(new File(ctx.getDataDir(), "app_webview")), files -> files > 0);
    }

    /** In how many files WebView has the old broker's localStorage; it writes them some time after the page. */
    private static int written(File folder) {
        int found = 0;
        File[] in = folder.listFiles();
        if (in != null) for (File f : in) {
            if (f.isDirectory()) { found += written(f); continue; }
            if (!f.getPath().contains("/Local Storage/")) continue;
            try {
                if (new String(DataKey.read(f), StandardCharsets.ISO_8859_1).contains("https://old.example")) found++;
            } catch (java.io.IOException e) { /* WebView has just replaced it */ }
        }
        return found;
    }

    @Test
    public void e_removesItAndKeepsTheDataOfTheApp() throws Exception {
        assertEquals("\"old\"", old("localStorage.getItem('login')"));
        try (ActivityScenario<MainActivity> app = ActivityScenario.launch(MainActivity.class)) {
            WebView web = Phone.page(app);
            Phone.untilJs(web, Phone.OPEN);
            Phone.until("the shared storage is cleaned", () -> ctx.getSharedPreferences("broker_data", 0).getAll(), left -> Boolean.FALSE.equals(left.get("pending")));
            Phone.until("the folder is gone", () -> BrokerData.folders(ctx.getDataDir(), ctx.getCacheDir()), List::isEmpty);
            assertEquals("null", old("localStorage.getItem('login')"));
            Phone.onMain(() -> {
                assertNull(CookieManager.getInstance().getCookie(OLD));
                if (WebViewFeature.isFeatureSupported(WebViewFeature.MULTI_PROFILE)) assertFalse(ProfileStore.getInstance().getAllProfileNames().contains("broker-old"));
                return null;
            });
            String lists = Phone.async(web, READ);
            assertTrue(lists, lists.contains(LIST));
        }
    }

    private static final String OLD = "https://old.example/";

    /** Runs a script on an empty page of the old broker, in the storage of the app. */
    private String old(String script) throws Exception {
        WebView web = Phone.onMain(() -> {
            WebView w = new WebView(ctx);
            w.getSettings().setJavaScriptEnabled(true);
            w.getSettings().setDomStorageEnabled(true);
            w.loadDataWithBaseURL(OLD, "<p></p>", "text/html", "utf-8", null);
            return w;
        });
        Phone.untilJs(web, "self.origin + '/' === '" + OLD + "' && document.readyState === 'complete'");
        String got = Phone.js(web, script);
        Phone.onMain(() -> { web.destroy(); return null; });
        return got;
    }
}
