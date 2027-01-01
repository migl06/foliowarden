package io.github.migl06.foliowarden;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.text.SimpleDateFormat;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Date;
import java.util.List;
import java.util.Locale;
import java.util.TimeZone;

/** One depot of the snapshot from the app (frontend/src/local/widget.js) with the figures to show; NaN is one that is not known. */
final class WidgetDepot {
    static final String REAL = "real";
    private static final long OLD_RATE = 7 * 86_400_000L;       // the ECB pauses for five days at most

    static final class Position {
        String name;
        double value, dayPct = Double.NaN, totalPct = Double.NaN;
    }

    String id, name, currency = "";       // of its amounts; empty is euro
    boolean simulation;
    double value, day = Double.NaN, dayPct = Double.NaN, total = Double.NaN, totalPct = Double.NaN;
    final List<Position> positions = new ArrayList<>();      // biggest first
    private long at;            // when its prices are from, or its exchange rate if that is much older
    private String time = "";   // the same from an older app version, as text

    private WidgetDepot() {}

    /** Where the holdings of the real depot are. An older app version sent only that depot, at the top level. Empty if there is none. */
    static JSONObject realPart(JSONObject data) {
        JSONArray all = data.optJSONArray("depots");
        if (all == null) return data;
        for (int i = 0; i < all.length(); i++) {
            JSONObject d = all.optJSONObject(i);
            if (d != null && REAL.equals(d.optString("id"))) return d;
        }
        return new JSONObject();
    }

    /** Every depot that has data, the real one first as the app sends it. One that is not readable is left out. */
    static List<WidgetDepot> all(String json) {
        List<WidgetDepot> out = new ArrayList<>();
        try {
            JSONObject data = new JSONObject(json);
            JSONArray all = data.optJSONArray("depots");
            if (all == null) all = new JSONArray().put(data);
            for (int i = 0; i < all.length(); i++) {
                try {
                    JSONObject d = all.getJSONObject(i);
                    WidgetDepot w = d.has("value") ? copied(d) : held(d);
                    if (w != null) out.add(w);
                } catch (JSONException ignored) { /* the others are still good */ }
            }
        } catch (JSONException ignored) { /* nothing readable */ }
        return out;
    }

    /** Null without data. */
    static WidgetDepot real(String json) { return find(all(json), REAL); }

    static WidgetDepot find(List<WidgetDepot> all, String id) {
        for (WidgetDepot d : all) if (d.id.equals(id)) return d;
        return null;
    }

    /** Today's biggest gainers (or losers), the biggest first. */
    List<Position> movers(boolean up) {
        List<Position> out = new ArrayList<>();
        for (Position p : positions) if (up ? p.dayPct > 0.004 : p.dayPct < -0.004) out.add(p);
        Collections.sort(out, (a, b) -> up ? Double.compare(b.dayPct, a.dayPct) : Double.compare(a.dayPct, b.dayPct));
        return out;
    }

    private static WidgetDepot described(JSONObject d) {
        WidgetDepot w = new WidgetDepot();
        w.id = d.optString("id", REAL);
        w.name = d.optString("name", "");
        w.simulation = "sim".equals(d.optString("kind"));
        w.at = d.optLong("at", 0);
        w.time = d.optString("time", "");
        return w;
    }

    /**
     * The real depot is computed from its holdings, because the widget refreshes their prices: today = change vs. previous close,
     * (shares bought today: vs. their price), total = current value vs. purchase cost of the shares held now (unrealized gain).
     * Prices are in euro. In another currency the app sends the rates of now and of yesterday, the costs are converted already.
     */
    private static WidgetDepot held(JSONObject d) throws JSONException {
        JSONArray hold = d.optJSONArray("holdings");
        if (hold == null || hold.length() == 0) return null;
        WidgetDepot w = described(d);
        double cost = 0, day = 0, rate = 1, before = 1;
        if (d.optDouble("rate", 0) > 0 && !d.optString("currency").isEmpty()) {
            w.currency = d.getString("currency");
            rate = before = d.getDouble("rate");
        }
        boolean trades = false, boughtToday = new SimpleDateFormat("yyyy-MM-dd", Locale.US).format(new Date()).equals(d.optString("today"));
        if (boughtToday && !w.currency.isEmpty()) before = d.optDouble("rate_before", rate);      // of another day: only the prices count
        boolean hasCost = true;  // data saved by an older app version has no purchase prices: show "–", not 0
        for (int i = 0; i < hold.length(); i++) {
            JSONObject h = hold.getJSONObject(i);
            double sh = h.optDouble("shares", 0), px = h.optDouble("price", 0) * rate, prev = h.optDouble("prev", 0) * before, buy = h.optDouble("buy_price", 0);
            double fresh = boughtToday ? Math.min(sh, h.optDouble("bought", 0)) : 0;
            double from = fresh > 0 ? ((sh - fresh) * prev + fresh * h.optDouble("bought_price", 0)) / sh : prev;
            Position p = new Position();
            p.name = h.optString("name");
            p.value = sh * px;
            if (from > 0) p.dayPct = (px - from) / from * 100;
            if (buy > 0) p.totalPct = (px - buy) / buy * 100;
            else hasCost = false;
            w.value += p.value;
            cost += sh * buy;
            if (from > 0) { day += sh * (px - from); trades = true; }
            w.positions.add(p);
        }
        if (trades) {      // otherwise nothing trades today, the app shows "–" then
            w.day = day;
            w.dayPct = w.value - day > 0 ? day / (w.value - day) * 100 : 0;
        }
        if (hasCost) {
            w.total = w.value - cost;
            w.totalPct = cost > 0 ? w.total / cost * 100 : 0;
        }
        long rated = d.optLong("rate_at", 0);
        if (rated > 0 && w.at - rated > OLD_RATE) w.at = rated;
        w.sort();
        return w;
    }

    /** A copy from the PC: its finished figures. "Today" only counts on the (German) day of the copy, as in the app (simDay.js). */
    private static WidgetDepot copied(JSONObject d) throws JSONException {
        WidgetDepot w = described(d);
        boolean today = berlinDay(w.at).equals(berlinDay(System.currentTimeMillis()));
        w.value = d.getDouble("value");
        w.total = d.optDouble("total");
        w.totalPct = d.optDouble("total_pct");
        if (today) {
            w.day = d.optDouble("day");
            w.dayPct = d.optDouble("day_pct");
        }
        JSONArray all = d.optJSONArray("positions");
        for (int i = 0; all != null && i < all.length(); i++) {
            JSONObject h = all.getJSONObject(i);
            Position p = new Position();
            p.name = h.optString("name");
            p.value = h.optDouble("value", 0);
            p.totalPct = h.optDouble("total_pct");
            if (today) p.dayPct = h.optDouble("day_pct");
            w.positions.add(p);
        }
        w.sort();
        return w;
    }

    private void sort() { Collections.sort(positions, (a, b) -> Double.compare(b.value, a.value)); }

    private static String berlinDay(long at) {
        SimpleDateFormat f = new SimpleDateFormat("yyyy-MM-dd", Locale.US);
        f.setTimeZone(TimeZone.getTimeZone("Europe/Berlin"));
        return f.format(new Date(at));
    }

    /** From when the figures are: the time, or the day if that was not today. */
    String asOf(Texts t) { return at > 0 ? t.moment(at) : time; }
}
