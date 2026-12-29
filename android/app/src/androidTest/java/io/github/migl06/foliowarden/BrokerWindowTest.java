package io.github.migl06.foliowarden;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotEquals;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

import android.accessibilityservice.AccessibilityService;
import android.app.ActivityManager;
import android.app.UiAutomation;
import android.content.Context;
import android.content.Intent;
import android.graphics.Rect;
import android.net.Uri;
import android.os.Bundle;
import android.os.ParcelFileDescriptor;
import android.os.Process;
import android.view.accessibility.AccessibilityNodeInfo;
import android.webkit.WebView;

import androidx.core.view.ViewCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.test.core.app.ActivityScenario;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;

import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.BlockingQueue;
import java.util.concurrent.TimeUnit;

/**
 * The window in its own process, against https servers on the phone. What the proxy lets through is led to them, whatever its name
 * (BrokerTestNet in src/debug); what goes past the proxy reaches them under the address of the phone.
 */
@RunWith(AndroidJUnit4.class)
public class BrokerWindowTest {
    private static final String HOME = "https://broker.example/", CANCEL = "Invented cancel", READ = "Invented read";

    private final Context ctx = Phone.ctx();
    private final File net = new File(ctx.getNoBackupFilesDir(), BrokerTestNet.FILE);
    private BrokerServers servers;

    @Before
    public void serve() throws Exception {
        Phone.fresh();
        servers = new BrokerServers(InstrumentationRegistry.getInstrumentation().getContext());
        DataKey.replace(net, String.valueOf(servers.port()).getBytes(StandardCharsets.UTF_8));
    }

    @After
    public void stop() throws Exception {
        BrokerLink.close();
        servers.close();
        assertTrue(net.delete());
    }

    /* ---------------------------------------------------------------- the window through its connection */

    private interface Ask { void with(BrokerLink.Done done); }

    /** {value, error} */
    private static String[] ask(Ask what) throws Exception {
        BlockingQueue<String[]> got = new ArrayBlockingQueue<>(1);
        what.with((v, error) -> got.offer(new String[]{v, error}));
        String[] a = got.poll(Phone.WAIT_MS, TimeUnit.MILLISECONDS);
        assertTrue("no answer from the window", a != null);
        return a;
    }

    /** The error, null: it is open. */
    private static String open(ActivityScenario<MainActivity> app, String url) throws Exception {
        MainActivity[] a = {null};
        app.onActivity(x -> a[0] = x);
        return ask(done -> BrokerLink.open(a[0], new Intent(a[0], BrokerActivity.class).putExtra("url", url).putExtra("title", "Invented broker")
                .putExtra("capture", true).putExtra("read", READ).putExtra("cancel", CANCEL)
                .putStringArrayListExtra("hosts", new ArrayList<>(Collections.singletonList("broker.example")))
                .putStringArrayListExtra("resources", new ArrayList<>(Collections.singletonList("static.example"))), done))[1];
    }

    private static String js(String expression) throws Exception {
        String[] a = ask(done -> BrokerLink.eval(expression, done));
        assertNull(expression, a[1]);
        return a[0];
    }

    private static void untilJs(String expression) throws Exception { Phone.until(expression, () -> js(expression).equals("true")); }

    private static void openHome(ActivityScenario<MainActivity> app) throws Exception {
        assertNull(open(app, HOME));
        untilJs("document.readyState === 'complete' && location.href === '" + HOME + "'");
    }

    private static boolean isOpen() throws Exception {
        BlockingQueue<Boolean> got = new ArrayBlockingQueue<>(1);
        BrokerLink.state((open, url, loading) -> got.offer(open));
        return Boolean.TRUE.equals(got.poll(Phone.WAIT_MS, TimeUnit.MILLISECONDS));
    }

    private List<File> folders() { return BrokerData.folders(ctx.getDataDir(), ctx.getCacheDir()); }

    private void untilGone() throws Exception {
        Phone.until("the window is closed", () -> !isOpen());
        Phone.until("its process has ended", () -> BrokerData.process(ctx) == 0);
        Phone.until("what it stored is deleted", () -> folders().isEmpty());
    }

    private String price() throws Exception {
        return ask(done -> HiddenWeb.get(ctx, "https://localhost:" + servers.port() + "/quote?of=Invented", 20_000, (status, body, error) -> done.done(status + body, error)))[0];
    }

    /* ---------------------------------------------------------------- the tests */

