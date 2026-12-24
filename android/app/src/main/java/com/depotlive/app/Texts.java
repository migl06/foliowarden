package com.depotlive.app;

import android.content.Context;

import org.json.JSONObject;

import java.text.NumberFormat;
import java.util.Locale;

/**
 * Texts and number formats of the native parts in the language of the app. The app sends them with the widget's data
 * (frontend/src/local/widget.js, keys native.* of the language files); until then the strings of the phone's language are used.
 */
final class Texts {
    private final JSONObject sent;
    private final Context ctx;

    Texts(Context ctx) {
        this.ctx = ctx;
        JSONObject t = null;
        try {
            t = new JSONObject(ctx.getSharedPreferences(DepotWidget.PREFS, Context.MODE_PRIVATE).getString("data", "{}")).optJSONObject("texts");
        } catch (Exception ignored) { /* nothing sent yet */ }
        sent = t == null ? new JSONObject() : t;
    }

    String get(String name, int fallback) {
        String s = sent.optString(name, "");
        return s.isEmpty() ? ctx.getString(fallback) : s;
    }

    static String get(Context ctx, String name, int fallback) { return new Texts(ctx).get(name, fallback); }

    String number(double v, int digits, boolean sign) {
        NumberFormat f = NumberFormat.getNumberInstance(Locale.forLanguageTag(get("locale", R.string.native_locale)));
        f.setMinimumFractionDigits(digits);
        f.setMaximumFractionDigits(digits);
        return (sign && v > 0.004 ? "+" : "") + f.format(v);
    }

    String euro(double v, int digits, boolean sign) { return filled(get("euro", R.string.native_euro), number(v, digits, sign)); }

    String percent(double v, int digits, boolean sign) { return filled(get("percent", R.string.native_percent), number(v, digits, sign)); }

    /** The sign stands before the currency: -€5.00 */
    private static String filled(String pattern, String number) {
        boolean signed = number.startsWith("+") || number.startsWith("-");
        return (signed ? number.substring(0, 1) : "") + pattern.replace("{n}", signed ? number.substring(1) : number);
    }
}
