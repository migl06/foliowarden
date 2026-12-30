package io.github.migl06.foliowarden;

import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.graphics.Paint;
import android.graphics.Typeface;
import android.text.SpannableString;
import android.text.Spanned;
import android.text.style.ForegroundColorSpan;
import android.util.TypedValue;
import android.view.View;
import android.widget.RemoteViews;

import androidx.annotation.RequiresApi;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.BooleanSupplier;

import static io.github.migl06.foliowarden.WidgetChoice.POSITIONS;
import static io.github.migl06.foliowarden.WidgetChoice.TODAY;
import static io.github.migl06.foliowarden.WidgetChoice.TOTAL;
import static io.github.migl06.foliowarden.WidgetChoice.VALUE;

/**
 * Draws a widget for a given size. A home screen cuts off what has no room, so the texts are measured first: from the richest
 * arrangement to the poorest the first one that fits is taken, and an amount gets shorter (no cents, then rounded) but is never cut.
 * The paddings and margins used here are those of the layouts.
 */
final class WidgetDraw {
    /**
     * Every widget: its class (never rename one, it would vanish from the home screens), its size in dp until the home screen tells it,
     * the figures to choose from, how many of them fit at once, and those shown without a choice.
     */
    enum Kind {
        LARGE(DepotWidget.class, 250, 200, VALUE | TODAY | TOTAL | POSITIONS, 4, VALUE | TODAY | TOTAL | POSITIONS),
        SMALL(DepotWidgetSmall.class, 110, 110, VALUE | TODAY | TOTAL, 3, VALUE | TODAY | TOTAL),
        BAR(DepotWidgetBar.class, 250, 40, VALUE | TODAY | TOTAL, 3, VALUE | TODAY | TOTAL),
        MINI(DepotWidgetMini.class, 110, 40, VALUE | TODAY | TOTAL, 2, VALUE | TODAY),
        COLUMN(DepotWidgetColumn.class, 40, 110, VALUE | TODAY | TOTAL, 2, VALUE | TODAY),
        OVERVIEW(DepotWidgetOverview.class, 250, 110, VALUE | TODAY | TOTAL, 3, VALUE | TODAY | TOTAL),
        PAGES(DepotWidgetPages.class, 250, 200, VALUE | TODAY | TOTAL, 3, VALUE | TODAY | TOTAL);

        final Class<? extends DepotWidget> widget;
        final int width, height, offers, most, standard;
        Kind(Class<? extends DepotWidget> widget, int width, int height, int offers, int most, int standard) {
            this.widget = widget;
            this.width = width;
            this.height = height;
            this.offers = offers;
            this.most = most;
            this.standard = standard;
        }
    }

    private static final int GREEN = 0xFF34D399, RED = 0xFFFB7185, GREY = 0xFF94A3B8, WHITE = 0xFFF8FAFC, SKY = 0xFF38BDF8, AMBER = 0xFFFBBF24;
    private static final float ANY = Float.MAX_VALUE, LEAST_DP = 10;      // no text gets smaller than that by shrinking
    private static final float[] SCALES = {1, .92f, .85f, .78f, .7f, .6f, .5f, .4f};
    private static final float[] ROW_SCALES = {1, .85f, .72f, .6f, .5f};
    private static final int[] TEXTS = {R.id.w_total, R.id.w_unit, R.id.w_app, R.id.w_time, R.id.w_label_today, R.id.w_today_pct, R.id.w_today_abs,
            R.id.w_label_all, R.id.w_all_pct, R.id.w_all_abs, R.id.w_tag, R.id.w_title, R.id.w_sub};
    private static final int[] PARTS = {R.id.w_head, R.id.w_left, R.id.w_today_box, R.id.w_all_box, R.id.w_list, R.id.w_lock};
    /** The two places for a figure: box, label, percent, amount. With "today" left out the total takes the first. */
    private static final int[][] PLACES = {{R.id.w_today_box, R.id.w_label_today, R.id.w_today_pct, R.id.w_today_abs}, {R.id.w_all_box, R.id.w_label_all, R.id.w_all_pct, R.id.w_all_abs}};
    private static final int NAV_DP = 44, MOVERS = 5;
    private static final int MOST_ROWS = 100;      // a widget is one message to the home screen, and those have a limit

