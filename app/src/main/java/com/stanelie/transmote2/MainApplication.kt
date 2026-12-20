package com.stanelie.transmote2

import android.app.Application
import com.google.firebase.messaging.FirebaseMessaging
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.launch

class MainApplication : Application() {

    override fun onCreate() {
        super.onCreate()
        AndroidApp.init(this)
        BackgroundPolling.register { hours -> scheduleRssWork(applicationContext, hours) }
        BackgroundPolling.registerServerPush { on ->
            if (on) TorrentMonitorService.stop(this) else TorrentMonitorService.start(this)
        }
        CoroutineScope(Dispatchers.IO).launch { TorrentMonitorService.startUnlessServerPush(this@MainApplication) }
        scheduleRssWorkFromSettings()
        fetchPushToken()
    }

    /** Firebase token for the push server; shown in Settings to copy, and
     *  registered automatically when a push server URL is set. */
    private fun fetchPushToken() {
        PushRegistration.platform = "android"
        FirebaseMessaging.getInstance().token
            .addOnSuccessListener { PushRegistration.onToken(it) }
            .addOnFailureListener { PushRegistration.onError(it.message ?: "Firebase unavailable") }
        CoroutineScope(Dispatchers.IO).launch {
            val settings = PreferencesDataStore().settingsFlow.first()
            PushRegistration.registerIfPossible(settings.pushServerUrl, settings.rssFeedUrl)
        }
    }

    private fun scheduleRssWorkFromSettings() {
        CoroutineScope(Dispatchers.IO).launch {
            val settings = PreferencesDataStore().settingsFlow.first()
            scheduleRssWork(applicationContext, settings.rssPollingIntervalHours)
        }
    }
}
