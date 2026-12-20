package com.stanelie.transmote2

import com.google.firebase.messaging.FirebaseMessagingService
import com.google.firebase.messaging.RemoteMessage

/**
 * Pushes from the user's own server, through Firebase.
 *
 * The server sends data-only messages ({kind, title, body, screen}) so that
 * this app builds every notification itself, on the channel for its kind,
 * whether or not the app is running. kind "wake" carries nothing to show.
 */
class PushMessagingService : FirebaseMessagingService() {

    override fun onNewToken(token: String) {
        // Firebase rotates tokens now and then; re-register the new one.
        PushRegistration.platform = "android"
        PushRegistration.onToken(token)
        PushTokenGuard.check(applicationContext, token)
    }

    override fun onMessageReceived(message: RemoteMessage) {
        val data = message.data
        val kind = data["kind"] ?: "transmote"
        if (kind == "wake") {
            Logger.d("PushMessagingService", "wake push received")
            return
        }
        val title = data["title"] ?: return
        val body = data["body"] ?: return
        NotificationHelper(this).apply {
            createNotificationChannel()
            showPushNotification(title, body, kind, data["screen"])
        }
    }
}
