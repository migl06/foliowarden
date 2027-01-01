package io.github.migl06.foliowarden;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertNotNull;
import static org.junit.Assert.assertNull;
import static org.junit.Assert.assertTrue;

import android.app.Activity;
import android.app.ActivityOptions;
import android.app.Instrumentation;
import android.appwidget.AppWidgetHostView;
import android.appwidget.AppWidgetManager;
import android.content.Context;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.os.Build;
import android.os.Bundle;
import android.os.Parcel;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.WebView;
import android.widget.Button;
import android.widget.CheckBox;
import android.widget.CompoundButton;
import android.widget.ListView;
import android.widget.RadioButton;
import android.widget.RemoteViews;
import android.widget.TextView;

import androidx.lifecycle.Lifecycle;
import androidx.test.core.app.ActivityScenario;
import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;

import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;

import java.io.File;
import java.io.FileOutputStream;
import java.util.ArrayList;
import java.util.List;
import java.util.Locale;

/** What each widget was told to show, the screen where that is chosen, and the two widgets with lists. Invented data. */
@RunWith(AndroidJUnit4.class)
public class WidgetChoiceTest {
    private static final String TEXTS = "\"texts\":{\"locale\":\"en-US\",\"euro\":\"€{n}\",\"percent\":\"{n}%\",\"locked\":\"Locked\",\"open_app\":\"Open the app\",\"updated\":\"{time}\","
            + "\"depot_gone\":\"No depot data\",\"simulation\":\"Simulation\",\"real\":\"Real\",\"widget_save\":\"Save\",\"cancel\":\"Cancel\",\"no_movers\":\"No changes today\"}";
    private static final String REAL = "{\"id\":\"real\",\"name\":\"Real money\",\"kind\":\"real\",\"at\":%d,\"holdings\":[{\"name\":\"Upward\",\"shares\":10,\"price\":110,\"prev\":100,\"buy_price\":50},"
            + "{\"name\":\"Downward\",\"shares\":10,\"price\":90,\"prev\":100,\"buy_price\":50}]}";
    private static final String PASSWORD = "invented password";
    private static final int V = WidgetChoice.VALUE, D = WidgetChoice.TODAY, T = WidgetChoice.TOTAL, P = WidgetChoice.POSITIONS;

    private final Context ctx = Phone.ctx();
    private HomeScreen home;

    @Before
    public void start() throws Exception {
        Phone.fresh();
        WidgetData.forget(ctx);
        ctx.getSharedPreferences("widget_choice", Context.MODE_PRIVATE).edit().clear().commit();
        home = new HomeScreen();
    }

    @After
    public void end() throws Exception { if (home != null) home.close(); }

    private static String copy(String id, String name, double value) {
        return String.format(Locale.US, "{\"id\":\"%s\",\"name\":\"%s\",\"kind\":\"sim\",\"at\":%d,\"value\":%f,\"day\":-20,\"day_pct\":-0.4,\"total\":500,\"total_pct\":12.5,"
                + "\"positions\":[{\"name\":\"Held by %s\",\"value\":9,\"day_pct\":3,\"total_pct\":4}]}", id, name, System.currentTimeMillis(), value, name);
    }

    private static String depots(String... all) { return "{" + TEXTS + ",\"depots\":[" + String.join(",", all) + "]}"; }

    private static String real() { return String.format(Locale.US, REAL, System.currentTimeMillis()); }

    private AppWidgetHostView place(WidgetDraw.Kind kind, int width, int height) throws Exception { return Phone.onMain(() -> home.place(kind, width, height)); }

    private void choose(AppWidgetHostView w, WidgetDraw.Kind kind, String depot, int shown) {
        WidgetChoice c = WidgetChoice.of(ctx, kind, w.getAppWidgetId());
        c.depot = depot;
        c.shown = shown;
        c.save(ctx, w.getAppWidgetId());
        DepotWidget.render(ctx, w.getAppWidgetId(), false);
    }

    private static String shown(View v) throws Exception { return Phone.onMain(() -> visible(v)); }

