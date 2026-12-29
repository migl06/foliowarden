package io.github.migl06.foliowarden;

import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.graphics.Paint;
import android.graphics.Typeface;
import android.os.Build;
import android.util.TypedValue;
import android.view.View;
import android.widget.RemoteViews;

import androidx.annotation.RequiresApi;

import java.util.HashMap;
import java.util.HashSet;
import java.util.Map;
import java.util.Set;
import java.util.function.BooleanSupplier;

/**
 * Draws a widget for a given size. A home screen cuts off what has no room, so the texts are measured first: from the richest
 * arrangement to the poorest the first one that fits is taken, and an amount gets shorter (no cents, then rounded) but is never cut.
 * The paddings and margins used here are those of the layouts.
 */
final class WidgetDraw {
    /** Every widget: its class (never rename one, it would vanish from the home screens), and its size in dp until the home screen tells it. */
    enum Kind {
        LARGE(DepotWidget.class, 250, 200), SMALL(DepotWidgetSmall.class, 110, 110),
        BAR(DepotWidgetBar.class, 250, 40), MINI(DepotWidgetMini.class, 110, 40), COLUMN(DepotWidgetColumn.class, 40, 110);

        final Class<? extends DepotWidget> widget;
        final int width, height;
        Kind(Class<? extends DepotWidget> widget, int width, int height) { this.widget = widget; this.width = width; this.height = height; }
    }

    private static final int GREEN = 0xFF34D399, RED = 0xFFFB7185, GREY = 0xFF94A3B8, WHITE = 0xFFF8FAFC;
    private static final float ANY = Float.MAX_VALUE, LEAST_DP = 10;      // no text gets smaller than that by shrinking
    private static final float[] SCALES = {1, .92f, .85f, .78f, .7f, .6f, .5f, .4f};
    private static final int[] TEXTS = {R.id.w_total, R.id.w_unit, R.id.w_app, R.id.w_time, R.id.w_label_today, R.id.w_today_pct, R.id.w_today_abs,
            R.id.w_label_all, R.id.w_all_pct, R.id.w_all_abs};
    private static final int[] PARTS = {R.id.w_head, R.id.w_today_box, R.id.w_all_box, R.id.w_list, R.id.w_lock};

    private static final class Line {
        String text;
        float px, width, height;
    }

