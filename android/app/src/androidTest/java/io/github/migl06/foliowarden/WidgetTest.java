package io.github.migl06.foliowarden;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import android.appwidget.AppWidgetHostView;
import android.content.Context;
import android.content.res.Configuration;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Rect;
import android.os.Build;
import android.text.Layout;
import android.view.View;
import android.view.ViewGroup;
import android.widget.FrameLayout;
import android.widget.ListView;
import android.widget.RemoteViews;
import android.widget.TextView;

import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;

import org.json.JSONObject;
import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;

import java.io.File;
import java.io.FileOutputStream;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.EnumMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;

/** All widgets on a home screen of the test's own, drawn by Android as on the real one. */
@RunWith(AndroidJUnit4.class)
public class WidgetTest {
    private static final String TEXTS = "\"texts\":{\"locale\":\"en-US\",\"euro\":\"€{n}\",\"percent\":\"{n}%\",\"locked\":\"Locked\",\"open_app\":\"Open the app\",\"updated\":\"{time}\"}";
    private static final String DEPOT = "{" + TEXTS + ",\"time\":\"12:34\",\"holdings\":[{\"name\":\"Invented Corp\",\"shares\":10,\"price\":110,\"prev\":100,\"buy_price\":50}]}";
    private static final String SIM = "{\"id\":\"ki\",\"name\":\"AI agent\",\"kind\":\"sim\",\"at\":1000,\"value\":77777,\"positions\":[]}";
    private static final String SEVERAL = "{" + TEXTS + ",\"depots\":[" + SIM + ",{\"id\":\"real\",\"name\":\"Real money\",\"kind\":\"real\",\"at\":1000,"
            + "\"holdings\":[{\"name\":\"Invented Corp\",\"shares\":10,\"price\":110,\"prev\":100,\"buy_price\":50}]}]}";
    private static final String PASSWORD = "invented password";

    private final Context ctx = Phone.ctx();
    private HomeScreen home;
    private final Map<WidgetDraw.Kind, AppWidgetHostView> widgets = new EnumMap<>(WidgetDraw.Kind.class);

    @Before
    public void placeWidgets() throws Exception {
        Phone.fresh();
        WidgetData.forget(ctx);
        home = new HomeScreen();
        Phone.onMain(() -> {
            place(WidgetDraw.Kind.LARGE, 320, 260);
            place(WidgetDraw.Kind.SMALL, 160, 200);
            place(WidgetDraw.Kind.BAR, 330, 56);
            place(WidgetDraw.Kind.MINI, 160, 56);
            place(WidgetDraw.Kind.COLUMN, 70, 130);
            return null;
        });
    }

    @After
    public void removeWidgets() throws Exception {
        if (home != null) home.close();
    }

    private void place(WidgetDraw.Kind kind, int width, int height) {
        widgets.put(kind, home.place(kind, width, height));
    }

    static String text(View root, int id) throws Exception {
        return Phone.onMain(() -> { TextView v = root.findViewById(id); return v == null ? "" : v.getText().toString(); });
    }

    /** Everything that is written on it, seen or not. */
    static String all(View v) {
        if (v instanceof TextView) return ((TextView) v).getText() + "\n";
        StringBuilder s = new StringBuilder();
        if (v instanceof ViewGroup) for (int i = 0; i < ((ViewGroup) v).getChildCount(); i++) s.append(all(((ViewGroup) v).getChildAt(i)));
        return s.toString();
    }

    /** The column has its own, rounded text; it has no room for words, they are its description. */
    private void shows(String total, String column) throws Exception {
        for (Map.Entry<WidgetDraw.Kind, AppWidgetHostView> w : widgets.entrySet()) {
            boolean narrow = w.getKey() == WidgetDraw.Kind.COLUMN;
            Phone.until(w.getKey() + " shows " + total, () -> text(w.getValue(), R.id.w_total), (narrow ? column : total)::equals);
        }
    }

    private void showsOnly(String message, String column) throws Exception {
        shows(message, column);
        for (AppWidgetHostView w : widgets.values()) {
            String texts = Phone.onMain(() -> all(w));
            assertFalse(texts, texts.matches("(?s).*\\d.*"));
            assertEquals(message, Phone.onMain(() -> String.valueOf(w.findViewById(R.id.w_root).getContentDescription())));
        }
        View list = widgets.get(WidgetDraw.Kind.LARGE);
        assertEquals(View.GONE, (int) Phone.onMain(() -> list.findViewById(R.id.w_list).getVisibility()));
        assertEquals("names are still there", 0, (int) Phone.onMain(() -> ((ListView) list.findViewById(R.id.w_listview)).getAdapter().getCount()));
    }