    private static String visible(View v) {
        if (v.getVisibility() != View.VISIBLE) return "";
        if (v instanceof TextView) return ((TextView) v).getText() + "\n";
        StringBuilder s = new StringBuilder();
        if (v instanceof ViewGroup) for (int i = 0; i < ((ViewGroup) v).getChildCount(); i++) s.append(visible(((ViewGroup) v).getChildAt(i)));
        return s.toString();
    }

    private static void untilShows(View w, String text) throws Exception { Phone.until("the widget shows " + text, () -> shown(w), s -> s.contains(text)); }

    /** The rows of a list, which is only filled once it is laid out. */
    private static String rows(AppWidgetHostView w) throws Exception {
        return Phone.onMain(() -> {
            ListView list = w.findViewById(R.id.w_listview);
            StringBuilder s = new StringBuilder();
            if (list.getAdapter() != null) for (int i = 0; i < list.getAdapter().getCount(); i++) s.append(WidgetTest.all(list.getAdapter().getView(i, null, list)));
            return s.toString();
        });
    }

    @Test
    public void equalWidgetsWithDifferentDepotsKeepTheirOwnChoice() throws Exception {
        DepotWidget.save(ctx, depots(real(), copy("ki", "AI agent", 5000), copy("regel", "Algorithm", 7000)));
        AppWidgetHostView a = place(WidgetDraw.Kind.SMALL, 160, 200), b = place(WidgetDraw.Kind.SMALL, 160, 200), untouched = place(WidgetDraw.Kind.SMALL, 160, 200);
        choose(a, WidgetDraw.Kind.SMALL, "ki", V | D | T);
        choose(b, WidgetDraw.Kind.SMALL, "regel", V | T);
        untilShows(a, "€5,000.00");
        untilShows(b, "€7,000.00");
        untilShows(untouched, "€2,000.00");
        assertTrue(shown(a), shown(a).contains("AI agent") && shown(a).contains("-0.40%"));
        assertFalse("today was not chosen: " + shown(b), shown(b).contains("-0.40%"));
        assertFalse(shown(untouched), shown(untouched).contains("SIM") || shown(untouched).contains("Real money"));

        choose(a, WidgetDraw.Kind.SMALL, "regel", V);      // changed later
        untilShows(a, "€7,000.00");
        choose(a, WidgetDraw.Kind.SMALL, "real", D);
        Phone.until("the widget shows only today", () -> shown(a), s -> !s.contains("€2,000.00") && s.contains("0.00%"));

        // ended or never synced: a sentence instead of old numbers
        DepotWidget.save(ctx, depots(real(), copy("ki", "AI agent", 5000)));
        untilShows(b, "No depot data");
        assertFalse(WidgetTest.all(b), WidgetTest.all(b).matches("(?s).*\\d.*"));
        // locked and open again: the choice is still there
        AppLock.of(ctx).turnOn(PASSWORD);
        choose(b, WidgetDraw.Kind.SMALL, "ki", V);
        DepotWidget.renderAll(ctx);
        untilShows(b, "Locked");
        assertFalse(WidgetTest.all(b), WidgetTest.all(b).matches("(?s).*(\\d|AI agent|SIM|Simulation).*"));
        AppLock.of(ctx).turnOff(PASSWORD);
        DepotWidget.renderAll(ctx);
        untilShows(b, "€5,000.00");
    }

