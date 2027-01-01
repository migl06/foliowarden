package io.github.migl06.foliowarden;

import android.content.Context;
import android.text.format.DateFormat;
import android.text.format.DateUtils;

import org.json.JSONObject;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.text.DecimalFormatSymbols;
import java.util.Calendar;
import java.util.Locale;

/**
 * Texts and number formats of the native parts in the language of the app. The app sends them with the widget's data
 * (frontend/src/local/widget.js, keys native.* of the language files); until then the strings of the phone's language are used.
 */
final class Texts {
    private final JSONObject sent;
    private final Context ctx;
    private final Forms forms = new Forms(this::region);

    Texts(Context ctx) {
        this.ctx = ctx;
        JSONObject t = null;
        try {
            t = new JSONObject(WidgetData.read(ctx)).optJSONObject("texts");
        } catch (Exception ignored) { /* nothing sent yet */ }
        sent = t == null ? new JSONObject() : t;
    }

    String get(String name, int fallback) {
        String s = sent.optString(name, "");
        return s.isEmpty() ? ctx.getString(fallback) : s;
    }

    static String get(Context ctx, String name, int fallback) { return new Texts(ctx).get(name, fallback); }

    private Locale locale() { return Locale.forLanguageTag(get("locale", R.string.native_locale)); }

    /** What the app sent of the region; before that what Android knows of the language. */
    private String region(String name) {
        JSONObject region = sent.optJSONObject("forms");
        if (region != null) return region.optString(name, "");
        switch (name) {
            case "decimal": return String.valueOf(DecimalFormatSymbols.getInstance(locale()).getDecimalSeparator());
            case "group": return String.valueOf(DecimalFormatSymbols.getInstance(locale()).getGroupingSeparator());
            case "time": return "{hh}:{min}";
            case "date_short": return DateFormat.getBestDateTimePattern(locale(), "ddMM").replace("dd", "{dd}").replace("MM", "{mm}");
            default: return "";
        }
    }

    String number(double v, int digits, boolean sign) { return forms.number(v, digits, sign); }

    String euro(double v, int digits, boolean sign) { return forms.money(get("euro", R.string.native_euro), forms.amount(v, digits, sign)); }

    /** An amount the app has converted to `ccy`. digits count as for euro: a currency without cents shows two less. */
    String money(double v, String ccy, int digits, boolean sign) {
        if (ccy.isEmpty() || ccy.equals("EUR")) return euro(v, digits, sign);
        int d = Math.max(0, digits - 2 + format(ccy).optInt("digits", 2));
        if (Math.abs(v) < 1e15) v = BigDecimal.valueOf(v).setScale(d, RoundingMode.HALF_UP).doubleValue();
        return forms.money(pattern(ccy), forms.amount(v, d, sign));
    }

    String moneyRounded(double v, String ccy, int digits, boolean sign) {
        return ccy.isEmpty() || ccy.equals("EUR") ? euroRounded(v, digits, sign) : forms.money(pattern(ccy), rounded(v, digits, sign, true));
    }

    /** The sign alone: €, CHF, US$. */
    String sign(String ccy) {
        return (ccy.isEmpty() || ccy.equals("EUR") ? get("euro", R.string.native_euro) : pattern(ccy)).replace("{n}", "").trim();
    }

    /** {number, unit, shorter unit} of an amount, to put them below each other where the language has a space between them. No unit: "". */
    static String[] split(String amount, String sign) {
        int lead = sign.length();
        if (amount.startsWith(sign) && amount.length() > lead && Character.isSpaceChar(amount.charAt(lead))) return new String[]{amount.substring(lead + 1), sign, sign};
        int end = amount.length();
        while (end > 0 && !Character.isDigit(amount.charAt(end - 1))) end--;
        if (end == 0 || end == amount.length() || !Character.isSpaceChar(amount.charAt(end))) return new String[]{amount, "", ""};
        String unit = amount.substring(end + 1), word = unit.endsWith(sign) ? unit.substring(0, unit.length() - lead).trim() : unit;      // the word matters more than the currency
        return new String[]{amount.substring(0, end), unit, word.isEmpty() ? unit : word};
    }

    private JSONObject format(String ccy) {
        JSONObject all = sent.optJSONObject("money"), one = all == null ? null : all.optJSONObject(ccy);
        return one == null ? new JSONObject() : one;
    }

    private String pattern(String ccy) { return format(ccy).optString("pattern", "{n} " + ccy); }

    String percent(double v, int digits, boolean sign) { return Forms.filled(get("percent", R.string.native_percent), number(v, digits, sign), false); }

    /** Like 12,4 Tsd. or 1.24M: three digits, or two if there is little room. */
    private String rounded(double v, int all, boolean sign, boolean amount) {
        double n = Math.abs(v);
        int step = 0;
        for (; step < 3 && Math.rint(n) >= 1000; step++) n /= 1000;
        int digits = step == 0 ? 0 : Math.max(0, all - (n < 9.995 ? 1 : n < 99.95 ? 2 : 3));
        if (v < 0) n = -n;
        String s = amount ? forms.amount(n, digits, sign) : number(n, digits, sign);
        return step == 0 ? s : Forms.filled(step == 1 ? get("thousand", R.string.native_thousand) : step == 2 ? get("million", R.string.native_million)
                : get("billion", R.string.native_billion), s, false);
    }

    String euroRounded(double v, int digits, boolean sign) { return forms.money(get("euro", R.string.native_euro), rounded(v, digits, sign, true)); }

    /** Never long: fewer digits from 1000 % on. "–" if it is not known. */
    String percentShort(double v, int digits) {
        double n = Math.abs(v);
        if (Double.isNaN(v)) return "–";
        return n < 100 ? percent(v, digits, true) : n < 1000 ? percent(v, Math.max(0, 2 * digits - 2), true)
                : Forms.filled(get("percent", R.string.native_percent), rounded(v, 3, true, false), false);
    }

    /** The time today, the day otherwise. */
    String moment(long at) {
        Calendar c = Calendar.getInstance();
        c.setTimeInMillis(at);
        return DateUtils.isToday(at) ? forms.time(c) : forms.day(c);
    }
}
