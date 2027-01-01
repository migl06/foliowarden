package io.github.migl06.foliowarden;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import android.content.pm.ActivityInfo;
import android.graphics.Bitmap;
import android.graphics.Rect;
import android.view.inputmethod.InputMethodManager;
import android.webkit.WebView;

import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.test.core.app.ActivityScenario;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;

import org.json.JSONArray;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Scanner;
import java.util.concurrent.atomic.AtomicReference;

/** The phone layout in the real app with the invented depot: system bars, keyboard, large system font, landscape. */
@RunWith(AndroidJUnit4.class)
public class LayoutTest {
    private static final String BAR = "document.querySelectorAll('body > div nav.fixed button')";
    /** What still changes on a page. An animation without an end counts as rest. */
    private static final String STATE = "(() => { const m = document.querySelector('main'); return m.innerText.trim().length + ' letters, ' + m.querySelectorAll('.animate-spin').length + ' loading, '"
            + " + document.getAnimations().filter((a) => a.playState === 'running' && Number.isFinite(a.effect.getComputedTiming().endTime)).length + ' moving, ' + document.documentElement.scrollHeight + ' high'; })()";

    @Before public void fresh() throws Exception { Phone.fresh(); }

    @Test
    public void nothingLiesUnderTheBarsOrOverlaps() throws Exception {
        try (ActivityScenario<MainActivity> app = ActivityScenario.launch(MainActivity.class)) {
            WebView web = demo(app);
            app.onActivity(a -> {
                assertFalse("light icons on the dark status bar", WindowCompat.getInsetsController(a.getWindow(), a.getWindow().getDecorView()).isAppearanceLightStatusBars());
                assertFalse("light icons on the dark navigation bar", WindowCompat.getInsetsController(a.getWindow(), a.getWindow().getDecorView()).isAppearanceLightNavigationBars());
            });
            List<String> found = new ArrayList<>();
            for (int zoom : new int[]{100, 130}) {
                app.onActivity(a -> web.getSettings().setTextZoom(zoom));
                int tabs = Integer.parseInt(Phone.js(web, BAR + ".length")) - 1;
                for (int i = 0; i < tabs; i++) {
                    Phone.js(web, BAR + "[" + i + "].click()");
                    look(app, web, zoom + "-tab" + i, found);
                }
                Phone.js(web, BAR + "[" + tabs + "].click()");
                Phone.untilJs(web, "document.querySelector('button[data-nav]') !== null");
                int more = Integer.parseInt(Phone.js(web, "document.querySelectorAll('button[data-nav]').length"));
                Phone.js(web, BAR + "[" + tabs + "].click()");
                for (int i = 0; i < more; i++) {
                    Phone.js(web, BAR + "[" + tabs + "].click()");
                    Phone.untilJs(web, "document.querySelector('button[data-nav]') !== null");
                    Phone.js(web, "document.querySelectorAll('button[data-nav]')[" + i + "].click()");
                    look(app, web, zoom + "-more" + i, found);
                }
            }
            assertEquals("", String.join("\n", found));
        }
    }

    @Test
    public void theKeyboardHidesNoFieldAndLandscapeFits() throws Exception {
        try (ActivityScenario<MainActivity> app = ActivityScenario.launch(MainActivity.class)) {
            WebView web = demo(app);
            typeInField(app, web);
            shot("keyboard");

            Phone.js(web, "document.activeElement.blur(); 0");
            app.onActivity(a -> {
                a.getSystemService(InputMethodManager.class).hideSoftInputFromWindow(web.getWindowToken(), 0);
                a.setRequestedOrientation(ActivityInfo.SCREEN_ORIENTATION_LANDSCAPE);
            });
            Phone.untilJs(web, "innerWidth > innerHeight");
            WebView turned = Phone.page(app);
            Phone.untilJs(turned, Phone.OPEN);
            Phone.untilJs(turned, "document.documentElement.scrollWidth <= document.documentElement.clientWidth");
            shot("landscape");
        }
    }

    @Test
    public void theKeyboardHidesNoFieldWithLargeText() throws Exception {
        try (ActivityScenario<MainActivity> app = ActivityScenario.launch(MainActivity.class)) {
            WebView web = demo(app);
            app.onActivity(a -> web.getSettings().setTextZoom(130));
            typeInField(app, web);
            shot("keyboard-130");
        }
    }

    /** Opens the keyboard for a field at the bottom edge and waits until the field is above it. */
    private static void typeInField(ActivityScenario<MainActivity> app, WebView web) throws Exception {
        Phone.js(web, BAR + "[3].click()");
        Phone.untilJs(web, "document.querySelector('main input') !== null");
        app.onActivity(a -> web.requestFocus());
        Phone.js(web, "const f = document.querySelector('main input'); f.scrollIntoView({block: 'end'}); f.focus(); 0");
        app.onActivity(a -> a.getSystemService(InputMethodManager.class).showSoftInput(web, InputMethodManager.SHOW_IMPLICIT));
        Phone.until("the keyboard is open", () -> insets(app, WindowInsetsCompat.Type.ime()).bottom, height -> height > 0);
        // the page scrolls the field into view once it has its new height
        Phone.until("the field is above the keyboard (bottom of the field, top of the keyboard)", () -> {
            Rect window = window(app, web);
            double bottom = number(web, "document.activeElement.getBoundingClientRect().bottom") * density(web);
            return Arrays.asList(window.top + bottom, (double) window.bottom - insets(app, WindowInsetsCompat.Type.ime()).bottom);
        }, at -> at.get(0) <= at.get(1) + 1);
    }

