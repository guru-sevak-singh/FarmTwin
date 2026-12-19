package farm.farmtwin.app.recording

import android.content.Context
import android.content.Intent
import android.util.Log
import androidx.core.content.ContextCompat
import farm.farmtwin.app.data.AppSettings
import farm.farmtwin.app.data.TokenStatus
import farm.farmtwin.app.sync.SyncWorker

/** Why recording cannot start, if it cannot (spec phone-setup, phone-gps-recording). */
enum class StartBlock { NO_DEVICE_TOKEN, NO_PRECISE_LOCATION, LOCATION_OFF }

/**
 * Starts and stops recording, and keeps the "should be recording" flag that the boot
 * receiver, START_STICKY and the watchdog act on (design D3).
 */
class RecordingController(private val context: Context, private val settings: AppSettings) : Recorder {

    override suspend fun isOn(): Boolean = settings.current().shouldRecord || RecordingService.isRunning

    suspend fun startBlock(): StartBlock? {
        if (settings.current().deviceTokenStatus == TokenStatus.NONE) return StartBlock.NO_DEVICE_TOKEN
        val p = Permissions.state(context)
        if (!p.precise) return StartBlock.NO_PRECISE_LOCATION
        if (!p.locationOn) return StartBlock.LOCATION_OFF
        return null
    }

    /** From the app: the farmer pressed start. */
    override suspend fun start(): StartBlock? {
        startBlock()?.let { return it }
        settings.setShouldRecord(true)
        launchService()
        return null
    }

    /** The farmer pressed stop: no resume after a restart, and leftover points still go out. */
    override suspend fun stop() {
        settings.setShouldRecord(false)
        context.stopService(Intent(context, RecordingService::class.java))
        SyncWorker.enqueue(context)
    }

    /**
     * After a restart, a kill or from the watchdog: start again only if the farmer left it on.
     * Needs "Allow all the time" when called from the background (design D3).
     */
    suspend fun resumeIfWanted(reason: String) {
        if (!settings.current().shouldRecord || RecordingService.isRunning) return
        if (startBlock() != null) return
        Log.i(TAG, "Resuming recording ($reason)")
        launchService()
    }

    private fun launchService() {
        try {
            ContextCompat.startForegroundService(context, Intent(context, RecordingService::class.java))
        } catch (e: Exception) {
            // ForegroundServiceStartNotAllowedException or SecurityException from the background
            Log.w(TAG, "Could not start the recording service", e)
        }
    }

    companion object {
        private const val TAG = "RecordingController"
    }
}
