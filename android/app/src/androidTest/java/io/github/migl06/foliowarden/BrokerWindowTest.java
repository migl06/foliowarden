package io.github.migl06.foliowarden;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotEquals;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

import android.accessibilityservice.AccessibilityService;
import android.app.ActivityManager;
import android.app.UiAutomation;
import android.content.Context;
import android.content.Intent;
import android.graphics.Rect;
import android.net.ConnectivityManager;
import android.net.Uri;
import android.net.VpnService;
import android.os.Bundle;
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

import java.io.File;
import java.net.InetAddress;
import java.net.Socket;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.TreeSet;
import java.util.concurrent.ArrayBlockingQueue;
import java.util.concurrent.BlockingQueue;
import java.util.concurrent.TimeUnit;

/**
 * The window in its own process, against https servers on the phone. What the proxy lets through is led to them, whatever its name
 * (BrokerProxy.dialer); what goes past the proxy reaches them under the address of the phone.
 */
@RunWith(AndroidJUnit4.class)
public class BrokerWindowTest {
    private static final String HOME = "https://broker.example/", CANCEL = "Invented cancel", READ = "Invented read";

    private final Context ctx = Phone.ctx();
    private final File net = new File(ctx.getNoBackupFilesDir(), BrokerTestNet.FILE);
    private final BrokerProxy.Dialer real = BrokerProxy.dialer;
    private BrokerServers servers;

    @Before
    public void serve() throws Exception {
        Phone.fresh();
        servers = new BrokerServers(InstrumentationRegistry.getInstrumentation().getContext());
        assertTrue(!net.exists() || net.delete());
        BrokerProxy.dialer = host -> new Socket(InetAddress.getByAddress(new byte[]{127, 0, 0, 1}), servers.port());
    }

    @After
    public void stop() throws Exception {
        BrokerLink.close();
        servers.close();
        BrokerProxy.dialer = real;
        assertTrue(!net.exists() || net.delete());
    }

    /* ---------------------------------------------------------------- the window through its connection */

    private interface Ask { void with(BrokerLink.Done done); }

    /** {value, error} */
    private static String[] ask(String name, Ask what) throws Exception {
        BlockingQueue<String[]> got = new ArrayBlockingQueue<>(1);
        what.with((v, error) -> got.offer(new String[]{v, error}));
        String[] a = got.poll(Phone.WAIT_MS, TimeUnit.MILLISECONDS);
        assertNotNull("No answer in " + Phone.WAIT_MS / 1000 + " s to: " + name + ". The window: " + state() + ", its process: " + BrokerData.process(Phone.ctx()), a);
        return a;
    }

    /** The error, null: it is open. */
    private static String open(ActivityScenario<MainActivity> app, String url) throws Exception {
        MainActivity[] a = {null};
        app.onActivity(x -> a[0] = x);
        return ask("open " + url, done -> BrokerLink.open(a[0], new Intent(a[0], BrokerActivity.class).putExtra("url", url).putExtra("title", "Invented broker")
                .putExtra("capture", true).putExtra("read", READ).putExtra("cancel", CANCEL)
                .putStringArrayListExtra("hosts", new ArrayList<>(Collections.singletonList("broker.example")))
                .putStringArrayListExtra("resources", new ArrayList<>(Collections.singletonList("static.example"))), done))[1];
    }

    private static String js(String expression) throws Exception {
        String name = expression.substring(0, Math.min(expression.length(), 200));
        String[] a = ask(name, done -> BrokerLink.eval(expression, done));
        assertNull(name, a[1]);
        return a[0];
    }

    private static void untilJs(String expression) throws Exception {
        Phone.until("the window says true to " + expression, () -> js(expression).equals("true") ? "true" : js("document.readyState + ' ' + location.href"), "true"::equals);
    }

    private static void openHome(ActivityScenario<MainActivity> app) throws Exception {
        assertNull(open(app, HOME));
        untilJs("document.readyState === 'complete' && location.href === '" + HOME + "'");
    }

    private static final String CLOSED = "closed";

    private static String state() throws Exception {
        BlockingQueue<String> got = new ArrayBlockingQueue<>(1);
        BrokerLink.state((open, url, loading) -> got.offer(open ? "open at " + url + (loading ? ", loading" : "") : CLOSED));
        String now = got.poll(Phone.WAIT_MS, TimeUnit.MILLISECONDS);
        return now == null ? "the main thread of the app does not answer" : now;
    }

    private List<File> folders() { return BrokerData.folders(ctx.getDataDir(), ctx.getCacheDir()); }

    private void untilGone() throws Exception {
        Phone.until("the window is closed", BrokerWindowTest::state, CLOSED::equals);
        Phone.until("the process of the window has ended", () -> BrokerData.process(ctx), pid -> pid == 0);
        Phone.until("what the window stored is deleted", this::folders, List::isEmpty);
    }