    @Test
    public void keepsToItsHostsAndForgetsThePageButNotTheApp() throws Exception {
        try (ActivityScenario<MainActivity> app = ActivityScenario.launch(MainActivity.class)) {
            WebView own = Phone.page(app);
            Phone.untilJs(own, Phone.OPEN);
            assertEquals("200", Phone.async(own, "localStorage.setItem('test.kept', 'yes'); return (await fetch('/api/watchlists', { method: 'POST', body: '{\"name\":\"Invented and kept\"}' })).status;"));

            openHome(app);
            assertEquals("\"Invented broker\"", js("document.title"));
            assertEquals("the part of a named server", "true", js("window.part === true"));
            untilJs("window.blocked === true");
            assertEquals("\"|null\"", js("window.before"));
            assertEquals("\"login=1\"", js("document.cookie"));
            assertFalse("the window has a folder of its own", folders().isEmpty());

            js("location.href = 'https://foreign.example/link'");
            js("document.body.insertAdjacentHTML('beforeend', '<form method=post action=\"https://foreign.example/form\"></form>'); document.forms[0].submit()");
            assertEquals("host", ask(done -> BrokerLink.load("https://foreign.example/load", done))[1]);
            Thread.sleep(2000);
            assertEquals("\"" + HOME + "\"", js("location.href"));

            BrokerLink.close();
            untilGone();
            openHome(app);
            assertEquals("a new window starts logged out", "\"|null\"", js("window.before"));
            assertNull("a second one takes its place", open(app, HOME));
            untilJs("window.before !== undefined");
            assertEquals("\"|null\"", js("window.before"));
            BrokerLink.close();
            untilGone();
            assertEquals(Collections.emptyList(), servers.foreign());

            String kept = Phone.async(own, "return localStorage.getItem('test.kept') + JSON.stringify(await (await fetch('/api/watchlists')).json());");
            assertTrue(kept, kept.startsWith("yes") && kept.contains("Invented and kept"));
        }
    }

    /** Where page_guard.js does not reach: a worker of the server's own, an SVG document, hints to connect. Only the proxy is in the way. */
    @Test
    public void nothingReachesAServerThatIsNotNamed() throws Exception {
        try (ActivityScenario<MainActivity> app = ActivityScenario.launch(MainActivity.class)) {
            openHome(app);
            js("new Worker('/worker.js'); 0");
            untilSeen("static.example /redirected-worker", "broker.example /socket-worker", "broker.example /opened-worker");
            servers.seen.clear();
            assertNull(ask(done -> BrokerLink.load(HOME + "doc.svg", done))[1]);
            untilSeen("static.example /redirected-svg", "broker.example /opened-svg", "static.example /redirected-worker", "broker.example /opened-worker");
            assertNull(ask(done -> BrokerLink.load(HOME + "hints", done))[1]);
            untilSeen("tls hint.broker.example");
            Thread.sleep(3000);
            assertEquals(Collections.emptyList(), servers.foreign());
        }
    }

    private void untilSeen(String... all) throws Exception {
        for (String one : all) Phone.until(one + " in " + servers.seen, () -> servers.seen.contains(one));
    }

    @Test
    public void pricesGoOnWithTheWindowOpenClosedAndKilled() throws Exception {
        String price = "200{\"price\":12.5}";
        try (ActivityScenario<MainActivity> app = ActivityScenario.launch(MainActivity.class)) {
            WebView own = Phone.page(app);
            Phone.untilJs(own, Phone.OPEN);
            Phone.js(own, "localStorage.setItem('test.kept', 'yes')");
            openHome(app);
            assertEquals(price, price());
            BrokerLink.close();
            untilGone();
            assertEquals(price, price());

            openHome(app);
            int pid = BrokerData.process(ctx);
            assertNotEquals(0, pid);
            assertNotEquals(Process.myPid(), pid);
            BlockingQueue<String> waiting = new ArrayBlockingQueue<>(1);
            BrokerLink.eval("for (const end = Date.now() + 5000; Date.now() < end; ); 1", (v, error) -> waiting.offer(v + " " + error));
            Process.killProcess(pid);
            assertEquals("who waits for the window gets an answer", "null closed", waiting.poll(Phone.WAIT_MS, TimeUnit.MILLISECONDS));
            untilGone();
            assertEquals(price, price());
            assertEquals("\"yes\"", Phone.js(own, "localStorage.getItem('test.kept')"));
            openHome(app);
            assertEquals("\"|null\"", js("window.before"));

            // a window that hangs is closed as well, when the app is locked for example
            ctx.getContentResolver().call(Uri.parse("content://" + ctx.getPackageName() + ".brokertest"), "hang", null, null);
            BrokerLink.close();
            untilGone();
        }
    }

    /** A Binder message ends at about 1 MB. */
    @Test
    public void carriesLongScriptsAndAnswers() throws Exception {
        try (ActivityScenario<MainActivity> app = ActivityScenario.launch(MainActivity.class)) {
            openHome(app);
            String x = String.join("", Collections.nCopies(3_000_000, "x"));
            assertEquals("3000000", js("'" + x + "'.length"));
            assertEquals("\"" + x + "\"", js("'x'.repeat(3000000)"));
            assertEquals("\"ä€😀\"", js("'ä€😀'"));
            assertEquals("null", js("undefined"));
            assertEquals("null", js("throw new Error('x')"));
            assertEquals("failed", ask(done -> BrokerLink.eval("'x'.repeat(" + (PipeText.MOST + 1) + ")", done))[1]);
            assertEquals("the window goes on", "2", js("1 + 1"));
            Bundle b = ctx.getContentResolver().call(Uri.parse("content://" + ctx.getPackageName() + ".brokertest"), "state", null, null);
            assertEquals(BrokerData.process(ctx), b.getInt("pid"));
            assertFalse("the window never opens the key of the data", b.getBoolean("key"));
        }
    }