    private void showsTheDepot() throws Exception {
        shows("€1,100.00", "€1.10K");
        for (Map.Entry<WidgetDraw.Kind, AppWidgetHostView> e : widgets.entrySet()) {
            AppWidgetHostView w = e.getValue();
            boolean column = e.getKey() == WidgetDraw.Kind.COLUMN, total = !column && e.getKey() != WidgetDraw.Kind.MINI;
            assertEquals(column ? "+10.0%" : "+10.00%", text(w, R.id.w_today_pct));
            if (!column) assertEquals("+€100.00", text(w, R.id.w_today_abs));
            if (total) assertEquals("+€600.00", text(w, R.id.w_all_abs));
            if (total) assertEquals("+120.00%", text(w, R.id.w_all_pct));
        }
    }

    @Test
    public void drawsTheDepotAndNoAmountsWhileThereIsAPassword() throws Exception {
        for (String data : new String[]{DEPOT, SEVERAL}) {      // from an older app version, and from this one
            DepotWidget.save(ctx, data);
            showsTheDepot();
            ListView list = widgets.get(WidgetDraw.Kind.LARGE).findViewById(R.id.w_listview);
            assertEquals(1, (int) Phone.onMain(() -> list.getAdapter().getCount()));

            AppLock.of(ctx).turnOn(PASSWORD);
            DepotWidget.renderAll(ctx);
            showsOnly("Locked", "");
            DepotWidget.save(ctx, data);      // new prices in the background change nothing about that
            Thread.sleep(2000);
            showsOnly("Locked", "");

            AppLock.of(ctx).turnOff(PASSWORD);
            DepotWidget.renderAll(ctx);
            showsTheDepot();
        }
    }

    /** The refresh and the app draw at any time, also while the password is being set. */
    @Test
    public void aPictureFromBeforeThePasswordNeverComesAfterIt() throws Exception {
        DepotWidget.save(ctx, SEVERAL);
        showsTheDepot();
        for (int round = 0; round < 5; round++) {
            java.util.concurrent.atomic.AtomicBoolean stop = new java.util.concurrent.atomic.AtomicBoolean();
            java.util.concurrent.atomic.AtomicInteger drawn = new java.util.concurrent.atomic.AtomicInteger();
            Thread[] others = new Thread[3];
            for (int i = 0; i < others.length; i++) {
                others[i] = new Thread(() -> { while (!stop.get()) { DepotWidget.renderAll(ctx); drawn.incrementAndGet(); } });
                others[i].start();
            }
            Phone.until("the others are drawing", drawn::get, n -> n >= 5);
            AppLock.of(ctx).turnOn(PASSWORD);
            stop.set(true);
            DepotWidget.renderAll(ctx);
            for (Thread t : others) t.join();
            Thread.sleep(300);
            showsOnly("Locked", "");
            AppLock.of(ctx).turnOff(PASSWORD);
            DepotWidget.renderAll(ctx);
            showsTheDepot();
        }
    }

    /** What the app saves while the widget fetches prices stays: a purchase, a sale, a new copy from the PC. */
    @Test
    public void fetchedPricesDoNotBringOldHoldingsBack() throws Exception {
        Map<String, double[]> quotes = new java.util.HashMap<>();
        quotes.put("XX0000000001", new double[]{120, Double.NaN});
        quotes.put("XX0000000002", new double[]{7, 6});      // sold meanwhile
        DepotWidget.save(ctx, "{" + TEXTS + ",\"depots\":[" + SIM + ",{\"id\":\"real\",\"at\":1000,\"holdings\":[{\"isin\":\"XX0000000001\",\"shares\":3,\"price\":110,\"prev\":100,\"buy_price\":50}]}]}");
        assertTrue(DepotWidget.priced(ctx, quotes));
        List<WidgetDepot> all = WidgetDepot.all(WidgetData.read(ctx));
        assertEquals(2, all.size());
        assertEquals(77777, WidgetDepot.find(all, "ki").value, 0);
        assertEquals(360, WidgetDepot.find(all, "real").value, 0);
        assertEquals(60, WidgetDepot.find(all, "real").day, 0);
        WidgetData.forget(ctx);      // started over: nothing comes back
        assertFalse(DepotWidget.priced(ctx, quotes));
        assertEquals("{}", WidgetData.read(ctx));
    }