    @Test
    public void aChoiceEndsWithItsWidgetAndFollowsNewNumbers() throws Exception {
        AppWidgetHostView w = place(WidgetDraw.Kind.MINI, 160, 56);
        int id = w.getAppWidgetId();
        choose(w, WidgetDraw.Kind.MINI, "ki", V | T);
        assertEquals("ki", WidgetChoice.of(ctx, WidgetDraw.Kind.MINI, id).depot);
        Phone.onMain(() -> { home.host.deleteAppWidgetId(id); return null; });
        Phone.until("the choice is forgotten", () -> String.valueOf(WidgetChoice.of(ctx, WidgetDraw.Kind.MINI, id).depot), "null"::equals);

        for (int i = 1; i <= 2; i++) {
            WidgetChoice c = new WidgetChoice(V);
            c.depot = "d" + i;
            c.save(ctx, i);
        }
        new DepotWidget().onRestored(ctx, new int[]{1, 2, 9}, new int[]{2, 3, 4});      // a new number can be somebody's old one
        assertNull(WidgetChoice.of(ctx, WidgetDraw.Kind.MINI, 1).depot);
        assertEquals("d1", WidgetChoice.of(ctx, WidgetDraw.Kind.MINI, 2).depot);
        assertEquals("d2", WidgetChoice.of(ctx, WidgetDraw.Kind.MINI, 3).depot);
        assertNull(WidgetChoice.of(ctx, WidgetDraw.Kind.MINI, 4).depot);

        for (String broken : new String[]{"", "[]", "{\"shown\":0}", "{\"shown\":255}", "{\"shown\":\"x\",\"view\":-1}"}) {
            ctx.getSharedPreferences("widget_choice", Context.MODE_PRIVATE).edit().putString("5", broken).commit();
            assertEquals(broken, V | D, WidgetChoice.of(ctx, WidgetDraw.Kind.MINI, 5).shown);
        }
    }

    /* ---------------------------------------------------------------- the screen */

    private static <W extends View> List<W> views(View v, Class<W> type) {
        List<W> out = new ArrayList<>();
        if (type.isInstance(v)) out.add(type.cast(v));
        if (v instanceof ViewGroup) for (int i = 0; i < ((ViewGroup) v).getChildCount(); i++) out.addAll(views(((ViewGroup) v).getChildAt(i), type));
        return out;
    }

    private static View root(Activity a) { return a.findViewById(android.R.id.content); }

    private static CompoundButton box(Activity a, Object tag) { return root(a).findViewWithTag(tag); }

    private static void press(Activity a, String text) {
        for (Button b : views(root(a), Button.class)) if (b.getText().toString().equals(text)) { assertTrue(b.performClick()); return; }
        throw new AssertionError("no button " + text);
    }

    /** Asked for earlier, it takes the library 45 seconds. */
    private static Instrumentation.ActivityResult result(ActivityScenario<?> s) throws Exception {
        Phone.until("the screen is closed", s::getState, Lifecycle.State.DESTROYED::equals);
        return s.getResult();
    }

