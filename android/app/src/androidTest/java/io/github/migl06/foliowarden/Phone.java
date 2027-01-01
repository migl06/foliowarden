package io.github.migl06.foliowarden;

import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;
import static org.junit.Assert.fail;

import android.app.ActivityManager;
import android.app.ApplicationExitInfo;
import android.content.Context;
import android.net.ConnectivityManager;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.os.ParcelFileDescriptor;
import android.os.SystemClock;
import android.provider.Settings;
import android.util.Log;
import android.webkit.WebView;

import androidx.test.core.app.ActivityScenario;
import androidx.test.platform.app.InstrumentationRegistry;
import androidx.test.runner.lifecycle.ActivityLifecycleMonitorRegistry;
import androidx.test.runner.lifecycle.Stage;

import org.json.JSONArray;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.util.Arrays;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.BlockingQueue;
import java.util.concurrent.Callable;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;
import java.util.function.Predicate;

/** What the tests on the emulator share. They change the data of the app and use invented data only. */
final class Phone {
    private Phone() {}

    private static final String TAG = "TestPhone";
    static final long WAIT_MS = 90_000;      // emulators on a build server are slow
    static final String OPEN = "document.querySelector('[data-settings]') !== null", LOCKED = "document.querySelector('[data-locked]') !== null";

    static Context ctx() { return InstrumentationRegistry.getInstrumentation().getTargetContext(); }

    /** First call of every test: never on somebody's real phone, and without the password of an earlier test. */
    static void fresh() throws Exception {
        prepare();
        for (String name : new String[]{"app.lock", "app.lock.tries"}) {
            File f = new File(ctx().getNoBackupFilesDir(), name);
            assertTrue(name, !f.exists() || f.delete());
        }
        assertFalse(AppLock.of(ctx()).on());
    }

    /** The same for a test that goes on with the password of an earlier one. */
    static void prepare() throws Exception {
        assertTrue("These tests change the data of the app: emulator only", Build.HARDWARE.equals("ranchu") || Build.HARDWARE.equals("goldfish"));
        logEarlierEnds();
        watchMainThread();
        playServicesOff();
        networkOff();
    }

    /**
     * The pages wait for prices, of the invented depot too. Without a network that fails at once, otherwise it takes as long as foreign
     * servers do. The servers of the tests run on the phone itself.
     */
    private static void networkOff() throws Exception {
        ConnectivityManager net = ctx().getSystemService(ConnectivityManager.class);
        if (Settings.Global.getInt(ctx().getContentResolver(), Settings.Global.AIRPLANE_MODE_ON, 0) == 0) shell("cmd connectivity airplane-mode enable");
        until("the network is off", () -> String.valueOf(net.getActiveNetwork()), "null"::equals);
    }

    /**
     * On a new emulator the Play services restart themselves while they set themselves up. Every WebView, also one with an empty page,
     * is connected to their provider of fonts for some seconds, and Android ends a process together with a provider it is connected to
     * ("depends on provider ... in dying proc"). The app itself does not use them.
     */
    private static void playServicesOff() throws Exception {
        String name = "com.google.android.gms";
        if (!Arrays.asList(shell("pm list packages -e " + name).split("\\s+")).contains("package:" + name)) return;
        String answer = shell("pm disable-user --user 0 " + name);
        assertTrue("The Play services stay on: " + answer, answer.contains("disabled-user"));
        until("the Play services have ended", () -> shell("pidof " + name + " " + name + ".persistent").trim(), String::isEmpty);
    }

    /** "Test instrumentation process crashed" does not say why. The log of the next test does. */
    private static void logEarlierEnds() {
        if (Build.VERSION.SDK_INT < 30) return;
        for (ApplicationExitInfo e : ctx().getSystemService(ActivityManager.class).getHistoricalProcessExitReasons(null, 0, 10)) {
            if (e.getProcessName().startsWith(ctx().getPackageName())) Log.i(TAG, "ended earlier: " + e);
        }
    }

    /** Android ends a test whose main thread does not answer for 5 seconds, also without a reason: what it was doing is then in the log. */
    private static void watchMainThread() {
        Thread main = Looper.getMainLooper().getThread();
        Thread watch = new Thread(() -> {
            try {
                while (true) {
                    CountDownLatch answered = new CountDownLatch(1);
                    new Handler(Looper.getMainLooper()).post(answered::countDown);
                    for (int s = 2; !answered.await(2, TimeUnit.SECONDS); s += 2) {
                        StringBuilder at = new StringBuilder("main thread busy for " + s + " s");
                        for (StackTraceElement e : main.getStackTrace()) at.append("\n  at ").append(e);
                        Log.w(TAG, at.toString());
                    }
                    Thread.sleep(250);
                }
            } catch (InterruptedException e) { /* the test is over */ }
        });
        watch.setDaemon(true);
        watch.start();
    }

    /** What a command prints, once it has ended. */
    static String shell(String command) throws IOException {
        ByteArrayOutputStream all = new ByteArrayOutputStream();
        try (InputStream in = new ParcelFileDescriptor.AutoCloseInputStream(InstrumentationRegistry.getInstrumentation().getUiAutomation().executeShellCommand(command))) {
            byte[] part = new byte[65536];
            for (int n; (n = in.read(part)) > 0; ) all.write(part, 0, n);
        }
        return all.toString("UTF-8");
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

    /** Looks until it sees what it waits for. The error names both: that, and what it saw last. */
    static <T> void until(String what, Callable<T> look, Predicate<T> there) throws Exception { until(what, look, there, () -> ""); }

    private static <T> void until(String what, Callable<T> look, Predicate<T> there, Callable<String> more) throws Exception {
        long end = SystemClock.elapsedRealtime() + WAIT_MS;
        for (T seen; !there.test(seen = look.call()); Thread.sleep(200)) {
            if (SystemClock.elapsedRealtime() >= end) fail("Waited " + WAIT_MS / 1000 + " s until " + what + ". Last seen: " + seen + more.call());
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

    /** Where the page is, what still turns, and its text. */
    private static final String PAGE = "[location.href, document.readyState, document.querySelectorAll('.animate-spin').length + ' turning', document.body ? document.body.innerText.slice(0, 600) : 'no body'].join(' | ')";

    static void untilJs(WebView web, String expression) throws Exception {
        until("the page says true to " + expression, () -> js(web, expression), "true"::equals, () -> " on " + js(web, PAGE));
    }

    /** Text an async function of the page returns. An error comes back as "failed: ...". */
    static String async(WebView web, String body) throws Exception {
        js(web, "window.testAnswer = null; (async () => {" + body + "})().then((v) => { window.testAnswer = String(v); }, (e) => { window.testAnswer = 'failed: ' + e; }); 0");
        untilJs(web, "typeof window.testAnswer === 'string'");
        return new JSONArray("[" + js(web, "window.testAnswer") + "]").getString(0);
    }

    /** Waits until the page has drawn what it contains now. */
    static void drawn(WebView web) throws Exception {
        async(web, "await document.fonts.ready; await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));");
    }

    /** The activities of the app that are in front. */
    static String onScreen() throws Exception {
        return onMain(() -> String.valueOf(ActivityLifecycleMonitorRegistry.getInstance().getActivitiesInStage(Stage.RESUMED)));
    }

    static WebView page(ActivityScenario<MainActivity> app) {
        AtomicReference<WebView> web = new AtomicReference<>();
        app.onActivity(a -> web.set(a.getBridge().getWebView()));
        return web.get();
    }
}
