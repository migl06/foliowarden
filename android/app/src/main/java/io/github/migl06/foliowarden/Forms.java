package io.github.migl06.foliowarden;

import java.math.BigDecimal;
import java.math.RoundingMode;
import java.util.Calendar;
import java.util.function.UnaryOperator;

/**
 * How the region writes numbers, amounts, dates and times, as frontend/src/i18n.js does from regions.json. The patterns come from
 * there with the widget's data. Without Android classes, so that tests/test_regions.py can run it on a computer.
 */
final class Forms {
    private final UnaryOperator<String> pattern;

    /** @param pattern the entry of a name of regions.json, "" if the region has none */
    Forms(UnaryOperator<String> pattern) { this.pattern = pattern; }

    private String or(String name, String other) {
        String s = pattern.apply(name);
        return s.isEmpty() ? pattern.apply(other) : s;
    }

    String number(double v, int digits, boolean sign) { return number(v, digits, sign, pattern.apply("decimal"), pattern.apply("group")); }

    private String number(double v, int digits, boolean sign, String decimal, String group) {
        if (Double.isNaN(v) || Double.isInfinite(v)) return "–";
        if (Math.abs(v) < 0.5 * Math.pow(10, -digits)) v = 0;      // no "-0"
        String plain = BigDecimal.valueOf(Math.abs(v)).setScale(digits, RoundingMode.HALF_UP).toPlainString();
        int point = digits > 0 ? plain.length() - digits - 1 : plain.length(), step = 3;
        StringBuilder out = new StringBuilder(plain.substring(0, point));
        for (int at = point - step; at > 0; at -= step) {
            out.insert(at, group);
            if (!pattern.apply("lakh").isEmpty()) step = 2;      // 12,34,567
        }
        if (digits > 0) out.append(decimal).append(plain.substring(point + 1));
        return (v < 0 ? "-" : sign && v > 0.004 ? "+" : "") + out;
    }

    /** Only the number of an amount: Austria and Switzerland write those differently. */
    String amount(double v, int digits, boolean sign) {
        return number(v, digits, sign, or("money_decimal", "decimal"), or("money_group", "group"));
    }

    /** The sign stands before the currency: -€5.00, in Switzerland before the number: EUR-5.00 */
    String money(String currency, String number) { return filled(currency, number, !pattern.apply("sign").isEmpty()); }

    static String filled(String pattern, String number, boolean inside) {
        boolean signed = number.startsWith("+") || number.startsWith("-");
        if (signed && inside) return pattern.replace(" {n}", "{n}").replace("{n}", number);
        return (signed ? number.substring(0, 1) : "") + pattern.replace("{n}", signed ? number.substring(1) : number);
    }

    String time(Calendar at) {
        int h = at.get(Calendar.HOUR_OF_DAY);
        return pattern.apply("time").replace("{hh}", two(h)).replace("{h}", String.valueOf(h % 12 == 0 ? 12 : h % 12))
                .replace("{min}", two(at.get(Calendar.MINUTE))).replace("{ap}", pattern.apply(h < 12 ? "am" : "pm"));
    }

    String day(Calendar at) {
        return pattern.apply("date_short").replace("{dd}", two(at.get(Calendar.DAY_OF_MONTH))).replace("{mm}", two(at.get(Calendar.MONTH) + 1));
    }

    private static String two(int n) { return n < 10 ? "0" + n : String.valueOf(n); }
}