    private final Context ctx;
    private final Texts t;
    private final Kind kind;
    private final WidgetDepot d;
    private final boolean locked;
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);

    private float width, height, scale;                                   // of the size being drawn, in px
    private final Map<Integer, Line> lines = new HashMap<>();             // what this arrangement shows
    private final Set<Integer> parts = new HashSet<>();
    private int digits;                                                   // of the percentages in the list
    private float dayWidth, gainWidth;

    /** depot: null if there is none to show. */
    WidgetDraw(Context ctx, Kind kind, WidgetDepot depot, boolean locked) {
        this.ctx = ctx;
        this.kind = kind;
        this.d = locked ? null : depot;
        this.locked = locked;
        t = new Texts(ctx);
    }

    RemoteViews at(float widthDp, float heightDp) {
        width = dp(widthDp);
        height = dp(heightDp);
        if (d == null) return message(locked ? t.get("locked", R.string.native_locked) : t.get("open_app", R.string.native_open_app));
        switch (kind) {
            case LARGE: return large();
            case SMALL: return small();
            case BAR: return bar();
            case MINI: return mini();
            default: return column();
        }
    }

    /* ---------------------------------------------------------------- measuring */

    private float dp(float v) { return v * ctx.getResources().getDisplayMetrics().density; }

    private float sp(float v) { return TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_SP, v, ctx.getResources().getDisplayMetrics()); }

    private Line measured(String text, float px, boolean bold) {
        paint.setTextSize(px);
        paint.setTypeface(bold ? Typeface.DEFAULT_BOLD : Typeface.DEFAULT);
        Line l = new Line();
        l.text = text;
        l.px = px;
        String[] rows = text.split("\n");
        for (String row : rows) l.width = Math.max(l.width, (float) Math.ceil(paint.measureText(row)) + 2);
        Paint.FontMetricsInt m = paint.getFontMetricsInt();
        l.height = rows.length * (m.descent - m.ascent + 1);
        return l;
    }

    /** Puts the first of the texts that fits; it may get a little smaller for that. False if none does. */
    private boolean put(int id, float room, float sp, boolean bold, String... texts) {
        float full = sp(sp), least = Math.min(full, dp(LEAST_DP));
        for (String text : texts) for (float own : new float[]{1, .9f, .8f}) {
            Line l = measured(text, Math.max(least, full * scale * own), bold);
            if (l.width <= room) { lines.put(id, l); return true; }
        }
        return false;
    }

    private float wide(int id) { Line l = lines.get(id); return l == null ? 0 : l.width; }

    private float high(int id) { Line l = lines.get(id); return l == null ? 0 : l.height; }

    /** Tries an arrangement, smaller and smaller down to `least`. */
    private boolean fits(float least, BooleanSupplier arrangement) {
        for (float s : SCALES) {
            if (s < least) break;
            scale = s;
            lines.clear();
            parts.clear();
            if (arrangement.getAsBoolean()) return true;
        }
        return false;
    }

    /* ---------------------------------------------------------------- texts */

    /** precision 0: with cents, 1: whole euros, 2: rounded, 3: rounded harder */
    private String euro(double v, int precision, boolean sign) {
        return precision < 2 ? t.euro(v, precision == 0 ? 2 : 0, sign) : t.euroRounded(v, precision == 2 ? 3 : 2, sign);
    }

    private String[] euros(double v, boolean sign) { return new String[]{euro(v, 0, sign), euro(v, 1, sign), euro(v, 2, sign), euro(v, 3, sign)}; }

    /** Label, percent and amount of today or in total, as far as wanted. */
    private boolean figures(boolean today, float room, float percentSp, boolean label, boolean amount) {
        double v = today ? d.day : d.total;
        parts.add(today ? R.id.w_today_box : R.id.w_all_box);
        return (!label || put(today ? R.id.w_label_today : R.id.w_label_all, room, 10, false, today ? t.get("today", R.string.native_today) : t.get("total", R.string.native_total)))
                && put(today ? R.id.w_today_pct : R.id.w_all_pct, room, percentSp, true, t.percentShort(today ? d.dayPct : d.totalPct, 2))
                && (!amount || Double.isNaN(v) || put(today ? R.id.w_today_abs : R.id.w_all_abs, room, 11, false, euros(v, true)));
    }

    /* ---------------------------------------------------------------- the widgets */

    private RemoteViews bar() {
        if (fits(.92f, () -> bar(true, 0)) || fits(.7f, () -> bar(false, 0)) || fits(.7f, () -> bar(false, 1)) || fits(.4f, () -> bar(false, 2))) return views(R.layout.widget_bar);
        return mini();      // too narrow for one line: two lines, without the total
    }

    private boolean bar(boolean amounts, int precision) {
        float room = width - dp(28), high = height - dp(8);
        if (!figures(true, ANY, 14, true, amounts) || !figures(false, ANY, 14, true, amounts)) return false;
        for (int[] c : new int[][]{{R.id.w_label_today, R.id.w_today_pct, R.id.w_today_abs}, {R.id.w_label_all, R.id.w_all_pct, R.id.w_all_abs}}) {
            float amount = wide(c[2]);
            room -= dp(14) + Math.max(wide(c[0]), wide(c[1]) + (amount > 0 ? dp(6) + amount : 0));
            if (high(c[0]) + Math.max(high(c[1]), high(c[2])) > high) return false;
        }
        return put(R.id.w_total, room, 18, true, euro(d.value, precision, false)) && high(R.id.w_total) <= high;
    }

    private RemoteViews mini() {
        boolean ok = fits(.92f, () -> mini(true, true, 0));
        for (int p = 0; p < 2 && !ok; p++) {
            int precision = p;
            ok = fits(.7f, () -> mini(true, false, precision)) || fits(.7f, () -> mini(false, false, precision));
        }
        for (int p = 0; p < 4 && !ok; p++) {
            int precision = p;
            ok = fits(.4f, () -> mini(true, false, precision)) || fits(.4f, () -> mini(false, false, precision));
        }
        if (!ok) onlyValue(dp(20), dp(8));
        return views(R.layout.widget_mini);
    }

    private boolean mini(boolean label, boolean amount, int precision) {
        float room = width - dp(20);
        if (!put(R.id.w_total, room, 17, true, euro(d.value, precision, false)) || !figures(true, ANY, 12, label, amount)) return false;
        float a = wide(R.id.w_today_abs);
        return wide(R.id.w_label_today) + (label ? dp(5) : 0) + wide(R.id.w_today_pct) + (a > 0 ? dp(6) + a : 0) <= room
                && high(R.id.w_total) + dp(2) + Math.max(high(R.id.w_label_today), Math.max(high(R.id.w_today_pct), high(R.id.w_today_abs))) <= height - dp(8);
    }

    private RemoteViews column() {
        boolean ok = false;
        for (int p = 2; p < 4 && !ok; p++) {
            int precision = p;
            ok = fits(.7f, () -> column(true, true, precision)) || fits(.7f, () -> column(true, false, precision));
        }
        if (!ok && !fits(.4f, () -> column(true, false, 3)) && !fits(.4f, () -> column(false, false, 3))) onlyValue(dp(4), dp(16));
        return views(R.layout.widget_column);
    }

    /** The unit goes below the number where the language puts a space between them. */
    private boolean column(boolean today, boolean label, int precision) {
        float room = width - dp(4);
        String value = euro(d.value, precision, false);
        int end = value.length();
        while (end > 0 && !Character.isDigit(value.charAt(end - 1))) end--;
        boolean two = end < value.length() && Character.isSpaceChar(value.charAt(end));
        String unit = two ? value.substring(end + 1) : "", word = unit.replace("€", "").trim();      // the word matters more than the currency
        if (today) parts.add(R.id.w_today_box);
        if (!put(R.id.w_total, room, 18, true, two ? value.substring(0, end) : value) || two && !put(R.id.w_unit, room, 11, false, unit, word.isEmpty() ? unit : word)
                || label && !put(R.id.w_label_today, room, 10, false, t.get("today", R.string.native_today))
                || today && !put(R.id.w_today_pct, room, 12, true, t.percentShort(d.dayPct, 1))) return false;
        return high(R.id.w_total) + high(R.id.w_unit) + (today ? dp(6) : 0) + high(R.id.w_label_today) + high(R.id.w_today_pct) <= height - dp(16);
    }

    private RemoteViews small() {
        if (!fits(.92f, () -> small(true, true, true)) && !fits(.85f, () -> small(false, true, true)) && !fits(.7f, () -> small(false, false, true))
                && !fits(.7f, () -> small(false, true, false)) && !fits(.4f, () -> small(false, false, false))) onlyValue(dp(20), dp(20));
        return views(R.layout.widget_depot_small);
    }

    private boolean small(boolean head, boolean amounts, boolean total) {
        float room = width - dp(20);
        if (!top(head, room, 20) || !figures(true, room - dp(16), 15, true, amounts) || total && !figures(false, room - dp(16), 15, true, amounts)) return false;
        return topHeight(4) + boxHeight(true) + (total ? dp(4) + boxHeight(false) : 0) <= height - dp(20);
    }

    private RemoteViews large() {
        boolean list = Build.VERSION.SDK_INT >= 31 && !d.positions.isEmpty();      // collection items without a service need Android 12
        if (!(list && (fits(.85f, () -> large(true, true, true, true)) || fits(.85f, () -> large(false, true, true, true)) || fits(.7f, () -> large(false, false, true, true))))
                && !fits(.85f, () -> large(true, true, true, false)) && !fits(.7f, () -> large(false, true, true, false))
                && !fits(.7f, () -> large(false, false, true, false)) && !fits(.4f, () -> large(false, false, false, false))) onlyValue(dp(24), dp(20));
        return views(R.layout.widget_depot);
    }

    private boolean large(boolean head, boolean amounts, boolean total, boolean list) {
        float room = width - dp(24), box = (total ? (room - dp(6)) / 2 : room) - dp(16);
        if (!top(head, room, 24) || !figures(true, box, 15, true, amounts) || total && !figures(false, box, 15, true, amounts)) return false;
        float rest = height - dp(20) - topHeight(6) - Math.max(boxHeight(true), total ? boxHeight(false) : 0);
        if (!list) return rest >= 0;
        parts.add(R.id.w_list);
        float row = measured("0", sp(12), true).height + dp(7);
        return rest >= dp(12) + measured("0", sp(10), false).height + 2 * row && columns(room);
    }

    /** The widths of the two percentages in the list: as many digits as leave the names room. */
    private boolean columns(float room) {
        for (digits = 2; digits >= 0; digits--) {
            dayWidth = measured(t.get("today", R.string.native_today), sp(10), false).width;
            gainWidth = measured(t.get("total", R.string.native_total), sp(10), false).width;
            for (WidgetDepot.Position p : d.positions) {
                dayWidth = Math.max(dayWidth, measured(t.percentShort(p.dayPct, digits), sp(12), false).width);
                gainWidth = Math.max(gainWidth, measured(t.percentShort(p.totalPct, digits), sp(12), true).width);
            }
            dayWidth += dp(8);
            gainWidth += dp(8);
            if (dayWidth + gainWidth <= room * (digits > 0 ? .62f : .8f)) return true;
        }
        return false;
    }

    /** Header (name of the app, time) and depot value of the two larger widgets. */
    private boolean top(boolean head, float room, float sp) {
        if (head) {
            parts.add(R.id.w_head);
            if (!put(R.id.w_time, room, 11, false, t.get("updated", R.string.native_updated).replace("{time}", d.asOf(t)))) return false;
            put(R.id.w_app, room - wide(R.id.w_time) - dp(6), 11, true, ctx.getString(R.string.app_name));
        }
        return put(R.id.w_total, room, sp, true, euros(d.value, false));
    }

    private float topHeight(float below) {
        return (parts.contains(R.id.w_head) ? Math.max(high(R.id.w_app), high(R.id.w_time)) + dp(2) : 0) + high(R.id.w_total) + dp(below);
    }

    private float boxHeight(boolean today) {
        return dp(8) + (today ? high(R.id.w_label_today) + high(R.id.w_today_pct) + high(R.id.w_today_abs) : high(R.id.w_label_all) + high(R.id.w_all_pct) + high(R.id.w_all_abs));
    }

    private void onlyValue(float besides, float above) {
        String[] texts = {euro(d.value, 0, false), euro(d.value, 1, false), euro(d.value, 2, false), euro(d.value, 3, false), "–"};
        for (String text : texts) if (fits(.4f, () -> put(R.id.w_total, width - besides, 17, true, text) && high(R.id.w_total) <= height - above)) return;
        lines.clear();
        parts.clear();
    }

    /** Nothing of the depot: "Locked" or "Open the app", in two lines if need be, or only a lock or "–" where words have no room. */
    private RemoteViews message(String text) {
        boolean large = kind == Kind.LARGE || kind == Kind.SMALL;
        float room = width - dp(kind == Kind.BAR ? 28 : 24), high = height - dp(large ? 20 : 8);
        int half = text.lastIndexOf(' ');
        String[] texts = {text, half < 0 ? text : text.substring(0, half) + "\n" + text.substring(half + 1)};
        boolean words = false;
        for (int i = 0; i < 2 && !words && kind != Kind.COLUMN; i++) {
            String s = texts[i];
            words = fits(.4f, () -> put(R.id.w_total, room, 17, true, s) && high(R.id.w_total) <= high);
        }
        if (!words) {
            lines.clear();
            parts.clear();
            scale = 1;
            if (locked) parts.add(R.id.w_lock);
            else put(R.id.w_total, ANY, 18, true, "–");
        }
        RemoteViews v = views(!words ? R.layout.widget_column : kind == Kind.LARGE ? R.layout.widget_depot : kind == Kind.SMALL ? R.layout.widget_depot_small
                : kind == Kind.BAR ? R.layout.widget_bar : R.layout.widget_mini);
        v.setTextColor(R.id.w_total, GREY);
        v.setContentDescription(R.id.w_root, text);
        return v;
    }

    /* ---------------------------------------------------------------- output */

    private static int tone(double v) { return v > 0.004 ? GREEN : v < -0.004 ? RED : GREY; }

    /** Every field is set: the home screen draws over the last picture, and what is left out stays there. */
    private RemoteViews views(int layout) {
        RemoteViews v = new RemoteViews(ctx.getPackageName(), layout);
        for (int id : TEXTS) {
            Line l = lines.get(id);
            v.setTextViewText(id, l == null ? "" : l.text);
            v.setViewVisibility(id, l == null ? View.GONE : View.VISIBLE);
            if (l != null) v.setTextViewTextSize(id, TypedValue.COMPLEX_UNIT_PX, l.px);
        }
        for (int id : PARTS) v.setViewVisibility(id, parts.contains(id) ? View.VISIBLE : View.GONE);
        Line total = lines.get(R.id.w_total);
        v.setInt(R.id.w_total, "setMaxLines", total != null && total.text.contains("\n") ? 2 : 1);
        v.setTextColor(R.id.w_total, WHITE);
        v.setTextColor(R.id.w_today_pct, d == null ? GREY : tone(d.dayPct));
        v.setTextColor(R.id.w_all_pct, d == null ? GREY : tone(d.totalPct));
        v.setContentDescription(R.id.w_root, null);
        Intent open = new Intent(ctx, MainActivity.class);
        open.setFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        v.setOnClickPendingIntent(R.id.w_root, PendingIntent.getActivity(ctx, 7, open, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE));
        if (layout == R.layout.widget_depot && Build.VERSION.SDK_INT >= 31) list(v, open);
        return v;
    }

    /** Scrollable list of all positions, biggest first; tapping a row opens the app like the rest. Empty if it is not shown. */
    @RequiresApi(31)
    private void list(RemoteViews v, Intent open) {
        RemoteViews.RemoteCollectionItems.Builder items = new RemoteViews.RemoteCollectionItems.Builder().setViewTypeCount(1);
        if (parts.contains(R.id.w_list)) {
            String position = t.get("position", R.string.native_position);
            boolean room = measured(position, sp(10), false).width <= width - dp(28) - dayWidth - gainWidth;
            v.setTextViewText(R.id.w_label_position, room ? position : "");
            v.setTextViewText(R.id.w_label_day, t.get("today", R.string.native_today));
            v.setTextViewText(R.id.w_label_gain, t.get("total", R.string.native_total));
            v.setViewLayoutWidth(R.id.w_label_day, dayWidth, TypedValue.COMPLEX_UNIT_PX);
            v.setViewLayoutWidth(R.id.w_label_gain, gainWidth, TypedValue.COMPLEX_UNIT_PX);
            for (int i = 0; i < d.positions.size(); i++) {
                WidgetDepot.Position p = d.positions.get(i);
                RemoteViews row = new RemoteViews(ctx.getPackageName(), R.layout.widget_row);
                row.setTextViewText(R.id.w_name, p.name);
                row.setTextViewText(R.id.w_day, t.percentShort(p.dayPct, digits));
                row.setTextColor(R.id.w_day, tone(p.dayPct));
                row.setTextViewText(R.id.w_gain, t.percentShort(p.totalPct, digits));
                row.setTextColor(R.id.w_gain, tone(p.totalPct));
                row.setViewLayoutWidth(R.id.w_day, dayWidth, TypedValue.COMPLEX_UNIT_PX);
                row.setViewLayoutWidth(R.id.w_gain, gainWidth, TypedValue.COMPLEX_UNIT_PX);
                row.setOnClickFillInIntent(R.id.w_row, new Intent());
                items.addItem(i, row);
            }
        }
        v.setRemoteAdapter(R.id.w_listview, items.build());
        v.setPendingIntentTemplate(R.id.w_listview, PendingIntent.getActivity(ctx, 8, open, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_MUTABLE));
    }
}