    private String price() throws Exception {
        return ask("a price", done -> HiddenWeb.get(ctx, "https://localhost:" + servers.port() + "/quote?of=Invented", 20_000, (status, body, error) -> done.done(status + body, error)))[0];
    }

    /**
     * With its page on the screen: only from there a user opens the window. On a slow emulator the main thread waits for seconds until the
     * first picture of the page is drawn; if a window opens over it meanwhile, Android takes the app for one that hangs, and ends it.
     */
    private static ActivityScenario<MainActivity> launch() throws Exception {
        ActivityScenario<MainActivity> app = ActivityScenario.launch(MainActivity.class);
        try {
            Phone.untilJs(Phone.page(app), Phone.OPEN);
            Phone.drawn(Phone.page(app));
        } catch (Exception | AssertionError e) { app.close(); throw e; }
        return app;
    }

    /* ---------------------------------------------------------------- the tests */

    @Test
    public void keepsToItsHostsAndForgetsThePageButNotTheApp() throws Exception {
        try (ActivityScenario<MainActivity> app = launch()) {
            WebView own = Phone.page(app);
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
            assertEquals("host", ask("load a foreign page", done -> BrokerLink.load("https://foreign.example/load", done))[1]);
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
        try (ActivityScenario<MainActivity> app = launch()) {
            openHome(app);
            js("new Worker('/worker.js'); 0");
            untilSeen("static.example /redirected-worker", "broker.example /socket-worker", "broker.example /opened-worker");
            servers.seen.clear();
            assertNull(ask("load doc.svg", done -> BrokerLink.load(HOME + "doc.svg", done))[1]);
            untilSeen("static.example /redirected-svg", "broker.example /opened-svg", "static.example /redirected-worker", "broker.example /opened-worker");
            assertNull(ask("load hints", done -> BrokerLink.load(HOME + "hints", done))[1]);
            untilSeen("tls hint.broker.example");
            Thread.sleep(3000);
            assertEquals(Collections.emptyList(), servers.foreign());
        }
    }

    /**
     * dns-prefetch looks a name up without the proxy, and no script is in time to stop it. BrokerTestVpn sees every lookup of this app.
     * A page of the app itself shows before and after that it does: the same link there is looked up. WebRTC goes past the proxy as well.
     * Such a VPN allows no way around it, the strictest kind.
     */
    @Test
    public void looksUpNoNameOfThePage() throws Exception {
        ConnectivityManager net = ctx.getSystemService(ConnectivityManager.class);
        Intent vpn = new Intent(ctx, BrokerTestVpn.class);
        Phone.shell("appops set " + ctx.getPackageName() + " ACTIVATE_VPN allow");
        try (ActivityScenario<MainActivity> app = launch()) {
            WebView own = Phone.page(app);
            assertNull("Android lets the test be a VPN", VpnService.prepare(ctx));
            ctx.startService(vpn);
            Phone.until("the VPN is on", () -> String.valueOf(net.getActiveNetwork()), now -> !now.equals("null"));
            lookedUp(own, "before");
            openHome(app);
            assertNull(ask("load names", done -> BrokerLink.load(HOME + "names", done))[1]);
            untilJs("document.title === 'Names' && document.readyState === 'complete' && document.querySelectorAll('link').length === 2");
            untilSeen("broker.example /names-frame");
            assertEquals("the page tried WebRTC in vain", "true", js("window.noWebRtc === true"));
            Thread.sleep(3000);
            lookedUp(own, "after");
            Phone.js(own, BrokerServers.webRtc("192.0.2.2") + " 0");
            Phone.until("the VPN has seen WebRTC of the app's page", () -> BrokerTestVpn.seen, seen -> seen.contains("udp 192.0.2.2"));
            TreeSet<String> names = new TreeSet<>(BrokerTestVpn.seen);
            names.removeIf(one -> !one.endsWith(".example") && !one.equals("udp 192.0.2.1"));
            assertEquals("[dns after.looked-up.example, dns before.looked-up.example]", names.toString());
        } finally {
            BrokerTestVpn.end();
            Phone.until("the VPN is off", () -> String.valueOf(net.getActiveNetwork()), "null"::equals);
            ctx.stopService(vpn);
            Phone.shell("appops set " + ctx.getPackageName() + " ACTIVATE_VPN default");
        }
    }

    /** Asks again until it is seen: WebView drops a lookup when the network changes meanwhile. */
    private static void lookedUp(WebView page, String name) throws Exception {
        Phone.until("the VPN has seen " + name, () -> {
            Phone.js(page, "{ const l = document.createElement('link'); l.rel = 'dns-prefetch'; l.href = 'https://" + name + ".looked-up.example'; document.head.append(l); } 0");
            return BrokerTestVpn.seen;
        }, seen -> seen.contains("dns " + name + ".looked-up.example"));
    }

    private void untilSeen(String... all) throws Exception {
        for (String one : all) Phone.until("the servers have seen " + one, () -> servers.seen, seen -> seen.contains(one));
    }

    @Test
    public void pricesGoOnWithTheWindowOpenClosedAndKilled() throws Exception {
        String price = "200{\"price\":12.5}";
        try (ActivityScenario<MainActivity> app = launch()) {
            WebView own = Phone.page(app);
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
        try (ActivityScenario<MainActivity> app = launch()) {
            openHome(app);
            String x = String.join("", Collections.nCopies(3_000_000, "x"));
            assertEquals("3000000", js("'" + x + "'.length"));
            assertEquals("\"" + x + "\"", js("'x'.repeat(3000000)"));
            assertEquals("\"ä€😀\"", js("'ä€😀'"));
            assertEquals("null", js("undefined"));
            assertEquals("null", js("throw new Error('x')"));
            assertEquals("failed", ask("a text that is too long", done -> BrokerLink.eval("'x'.repeat(" + (PipeText.MOST + 1) + ")", done))[1]);
            assertEquals("the window goes on", "2", js("1 + 1"));
            Bundle b = ctx.getContentResolver().call(Uri.parse("content://" + ctx.getPackageName() + ".brokertest"), "state", null, null);
            assertEquals(BrokerData.process(ctx), b.getInt("pid"));
            assertFalse("the window never opens the key of the data", b.getBoolean("key"));
        }
    }

    @Test
    public void doesNotOpenAForeignFirstPageOrWithoutItsGuard() throws Exception {
        try (ActivityScenario<MainActivity> app = launch()) {
            for (String url : new String[]{"https://foreign.example/", "http://broker.example/", "file:///data/local/tmp/x", ""}) {
                assertEquals(url, "host", open(app, url));
                assertEquals(CLOSED, state());
            }
            untilGone();
            DataKey.replace(net, new byte[]{1});
            assertEquals("no_guard", open(app, HOME));
            untilGone();
            assertEquals("closed", ask("a closed window", done -> BrokerLink.eval("1", done))[1]);
            assertEquals(Collections.emptySet(), servers.seen);
        }
    }

    @Test
    public void staysOpenInTheBackgroundButNotWhenTheAppWasLocked() throws Exception {
        try (ActivityScenario<MainActivity> app = launch()) {
            AppLock lock = AppLock.of(ctx);
            lock.turnOn("invented password");
            openHome(app);
            Phone.until("the window allows no pictures", BrokerWindowTest::flags, flags -> flags.contains("SECURE"));
            leaveAndReturn(() -> { });
            assertEquals("\"" + HOME + "\"", js("location.href"));
            Phone.until("the window is shown again", () -> shows(CANCEL), SHOWN::equals);
            leaveAndReturn(lock::lock);
            untilGone();
            lock.turnOff("invented password");
        }
    }

    private void leaveAndReturn(Runnable meanwhile) throws Exception {
        ui().performGlobalAction(AccessibilityService.GLOBAL_ACTION_HOME);
        Phone.until("the window is in the background", () -> shows(CANCEL), now -> !now.equals(SHOWN));
        Phone.until("Android has stopped the window", BrokerWindowTest::stage, "STOPPED"::equals);
        meanwhile.run();
        ctx.getSystemService(ActivityManager.class).getAppTasks().get(0).moveToFront();
    }

    private static UiAutomation ui() { return InstrumentationRegistry.getInstrumentation().getUiAutomation(); }

    /** Of the window, as Android lists it: RESUMED, STOPPED, ... */
    private static String stage() throws Exception {
        for (String one : Phone.shell("dumpsys activity activities").split("\\* Hist ")) {
            if (!one.split("\n")[0].contains("BrokerActivity")) continue;
            for (String word : one.split("\\s+")) if (word.startsWith("state=")) return word.substring(6);
        }
        return "no window";
    }

    /** Of the window, as Android lists them. */
    private static String flags() throws Exception {
        for (String window : Phone.shell("dumpsys window windows").split("Window #")) {
            if (window.split("\n")[0].contains("BrokerActivity")) for (String line : window.split("\n")) if (line.trim().startsWith("fl=")) return line.trim();
        }
        return "no window";
    }

    private static final String SHOWN = "the button";

    /** SHOWN, or what is in front instead. */
    private static String shows(String button) {
        if (button(button) != null) return SHOWN;
        AccessibilityNodeInfo root = ui().getRootInActiveWindow();
        return root == null ? "no window" : "a window of " + root.getPackageName() + " without the button";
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
        try (ActivityScenario<MainActivity> app = launch()) {
            WebView own = Phone.page(app);
            Phone.js(own, "window.events = []; for (const e of ['brokerCapture', 'brokerClosed']) Capacitor.Plugins.DepotNative.addListener(e, () => events.push(e)); 0");
            int bar = Phone.onMain(() -> ViewCompat.getRootWindowInsets(own).getInsets(WindowInsetsCompat.Type.statusBars() | WindowInsetsCompat.Type.displayCutout()).top);
            assertTrue(bar > 0);
            openHome(app);
            Phone.until("the button is laid out", () -> shows(CANCEL), SHOWN::equals);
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
