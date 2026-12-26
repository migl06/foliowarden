package io.github.migl06.foliowarden;

import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;
import android.os.Build;

import androidx.core.app.NotificationCompat;
import androidx.core.app.NotificationManagerCompat;

/** Android system notifications for advisor alerts (used by the app and the background worker). */
final class Notifier {
    static final String CHANNEL_ALERTS = "depot_alerts";
    static final String CHANNEL_INFO = "depot_info";

    private Notifier() {}

    static void ensureChannels(Context ctx) {
        if (Build.VERSION.SDK_INT < 26) return;
        NotificationManager nm = ctx.getSystemService(NotificationManager.class);
        Texts t = new Texts(ctx);   // creating a channel again renames it
        NotificationChannel a = new NotificationChannel(CHANNEL_ALERTS, t.get("channel_alerts", R.string.native_channel_alerts), NotificationManager.IMPORTANCE_HIGH);
        a.setDescription(t.get("channel_alerts_text", R.string.native_channel_alerts_text));
        NotificationChannel i = new NotificationChannel(CHANNEL_INFO, t.get("channel_info", R.string.native_channel_info), NotificationManager.IMPORTANCE_DEFAULT);
        i.setDescription(t.get("channel_info_text", R.string.native_channel_info_text));
        nm.createNotificationChannel(a);
        nm.createNotificationChannel(i);
    }

    static boolean show(Context ctx, int id, String title, String body, boolean important) {
        ensureChannels(ctx);
        Intent open = new Intent(ctx, MainActivity.class);
        open.setFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_SINGLE_TOP);
        open.putExtra("openSignals", true);
        PendingIntent pi = PendingIntent.getActivity(ctx, id, open, PendingIntent.FLAG_UPDATE_CURRENT | PendingIntent.FLAG_IMMUTABLE);
        NotificationCompat.Builder b = new NotificationCompat.Builder(ctx, important ? CHANNEL_ALERTS : CHANNEL_INFO)
                .setSmallIcon(R.mipmap.ic_launcher)
                .setContentTitle(title)
                .setContentText(body)
                .setStyle(new NotificationCompat.BigTextStyle().bigText(body))
                .setPriority(important ? NotificationCompat.PRIORITY_HIGH : NotificationCompat.PRIORITY_DEFAULT)
                .setAutoCancel(true)
                .setContentIntent(pi);
        try {
            NotificationManagerCompat.from(ctx).notify(id, b.build());
            return true;
        } catch (SecurityException e) {
            return false; // permission not granted
        }
    }
}
