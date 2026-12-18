package farm.farmtwin.app.recording

import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update

/** In-memory state of the recording service, for the Home screen. */
data class LiveStatus(
    val running: Boolean = false,
    /** SystemClock.elapsedRealtime() when the last fix arrived; null: "Waiting for GPS". */
    val lastFixElapsedMs: Long? = null,
    val lastAccuracyM: Double? = null,
    val gpsProviderEnabled: Boolean = true,
)

class LiveRecordingStatus {
    private val state = MutableStateFlow(LiveStatus())
    val flow: StateFlow<LiveStatus> = state.asStateFlow()

    fun started() = state.update { LiveStatus(running = true) }
    fun stopped() = state.update { LiveStatus(running = false) }
    fun fix(elapsedMs: Long, accuracyM: Double?) =
        state.update { it.copy(lastFixElapsedMs = elapsedMs, lastAccuracyM = accuracyM, gpsProviderEnabled = true) }
    fun providerEnabled(on: Boolean) = state.update { it.copy(gpsProviderEnabled = on) }
}
