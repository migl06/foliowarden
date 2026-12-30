package io.github.migl06.foliowarden;

import android.app.PendingIntent;
import android.appwidget.AppWidgetManager;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;

/** 4x3 with four views to page through: depot, positions, gainers and losers, all depots. Everything else lives in DepotWidget. */
public class DepotWidgetPages extends DepotWidget {
    private static final String ACTION_TURN = "io.github.migl06.foliowarden.WIDGET_TURN";

    /** For an arrow of one widget. The address only keeps the intents apart. */
    static PendingIntent turn(Context ctx, int id, int step) {
        Intent i = new Intent(ctx, DepotWidgetPages.class).setAction(ACTION_TURN).setData(Uri.parse("widget:" + id + "/" + step))
                .putExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, id).putExtra("step", step);
        return PendingIntent.getBroadcast(ctx, 12, i, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
    }

    @Override
    public void onReceive(Context ctx, Intent intent) {
        if (!ACTION_TURN.equals(intent.getAction())) { super.onReceive(ctx, intent); return; }
        int id = intent.getIntExtra(AppWidgetManager.EXTRA_APPWIDGET_ID, AppWidgetManager.INVALID_APPWIDGET_ID);
        if (kindOf(ctx, id) != WidgetDraw.Kind.PAGES) return;
        WidgetChoice c = WidgetChoice.of(ctx, WidgetDraw.Kind.PAGES, id);
        c.view = Math.floorMod(c.view + (intent.getIntExtra("step", 1) < 0 ? -1 : 1), WidgetChoice.VIEWS);
        c.save(ctx, id);
        render(ctx, id, true);
    }
}