    /** The app with the invented depot of backend/demo.py brought in. */
    private static WebView demo(ActivityScenario<MainActivity> app) throws Exception {
        WebView web = Phone.page(app);
        Phone.untilJs(web, Phone.OPEN);
        String backup;
        try (InputStream in = InstrumentationRegistry.getInstrumentation().getContext().getAssets().open("demo.json")) {
            backup = new Scanner(in, "UTF-8").useDelimiter("\\A").next();
        }
        Phone.js(web, "window.testBackup = " + backup + "; 0");
        String done = Phone.async(web, "const r = await fetch('/api/backup/import', {method: 'POST', body: JSON.stringify(window.testBackup)}); return r.status;");
        assertEquals("200", done);
        Phone.js(web, "window.testOld = true; location.reload()");
        Phone.untilJs(web, "!window.testOld && " + Phone.OPEN);
        Phone.untilJs(web, "document.querySelector('main').innerText.trim().length > 0");
        return web;
    }

    /** One page: a picture, the header below the status bar, the bottom bar above the navigation bar, no overlapping texts. */
    private static void look(ActivityScenario<MainActivity> app, WebView web, String name, List<String> found) throws Exception {
        Phone.js(web, "scrollTo(0, 0)");
        Phone.drawn(web);
        String[] before = {""};
        Phone.until("the page " + name + " is at rest", () -> Phone.js(web, STATE), now -> {
            boolean same = now.equals(before[0]);
            before[0] = now;
            return same && !now.startsWith("\"0 letters") && now.contains(", 0 loading, 0 moving,");
        });
        Insets bars = insets(app, WindowInsetsCompat.Type.systemBars() | WindowInsetsCompat.Type.displayCutout());
        Rect window = window(app, web);
        double top = number(web, "Math.min(...[...document.querySelectorAll('header button')].filter((b) => b.offsetParent).map((b) => b.getBoundingClientRect().top))");
        double bottom = number(web, "Math.max(...[..." + BAR + "].map((b) => b.getBoundingClientRect().bottom))");
        double dp = density(web);      // CSS pixels and insets round differently, so 1 dp is allowed
        if (window.top + top * dp < bars.top - dp) found.add(name + ": the header lies under the status bar");
        if (window.top + bottom * dp > window.bottom - bars.bottom + dp) found.add(name + ": the bar lies under the navigation bar");
        String check;
        try (InputStream in = InstrumentationRegistry.getInstrumentation().getContext().getAssets().open("ui_layout.js")) {
            check = new Scanner(in, "UTF-8").useDelimiter("\\A").next();
        }
        JSONArray all = new JSONArray(Phone.js(web, "(" + check.substring(check.indexOf("(edge) => {")) + ")(null)"));
        for (int i = 0; i < all.length(); i++) {
            JSONArray one = all.getJSONArray(i);
            if (one.getString(0).equals("Overlap")) found.add(name + ": " + one.getString(1) + " in " + one.getString(2));
        }
        shot(name);
    }

    private static Insets insets(ActivityScenario<MainActivity> app, int types) {
        AtomicReference<Insets> out = new AtomicReference<>(Insets.NONE);
        app.onActivity(a -> {
            WindowInsetsCompat all = ViewCompat.getRootWindowInsets(a.getWindow().getDecorView());
            if (all != null) out.set(all.getInsets(types));
        });
        return out.get();
    }

    /** The web view inside the window: its top edge on the screen and the height of the whole window. */
    private static Rect window(ActivityScenario<MainActivity> app, WebView web) {
        Rect out = new Rect();
        app.onActivity(a -> {
            int[] at = new int[2];
            web.getLocationInWindow(at);
            out.set(0, at[1], a.getWindow().getDecorView().getWidth(), a.getWindow().getDecorView().getHeight());
        });
        return out;
    }

    private static double number(WebView web, String expression) throws Exception { return Double.parseDouble(Phone.js(web, expression)); }

    private static double density(WebView web) throws Exception { return number(web, "devicePixelRatio"); }

    /** Into the output Gradle collects from the emulator; without it (run by hand) no picture. */
    private static void shot(String name) throws IOException {
        String dir = InstrumentationRegistry.getArguments().getString("additionalTestOutputDir");
        if (dir == null) return;
        new File(dir).mkdirs();   // Gradle does not always make it
        Bitmap picture = InstrumentationRegistry.getInstrumentation().getUiAutomation().takeScreenshot();
        try (FileOutputStream out = new FileOutputStream(new File(dir, "layout-" + name + ".png"))) {
            picture.compress(Bitmap.CompressFormat.PNG, 100, out);
        }
    }
}
