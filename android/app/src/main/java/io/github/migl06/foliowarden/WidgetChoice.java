package io.github.migl06.foliowarden;

import android.content.Context;
import android.content.SharedPreferences;

import org.json.JSONException;
import org.json.JSONObject;

/** What the user chose for one widget: a depot and figures, and which view of the paging one is open. No names, no amounts. */
final class WidgetChoice {
    static final int VALUE = 1, TODAY = 2, TOTAL = 4, POSITIONS = 8;
    static final int VIEWS = 4;
    private static final String PREFS = "widget_choice";

    String depot;      // null: never chosen, the real one
    int shown, view;

    WidgetChoice(int shown) { this.shown = shown; }

    boolean has(int figure) { return (shown & figure) != 0; }

    private static SharedPreferences prefs(Context ctx) { return ctx.getSharedPreferences(PREFS, Context.MODE_PRIVATE); }

    /** What a widget shows without a choice, also if the saved one makes no sense. */
    static WidgetChoice of(Context ctx, WidgetDraw.Kind kind, int id) {
        WidgetChoice c = new WidgetChoice(kind.standard);
        try {
            JSONObject saved = new JSONObject(prefs(ctx).getString(String.valueOf(id), "{}"));
            String depot = saved.optString("depot", "");
            if (!depot.isEmpty()) c.depot = depot;
            int shown = saved.optInt("shown", 0) & kind.offers;
            if (shown != 0 && Integer.bitCount(shown) <= kind.most) c.shown = shown;
            c.view = Math.floorMod(saved.optInt("view", 0), VIEWS);
        } catch (JSONException ignored) { /* the standard */ }
        return c;
    }

    void save(Context ctx, int id) {
        try {
            prefs(ctx).edit().putString(String.valueOf(id), new JSONObject().putOpt("depot", depot).put("shown", shown).put("view", view).toString()).apply();
        } catch (JSONException e) {
            throw new IllegalStateException(e);
        }
    }

    static void forget(Context ctx, int[] ids) {
        SharedPreferences.Editor e = prefs(ctx).edit();
        for (int id : ids) e.remove(String.valueOf(id));
        e.apply();
    }

    /** The home screen was restored and gave the widgets new numbers; a new one can be the old one of another widget. */
    static void renumber(Context ctx, int[] before, int[] now) {
        if (before == null || now == null || before.length != now.length) return;
        String[] saved = new String[before.length];
        for (int i = 0; i < before.length; i++) saved[i] = prefs(ctx).getString(String.valueOf(before[i]), null);
        SharedPreferences.Editor e = prefs(ctx).edit();
        for (int id : before) e.remove(String.valueOf(id));
        e.apply();
        e = prefs(ctx).edit();
        for (int i = 0; i < now.length; i++) if (saved[i] != null) e.putString(String.valueOf(now[i]), saved[i]);
        e.apply();
    }
}