    @Test
    public void leavesNoOldAmountsWhenTheDataIsGone() throws Exception {
        for (String none : new String[]{"\"holdings\":[]", "\"holdings\":[null]", "\"depots\":[]", "\"depots\":[null,{\"id\":\"real\"}," + SIM + "]"}) {
            DepotWidget.save(ctx, DEPOT);
            showsTheDepot();
            DepotWidget.save(ctx, "{" + TEXTS + "," + none + "}");
            showsOnly("Open the app", "–");
        }
        DepotWidget.save(ctx, DEPOT);
        showsTheDepot();
        DepotWidget.save(ctx, "broken");
        showsOnly(ctx.getString(R.string.native_open_app), "–");
    }

    @Test
    public void copiesFromThePcKeepTheirOwnFiguresAndTime() throws Exception {
        long now = System.currentTimeMillis(), old = now - 3 * 86_400_000L;
        String copy = "{\"id\":\"ki\",\"name\":\"AI agent\",\"kind\":\"sim\",\"at\":%d,\"value\":5000.5,\"day\":-20,\"day_pct\":-0.4,\"total\":null,\"total_pct\":12.5,"
                + "\"positions\":[{\"name\":\"Small\",\"value\":1,\"day_pct\":1,\"total_pct\":2},{\"name\":\"Big\",\"value\":9,\"day_pct\":3,\"total_pct\":null}]}";
        String broken = "{\"id\":\"regel\",\"value\":null}";
        List<WidgetDepot> all = WidgetDepot.all("{\"depots\":[" + broken + "," + String.format(Locale.US, copy, now) + "," + String.format(Locale.US, copy, old) + "]}");
        assertEquals(2, all.size());
        WidgetDepot fresh = all.get(0), stale = all.get(1);
        assertTrue(fresh.simulation);
        assertEquals("AI agent", fresh.name);
        assertEquals(5000.5, fresh.value, 0);
        assertEquals(-20, fresh.day, 0);
        assertEquals(3, fresh.positions.get(0).dayPct, 0);
        assertEquals("Big", fresh.positions.get(0).name);
        assertTrue(Double.isNaN(fresh.total) && Double.isNaN(fresh.positions.get(0).totalPct));
        // "today" of an earlier day is not today, and the day of the copy is named instead of a time
        assertTrue(Double.isNaN(stale.day) && Double.isNaN(stale.dayPct) && Double.isNaN(stale.positions.get(0).dayPct));
        assertEquals(12.5, stale.totalPct, 0);
        assertTrue(fresh.asOf(new Texts(ctx)).contains(":"));
        assertFalse(stale.asOf(new Texts(ctx)).contains(":"));
        // fresh prices go into the real depot only
        JSONObject data = new JSONObject(SEVERAL);
        assertEquals("real", WidgetDepot.realPart(data).getString("id"));
        assertEquals(0, WidgetDepot.realPart(new JSONObject("{\"depots\":[" + SIM + "]}")).length());
        assertEquals("12:34", WidgetDepot.real(DEPOT).asOf(new Texts(ctx)));
    }

    /** As the app writes them (tests/test_i18n.py), with the pattern it sends. */
    @Test
    public void amountsInAnotherCurrency() {
        DepotWidget.save(ctx, "{\"texts\":{\"locale\":\"en-GB\",\"euro\":\"€{n}\",\"million\":\"{n}M\",\"money\":{\"CHF\":{\"pattern\":\"CHF {n}\",\"digits\":2},"
                + "\"JPY\":{\"pattern\":\"JP¥{n}\",\"digits\":0}}}}");
        Texts t = new Texts(ctx);
        assertEquals("+CHF 1,234.50", t.money(1234.5, "CHF", 2, true));
        assertEquals("-CHF 1.23M", t.moneyRounded(-1234567, "CHF", 3, true));
        assertEquals("JP¥1,235", t.money(1234.5, "JPY", 2, false));
        assertEquals("€1,234.50", t.money(1234.5, "EUR", 2, false));
        assertEquals("0.00 XXX", t.money(-0.001, "XXX", 2, false));      // not sent yet: with its code
    }

