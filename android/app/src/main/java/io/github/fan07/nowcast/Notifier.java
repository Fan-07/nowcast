package io.github.fan07.nowcast;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.content.Context;
import android.content.Intent;

/** Shows Nowcast's alerts. The tag is the one the server uses, so one alert shows once. */
final class Notifier {
    private static final String CHANNEL = "alerts", PREFS = "nowcast";

    static void show(Context context, String title, String body, String tag) {
        NotificationManager manager = context.getSystemService(NotificationManager.class);
        if (manager == null) return;
        manager.createNotificationChannel(new NotificationChannel(CHANNEL, context.getString(R.string.alertsChannel), NotificationManager.IMPORTANCE_HIGH));
        Intent open = new Intent(context, MainActivity.class).addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP);
        Notification n = new Notification.Builder(context, CHANNEL)
            .setSmallIcon(R.drawable.ic_notification)
            .setContentTitle(title)
            .setContentText(body)
            .setStyle(new Notification.BigTextStyle().bigText(body))
            .setAutoCancel(true)
            .setContentIntent(PendingIntent.getActivity(context, 0, open, PendingIntent.FLAG_IMMUTABLE))
            .build();
        try {
            manager.notify(tag, 0, n);
        } catch (SecurityException notAllowed) {
            // notifications are off for Nowcast
        }
    }

    static boolean askedBefore(Context context) {
        return context.getSharedPreferences(PREFS, 0).getBoolean("asked-notifications", false);
    }

    static void markAsked(Context context) {
        context.getSharedPreferences(PREFS, 0).edit().putBoolean("asked-notifications", true).apply();
    }
}
