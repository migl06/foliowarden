package io.github.migl06.foliowarden;

import android.app.AlarmManager;
import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.appwidget.AppWidgetProvider;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.os.Build;
import android.os.PowerManager;
import android.view.View;
import android.widget.RemoteViews;

import org.json.JSONArray;
import org.json.JSONObject;

import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Calendar;
import java.util.Collections;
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
    private static final int GREEN = 0xFF34D399, RED = 0xFFFB7185, GREY = 0xFF94A3B8;

    static void save(Context ctx, String json) {
        WidgetData.write(ctx, json);
        renderAll(ctx);
        schedule(ctx);
    }

    @Override
    public void onUpdate(Context ctx, AppWidgetManager m, int[] ids) {
        renderAll(ctx);
        schedule(ctx);
    }

    @Override
    public void onDisabled(Context ctx) {
        schedule(ctx);  // cancels the refresh once neither widget variant is on the home screen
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
        AppWidgetManager m = AppWidgetManager.getInstance(ctx);
        return m.getAppWidgetIds(new ComponentName(ctx, DepotWidget.class)).length > 0
                || m.getAppWidgetIds(new ComponentName(ctx, DepotWidgetSmall.class)).length > 0;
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
        JSONArray hold = d.optJSONArray("holdings");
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
        boolean any = false;
        for (int i = 0; i < hold.length(); i++) {
            double[] q = fs.get(i).isDone() ? fs.get(i).get() : null;
            if (q == null) continue;
            JSONObject h = hold.getJSONObject(i);
            h.put("price", q[0]);
            if (q[1] > 0) h.put("prev", q[1]);
            any = true;
        }
        if (!any) return;
        d.put("holdings", hold).put("time", new SimpleDateFormat("HH:mm", Locale.GERMANY).format(new Date()));
        WidgetData.write(ctx, d.toString());
        renderAll(ctx);
    }

    /* ---------------------------------------------------------------- rendering */

    private static int tone(double v) { return v > 0.004 ? GREEN : v < -0.004 ? RED : GREY; }

    private static int pill(double v) {
        return v > 0.004 ? R.drawable.widget_pill_up : v < -0.004 ? R.drawable.widget_pill_down : R.drawable.widget_pill_flat;
    }

    static void renderAll(Context ctx) {
        AppWidgetManager m = AppWidgetManager.getInstance(ctx);
        for (int id : m.getAppWidgetIds(new ComponentName(ctx, DepotWidget.class))) m.updateAppWidget(id, build(ctx, R.layout.widget_depot));
        for (int id : m.getAppWidgetIds(new ComponentName(ctx, DepotWidgetSmall.class))) m.updateAppWidget(id, build(ctx, R.layout.widget_depot_small));
    }

    /** No amounts, no names. Every field is set: the home screen draws over the last picture, and what is left out stays visible. */
    private static RemoteViews blank(RemoteViews v, String text, int layout) {
        v.setTextViewText(R.id.w_total, text);
        v.setTextViewText(R.id.w_time, "");
        for (int id : new int[]{R.id.w_today_pct, R.id.w_all_pct}) { v.setTextViewText(id, "–"); v.setTextColor(id, GREY); }
        for (int id : new int[]{R.id.w_today_abs, R.id.w_all_abs}) v.setTextViewText(id, "");
        for (int id : new int[]{R.id.w_today_box, R.id.w_all_box}) v.setInt(id, "setBackgroundResource", R.drawable.widget_pill_flat);
        if (layout == R.layout.widget_depot) v.setViewVisibility(R.id.w_list, View.GONE);
        return v;
    }

    /**
     * Everything is computed from the holdings, like the app's summary: today = change vs. previous close,
     * total = current value vs. purchase cost of the shares held now (unrealized gain).
     */
    static RemoteViews build(Context ctx, int layout) {
        RemoteViews v = new RemoteViews(ctx.getPackageName(), layout);
        Texts t = new Texts(ctx);
        v.setTextViewText(R.id.w_label_today, t.get("today", R.string.native_today));
        v.setTextViewText(R.id.w_label_all, t.get("total", R.string.native_total));
        if (layout == R.layout.widget_depot) {
            v.setTextViewText(R.id.w_label_position, t.get("position", R.string.native_position));
            v.setTextViewText(R.id.w_label_day, t.get("today", R.string.native_today));
            v.setTextViewText(R.id.w_label_gain, t.get("total", R.string.native_total));
        }
        Intent open = new Intent(ctx, MainActivity.class);
        open.setFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        v.setOnClickPendingIntent(R.id.w_root, PendingIntent.getActivity(ctx, 7, open, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE));
        if (AppLock.of(ctx).on()) return blank(v, t.get("locked", R.string.native_locked), layout);
        try {
            JSONObject d = new JSONObject(WidgetData.read(ctx));
            JSONArray hold = d.optJSONArray("holdings");
            if (hold == null || hold.length() == 0) throw new IllegalStateException("no data");
            double value = 0, cost = 0, day = 0;
            boolean hasCost = true;  // data saved by an older app version has no purchase prices: show "–", not 0
            List<double[]> rows = new ArrayList<>();      // value, day %, total %, index
            for (int i = 0; i < hold.length(); i++) {
                JSONObject h = hold.getJSONObject(i);
                double sh = h.optDouble("shares", 0), px = h.optDouble("price", 0), prev = h.optDouble("prev", 0), buy = h.optDouble("buy_price", 0);
                double val = sh * px;
                value += val;
                cost += sh * buy;
                if (!(buy > 0)) hasCost = false;
                if (prev > 0) day += sh * (px - prev);
                rows.add(new double[]{val, prev > 0 ? (px - prev) / prev * 100 : 0, buy > 0 ? (px - buy) / buy * 100 : 0, i});
            }
            double dayPct = value - day > 0 ? day / (value - day) * 100 : 0;
            double gain = value - cost, gainPct = cost > 0 ? gain / cost * 100 : 0;

            v.setTextViewText(R.id.w_total, t.euro(value, 2, false));
            v.setTextViewText(R.id.w_time, t.get("updated", R.string.native_updated).replace("{time}", d.optString("time", "")));
            v.setTextViewText(R.id.w_today_pct, t.percent(dayPct, 2, true));
            v.setTextColor(R.id.w_today_pct, tone(dayPct));
            v.setTextViewText(R.id.w_today_abs, t.euro(day, 2, true));
            v.setInt(R.id.w_today_box, "setBackgroundResource", pill(dayPct));
            if (hasCost) {
                v.setTextViewText(R.id.w_all_pct, t.percent(gainPct, 2, true));
                v.setTextColor(R.id.w_all_pct, tone(gainPct));
                v.setTextViewText(R.id.w_all_abs, t.euro(gain, 2, true));
                v.setInt(R.id.w_all_box, "setBackgroundResource", pill(gainPct));
            } else {
                v.setTextViewText(R.id.w_all_pct, "–");
                v.setTextColor(R.id.w_all_pct, GREY);
                v.setTextViewText(R.id.w_all_abs, t.get("open_app", R.string.native_open_app));
                v.setInt(R.id.w_all_box, "setBackgroundResource", R.drawable.widget_pill_flat);
            }

            Collections.sort(rows, (a, b) -> Double.compare(b[0], a[0]));
            if (layout == R.layout.widget_depot) {
                if (Build.VERSION.SDK_INT >= 31) {
                    v.setViewVisibility(R.id.w_list, View.VISIBLE);
                    // scrollable list of all positions (biggest first); tapping a row opens the app like the rest
                    RemoteViews.RemoteCollectionItems.Builder items = new RemoteViews.RemoteCollectionItems.Builder().setViewTypeCount(1);
                    for (double[] r : rows) {
                        RemoteViews row = new RemoteViews(ctx.getPackageName(), R.layout.widget_row);
                        row.setTextViewText(R.id.w_name, hold.getJSONObject((int) r[3]).optString("name"));
                        row.setTextViewText(R.id.w_day, t.percent(r[1], 2, true));
                        row.setTextColor(R.id.w_day, tone(r[1]));
                        boolean b = hold.getJSONObject((int) r[3]).optDouble("buy_price", 0) > 0;
                        row.setTextViewText(R.id.w_gain, b ? t.percent(r[2], 2, true) : "–");
                        row.setTextColor(R.id.w_gain, tone(r[2]));
                        row.setOnClickFillInIntent(R.id.w_row, new Intent());
                        items.addItem((long) r[3], row);
                    }
                    v.setRemoteAdapter(R.id.w_listview, items.build());
                    v.setPendingIntentTemplate(R.id.w_listview, PendingIntent.getActivity(ctx, 8, open,
                            PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_MUTABLE));
                } else {
                    v.setViewVisibility(R.id.w_list, View.GONE);  // collection items without a service need Android 12
                }
            }
        } catch (Exception e) {
            return blank(v, t.get("open_app", R.string.native_open_app), layout);
        }
        return v;
    }
}