    @Test
    public void doesNotOpenAForeignFirstPageOrWithoutItsGuard() throws Exception {
        try (ActivityScenario<MainActivity> app = ActivityScenario.launch(MainActivity.class)) {
            for (String url : new String[]{"https://foreign.example/", "http://broker.example/", "file:///data/local/tmp/x", ""}) {
                assertEquals(url, "host", open(app, url));
                assertFalse(isOpen());
            }
            untilGone();
            DataKey.replace(net, BrokerTestNet.NO_FOLDER.getBytes(StandardCharsets.UTF_8));
            assertEquals("no_guard", open(app, HOME));
            untilGone();
            assertEquals("closed", ask(done -> BrokerLink.eval("1", done))[1]);
            assertEquals(Collections.emptySet(), servers.seen);
        }
    }

    @Test
    public void staysOpenInTheBackgroundButNotWhenTheAppWasLocked() throws Exception {
        try (ActivityScenario<MainActivity> app = ActivityScenario.launch(MainActivity.class)) {
            AppLock lock = AppLock.of(ctx);
            lock.turnOn("invented password");
            openHome(app);
            Phone.until("no pictures of the window", () -> secret());
            leaveAndReturn(() -> { });
            assertEquals("\"" + HOME + "\"", js("location.href"));
            Phone.until("the window is shown again", () -> button(CANCEL) != null);
            leaveAndReturn(lock::lock);
            untilGone();
            lock.turnOff("invented password");
        }
    }

    private void leaveAndReturn(Runnable meanwhile) throws Exception {
        ui().performGlobalAction(AccessibilityService.GLOBAL_ACTION_HOME);
        Phone.until("the window is in the background", () -> button(CANCEL) == null);
        Thread.sleep(1500);
        meanwhile.run();
        ctx.getSystemService(ActivityManager.class).getAppTasks().get(0).moveToFront();
    }

    private static UiAutomation ui() { return InstrumentationRegistry.getInstrumentation().getUiAutomation(); }

    private static boolean secret() throws Exception {
        ByteArrayOutputStream all = new ByteArrayOutputStream();
        try (InputStream in = new ParcelFileDescriptor.AutoCloseInputStream(ui().executeShellCommand("dumpsys window windows"))) {
            byte[] part = new byte[65536];
            for (int n; (n = in.read(part)) > 0; ) all.write(part, 0, n);
        }
        for (String window : all.toString("UTF-8").split("Window #")) if (window.split("\n")[0].contains("BrokerActivity")) return window.matches("(?s).*\\bfl=[^\n]*\\bSECURE\\b.*");
        return false;
    }

    private static AccessibilityNodeInfo button(String text) {
        AccessibilityNodeInfo root = ui().getRootInActiveWindow();
        if (root == null) return null;
        for (AccessibilityNodeInfo n : root.findAccessibilityNodeInfosByText(text)) if (n.isClickable() && n.isVisibleToUser()) return n;
        return null;
    }

    /** From Android 15 on the window reaches below the bars. */
    @Test
    public void itsButtonsAreNotBelowTheStatusBarAndWork() throws Exception {
        try (ActivityScenario<MainActivity> app = ActivityScenario.launch(MainActivity.class)) {
            WebView own = Phone.page(app);
            Phone.untilJs(own, Phone.OPEN);
            Phone.js(own, "window.events = []; for (const e of ['brokerCapture', 'brokerClosed']) Capacitor.Plugins.DepotNative.addListener(e, () => events.push(e)); 0");
            int bar = Phone.onMain(() -> ViewCompat.getRootWindowInsets(own).getInsets(WindowInsetsCompat.Type.statusBars() | WindowInsetsCompat.Type.displayCutout()).top);
            assertTrue(bar > 0);
            openHome(app);
            Phone.until("the button is laid out", () -> button(CANCEL) != null);
            Rect at = new Rect();
            button(CANCEL).getBoundsInScreen(at);
            assertTrue(at + " is above " + bar, at.top >= bar && at.height() > 0);
            assertTrue(button(READ).performAction(AccessibilityNodeInfo.ACTION_CLICK));
            Phone.untilJs(own, "events.join() === 'brokerCapture'");
            assertTrue(button(CANCEL).performAction(AccessibilityNodeInfo.ACTION_CLICK));
            Phone.untilJs(own, "events.join() === 'brokerCapture,brokerClosed'");
            untilGone();
        }
    }
}
