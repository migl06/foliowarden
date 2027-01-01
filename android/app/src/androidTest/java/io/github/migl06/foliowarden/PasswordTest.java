package io.github.migl06.foliowarden;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import android.view.WindowManager;
import android.webkit.WebView;

import androidx.test.core.app.ActivityScenario;
import androidx.test.ext.junit.runners.AndroidJUnit4;

import org.json.JSONObject;
import org.junit.FixMethodOrder;
import org.junit.Test;
import org.junit.runner.RunWith;
import org.junit.runners.MethodSorters;

/** The way of the user: page, bridge, AppLock, Keystore. The order of the names counts, each runs in a new process. */
@RunWith(AndroidJUnit4.class)
@FixMethodOrder(MethodSorters.NAME_ASCENDING)
public class PasswordTest {
    private static final String RIGHT = "invented pässword", WRONG = "invented password";

    private static String post(WebView web, String route, String body) throws Exception {
        return Phone.async(web, "return (await fetch('/api/lock/" + route + "', { method: 'POST', body: " + JSONObject.quote(body) + " })).status;");
    }

    /** Types into the field as React expects it and presses the button. */
    private static void enter(WebView web, String password) throws Exception {
        Phone.js(web, "(() => { const f = document.querySelector('[data-locked] input');"
                + "Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(f, " + JSONObject.quote(password) + ");"
                + "f.dispatchEvent(new Event('input', { bubbles: true })); })()");
        Phone.untilJs(web, "(() => { const b = document.querySelector('[data-locked] form button'); if (b.disabled) return false; b.click(); return true; })()");
    }

    private static boolean secret(ActivityScenario<MainActivity> app) {
        boolean[] on = {false};
        app.onActivity(a -> on[0] = (a.getWindow().getAttributes().flags & WindowManager.LayoutParams.FLAG_SECURE) != 0);
        return on[0];
    }

    @Test
    public void a_locksAndOpensOnlyWithTheRightPassword() throws Exception {
        Phone.fresh();
        AppLock lock = AppLock.of(Phone.ctx());
        try (ActivityScenario<MainActivity> app = ActivityScenario.launch(MainActivity.class)) {
            WebView web = Phone.page(app);
            Phone.untilJs(web, Phone.OPEN);
            assertFalse(secret(app));
            assertEquals("400", post(web, "on", "{\"password\":\"short\"}"));
            assertFalse(lock.on());
            assertEquals("200", post(web, "on", "{\"password\":\"" + RIGHT + "\"}"));
            assertTrue(lock.on());
            Phone.until("the screen allows no pictures", () -> secret(app), on -> on);

            assertEquals("200", post(web, "now", "{}"));
            assertTrue(lock.locked());
            Phone.js(web, "location.reload()");
            Phone.untilJs(web, Phone.LOCKED);
            assertEquals("false", Phone.js(web, Phone.OPEN));

            enter(web, WRONG);
            Phone.untilJs(web, "document.querySelector('[data-locked] [role=alert]') !== null");
            assertTrue(lock.locked());

            enter(web, RIGHT);
            Phone.untilJs(web, Phone.OPEN);
            assertFalse(lock.locked());
        }
    }

    @Test
    public void b_asksAgainAfterARestart() throws Exception {
        Phone.prepare();
        AppLock lock = AppLock.of(Phone.ctx());
        assertTrue("run a_ first", lock.on());
        try (ActivityScenario<MainActivity> app = ActivityScenario.launch(MainActivity.class)) {
            WebView web = Phone.page(app);
            Phone.untilJs(web, Phone.LOCKED);
            assertTrue(secret(app));
            assertEquals("403", post(web, "off", "{\"password\":\"" + WRONG + "\"}"));
            enter(web, RIGHT);
            Phone.untilJs(web, Phone.OPEN);
            assertEquals("200", post(web, "off", "{\"password\":\"" + RIGHT + "\"}"));
            assertFalse(lock.on());
            Phone.until("the screen allows pictures again", () -> secret(app), on -> !on);
        }
    }
}