    /** The same sums as in the app (frontend/src/local/portfolio.js), also for shares bought today and on a day without trading. */
    @Test
    public void todayOfTheRealDepotIsThatOfTheApp() throws Exception {
        String data = "{\"depots\":[{\"id\":\"real\",\"today\":\"%s\",\"holdings\":[{\"shares\":10,\"price\":110,\"prev\":%d,\"buy_price\":90,\"bought\":4,\"bought_price\":105},"
                + "{\"shares\":1,\"price\":50,\"prev\":%d,\"buy_price\":50}]}]}";
        String today = new java.text.SimpleDateFormat("yyyy-MM-dd", Locale.US).format(new java.util.Date());
        WidgetDepot d = WidgetDepot.real(String.format(Locale.US, data, today, 100, 40));
        assertEquals(6 * 10 + 4 * 5 + 10, d.day, 1e-6);
        assertEquals(90 / 1060.0 * 100, d.dayPct, 1e-6);
        assertEquals(80 / 1020.0 * 100, d.positions.get(0).dayPct, 1e-6);
        assertEquals("on the next day they are like the others", 10 * 10 + 10, WidgetDepot.real(String.format(Locale.US, data, "2020-01-02", 100, 40)).day, 1e-6);
        WidgetDepot closed = WidgetDepot.real(String.format(Locale.US, data, "2020-01-02", 0, 0));
        assertTrue(Double.isNaN(closed.day) && Double.isNaN(closed.dayPct) && Double.isNaN(closed.positions.get(0).dayPct));
        assertEquals(1150, closed.value, 0);
        assertEquals(200, closed.total, 1e-6);
    }

    /** Prices in euro with two rates, the costs converted by the app (tests/js/widget.test.mjs sends the same). */
    @Test
    public void theRealDepotInAnotherCurrency() throws Exception {
        String data = "{\"depots\":[{\"id\":\"real\",\"at\":%d,\"today\":\"%s\",\"currency\":\"CHF\",\"rate\":0.9,\"rate_before\":0.8,\"rate_at\":%d,"
                + "\"holdings\":[{\"shares\":10,\"price\":110,\"prev\":100,\"buy_price\":95}]}]}";
        String today = new java.text.SimpleDateFormat("yyyy-MM-dd", Locale.US).format(new java.util.Date());
        long now = System.currentTimeMillis(), day = 86_400_000L;
        WidgetDepot d = WidgetDepot.real(String.format(Locale.US, data, now, today, now - 5 * day));
        assertEquals("CHF", d.currency);
        assertEquals(990, d.value, 1e-6);
        assertEquals(990 - 800, d.day, 1e-6);
        assertEquals(990 - 950, d.total, 1e-6);
        assertEquals("yesterday's rate is only known on the day it was sent", 990 - 900, WidgetDepot.real(String.format(Locale.US, data, now, "2020-01-02", now)).day, 1e-6);
        Texts t = new Texts(ctx);
        assertEquals(t.moment(now), d.asOf(t));
        assertEquals("an old rate makes the figures old", t.moment(now - 30 * day), WidgetDepot.real(String.format(Locale.US, data, now, today, now - 30 * day)).asOf(t));
        assertEquals("euro as before", "", WidgetDepot.real(SEVERAL).currency);
    }

    @Test
    public void roundsInTheLanguageOfTheApp() throws Exception {
        String[][] want = {{"en", "€0", "€950", "€1.00K", "€12.3K", "€1.00M", "-€123M", "€4.57B"}, {"de", "0 €", "950 €", "1,00 Tsd. €", "12,3 Tsd. €", "1,00 Mio. €", "-123 Mio. €", "4,57 Mrd. €"},
                {"fr", "0 €", "950 €", "1,00 k €", "12,3 k €", "1,00 M €", "-123 M €", "4,57 Md €"}, {"es", "0 €", "950 €", "1,00 mil €", "12,3 mil €", "1,00 M €", "-123 M €", "4,57 mil M €"}};
        double[] values = {-0.3, 950.4, 999.6, 12_345.67, 999_999, -123_456_789, 4_567_000_000d};
        WidgetData.forget(ctx);
        for (String[] w : want) {
            Texts t = new Texts(in(ctx, w[0], 1));
            for (int i = 0; i < values.length; i++) assertEquals(w[i + 1], t.euroRounded(values[i], 3, false));
            assertEquals("–", t.percentShort(Double.NaN, 2));
        }
    }

