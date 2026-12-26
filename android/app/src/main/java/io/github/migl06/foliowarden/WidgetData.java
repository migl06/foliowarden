package io.github.migl06.foliowarden;

import android.content.Context;
import android.content.SharedPreferences;
import android.util.Base64;
import android.util.Log;

import java.nio.charset.StandardCharsets;

/** The snapshot the widget draws (holdings, texts), encrypted with the data key. "data" is the unencrypted one of earlier versions. */
final class WidgetData {
    private WidgetData() {}

    private static final String PLAIN = "data", SEALED = "sealed", PURPOSE = "widget";

    private static SharedPreferences prefs(Context ctx) { return ctx.getSharedPreferences(DepotWidget.PREFS, Context.MODE_PRIVATE); }

    /** "{}" if there is none or it cannot be read: the widget then says "open the app". */
    static String read(Context ctx) {
        String sealed = prefs(ctx).getString(SEALED, null);
        if (sealed == null) return prefs(ctx).getString(PLAIN, "{}");
        try {
            return new String(SealedBox.open(DataKey.of(ctx).get(), PURPOSE, Base64.decode(sealed, Base64.NO_WRAP)), StandardCharsets.UTF_8);
        } catch (Exception e) {
            Log.w("WidgetData", "not readable: " + e.getMessage());
            return "{}";
        }
    }

    static void write(Context ctx, String json) {
        try {
            byte[] box = SealedBox.seal(DataKey.of(ctx).get(), PURPOSE, json.getBytes(StandardCharsets.UTF_8));
            prefs(ctx).edit().putString(SEALED, Base64.encodeToString(box, Base64.NO_WRAP)).remove(PLAIN).apply();
        } catch (Exception e) {
            Log.w("WidgetData", "not saved: " + e.getMessage());
        }
    }

    static void forget(Context ctx) { prefs(ctx).edit().remove(SEALED).apply(); }
}