    private Intent settings(int id) { return new Intent(ctx, WidgetSettings.class).putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, id); }

    private static void picture(Activity a, String name) throws Exception {
        String where = InstrumentationRegistry.getArguments().getString("additionalTestOutputDir");
        if (where == null) return;
        View v = root(a);
        Bitmap b = Bitmap.createBitmap(v.getWidth(), v.getHeight(), Bitmap.Config.ARGB_8888);
        v.draw(new Canvas(b));
        assertTrue(new File(where).isDirectory() || new File(where).mkdirs());
        try (FileOutputStream out = new FileOutputStream(new File(where, name + ".jpg"))) { b.compress(Bitmap.CompressFormat.JPEG, 90, out); }
    }

    @Test
    public void theScreenSavesAndCancellingAddsNothing() throws Exception {
        DepotWidget.save(ctx, depots(real(), copy("ki", "AI agent", 5000)));
        AppWidgetHostView w = place(WidgetDraw.Kind.MINI, 160, 56);
        int id = w.getAppWidgetId();
        try (ActivityScenario<WidgetSettings> s = ActivityScenario.launchActivityForResult(settings(id))) {
            s.onActivity(a -> { box(a, "ki").performClick(); press(a, "Cancel"); });
            assertEquals(Activity.RESULT_CANCELED, result(s).getResultCode());
        }
        assertNull(WidgetChoice.of(ctx, WidgetDraw.Kind.MINI, id).depot);
        try (ActivityScenario<WidgetSettings> s = ActivityScenario.launchActivityForResult(settings(id))) {
            s.onActivity(a -> {
                assertTrue(box(a, "real").isChecked());
                assertEquals(2, views(root(a), RadioButton.class).size());
                assertEquals("positions do not fit in there", 3, views(root(a), CheckBox.class).size());
                assertFalse("only two fit", box(a, T).isEnabled());
                box(a, "ki").performClick();
                assertFalse(box(a, "real").isChecked());
                box(a, D).performClick();
                box(a, T).performClick();
                box(a, V).performClick();
                assertFalse("the last one stays", box(a, T).isEnabled());
                box(a, V).performClick();
                float dp = a.getResources().getDisplayMetrics().density;
                for (CompoundButton b : views(root(a), CompoundButton.class)) assertTrue("too small for a finger", b.getHeight() >= 47 * dp);
                try { picture(a, "settings_mini"); } catch (Exception e) { throw new AssertionError(e); }
            });
            s.recreate();      // the phone was turned
            s.onActivity(a -> { assertTrue(box(a, "ki").isChecked() && box(a, T).isChecked() && !box(a, D).isChecked()); press(a, "Save"); });
            assertEquals(Activity.RESULT_OK, result(s).getResultCode());
            assertEquals(id, s.getResult().getResultData().getIntExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, 0));
        }
        untilShows(w, "+12.50%");
        untilShows(w, "€5,000.00");

        // a depot that is gone stays chosen until the user picks another
        DepotWidget.save(ctx, depots(real()));
        try (ActivityScenario<WidgetSettings> s = ActivityScenario.launch(settings(id))) {
            s.onActivity(a -> assertTrue(box(a, "ki").isChecked()));
        }
        // a number that is nobody's
        try (ActivityScenario<WidgetSettings> s = ActivityScenario.launchActivityForResult(settings(987654))) {
            assertEquals(Activity.RESULT_CANCELED, result(s).getResultCode());
        }
    }

    @Test
    public void theScreenNamesNothingWhileThereIsAPassword() throws Exception {
        DepotWidget.save(ctx, depots(real(), copy("ki", "AI agent", 5000)));
        AppWidgetHostView w = place(WidgetDraw.Kind.LARGE, 320, 260);
        choose(w, WidgetDraw.Kind.LARGE, "ki", V | P);
        try (ActivityScenario<WidgetSettings> s = ActivityScenario.launch(new Intent(ctx, WidgetSettings.class))) {      // from the app: the list
            s.onActivity(a -> {
                assertTrue(WidgetTest.all(root(a)), WidgetTest.all(root(a)).contains("AI agent · Simulation"));
                try { picture(a, "settings_list"); } catch (Exception e) { throw new AssertionError(e); }
            });
            s.moveToState(Lifecycle.State.STARTED);
            AppLock.of(ctx).turnOn(PASSWORD);      // set while the screen is in the background
            s.moveToState(Lifecycle.State.RESUMED);
            s.onActivity(a -> assertFalse(WidgetTest.all(root(a)), WidgetTest.all(root(a)).matches("(?s).*(AI agent|Real money|Simulation|5,000).*")));
        }
        try (ActivityScenario<WidgetSettings> s = ActivityScenario.launchActivityForResult(settings(w.getAppWidgetId()))) {
            s.onActivity(a -> {
                assertFalse(WidgetTest.all(root(a)), WidgetTest.all(root(a)).matches("(?s).*(AI agent|Real money|Simulation|5,000).*"));
                assertTrue((a.getWindow().getAttributes().flags & android.view.WindowManager.LayoutParams.FLAG_SECURE) != 0);
                press(a, "Save");
            });
            assertEquals(Activity.RESULT_OK, result(s).getResultCode());
        }
        assertEquals("the choice is kept", "ki", WidgetChoice.of(ctx, WidgetDraw.Kind.LARGE, w.getAppWidgetId()).depot);
        AppLock.of(ctx).turnOff(PASSWORD);
    }

    /** It is not exported: Android has to open it for the home screen, both for adding and for changing. */
    @Test
    public void theHomeScreenOpensIt() throws Exception {
        AppWidgetHostView w = place(WidgetDraw.Kind.PAGES, 320, 260);
        for (WidgetDraw.Kind kind : WidgetDraw.Kind.values()) {
            android.appwidget.AppWidgetProviderInfo info = Phone.onMain(() -> home.place(kind, 200, 200)).getAppWidgetInfo();
            assertEquals(WidgetSettings.class.getName(), info.configure.getClassName());
            assertTrue((info.widgetFeatures & android.appwidget.AppWidgetProviderInfo.WIDGET_FEATURE_RECONFIGURABLE) != 0);
        }
        Instrumentation in = InstrumentationRegistry.getInstrumentation();
        Instrumentation.ActivityMonitor opened = in.addMonitor(WidgetSettings.class.getName(), null, false);
        try (ActivityScenario<MainActivity> app = ActivityScenario.launch(MainActivity.class)) {
            // from Android 14 on a home screen has to allow this explicitly, or Android opens nothing at all
            Bundle allowed = Build.VERSION.SDK_INT < 34 ? null : ActivityOptions.makeBasic().setPendingIntentBackgroundActivityStartMode(ActivityOptions.MODE_BACKGROUND_ACTIVITY_START_ALLOWED).toBundle();
            app.onActivity(a -> home.host.startAppWidgetConfigureActivityForResult(a, w.getAppWidgetId(), 0, 5, allowed));
            Activity a = in.waitForMonitorWithTimeout(opened, Phone.WAIT_MS);
            assertNotNull("Android did not open the settings of the widget, on the screen: " + Phone.onScreen(), a);
            assertEquals(w.getAppWidgetId(), a.getIntent().getIntExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, 0));
            Phone.onMain(() -> { a.finish(); return null; });
            // the way from the settings of the app, for home screens that offer nothing after adding
            Instrumentation.ActivityMonitor list = in.addMonitor(WidgetSettings.class.getName(), null, false);
            WebView page = Phone.page(app);
            Phone.untilJs(page, "!!(window.Capacitor && window.Capacitor.Plugins && window.Capacitor.Plugins.DepotNative)");
            Phone.js(page, "window.Capacitor.Plugins.DepotNative.widgetSettings(); 0");
            Activity b = in.waitForMonitorWithTimeout(list, Phone.WAIT_MS);
            assertNotNull("the app did not open the settings of the widgets, on the screen: " + Phone.onScreen(), b);
            assertFalse(b.getIntent().hasExtra(AppWidgetManager.EXTRA_APPWIDGET_ID));
            Phone.onMain(() -> { b.finish(); return null; });
        }
    }

    /* ---------------------------------------------------------------- lists */

    private void turn(AppWidgetHostView w, int arrow) throws Exception { assertTrue(Phone.onMain(() -> w.findViewById(arrow).performClick())); }

    @Test
    public void theArrowsTurnTheViewsOfOneWidget() throws Exception {
        DepotWidget.save(ctx, depots(real(), copy("ki", "AI agent", 5000)));
        AppWidgetHostView w = place(WidgetDraw.Kind.PAGES, 320, 260), other = place(WidgetDraw.Kind.PAGES, 320, 260);
        untilShows(w, "€2,000.00");
        untilShows(other, "€2,000.00");
        turn(w, R.id.w_next);
        untilShows(w, "Positions");
        assertTrue(rows(w), rows(w).contains("Upward") && rows(w).contains("+80.00%"));
        turn(w, R.id.w_next);
        Phone.until("the widget lists gainers", () -> rows(w), s -> s.contains("GAINERS"));
        String movers = rows(w);
        assertTrue(movers, movers.indexOf("Upward") < movers.indexOf("LOSERS") && movers.indexOf("LOSERS") < movers.indexOf("Downward"));
        turn(w, R.id.w_next);
        Phone.until("the widget lists all depots", () -> rows(w), s -> s.contains("AI agent"));
        for (String s : new String[]{"Real money", "€2,000.00", "0.00%", "+100.00%", "Real", "AI agent", "€5,000.00", "-0.40%", "+12.50%", "Simulation"}) assertTrue(s + " in " + rows(w), rows(w).contains(s));
        assertTrue(shown(other), shown(other).contains("€2,000.00"));

        AppLock.of(ctx).turnOn(PASSWORD);
        DepotWidget.renderAll(ctx);
        untilShows(w, "Locked");
        ctx.sendBroadcast(new Intent(ctx, DepotWidgetPages.class).setAction("io.github.migl06.foliowarden.WIDGET_TURN").putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, w.getAppWidgetId()).putExtra("step", -1));
        Phone.until("the widget is back at view 2", () -> WidgetChoice.of(ctx, WidgetDraw.Kind.PAGES, w.getAppWidgetId()).view, view -> view == 2);
        Thread.sleep(1000);
        assertFalse(WidgetTest.all(w), (WidgetTest.all(w) + rows(w)).matches("(?s).*(\\d|Upward|AI agent).*"));
        AppLock.of(ctx).turnOff(PASSWORD);
        DepotWidget.renderAll(ctx);
        Phone.until("the widget shows the same view as before", () -> rows(w), s -> s.contains("GAINERS"));
    }

    @Test
    public void anEarlierDayIsNotADayWithoutChanges() throws Exception {
        String quiet = copy("ki", "AI agent", 5000).replace("\"day_pct\":3", "\"day_pct\":0");
        AppWidgetHostView w = place(WidgetDraw.Kind.PAGES, 320, 260);
        WidgetChoice c = WidgetChoice.of(ctx, WidgetDraw.Kind.PAGES, w.getAppWidgetId());
        c.depot = "ki";
        c.view = 2;
        c.save(ctx, w.getAppWidgetId());
        DepotWidget.save(ctx, depots(real(), quiet));
        untilShows(w, "No changes today");
        DepotWidget.save(ctx, depots(real(), quiet.replaceFirst("\"at\":\\d+", "\"at\":" + (System.currentTimeMillis() - 3 * 86_400_000L))));
        Phone.until("the change is not known", () -> WidgetTest.text(w, R.id.w_total), "–"::equals);
    }

    @Test
    public void theOverviewListsEveryDepotAlsoOfAnOlderApp() throws Exception {
        AppWidgetHostView w = place(WidgetDraw.Kind.OVERVIEW, 320, 200);
        DepotWidget.save(ctx, depots(copy("ki", "AI agent", 5000), "{\"id\":\"regel\"}", copy("live", "Third", 7000)));
        Phone.until("the widget lists two depots", () -> rows(w), s -> s.contains("AI agent") && s.contains("Third"));
        DepotWidget.save(ctx, "{" + TEXTS + ",\"time\":\"12:34\",\"holdings\":[{\"name\":\"Invented Corp\",\"shares\":10,\"price\":110,\"prev\":100,\"buy_price\":50}]}");
        Phone.until("the widget lists the only depot", () -> rows(w), s -> s.contains("€1,100.00") && !s.contains("Third"));
        DepotWidget.save(ctx, depots());
        untilShows(w, "Open the app");
        assertEquals("", rows(w));
    }

    /** One message to the home screen has a limit of about 1 MB, for all sizes of the widget together. */
    @Test
    public void veryManyPositionsStillReachTheHomeScreen() throws Exception {
        StringBuilder hold = new StringBuilder();
        for (int i = 0; i < 1000; i++) hold.append(i == 0 ? "" : ",").append("{\"name\":\"Invented Corporation with a long name ").append(i).append("\",\"shares\":1,\"price\":").append(2000 - i).append(",\"prev\":1,\"buy_price\":1}");
        DepotWidget.save(ctx, depots("{\"id\":\"real\",\"name\":\"Real money\",\"at\":1000,\"holdings\":[" + hold + "]}"));
        AppWidgetHostView w = place(WidgetDraw.Kind.LARGE, 320, 260);
        Phone.until("the widget lists a hundred positions", () -> rows(w), s -> s.contains("long name 0\n") && s.contains("long name 99\n") && !s.contains("long name 100\n"));
        List<android.util.SizeF> sizes = new ArrayList<>();
        for (int i = 0; i < 4; i++) sizes.add(new android.util.SizeF(320 + i, 260));
        Bundle b = new Bundle();
        b.putParcelableArrayList(AppWidgetManager.OPTION_APPWIDGET_SIZES, new ArrayList<>(sizes));
        Parcel p = Parcel.obtain();
        DepotWidget.build(ctx, WidgetDraw.Kind.LARGE, w.getAppWidgetId(), b, false).writeToParcel(p, 0);
        int size = p.dataSize();
        p.recycle();
        assertTrue(size + " bytes", size < 500_000);
    }

    /* ---------------------------------------------------------------- every size */

    private static String many(double factor) {
        StringBuilder s = new StringBuilder("{\"depots\":[");
        s.append(WidgetTest.depot(50 * factor, 100.9, 99.67, 80.1).replaceFirst("^\\{\"depots\":\\[", "").replaceFirst("\\]\\}$", "").replaceFirst("\"id\":\"real\"", "\"id\":\"real\",\"name\":\"Invented real money\""));
        for (int i = 0; i < 4; i++) s.append(',').append(String.format(Locale.US, "{\"id\":\"sim%d\",\"name\":\"Invented agent %d\",\"kind\":\"sim\",\"at\":%d,\"value\":%f,\"day\":%f,\"day_pct\":%f,\"total\":%f,\"total_pct\":%f,\"positions\":[%s]}",
                i, i, System.currentTimeMillis() - (i == 3 ? 5 * 86_400_000L : 0), 10_500.25 * factor, -120.5 * factor, -1.13, 500.4 * factor, i == 2 ? 82_400.0 : 5.01, positions()));
        return s.append("]}").toString();
    }

    private static String positions() {
        StringBuilder s = new StringBuilder();
        for (int i = 0; i < 9; i++) s.append(i == 0 ? "" : ",").append(String.format(Locale.US, "{\"name\":\"Invented Corporation %d\",\"value\":%d,\"day_pct\":%f,\"total_pct\":%f}", i, 100 - i, i < 7 ? 1.5 + i : -2.5 * i, 7.5 * i - 20));
        return s.toString();
    }

    @Test
    public void everyChoiceFitsInEverySizeWithAndWithoutScrolling() throws Exception {
        int[][][] sizes = {{{250, 200}, {320, 260}}, {{110, 110}, {160, 200}}, {{110, 40}, {330, 56}}, {{80, 40}, {160, 56}}, {{40, 60}, {64, 130}}, {{180, 80}, {250, 110}, {330, 260}}, {{180, 110}, {250, 200}, {330, 260}}};
        String where = InstrumentationRegistry.getArguments().getString("additionalTestOutputDir");
        if (where != null) assertTrue(new File(where).isDirectory() || new File(where).mkdirs());
        List<String> wrong = new ArrayList<>();
        String[] looks = {"de 1.0", "en 1.3", "de 1.3", "fr 1.3", "es 1.3", "fr 2.0"};
        for (String look : looks) for (double factor : new double[]{1, 300_000}) {
            if (factor > 1 && look.endsWith("1.0")) continue;      // 1.3 is harder
            Context c = WidgetTest.in(ctx, look.substring(0, 2), Float.parseFloat(look.substring(3)));
            float dp = c.getResources().getDisplayMetrics().density;
            List<WidgetDepot> all = WidgetDepot.all(many(factor));
            assertEquals(5, all.size());
            Bitmap sheet = Bitmap.createBitmap(3000, 3600, Bitmap.Config.ARGB_8888);
            Canvas canvas = new Canvas(sheet);
            canvas.scale(1.3f / dp, 1.3f / dp);
            canvas.drawColor(0xFF51708A);
            float x = 10 * dp, y = 10 * dp, tallest = 0;
            for (WidgetDraw.Kind kind : WidgetDraw.Kind.values()) for (int shown = 1; shown <= kind.offers; shown++) {
                if ((shown & ~kind.offers) != 0 || Integer.bitCount(shown) > kind.most) continue;
                boolean list = kind == WidgetDraw.Kind.OVERVIEW || kind == WidgetDraw.Kind.PAGES || (shown & P) != 0;
                for (int[] size : sizes[kind.ordinal()]) for (int view = 0; view < (kind == WidgetDraw.Kind.PAGES ? 4 : 1); view++) for (String depot : new String[]{"sim3", "sim1"}) for (int still = 0; still < (list ? 2 : 1); still++) {
                    if (depot.equals("sim3") && (kind == WidgetDraw.Kind.OVERVIEW || factor > 1 || kind == WidgetDraw.Kind.PAGES && view != 2)) continue;
                    WidgetChoice choice = new WidgetChoice(shown);
                    choice.depot = depot;
                    choice.view = view;
                    String what = look + " x" + factor + " " + kind + " " + size[0] + "x" + size[1] + " shows " + shown + " view " + view + " of " + depot + (still == 1 ? " without scrolling" : "");
                    RemoteViews views = new WidgetDraw(c, kind, 1, choice, all, false, still == 0).at(size[0], size[1]);
                    View v = Phone.onMain(() -> WidgetTest.drawn(c, views, size, dp));
                    String s = shown(v);
                    WidgetTest.checkTexts(what, v, wrong);
                    boolean normal = !look.endsWith("2.0");
                    boolean amber = v.findViewById(R.id.w_total) != null && ((TextView) v.findViewById(R.id.w_total)).getCurrentTextColor() == 0xFFFBBF24;
                    if (!amber && !s.matches("(?s).*(SIM|Simula).*") && kind != WidgetDraw.Kind.OVERVIEW && !(kind == WidgetDraw.Kind.PAGES && view == 3)) wrong.add(what + " does not say that it is a simulation: " + s);
                    if (normal && kind != WidgetDraw.Kind.PAGES && kind != WidgetDraw.Kind.OVERVIEW && (shown & V) != 0 && !WidgetTest.text(v, R.id.w_total).matches(".*\\d.*")) wrong.add(what + " has no value: " + s);
                    if (kind == WidgetDraw.Kind.OVERVIEW || kind == WidgetDraw.Kind.PAGES && view > 0 && !(view == 2 && depot.equals("sim3"))) {
                        if (!s.contains("Invented")) wrong.add(what + " has no row: " + s);
                        if (kind == WidgetDraw.Kind.OVERVIEW && size[0] >= 250 && normal && (shown & V) != 0 && !s.matches("(?s).*\\d.*(€|k|M).*")) wrong.add(what + " has no value: " + s);
                    }
                    if (normal && kind == WidgetDraw.Kind.PAGES && WidgetTest.text(v, R.id.w_title).isEmpty()) wrong.add(what + " has no title");
                    if (normal && still == 1 && view == 2 && depot.equals("sim1") && size[1] > 110 && !(s.contains("Corporation 6") && s.contains("Corporation 8"))) wrong.add(what + " lacks gainers or losers: " + s);
                    boolean standard = shown == kind.standard || shown == (D | T) || shown == V;
                    if (where == null || !standard || depot.equals("sim3") && !(kind == WidgetDraw.Kind.PAGES && view == 2)) continue;
                    if (x + v.getWidth() > 3000 / 1.3f * dp) { x = 10 * dp; y += tallest + 10 * dp; tallest = 0; }
                    float left = x, top = y;
                    Phone.onMain(() -> { canvas.save(); canvas.translate(left, top); v.draw(canvas); canvas.restore(); return null; });
                    x += v.getWidth() + 10 * dp;
                    tallest = Math.max(tallest, v.getHeight());
                }
            }
            if (where != null) try (FileOutputStream out = new FileOutputStream(new File(where, "choices_" + look.replace(' ', '_') + "_" + (factor > 1 ? "big" : "small") + ".jpg"))) {
                sheet.compress(Bitmap.CompressFormat.JPEG, 90, out);
            }
        }
        assertEquals(wrong.size() + " wrong:\n" + String.join("\n", wrong.subList(0, Math.min(40, wrong.size()))), 0, wrong.size());
    }
}
