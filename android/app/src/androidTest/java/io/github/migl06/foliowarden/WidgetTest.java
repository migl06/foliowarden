package io.github.migl06.foliowarden;

import static org.junit.Assert.assertEquals;
import static org.junit.Assert.assertFalse;
import static org.junit.Assert.assertTrue;

import android.appwidget.AppWidgetHost;
import android.appwidget.AppWidgetHostView;
import android.appwidget.AppWidgetManager;
import android.content.ComponentName;
import android.content.Context;
import android.os.ParcelFileDescriptor;
import android.view.View;
import android.view.ViewGroup;
import android.widget.TextView;

import androidx.test.ext.junit.runners.AndroidJUnit4;
import androidx.test.platform.app.InstrumentationRegistry;

import org.junit.After;
import org.junit.Before;
import org.junit.Test;
import org.junit.runner.RunWith;

import java.io.InputStream;

/** Both widgets on a home screen of the test's own, drawn by Android as on the real one. */
@RunWith(AndroidJUnit4.class)
public class WidgetTest {
    private static final String TEXTS = "\"texts\":{\"locale\":\"en-US\",\"euro\":\"€{n}\",\"percent\":\"{n}%\",\"locked\":\"Locked\",\"open_app\":\"Open the app\",\"updated\":\"{time}\"}";
    private static final String DEPOT = "{" + TEXTS + ",\"time\":\"12:34\",\"holdings\":[{\"name\":\"Invented Corp\",\"shares\":10,\"price\":110,\"prev\":100,\"buy_price\":50}]}";
    private static final String PASSWORD = "invented password";

    private final Context ctx = Phone.ctx();
    private AppWidgetHost home;
    private AppWidgetHostView large, small;

    @Before
    public void placeWidgets() throws Exception {
        Phone.fresh();
        ParcelFileDescriptor done = InstrumentationRegistry.getInstrumentation().getUiAutomation()
                .executeShellCommand("appwidget grantbind --package " + ctx.getPackageName() + " --user 0");
        try (InputStream in = new ParcelFileDescriptor.AutoCloseInputStream(done)) { while (in.read() >= 0) { /* until it has ended */ } }
        WidgetData.forget(ctx);
        Phone.onMain(() -> {
            home = new AppWidgetHost(ctx, 1);
            home.deleteHost();
            home = new AppWidgetHost(ctx, 1);
            home.startListening();
            large = place(DepotWidget.class);
            small = place(DepotWidgetSmall.class);
            return null;
        });
    }

    @After
    public void removeWidgets() throws Exception {
        if (home != null) Phone.onMain(() -> { home.stopListening(); home.deleteHost(); return null; });
    }

    private AppWidgetHostView place(Class<?> widget) {
        AppWidgetManager m = AppWidgetManager.getInstance(ctx);
        int id = home.allocateAppWidgetId();
        assertTrue("not allowed to place a widget", m.bindAppWidgetIdIfAllowed(id, new ComponentName(ctx, widget)));
        return home.createView(ctx, id, m.getAppWidgetInfo(id));
    }

    private static String text(View root, int id) throws Exception {
        return Phone.onMain(() -> { TextView v = root.findViewById(id); return v == null ? "" : v.getText().toString(); });
    }

    /** Everything that is written on it, seen or not. */
    private static String all(View v) {
        if (v instanceof TextView) return ((TextView) v).getText() + "\n";
        StringBuilder s = new StringBuilder();
        if (v instanceof ViewGroup) for (int i = 0; i < ((ViewGroup) v).getChildCount(); i++) s.append(all(((ViewGroup) v).getChildAt(i)));
        return s.toString();
    }

    private void shows(String total) throws Exception {
        for (View w : new View[]{large, small}) Phone.until("the widget shows " + total, () -> text(w, R.id.w_total).equals(total));
    }

    private void showsNoAmounts() throws Exception {
        for (View w : new View[]{large, small}) {
            String texts = Phone.onMain(() -> all(w));
            assertFalse(texts, texts.matches("(?s).*\\d.*") || w == small && texts.contains("Invented"));
        }
        assertEquals(View.GONE, (int) Phone.onMain(() -> large.findViewById(R.id.w_list).getVisibility()));
    }

    @Test
    public void drawsTheDepotAndNoAmountsWhileThereIsAPassword() throws Exception {
        DepotWidget.save(ctx, DEPOT);
        shows("€1,100.00");
        for (View w : new View[]{large, small}) {
            assertEquals("+€100.00", text(w, R.id.w_today_abs));
            assertEquals("+10.00%", text(w, R.id.w_today_pct));
            assertEquals("+€600.00", text(w, R.id.w_all_abs));
            assertEquals("+120.00%", text(w, R.id.w_all_pct));
        }
        assertEquals(View.VISIBLE, (int) Phone.onMain(() -> large.findViewById(R.id.w_list).getVisibility()));

        AppLock.of(ctx).turnOn(PASSWORD);
        DepotWidget.renderAll(ctx);
        shows("Locked");
        showsNoAmounts();
        DepotWidget.save(ctx, DEPOT);      // new prices in the background change nothing about that
        Thread.sleep(2000);
        shows("Locked");
        showsNoAmounts();

        AppLock.of(ctx).turnOff(PASSWORD);
        DepotWidget.renderAll(ctx);
        shows("€1,100.00");
    }

    @Test
    public void leavesNoOldAmountsWhenTheDataIsGone() throws Exception {
        for (String none : new String[]{"{" + TEXTS + "}", "{" + TEXTS + ",\"holdings\":[]}", "{" + TEXTS + ",\"holdings\":[null]}"}) {
            DepotWidget.save(ctx, DEPOT);
            shows("€1,100.00");
            DepotWidget.save(ctx, none);
            shows("Open the app");
            showsNoAmounts();
        }
        DepotWidget.save(ctx, DEPOT);
        shows("€1,100.00");
        DepotWidget.save(ctx, "broken");
        shows(ctx.getString(R.string.native_open_app));
        showsNoAmounts();
    }
}