    /* ---------------------------------------------------------------- every size */

    static Context in(Context ctx, String language, float font) {
        Configuration c = new Configuration(ctx.getResources().getConfiguration());
        c.setLocale(Locale.forLanguageTag(language));
        c.fontScale = font;
        return ctx.createConfigurationContext(c);
    }

    static String depot(double shares, double price, double prev, double buy) {
        StringBuilder s = new StringBuilder("{\"depots\":[{\"id\":\"real\",\"at\":" + (System.currentTimeMillis() - 3 * 86_400_000L) + ",\"holdings\":[");
        for (int i = 1; i <= 6; i++) s.append(i == 1 ? "" : ",").append(String.format(Locale.US,
                "{\"name\":\"Invented Corporation %d\",\"shares\":%f,\"price\":%f,\"prev\":%f,\"buy_price\":%f}", i, shares / i, price, prev, buy));
        return s.append("]}]}").toString();
    }

    @Test
    public void nothingIsCutOffInAnySize() throws Exception {
        int[][][] sizes = {{{130, 110}, {130, 200}, {250, 200}, {320, 260}, {420, 640}}, {{110, 110}, {160, 200}, {420, 420}}, {{110, 40}, {330, 56}, {640, 110}},
                {{80, 40}, {160, 56}, {420, 110}}, {{40, 60}, {40, 110}, {64, 130}, {110, 300}}, {{180, 80}, {250, 110}, {420, 300}}, {{130, 110}, {180, 110}, {250, 200}, {420, 420}}};
        String[] depots = {depot(50, 100.9, 99.67, 80.1), depot(2_000_000, 251.37, 263.99, 987.65), depot(3_000_000, 412.5, 40.1, 0.5), depot(3, 412.5, 0.0123, 0.0001)};
        String where = InstrumentationRegistry.getArguments().getString("additionalTestOutputDir");
        if (where != null) assertTrue(new File(where).isDirectory() || new File(where).mkdirs());
        List<String> wrong = new ArrayList<>();
        WidgetData.forget(ctx);      // so that the texts come from the language of the phone
        for (String look : new String[]{"en 1.0", "de 1.0", "de 1.3", "en 1.3", "fr 1.3", "es 1.3", "fr 2.0"}) {
            Context c = in(ctx, look.substring(0, 2), Float.parseFloat(look.substring(3)));
            float dp = c.getResources().getDisplayMetrics().density;
            for (int n = 0; n < depots.length + 2; n++) {
                Bitmap sheet = Bitmap.createBitmap(1800, 3500, Bitmap.Config.ARGB_8888);
                Canvas canvas = new Canvas(sheet);
                canvas.scale(1.5f / dp, 1.5f / dp);
                canvas.drawColor(0xFF51708A);
                float y = 10 * dp;
                for (WidgetDraw.Kind kind : WidgetDraw.Kind.values()) {
                    float x = 10 * dp, tallest = 0;
                    for (int[] size : sizes[kind.ordinal()]) {
                        String what = look + (n == depots.length ? " locked " : n > depots.length ? " empty " : " depot " + n + " ") + kind + " " + size[0] + "x" + size[1];
                        WidgetDraw draw = new WidgetDraw(c, kind, 1, new WidgetChoice(kind.standard), n > depots.length ? new ArrayList<>() : WidgetDepot.all(depots[Math.min(n, depots.length - 1)]), n == depots.length, true);
                        View v = Phone.onMain(() -> drawn(c, draw.at(size[0], size[1]), size, dp));
                        String shown = Phone.onMain(() -> all(v));
                        if (n >= depots.length) assertTrue("neither words nor a lock", !text(v, R.id.w_total).isEmpty() || n == depots.length && v.findViewById(R.id.w_lock).getVisibility() == View.VISIBLE);
                        else if (kind != WidgetDraw.Kind.OVERVIEW && !text(v, R.id.w_total).matches(".*\\d.*")) wrong.add(what + " shows no value: " + shown);
                        if (n < 3 && kind != WidgetDraw.Kind.OVERVIEW && size != sizes[kind.ordinal()][0] && text(v, R.id.w_today_pct).isEmpty()) wrong.add(what + " leaves out today: " + shown);
                        if (n < depots.length && !look.endsWith("2.0") && kind == WidgetDraw.Kind.LARGE && size[1] > 200 && Build.VERSION.SDK_INT >= 31 && !shown.contains("Invented Corporation 2")) wrong.add(what + " has no list");
                        checkTexts(what, v, wrong);
                        float left = x, top = y;
                        Phone.onMain(() -> { canvas.save(); canvas.translate(left, top); v.draw(canvas); canvas.restore(); return null; });
                        x += v.getWidth() + 10 * dp;
                        tallest = Math.max(tallest, v.getHeight());
                    }
                    y += tallest + 10 * dp;
                }
                if (where != null) try (FileOutputStream out = new FileOutputStream(new File(where, "widgets_" + look.replace(' ', '_') + "_" + n + ".jpg"))) {
                    sheet.compress(Bitmap.CompressFormat.JPEG, 92, out);
                }
            }
        }
        assertEquals(String.join("\n", wrong), 0, wrong.size());
    }

