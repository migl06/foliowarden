package io.github.migl06.foliowarden;

import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import android.content.Context;
import android.os.Build;
import android.os.SystemClock;
import android.webkit.WebView;

import androidx.test.core.app.ActivityScenario;
import androidx.test.platform.app.InstrumentationRegistry;

import org.json.JSONArray;

import java.io.File;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.BlockingQueue;
import java.util.concurrent.Callable;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;

/** What the tests on the emulator share. They change the data of the app and use invented data only. */
final class Phone {
    private Phone() {}

    static final long WAIT_MS = 90_000;      // emulators on a build server are slow
    static final String OPEN = "document.querySelector('[data-settings]') !== null", LOCKED = "document.querySelector('[data-locked]') !== null";

    static Context ctx() { return InstrumentationRegistry.getInstrumentation().getTargetContext(); }

    /** First call of every test: never on somebody's real phone, and without the password of an earlier test. */
    static void fresh() {
        onlyEmulator();
        for (String name : new String[]{"app.lock", "app.lock.tries"}) {
            File f = new File(ctx().getNoBackupFilesDir(), name);
            assertTrue(name, !f.exists() || f.delete());
        }
        assertFalse(AppLock.of(ctx()).on());
    }

    static void onlyEmulator() {
        assertTrue("These tests change the data of the app: emulator only", Build.HARDWARE.equals("ranchu") || Build.HARDWARE.equals("goldfish"));
    }

    static <T> T onMain(Callable<T> job) throws Exception {
        AtomicReference<T> out = new AtomicReference<>();
        AtomicReference<Exception> failed = new AtomicReference<>();
        InstrumentationRegistry.getInstrumentation().runOnMainSync(() -> {
            try { out.set(job.call()); } catch (Exception e) { failed.set(e); }
        });
        if (failed.get() != null) throw failed.get();
        return out.get();
    }

    static void until(String what, Callable<Boolean> done) throws Exception {
        long end = SystemClock.elapsedRealtime() + WAIT_MS;
        while (!done.call()) {
            assertTrue("Did not happen: " + what, SystemClock.elapsedRealtime() < end);
            Thread.sleep(200);
        }
    }

    /** The value of an expression as JSON; "null" also if it throws. */
    static String js(WebView web, String expression) throws Exception {
        BlockingQueue<String> answer = new ArrayBlockingQueue<>(1);
        onMain(() -> { web.evaluateJavascript(expression, v -> answer.offer(String.valueOf(v))); return null; });
        String v = answer.poll(WAIT_MS, TimeUnit.MILLISECONDS);
        assertTrue("The page does not answer: " + expression, v != null);
        return v;
    }

    static void untilJs(WebView web, String expression) throws Exception { until(expression, () -> js(web, expression).equals("true")); }

    /** Text an async function of the page returns. An error comes back as "failed: ...". */
    static String async(WebView web, String body) throws Exception {
        js(web, "window.testAnswer = null; (async () => {" + body + "})().then((v) => { window.testAnswer = String(v); }, (e) => { window.testAnswer = 'failed: ' + e; }); 0");
        untilJs(web, "typeof window.testAnswer === 'string'");
        return new JSONArray("[" + js(web, "window.testAnswer") + "]").getString(0);
    }

    static WebView page(ActivityScenario<MainActivity> app) {
        AtomicReference<WebView> web = new AtomicReference<>();
        app.onActivity(a -> web.set(a.getBridge().getWebView()));
        return web.get();
    }
}
