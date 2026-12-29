package io.github.migl06.foliowarden;

import static org.junit.Assert.assertArrayEquals;
import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotEquals;
import static org.junit.Assert.assertTrue;

import android.content.Context;
import android.content.SharedPreferences;
import android.os.Process;
import android.webkit.WebView;

import androidx.test.core.app.ActivityScenario;
import androidx.test.ext.junit.runners.AndroidJUnit4;

import org.junit.Before;
import org.junit.FixMethodOrder;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.junit.runners.MethodSorters;

import java.io.File;
import java.nio.charset.StandardCharsets;
import java.security.KeyStore;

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

    @Before public void fresh() { Phone.fresh(); }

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
        // only now: an open app replaces the widget's data with its own, here an empty depot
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
}
