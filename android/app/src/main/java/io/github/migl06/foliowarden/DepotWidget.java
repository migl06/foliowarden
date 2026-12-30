package io.github.migl06.foliowarden;

import android.app.AlarmManager;
import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.appwidget.AppWidgetProviderInfo;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.os.Build;
import android.os.Bundle;
import android.os.PowerManager;
import android.util.SizeF;
import android.widget.RemoteViews;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Calendar;
import java.util.Date;
import java.util.HashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.concurrent.ExecutorService;
import java.util.concurrent.Executors;
import java.util.concurrent.Future;
import java.util.concurrent.TimeUnit;

/**
 * Home-screen widgets: depot value, today's change and the total gain of the shares held (large variant: per position too).
 * This class is the large one; the other sizes only have a class of their own because Android lists widgets by class (WidgetDraw.Kind).
 *
 * The app and the 15-minute background job push a full snapshot (incl. holdings) via save(). In between, the
 * widget refreshes itself every ~2 minutes with plain Tradegate requests (no WebView, a few KB) - but only while
 * the screen is on and Tradegate is trading. The alarm is non-waking, so a sleeping phone is never woken up;
 * a tick that came due during sleep runs right when the phone is used again.
 */
public class DepotWidget extends AppWidgetProvider {
    static final String PREFS = "depot_widget";
    private static final String ACTION_TICK = "io.github.migl06.foliowarden.WIDGET_TICK";
    private static final long TICK_MS = 2 * 60_000L;

    static void save(Context ctx, String json) {
        synchronized (DepotWidget.class) { WidgetData.write(ctx, json); }
        renderAll(ctx);
        schedule(ctx);
    }

    @Override
    public void onUpdate(Context ctx, AppWidgetManager m, int[] ids) {
        renderAll(ctx);
        schedule(ctx);
    }

    @Override
    public void onAppWidgetOptionsChanged(Context ctx, AppWidgetManager m, int id, Bundle options) {
        render(ctx, id, false);
    }

    @Override
    public void onDeleted(Context ctx, int[] ids) { WidgetChoice.forget(ctx, ids); }

    /** onUpdate with the new numbers follows. */
    @Override
    public void onRestored(Context ctx, int[] before, int[] now) { WidgetChoice.renumber(ctx, before, now); }

    @Override
    public void onDisabled(Context ctx) {
        schedule(ctx);  // cancels the refresh once none of the widgets is on the home screen
    }

    @Override
    public void onReceive(Context ctx, Intent intent) {
        if (!ACTION_TICK.equals(intent.getAction())) { super.onReceive(ctx, intent); return; }
        final PendingResult pr = goAsync();
        new Thread(() -> {
            try {
                if (hasWidgets(ctx) && !AppLock.of(ctx).on() && isInteractive(ctx) && marketOpen(Calendar.getInstance())) refreshQuotes(ctx);
            } catch (Exception ignored) {
            } finally {
                schedule(ctx);
                pr.finish();
            }
        }).start();
    }

    /* ---------------------------------------------------------------- scheduling */

