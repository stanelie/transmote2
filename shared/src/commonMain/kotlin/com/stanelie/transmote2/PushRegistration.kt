package com.stanelie.transmote2

import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/**
 * Holds this device's push token (APNs on iOS, Firebase on Android). The user
 * copies it from Settings into the push server's device list.
 */
object PushRegistration {
    private val _token = MutableStateFlow<String?>(null)
    val token: StateFlow<String?> = _token.asStateFlow()

    private val _error = MutableStateFlow<String?>(null)
    val error: StateFlow<String?> = _error.asStateFlow()

    /** "ios" or "android"; Settings shows Android-only controls by it. */
    var platform = "ios"

    fun onToken(token: String) {
        Logger.d("PushRegistration", "$platform push token: $token")
        _token.value = token
        _error.value = null
    }

    fun onError(message: String) {
        Logger.e("PushRegistration", "push registration failed: $message")
        _error.value = message
    }
}

/** Screen a tapped push notification should open. */
object PushRouting {
    private val _pendingScreen = MutableStateFlow<String?>(null)
    val pendingScreen: StateFlow<String?> = _pendingScreen.asStateFlow()

    fun onNotificationOpened(screen: String?) {
        _pendingScreen.value = when (screen) {
            "rss" -> Routes.RSS_SCREEN
            else -> Routes.MAIN_SCREEN
        }
    }

    fun consume() {
        _pendingScreen.value = null
    }
}
