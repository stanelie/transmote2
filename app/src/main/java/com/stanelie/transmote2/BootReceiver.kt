package com.stanelie.transmote2

import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch

class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action == Intent.ACTION_BOOT_COMPLETED) {
            // reading settings is async: keep the receiver alive until done
            val pending = goAsync()
            CoroutineScope(Dispatchers.IO).launch {
                try {
                    TorrentMonitorService.startUnlessServerPush(context.applicationContext)
                } finally {
                    pending.finish()
                }
            }
        }
    }
}