    private static final class Line {
        String text;
        float px, width, height;
    }

    /** One row of a list: a heading, a position (a) or a depot. */
    private static final class Row {
        String title, name;
        double day = Double.NaN, total = Double.NaN;
        WidgetDepot depot;
    }

    private final Context ctx;
    private final Texts t;
    private final Kind kind;
    private final int id;
    private final WidgetChoice choice;
    private final List<WidgetDepot> all;
    private final WidgetDepot d;                                          // the chosen one; null without data
    private final boolean locked, scrolls;
    private final int[] figs;                                             // TODAY and TOTAL as far as chosen
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    boolean turned;

    private float width, height, scale;                                   // of the size being drawn, in px
    private final Map<Integer, Line> lines = new HashMap<>(), kept = new HashMap<>();      // what this arrangement shows; what every one shows
    private final Set<Integer> parts = new HashSet<>();

    // of the list
    private List<Row> rows = new ArrayList<>();
    private int[] columns = {};
    private final float[] columnWidth = new float[2];
    private float rowScale;
    private int digits, amounts, values, room;                            // precisions; amounts -1: none. room: rows without scrolling
    private boolean labels, when, shortKind;

    /** Without depots there is nothing to show. scrolls: false before Android 12, where a list would need a service. */
    WidgetDraw(Context ctx, Kind kind, int id, WidgetChoice choice, List<WidgetDepot> all, boolean locked, boolean scrolls) {
        this.ctx = ctx;
        this.kind = kind;
        this.id = id;
        this.choice = choice;
        this.all = locked ? new ArrayList<>() : all;
        this.locked = locked;
        this.scrolls = scrolls;
        d = WidgetDepot.find(this.all, choice.depot == null ? WidgetDepot.REAL : choice.depot);
        figs = choice.has(TODAY) ? choice.has(TOTAL) ? new int[]{TODAY, TOTAL} : new int[]{TODAY} : choice.has(TOTAL) ? new int[]{TOTAL} : new int[0];
        t = new Texts(ctx);
    }

    RemoteViews at(float widthDp, float heightDp) {
        width = dp(widthDp);
        height = dp(heightDp);
        rows = new ArrayList<>();
        kept.clear();
        if (locked) return message(t.get("locked", R.string.native_locked));
        if (all.isEmpty() || d == null && choice.depot == null && kind != Kind.OVERVIEW && kind != Kind.PAGES) return message(t.get("open_app", R.string.native_open_app));
        if (kind == Kind.OVERVIEW) return overview();
        if (kind == Kind.PAGES) return pages();
        if (d == null) return message(gone());
        switch (kind) {
            case LARGE: return large();
            case SMALL: return small();
            case BAR: return bar();
            case MINI: return mini();
            default: return column();
        }
    }

    private String gone() { return t.get("depot_gone", R.string.native_depot_gone); }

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

    private void reset() {
        lines.clear();
        lines.putAll(kept);
        parts.clear();
    }

