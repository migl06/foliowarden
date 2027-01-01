package io.github.migl06.foliowarden;

import static org.junit.Assert.assertTrue;

import android.appwidget.AppWidgetHost;
import android.appwidget.AppWidgetHostView;
import android.appwidget.AppWidgetManager;
import android.content.ComponentName;
import android.content.Context;
import android.os.Bundle;



/** A home screen of the tests' own. */
final class HomeScreen {
    private final Context ctx = Phone.ctx();
    AppWidgetHost host;

    HomeScreen() throws Exception {
        Phone.shell("appwidget grantbind --package " + ctx.getPackageName() + " --user 0");
        Phone.onMain(() -> {
            new AppWidgetHost(ctx, 1).deleteHost();
            host = new AppWidgetHost(ctx, 1);
            host.startListening();
            return null;
        });
    }

    /** On the main thread. */
    AppWidgetHostView place(WidgetDraw.Kind kind, int width, int height) {
        AppWidgetManager m = AppWidgetManager.getInstance(ctx);
        int id = host.allocateAppWidgetId();
        Bundle b = new Bundle();
        b.putInt(AppWidgetManager.OPTION_APPWIDGET_MIN_WIDTH, width);
        b.putInt(AppWidgetManager.OPTION_APPWIDGET_MAX_WIDTH, width);
        b.putInt(AppWidgetManager.OPTION_APPWIDGET_MIN_HEIGHT, height);
        b.putInt(AppWidgetManager.OPTION_APPWIDGET_MAX_HEIGHT, height);
        assertTrue("not allowed to place a widget", m.bindAppWidgetIdIfAllowed(id, new ComponentName(ctx, kind.widget), b));
        return host.createView(ctx, id, m.getAppWidgetInfo(id));
    }

    void close() throws Exception { Phone.onMain(() -> { host.stopListening(); host.deleteHost(); return null; }); }
}
