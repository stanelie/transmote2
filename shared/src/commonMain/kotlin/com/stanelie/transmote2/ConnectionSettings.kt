package com.stanelie.transmote2

data class ConnectionSettings(
    val serverAddress: String = "",
    val port: String = "",
    val username: String = "",
    val password: String = "",
    val useSsl: Boolean = false,
    val refreshFrequency: Int = 30,
    val rssFeedUrl: String = "",
    val webDownloadUrl: String = "",
    val rssPollingIntervalHours: Int = 6,
    /**
     * Android: download-complete notifications arrive as pushes from the
     * user's server, so the 60-second background check is switched off.
     * Only right when this device's token is in the server's device list.
     */
    val serverPush: Boolean = false,
    /**
     * The push token at the moment serverPush was switched on. If the token
     * later changes (reinstall, Firebase rotation) the server no longer
     * reaches this device, so the app falls back to polling.
     */
    val serverPushToken: String = ""
)