    /** Tries an arrangement, smaller and smaller down to `least`. */
    private boolean fits(float least, BooleanSupplier arrangement) {
        for (float s : SCALES) {
            if (s < least) break;
            scale = s;
            reset();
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

    private String label(int figure) { return figure == TODAY ? t.get("today", R.string.native_today) : t.get("total", R.string.native_total); }

    /** Label, percent and amount of the first or second chosen figure, as far as wanted. */
    private boolean figure(int place, float room, float percentSp, boolean label, boolean amount, int digits) {
        int[] ids = PLACES[place];
        boolean today = figs[place] == TODAY;
        double v = today ? d.day : d.total;
        parts.add(ids[0]);
        return (!label || put(ids[1], room, 10, false, label(figs[place])))
                && put(ids[2], room, percentSp, true, t.percentShort(today ? d.dayPct : d.totalPct, digits))
                && (!amount || Double.isNaN(v) || put(ids[3], room, 11, false, euros(v, true)));
    }

    private String kindWord(WidgetDepot d, boolean brief) {
        return !d.simulation ? t.get("real", R.string.native_real) : brief ? "SIM" : t.get("simulation", R.string.native_simulation);
    }

    private static String title(WidgetDepot d, String kind) { return d.name.isEmpty() ? kind : d.name + " · " + kind; }

    /** Another depot than the real one says which it is. */
    private boolean named() { return d.simulation || !WidgetDepot.REAL.equals(d.id); }

    private String[] names() {
        if (!d.simulation) return new String[]{d.name};
        String word = kindWord(d, false), brief = kindWord(d, true);
        return new String[]{title(d, word), title(d, brief), word, brief};
    }

    /** Which depot it is, as far as there is room; a simulation always says that it is one. */
    private boolean tag(float room) { return !named() || put(R.id.w_tag, room, 10, false, names()) || !d.simulation; }

    /* ---------------------------------------------------------------- the widgets */

    private RemoteViews bar() {
        if (fits(.92f, () -> bar(true, 0)) || fits(.7f, () -> bar(false, 0)) || fits(.7f, () -> bar(false, 1)) || fits(.4f, () -> bar(false, 2))) return views(R.layout.widget_bar);
        return mini();      // too narrow for one line: two lines, without the total
    }

    private boolean bar(boolean amounts, int precision) {
        float room = width - dp(28), high = height - dp(8);
        for (int i = 0; i < figs.length; i++) {
            if (!figure(i, ANY, 14, true, amounts, 2)) return false;
            int[] p = PLACES[i];
            float amount = wide(p[3]);
            room -= dp(14) + Math.max(wide(p[1]), wide(p[2]) + (amount > 0 ? dp(6) + amount : 0));
            if (high(p[1]) + Math.max(high(p[2]), high(p[3])) > high) return false;
        }
        if (choice.has(VALUE) || named()) parts.add(R.id.w_left);
        return room >= 0 && (!choice.has(VALUE) || put(R.id.w_total, room, 18, true, euro(d.value, precision, false))) && tag(room) && high(R.id.w_tag) + high(R.id.w_total) <= high;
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

    /** Two lines: the value and a figure, or two figures. */
    private boolean mini(boolean label, boolean amount, int precision) {
        boolean value = choice.has(VALUE);
        int n = value ? Math.min(1, figs.length) : figs.length;
        float room = width - dp(20);
        if (value && !put(R.id.w_total, room, 17, true, euro(d.value, precision, false))) return false;
        float high = high(R.id.w_total);
        for (int i = 0; i < n || i == 0; i++) {
            int[] p = PLACES[i];
            if (i < n && !figure(i, ANY, value ? 12 : n == 1 ? 15 : 13, label, amount, 2)) return false;
            float a = wide(p[3]), line = i == n ? 0 : wide(p[1]) + (label ? dp(5) : 0) + wide(p[2]) + (a > 0 ? dp(6) + a : 0);
            if (line > room || i == 0 && !tag(room - line - dp(6))) return false;
            high += dp(2) + Math.max(Math.max(high(p[1]), i == 0 ? high(R.id.w_tag) : 0), Math.max(high(p[2]), high(p[3])));
        }
        return high <= height - dp(8);
    }

    private RemoteViews column() {
        boolean ok = false;
        for (int p = 2; p < 4 && !ok; p++) {
            int precision = p;
            ok = fits(.7f, () -> column(true, true, precision)) || fits(.7f, () -> column(true, false, precision));
        }
        if (!ok && !fits(.4f, () -> column(true, false, 3)) && !(choice.has(VALUE) && fits(.4f, () -> column(false, false, 3)))) onlyValue(dp(4), dp(16));
        return views(R.layout.widget_column);
    }

    /** The unit goes below the number where the language puts a space between them. */
    private boolean column(boolean figures, boolean label, int precision) {
        float room = width - dp(4);
        if (d.simulation && !tag(room)) return false;
        if (choice.has(VALUE)) {
            String value = euro(d.value, precision, false);
            int end = value.length();
            while (end > 0 && !Character.isDigit(value.charAt(end - 1))) end--;
            boolean two = end < value.length() && Character.isSpaceChar(value.charAt(end));
            String unit = two ? value.substring(end + 1) : "", word = unit.replace("€", "").trim();      // the word matters more than the currency
            if (!put(R.id.w_total, room, 18, true, two ? value.substring(0, end) : value) || two && !put(R.id.w_unit, room, 11, false, unit, word.isEmpty() ? unit : word)) return false;
        }
        float high = high(R.id.w_tag) + high(R.id.w_total) + high(R.id.w_unit);
        for (int i = 0; figures && i < (choice.has(VALUE) ? Math.min(1, figs.length) : figs.length); i++) {
            if (!figure(i, room, 12, label, false, 1)) return false;
            high += dp(6) + high(PLACES[i][1]) + high(PLACES[i][2]);
        }
        return high <= height - dp(16);
    }

    private RemoteViews small() {
        if (!fits(.92f, () -> small(true, true, 2)) && !fits(.85f, () -> small(false, true, 2)) && !fits(.7f, () -> small(false, false, 2))
                && !fits(.7f, () -> small(false, true, 1)) && !fits(.4f, () -> small(false, false, 1))) onlyValue(dp(20), dp(20));
        return views(R.layout.widget_depot_small);
    }

    private boolean small(boolean head, boolean amounts, int most) {
        float room = width - dp(20);
        if (!top(head, room, 20)) return false;
        float high = topHeight(4);
        for (int i = 0; i < Math.min(most, figs.length); i++) {
            if (!figure(i, room - dp(16), 15, true, amounts, 2)) return false;
            high += (i > 0 ? dp(4) : 0) + boxHeight(i);
        }
        return high <= height - dp(20);
    }

    private RemoteViews large() {
        boolean list = choice.has(POSITIONS);
        if (list) positions();
        if (list && d.positions.isEmpty() && choice.shown == POSITIONS) return message(t.get("no_positions", R.string.native_no_positions));
        list = list && !d.positions.isEmpty();
        if (!(list && (fits(.85f, () -> large(true, true, 2, true)) || fits(.85f, () -> large(false, true, 2, true)) || fits(.7f, () -> large(false, false, 2, true))))) figuresOnly();
        return views(R.layout.widget_depot);
    }

    private void figuresOnly() {
        if (choice.shown == POSITIONS || !fits(.85f, () -> large(true, true, 2, false)) && !fits(.7f, () -> large(false, true, 2, false))
                && !fits(.7f, () -> large(false, false, 2, false)) && !fits(.4f, () -> large(false, false, 1, false))) onlyValue(dp(24), dp(20));
    }

    private boolean large(boolean head, boolean amounts, int most, boolean list) {
        int n = Math.min(most, figs.length);
        float room = width - dp(24), box = (n == 2 ? (room - dp(6)) / 2 : room) - dp(16), boxes = 0;
        if (kind != Kind.PAGES ? !top(head, room, 24) : choice.has(VALUE) && !put(R.id.w_total, room, 24, true, euros(d.value, false))) return false;
        for (int i = 0; i < n; i++) {
            if (!figure(i, box, 15, true, amounts, 2)) return false;
            boxes = Math.max(boxes, boxHeight(i));
        }
        float rest = height - dp(20) - topHeight(6) - boxes;
        return list ? listFits(rest, 2, false) : rest >= 0;
    }

    /** Header (name of the app or of the depot, time) and depot value of the two larger widgets. */
    private boolean top(boolean head, float room, float sp) {
        if (head || d.simulation) {
            parts.add(R.id.w_head);
            String asOf = d.asOf(t), time = t.get("updated", R.string.native_updated).replace("{time}", asOf);
            boolean ok = false;
            if (!named()) {
                if (!put(R.id.w_time, room, 11, false, time)) return false;
                ok = put(R.id.w_app, room - wide(R.id.w_time) - dp(6), 11, true, ctx.getString(R.string.app_name));
            } else {
                String[] names = names();
                for (int name = 0; name < names.length && !ok; name++) for (String when : head ? new String[]{time, asOf} : new String[]{""}) {
                    lines.remove(R.id.w_time);
                    ok = (when.isEmpty() || put(R.id.w_time, room, 11, false, when)) && put(R.id.w_app, room - wide(R.id.w_time) - dp(6), 11, true, names[name]);
                    if (ok) break;
                }
            }
            if (!ok && d.simulation) return false;
        }
        return !choice.has(VALUE) || put(R.id.w_total, room, sp, true, euros(d.value, false));
    }

    private float topHeight(float below) {
        return (parts.contains(R.id.w_head) ? Math.max(high(R.id.w_app), high(R.id.w_time)) + dp(2) : 0) + (high(R.id.w_total) > 0 ? high(R.id.w_total) + dp(below) : 0);
    }

    private float boxHeight(int place) { return dp(8) + high(PLACES[place][1]) + high(PLACES[place][2]) + high(PLACES[place][3]); }

    /** The most important number alone, or "–". */
    private void onlyValue(float besides, float above) {
        List<String> texts = new ArrayList<>();
        if (choice.has(VALUE)) for (String s : euros(d.value, false)) texts.add(s);
        else for (int f : figs) if (!Double.isNaN(f == TODAY ? d.dayPct : d.totalPct)) texts.add(t.percentShort(f == TODAY ? d.dayPct : d.totalPct, 1));
        texts.add("–");
        for (String text : texts) if (fits(.4f, () -> put(R.id.w_total, width - besides, 17, true, text) && high(R.id.w_total) <= height - above)) return;
        reset();
    }

    /* ---------------------------------------------------------------- lists */

    private RemoteViews overview() {
        depots();
        if (!rowsFit(height - dp(20), true)) return message("–");
        return views(R.layout.widget_overview);
    }

    private RemoteViews pages() {
        String[] titles = {ctx.getString(R.string.app_name), t.get("positions", R.string.native_positions), t.get("movers", R.string.native_movers), t.get("all_depots", R.string.native_all_depots)};
        String[] brief = {"", "", label(TODAY), t.get("depot", R.string.native_depot)};
        boolean everything = choice.view == 3;
        fits(.4f, () -> {
            float room = width - dp(96);
            boolean title = put(R.id.w_title, room, 13, true, titles[choice.view], brief[choice.view]);
            if (everything || d == null) return title && high(R.id.w_title) <= dp(NAV_DP);
            String asOf = d.asOf(t);
            List<String> sub = new ArrayList<>();
            for (String name : named() ? names() : new String[]{t.get("updated", R.string.native_updated).replace("{time}", asOf)}) {
                if (named()) sub.add(name + " · " + asOf);
                sub.add(name);
            }
            return (put(R.id.w_sub, room, 10, false, sub.toArray(new String[0])) || !d.simulation) && title && high(R.id.w_title) + high(R.id.w_sub) <= dp(NAV_DP);
        });
        for (int i : new int[]{R.id.w_title, R.id.w_sub}) if (lines.containsKey(i)) kept.put(i, lines.get(i));
        height -= dp(NAV_DP - 10);      // what is left has a padding below only
        if (everything) depots();
        else if (d == null) return note(gone());
        else if (choice.view == 0) {
            figuresOnly();
            return views(R.layout.widget_pages);
        } else if (choice.view == 1) positions();
        else movers();
        // today is not known in a copy of an earlier day, that is not "no changes"
        if (rows.isEmpty()) return note(choice.view == 1 ? t.get("no_positions", R.string.native_no_positions) : Double.isNaN(d.day) && Double.isNaN(d.dayPct) ? "–" : t.get("no_movers", R.string.native_no_movers));
        if (!rowsFit(height - dp(20), everything)) return note("–");
        return views(R.layout.widget_pages);
    }

    private static Row row(WidgetDepot.Position p) {
        Row r = new Row();
        r.name = p.name;
        r.day = p.dayPct;
        r.total = p.totalPct;
        return r;
    }

    private Row heading(String text) {
        Row r = new Row();
        r.title = text;
        return r;
    }

    private void positions() {
        columns = figs.length == 0 ? new int[]{TODAY, TOTAL} : figs;
        for (WidgetDepot.Position p : d.positions) if (rows.size() < MOST_ROWS) rows.add(row(p));
    }

    private void movers() {
        columns = new int[]{TODAY};
        movers(MOVERS, MOVERS, true);
    }

    private void movers(int ups, int downs, boolean headings) {
        rows = new ArrayList<>();
        for (boolean up : new boolean[]{true, false}) {
            List<WidgetDepot.Position> list = d.movers(up);
            int most = Math.min(list.size(), up ? ups : downs);
            if (headings && most > 0) rows.add(heading(up ? t.get("gainers", R.string.native_gainers) : t.get("losers", R.string.native_losers)));
            for (int i = 0; i < most; i++) rows.add(row(list.get(i)));
        }
    }

    /** Without scrolling: as many gainers as losers, not five gainers and nothing else. */
    private void moversIn(int places) {
        int ups = Math.min(MOVERS, d.movers(true).size()), downs = Math.min(MOVERS, d.movers(false).size());
        int headings = (ups > 0 ? 1 : 0) + (downs > 0 ? 1 : 0);
        boolean shown = places >= 2 * headings;
        int free = shown ? places - headings : places;
        while (ups + downs > free) if (downs >= ups) downs--; else ups--;
        movers(ups, downs, shown);
    }

    private void depots() {
        columns = figs;
        for (WidgetDepot d : all) {
            if (rows.size() >= MOST_ROWS) break;
            Row r = new Row();
            r.name = d.name.isEmpty() ? ctx.getString(R.string.app_name) : d.name;
            r.day = d.dayPct;
            r.total = d.totalPct;
            r.depot = d;
            rows.add(r);
        }
    }

    /** Finds the size of the texts and how exact the numbers are, so that names keep room and at least some rows fit. */
    private boolean listFits(float rest, int least, boolean depots) {
        parts.add(R.id.w_list);
        int[][] plans = depots ? new int[][]{{2, 1, 1, 1}, {2, 2, 1, 1}, {2, -1, 1, 1}, {2, -1, 2, 1}, {1, -1, 3, 1}, {1, -1, 3, 0}, {0, -1, 3, 0}} : new int[][]{{2, -1, 0, 0}, {1, -1, 0, 0}, {0, -1, 0, 0}};
        for (float s : ROW_SCALES) for (int[] plan : plans) {
            rowScale = s;
            digits = plan[0];
            amounts = plan[1];
            when = plan[3] == 1;
            if (!columnsFit(depots, plan[2])) continue;
            for (int l = 1; l >= (least == 1 ? 0 : 1); l--) {      // the labels go last
                labels = l == 1;
                float free = rest - dp(8) - (labels ? dp(4) + rowText("0", 10, false).height : 0);
                room = (int) Math.floor(free / rowHeight(depots));
                if (room >= least) return true;
            }
        }
        return false;
    }

    /** At least one row; if two percentages leave no room for the names, only the first. */
    private boolean rowsFit(float rest, boolean depots) {
        if (fits(1, () -> listFits(rest, 1, depots))) return true;
        if (columns.length < 2) return false;
        columns = new int[]{columns[0]};
        return fits(1, () -> listFits(rest, 1, depots));
    }

    private float rowSize(float sp) { return Math.max(Math.min(sp(sp), dp(LEAST_DP)), sp(sp) * rowScale); }

    private Line rowText(String text, float sp, boolean bold) { return measured(text, rowSize(sp), bold); }

    private float rowHeight(boolean depots) {
        float percent = rowText("0", 12, true).height, below = rowText("0", 11, false).height;
        return dp(9) + (depots ? Math.max(percent, rowText("0", 10, false).height) + below : percent);
    }

    private double pct(Row r, int column) { return columns[column] == TODAY ? r.day : r.total; }

    /** "" if it is not known or there is no room for amounts. */
    private String amount(Row r, int column) {
        double v = columns[column] == TODAY ? r.depot.day : r.depot.total;
        return amounts < 0 || Double.isNaN(v) ? "" : euro(v, amounts, true);
    }

    private String valueText(Row r) {
        String word = kindWord(r.depot, shortKind);
        return choice.has(VALUE) ? euro(r.depot.value, values, false) + " · " + word : word;
    }

    private boolean columnsFit(boolean depots, int leastValue) {
        float all = width - dp(24), names = all;
        for (int c = 0; c < columns.length; c++) {
            float w = rowText(label(columns[c]), 10, false).width;
            for (Row r : rows) if (r.title == null) {
                w = Math.max(w, rowText(t.percentShort(pct(r, c), digits), 12, c == 1).width);
                if (depots) w = Math.max(w, rowText(amount(r, c), 10, false).width);
            }
            columnWidth[c] = w + dp(8);
            names -= columnWidth[c];
        }
        if (!depots) return names >= all * (digits > 0 ? .38f : .2f);
        for (values = 0; values <= leastValue; values++) for (int s = 0; s < 2; s++) {
            shortKind = s == 1;
            boolean ok = names >= dp(when ? 80 : 40);
            for (Row r : rows) ok = ok && rowText(valueText(r), 11, false).width <= names && (!when || rowText(r.depot.asOf(t), 10, false).width + dp(46) <= names);
            if (ok) return true;
        }
        return false;
    }

    /* ---------------------------------------------------------------- messages */

    /** A sentence, in two lines if need be. */
    private boolean words(String text, float room, float high, float sp) {
        int half = text.lastIndexOf(' ');
        for (String s : new String[]{text, half < 0 ? text : text.substring(0, half) + "\n" + text.substring(half + 1)})
            if (fits(.4f, () -> put(R.id.w_total, room, sp, true, s) && high(R.id.w_total) <= high)) return true;
        return false;
    }

    /** Instead of one view of the paging widget; the arrows stay. */
    private RemoteViews note(String text) {
        rows = new ArrayList<>();
        if (!words(text, width - dp(24), height - dp(20), 15)) reset();
        RemoteViews v = views(R.layout.widget_pages);
        v.setTextColor(R.id.w_total, GREY);
        return v;
    }

    /** Nothing of the depot: "Locked" or "Open the app", or only a lock or "–" where words have no room. */
    private RemoteViews message(String text) {
        boolean narrow = kind == Kind.BAR || kind == Kind.MINI;
        rows = new ArrayList<>();
        boolean words = kind != Kind.COLUMN && words(text, width - dp(kind == Kind.BAR ? 28 : 24), height - dp(narrow ? 8 : 20), 17);
        if (!words) {
            reset();
            scale = 1;
            if (locked) parts.add(R.id.w_lock);
            else put(R.id.w_total, ANY, 18, true, "–");
        }
        if (kind == Kind.BAR) parts.add(R.id.w_left);
        RemoteViews v = views(!words ? R.layout.widget_column : kind == Kind.SMALL ? R.layout.widget_depot_small
                : kind == Kind.BAR ? R.layout.widget_bar : kind == Kind.MINI ? R.layout.widget_mini : R.layout.widget_depot);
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
        boolean simulation = d != null && d.simulation;
        v.setInt(R.id.w_total, "setMaxLines", total != null && total.text.contains("\n") ? 2 : 1);
        // where not even "SIM" had room, the colour says it
        v.setTextColor(R.id.w_total, simulation && !lines.containsKey(R.id.w_tag) && !lines.containsKey(R.id.w_app) && !lines.containsKey(R.id.w_sub) ? AMBER : WHITE);
        v.setTextColor(R.id.w_tag, simulation ? AMBER : SKY);
        v.setTextColor(R.id.w_app, simulation ? AMBER : SKY);
        v.setTextColor(R.id.w_sub, simulation && choice.view < 3 ? AMBER : GREY);
        for (int i = 0; i < figs.length; i++) v.setTextColor(PLACES[i][2], d == null ? GREY : tone(figs[i] == TODAY ? d.dayPct : d.totalPct));
        v.setContentDescription(R.id.w_root, null);
        String whose = d != null && named() ? title(d, kindWord(d, false)) : null;
        v.setContentDescription(R.id.w_tag, whose);      // the whole name also where only "SIM" has room
        if (total != null) v.setContentDescription(R.id.w_total, whose != null && layout != R.layout.widget_pages && layout != R.layout.widget_overview ? whose + " " + total.text : null);
        Intent open = new Intent(ctx, MainActivity.class);
        open.setFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        v.setOnClickPendingIntent(R.id.w_root, PendingIntent.getActivity(ctx, 7, open, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE));
        if (layout == R.layout.widget_pages) {
            v.setOnClickPendingIntent(R.id.w_prev, DepotWidgetPages.turn(ctx, id, -1));
            v.setOnClickPendingIntent(R.id.w_next, DepotWidgetPages.turn(ctx, id, 1));
            v.setContentDescription(R.id.w_prev, t.get("previous_view", R.string.native_previous_view));
            v.setContentDescription(R.id.w_next, t.get("next_view", R.string.native_next_view));
        }
        if (layout == R.layout.widget_depot || layout == R.layout.widget_overview || layout == R.layout.widget_pages) list(v, open);
        return v;
    }

    /** The rows, or none if the list is not shown: old ones would stay in it. */
    private void list(RemoteViews v, Intent open) {
        boolean shown = parts.contains(R.id.w_list);
        if (shown) {
            v.setViewVisibility(R.id.w_labels, labels ? View.VISIBLE : View.GONE);
            v.setViewVisibility(R.id.w_line, labels ? View.VISIBLE : View.GONE);
            String name = rows.get(0).depot != null ? t.get("depot", R.string.native_depot) : t.get("position", R.string.native_position);
            float names = width - dp(28);
            for (int c = 0; c < columns.length; c++) names -= columnWidth[c];
            text(v, R.id.w_label_position, rowText(name, 10, false).width <= names ? name : "", 10);
            for (int c = 0; c < 2; c++) cell(v, c == 0 ? R.id.w_label_day : R.id.w_label_gain, c, c < columns.length ? label(columns[c]) : "", 10, false);
        }
        v.setViewVisibility(R.id.w_listview, scrolls ? View.VISIBLE : View.GONE);
        v.setViewVisibility(R.id.w_rows, scrolls ? View.GONE : View.VISIBLE);
        if (scrolls) { scrolling(v, open, shown); return; }
        v.removeAllViews(R.id.w_rows);
        if (shown && rows.get(0).title != null) moversIn(room);
        for (int i = 0; shown && i < Math.min(room, rows.size()); i++) v.addView(R.id.w_rows, row(rows.get(i)));
    }

    /** Tapping a row opens the app like the rest. */
    @RequiresApi(31)
    private void scrolling(RemoteViews v, Intent open, boolean shown) {
        RemoteViews.RemoteCollectionItems.Builder items = new RemoteViews.RemoteCollectionItems.Builder().setViewTypeCount(3);
        for (int i = 0; shown && i < rows.size(); i++) {
            RemoteViews r = row(rows.get(i));
            r.setOnClickFillInIntent(R.id.w_row, new Intent());
            items.addItem(i, r);
        }
        v.setRemoteAdapter(R.id.w_listview, items.build());
        if (turned && shown) v.setScrollPosition(R.id.w_listview, 0);
        v.setPendingIntentTemplate(R.id.w_listview, PendingIntent.getActivity(ctx, 8, open, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_MUTABLE));
    }

    private void text(RemoteViews v, int id, CharSequence text, float sp) {
        v.setTextViewText(id, text);
        v.setTextViewTextSize(id, TypedValue.COMPLEX_UNIT_PX, rowSize(sp));
    }

    /** The padding brings it to the width of its column: a width can only be set from Android 12 on. */
    private void cell(RemoteViews v, int id, int column, String text, float sp, boolean bold) {
        text(v, id, text, sp);
        v.setViewVisibility(id, column < columns.length ? View.VISIBLE : View.GONE);
        if (column < columns.length) v.setViewPadding(id, (int) (columnWidth[column] - rowText(text, sp, bold).width), 0, 0, 0);
    }

    private RemoteViews row(Row r) {
        RemoteViews v = new RemoteViews(ctx.getPackageName(), r.title != null ? R.layout.widget_row_title : r.depot != null ? R.layout.widget_row_depot : R.layout.widget_row);
        text(v, R.id.w_name, r.title != null ? r.title : r.name, r.title != null ? 10 : 12);
        if (r.title != null) return v;
        for (int c = 0; c < 2; c++) {
            int id = c == 0 ? R.id.w_day : R.id.w_gain;
            double p = c < columns.length ? pct(r, c) : 0;
            cell(v, id, c, c < columns.length ? t.percentShort(p, digits) : "", 12, c == 1);
            v.setTextColor(id, tone(p));
        }
        if (r.depot == null) return v;
        for (int c = 0; c < 2; c++) {
            String amount = c < columns.length ? amount(r, c) : "";
            int id = c == 0 ? R.id.w_day_abs : R.id.w_gain_abs;
            text(v, id, amount, 10);
            v.setViewVisibility(id, amount.isEmpty() ? View.GONE : View.VISIBLE);
        }
        text(v, R.id.w_when, when ? r.depot.asOf(t) : "", 10);
        v.setViewVisibility(R.id.w_when, when ? View.VISIBLE : View.GONE);
        String value = valueText(r);
        SpannableString s = new SpannableString(value);
        int kind = value.length() - kindWord(r.depot, shortKind).length();
        s.setSpan(new ForegroundColorSpan(0xFFE2E8F0), 0, kind, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        s.setSpan(new ForegroundColorSpan(r.depot.simulation ? AMBER : SKY), kind, value.length(), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        text(v, R.id.w_value, s, 11);
        return v;
    }
}
