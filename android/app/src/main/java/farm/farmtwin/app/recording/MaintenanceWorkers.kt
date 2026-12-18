package farm.farmtwin.app.recording

import android.content.Context
import androidx.work.CoroutineWorker
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import farm.farmtwin.app.FarmTwinApp
import farm.farmtwin.app.data.PointDao
import java.util.concurrent.TimeUnit

/** Every 15 minutes: restart recording if it should be on but is not (Motorola, design D3). */
class WatchdogWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result {
        (applicationContext as FarmTwinApp).container.recording.resumeIfWanted("watchdog")
        return Result.success()
    }
}

/** Daily: delete points the server confirmed more than 30 days after they were recorded. */
class CleanupWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result {
        val c = (applicationContext as FarmTwinApp).container
        Retention.cleanUp(c.db.pointDao(), c.clock.nowMs())
        return Result.success()
    }
}

object Retention {
    const val KEEP_DAYS = 30L
    private val KEEP_MS = TimeUnit.DAYS.toMillis(KEEP_DAYS)

    /** Only synced points go; unsent, rejected and conflicting points are never deleted. */
    suspend fun cleanUp(dao: PointDao, nowMs: Long): Int = dao.deleteSyncedRecordedBefore(nowMs - KEEP_MS)

    fun schedule(context: Context) {
        val wm = WorkManager.getInstance(context)
        wm.enqueueUniquePeriodicWork(
            "recording-watchdog",
            ExistingPeriodicWorkPolicy.KEEP,
            PeriodicWorkRequestBuilder<WatchdogWorker>(15, TimeUnit.MINUTES).build(),
        )
        wm.enqueueUniquePeriodicWork(
            "point-cleanup",
            ExistingPeriodicWorkPolicy.KEEP,
            PeriodicWorkRequestBuilder<CleanupWorker>(1, TimeUnit.DAYS).build(),
        )
    }
}