    private static PendingIntent tickIntent(Context ctx) {
        Intent i = new Intent(ctx, DepotWidget.class).setAction(ACTION_TICK);
        return PendingIntent.getBroadcast(ctx, 11, i, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }

    private static boolean hasWidgets(Context ctx) {
        return !ids(ctx).isEmpty();
    }

    private static boolean isInteractive(Context ctx) {
        PowerManager pm = (PowerManager) ctx.getSystemService(Context.POWER_SERVICE);
        return pm == null || pm.isInteractive();
    }

    /** Tradegate trades Mon-Fri 8:00-22:00 (German time; the phone is assumed to be in that zone). */
    static boolean marketOpen(Calendar c) {
        int wd = c.get(Calendar.DAY_OF_WEEK), min = c.get(Calendar.HOUR_OF_DAY) * 60 + c.get(Calendar.MINUTE);
        return wd != Calendar.SATURDAY && wd != Calendar.SUNDAY && min >= 7 * 60 + 58 && min <= 22 * 60 + 5;
    }

    /** Next tick: in 2 minutes while trading, otherwise at the next opening. Non-waking (RTC), inexact. */
    static void schedule(Context ctx) {
        AlarmManager am = (AlarmManager) ctx.getSystemService(Context.ALARM_SERVICE);
        if (am == null) return;
        if (!hasWidgets(ctx)) { am.cancel(tickIntent(ctx)); return; }
        long at = System.currentTimeMillis() + TICK_MS;
        Calendar c = Calendar.getInstance();
        c.setTimeInMillis(at);
        if (!marketOpen(c)) {
            // next 8:00 on a weekday (today if it is still early, otherwise a following day)
            if (c.get(Calendar.HOUR_OF_DAY) >= 8) c.add(Calendar.DAY_OF_MONTH, 1);
            c.set(Calendar.HOUR_OF_DAY, 8);
            c.set(Calendar.MINUTE, 0);
            c.set(Calendar.SECOND, 0);
            while (!marketOpen(c)) c.add(Calendar.DAY_OF_MONTH, 1);
            at = c.getTimeInMillis();
        }
        am.set(AlarmManager.RTC, at, tickIntent(ctx));
    }

    /* ---------------------------------------------------------------- native quote refresh */

    private static double num(Object v) {
        if (v == null) return Double.NaN;
        if (v instanceof Number) return ((Number) v).doubleValue();
        String s = v.toString().trim();
        if (s.isEmpty()) return Double.NaN;
        try { return Double.parseDouble(s.replace(".", "").replace(",", ".")); } catch (Exception e) { return Double.NaN; }
    }

    /** Same rule as the app (market.js tradegateQuote): last trade, else mid of bid/ask; close = previous close. */
    private static double[] tradegate(String isin) {
        try {
            Map<String, String> h = new HashMap<>();
            h.put("User-Agent", "Mozilla/5.0");
            Net.Result r = Net.get("https://www.tradegatebsx.com/refresh.php?isin=" + isin, h, 6000);
            if (r.status != 200 || r.body == null || r.body.trim().isEmpty()) return null;
            JSONObject j = new JSONObject(r.body);
            double bid = num(j.opt("bid")), ask = num(j.opt("ask")), last = num(j.opt("last")), prev = num(j.opt("close"));
            if (!(last > 0)) last = bid > 0 && ask > 0 ? (bid + ask) / 2 : Double.NaN;
            return last > 0 ? new double[]{last, prev} : null;
        } catch (Exception e) {
            return null;
        }
    }

    private static void refreshQuotes(Context ctx) throws Exception {
        JSONObject d = new JSONObject(WidgetData.read(ctx));
        JSONArray hold = WidgetDepot.realPart(d).optJSONArray("holdings");
        if (hold == null || hold.length() == 0) return;
        // On a holiday Tradegate still answers with the last trading day's change: keep what the app saved
        JSONArray holidays = d.optJSONArray("holidays");
        String today = new SimpleDateFormat("yyyy-MM-dd", Locale.US).format(new Date());
        for (int i = 0; holidays != null && i < holidays.length(); i++) if (today.equals(holidays.optString(i))) return;
        ExecutorService ex = Executors.newFixedThreadPool(4);
        List<Future<double[]>> fs = new ArrayList<>();
        for (int i = 0; i < hold.length(); i++) {
            final String isin = hold.getJSONObject(i).optString("isin");
            fs.add(ex.submit(() -> isin.length() == 12 ? tradegate(isin) : null));
        }
        ex.shutdown();
        ex.awaitTermination(8, TimeUnit.SECONDS);
        Map<String, double[]> quotes = new HashMap<>();
        for (int i = 0; i < hold.length(); i++) {
            double[] q = fs.get(i).isDone() ? fs.get(i).get() : null;
            if (q != null) quotes.put(hold.getJSONObject(i).optString("isin"), q);
        }
        if (priced(ctx, quotes)) renderAll(ctx);
    }

    /** Puts the prices into what is saved now: the app may have saved other holdings or depots while they were fetched. */
    static synchronized boolean priced(Context ctx, Map<String, double[]> quotes) throws JSONException {
        JSONObject d = new JSONObject(WidgetData.read(ctx));
        JSONObject real = WidgetDepot.realPart(d);      // the others are copies from the PC and stay as old as they are
        JSONArray hold = real.optJSONArray("holdings");
        boolean any = false;
        for (int i = 0; hold != null && i < hold.length(); i++) {
            JSONObject h = hold.getJSONObject(i);
            double[] q = quotes.get(h.optString("isin"));
            if (q == null) continue;
            h.put("price", q[0]);
            if (q[1] > 0) h.put("prev", q[1]);
            any = true;
        }
        if (!any) return false;
        real.put("at", System.currentTimeMillis());
        WidgetData.write(ctx, d.toString());
        return true;
    }

    /* ---------------------------------------------------------------- rendering */

    static void renderAll(Context ctx) { for (int id : ids(ctx)) render(ctx, id, false); }

    /** Every widget on a home screen, also one that is just being added. */
    static List<Integer> ids(Context ctx) {
        AppWidgetManager m = AppWidgetManager.getInstance(ctx);
        List<Integer> all = new ArrayList<>();
        for (WidgetDraw.Kind k : WidgetDraw.Kind.values()) for (int id : m.getAppWidgetIds(new ComponentName(ctx, k.widget))) all.add(id);
        return all;
    }

    /** Null if the number is not one of our widgets. */
    static WidgetDraw.Kind kindOf(Context ctx, int id) {
        AppWidgetProviderInfo info = AppWidgetManager.getInstance(ctx).getAppWidgetInfo(id);
        for (WidgetDraw.Kind k : WidgetDraw.Kind.values()) if (info != null && new ComponentName(ctx, k.widget).equals(info.provider)) return k;
        return null;
    }

    /**
     * turned: another view of the same widget, its list starts at the top. One at a time: a picture drawn just before the password
     * was set must not reach the home screen after the locked one.
     */
    static synchronized void render(Context ctx, int id, boolean turned) {
        WidgetDraw.Kind k = kindOf(ctx, id);
        if (k == null) return;
        AppWidgetManager m = AppWidgetManager.getInstance(ctx);
        m.updateAppWidget(id, build(ctx, k, id, m.getAppWidgetOptions(id), turned));
    }

    /** The widget for every size the home screen shows it in (upright, sideways, folded). While the app has a password: no amounts, no names. */
    static RemoteViews build(Context ctx, WidgetDraw.Kind kind, int id, Bundle options, boolean turned) {
        boolean locked = AppLock.of(ctx).on();
        List<WidgetDepot> depots = locked ? new ArrayList<>() : WidgetDepot.all(WidgetData.read(ctx));
        WidgetDraw draw = new WidgetDraw(ctx, kind, id, WidgetChoice.of(ctx, kind, id), depots, locked, Build.VERSION.SDK_INT >= 31);
        draw.turned = turned;
        if (Build.VERSION.SDK_INT >= 31) {
            List<SizeF> sizes = options.getParcelableArrayList(AppWidgetManager.OPTION_APPWIDGET_SIZES);
            Map<SizeF, RemoteViews> views = new HashMap<>();
            if (sizes != null) for (SizeF s : sizes) if (s.getWidth() > 0 && s.getHeight() > 0 && views.size() < 16) views.put(s, draw.at(s.getWidth(), s.getHeight()));
            if (!views.isEmpty()) return new RemoteViews(views);
        }
        int narrow = options.getInt(AppWidgetManager.OPTION_APPWIDGET_MIN_WIDTH), wide = options.getInt(AppWidgetManager.OPTION_APPWIDGET_MAX_WIDTH);
        int low = options.getInt(AppWidgetManager.OPTION_APPWIDGET_MIN_HEIGHT), high = options.getInt(AppWidgetManager.OPTION_APPWIDGET_MAX_HEIGHT);
        if (narrow <= 0 || low <= 0) return draw.at(kind.width, kind.height);
        return new RemoteViews(draw.at(Math.max(narrow, wide), low), draw.at(narrow, Math.max(low, high)));
    }
}