    static View drawn(Context c, RemoteViews views, int[] size, float dp) {
        AppWidgetHostView screen = new AppWidgetHostView(c);      // only in such a one Android fills the list
        View v = views.apply(c, screen);
        screen.addView(v, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        screen.measure(View.MeasureSpec.makeMeasureSpec((int) (size[0] * dp), View.MeasureSpec.EXACTLY), View.MeasureSpec.makeMeasureSpec((int) (size[1] * dp), View.MeasureSpec.EXACTLY));
        screen.layout(0, 0, screen.getMeasuredWidth(), screen.getMeasuredHeight());
        return screen;
    }

    private static void texts(View v, List<TextView> out) {
        if (v.getVisibility() != View.VISIBLE) return;
        if (v instanceof TextView && ((TextView) v).length() > 0) out.add((TextView) v);
        if (v instanceof ViewGroup) for (int i = 0; i < ((ViewGroup) v).getChildCount(); i++) texts(((ViewGroup) v).getChildAt(i), out);
    }

    private static final List<Integer> ROW = Arrays.asList(R.id.w_day, R.id.w_gain, R.id.w_day_abs, R.id.w_gain_abs, R.id.w_when, R.id.w_value);

    /** Every text is drawn completely, inside the widget and clear of the others. Only a name in the list may end in "…", and the list scrolls. */
    static void checkTexts(String what, View root, List<String> wrong) throws Exception {
        Phone.onMain(() -> {
            List<TextView> all = new ArrayList<>();
            texts(root, all);
            List<Rect> places = new ArrayList<>();
            ListView list = root.findViewById(R.id.w_listview);
            for (TextView v : all) {
                String about = what + ": '" + v.getText() + "'";
                Layout l = v.getLayout();
                boolean name = v.getId() == R.id.w_name, row = ((View) v.getParent()).getId() == R.id.w_row || name || ROW.contains(v.getId());
                boolean scrolls = list != null && list.getVisibility() == View.VISIBLE;
                if (v.getText().toString().split("\n").length != l.getLineCount()) wrong.add(about + " has other lines");
                Rect r = new Rect(0, 0, 0, 0);
                for (int i = 0; i < l.getLineCount(); i++) {
                    if (!name && l.getEllipsisCount(i) > 0) wrong.add(about + " is shortened");
                    if (l.getLineWidth(i) > v.getWidth() - v.getPaddingLeft() - v.getPaddingRight() + 0.5f) wrong.add(about + " is wider than its place");
                    r.right = Math.max(r.right, (int) l.getLineRight(i));
                    if (i == 0) r.left = (int) l.getLineLeft(i);
                }
                if (l.getHeight() > v.getHeight()) wrong.add(about + " is higher than its place");
                r.bottom = v.getHeight();
                ((ViewGroup) root).offsetDescendantRectToMyCoords(v, r);
                Rect place = new Rect(0, 0, root.getWidth(), root.getHeight());
                if (row) {
                    View box = scrolls ? list : root.findViewById(R.id.w_list);
                    place = new Rect(0, 0, box.getWidth(), scrolls ? 1_000_000 : box.getHeight());
                    ((ViewGroup) root).offsetDescendantRectToMyCoords(box, place);
                }
                if (!place.contains(r)) wrong.add(about + " sticks out: " + r + " of " + place);
                for (int i = 0; i < places.size(); i++) if (Rect.intersects(places.get(i), r)) wrong.add(about + " overlaps '" + all.get(i).getText() + "'");
                places.add(r);
            }
            return null;
        });
    }
}
