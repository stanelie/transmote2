package com.stanelie.transmote2

import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.util.Log
import androidx.core.app.NotificationCompat
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch

/**
 * With "Notifications come from my server" on, the 60-second check is off and
 * the server is the only source of download notifications. It sends to the
 * token the user copied. If this device's token is no longer that one, the
 * server's pushes go nowhere, so turn polling back on and say so once.
 */
object PushTokenGuard {
    private const val TAG = "PushTokenGuard"
    private const val NOTIFICATION_ID = -200

    fun check(context: Context, token: String) {
        val app = context.applicationContext
        CoroutineScope(Dispatchers.IO).launch {
            val store = PreferencesDataStore()
            val settings = store.settingsFlow.first()
            if (!settings.serverPush) return@launch
            // Switched on by v1.11, which did not record the token: adopt it.
            if (settings.serverPushToken.isEmpty()) {
                store.saveSettings(
                    settings.serverAddress, settings.port, settings.username, settings.password,
                    settings.useSsl, settings.refreshFrequency, settings.rssFeedUrl,
                    settings.webDownloadUrl, settings.rssPollingIntervalHours,
                    serverPush = true, serverPushToken = token
                )
                return@launch
            }
            if (settings.serverPushToken == token) return@launch

            Log.w(TAG, "push token changed: back to polling")
            store.disableServerPush()
            TorrentMonitorService.start(app)
            notify(app)
        }
    }

    private fun notify(context: Context) {
        NotificationHelper(context).createNotificationChannel()
        val tap = PendingIntent.getActivity(
            context, NOTIFICATION_ID,
            Intent(context, MainActivity::class.java).apply {
                flags = Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TASK
            },
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT
        )
        val body = "This phone's push token changed, so your server can no longer reach it. " +
            "Background checking is back on. Copy the new token from Settings to the server, " +
            "then turn \"Notifications come from my server\" on again."
        val n = NotificationCompat.Builder(context, NotificationHelper.CHANNEL_ID)
            .setSmallIcon(R.drawable.ic_notification)
            .setContentTitle("Push token changed")
            .setContentText(body)
            .setStyle(NotificationCompat.BigTextStyle().bigText(body))
            .setContentIntent(tap)
            .setAutoCancel(true)
            .build()
        (context.getSystemService(Context.NOTIFICATION_SERVICE) as NotificationManager)
            .notify(NOTIFICATION_ID, n)
    }
}
