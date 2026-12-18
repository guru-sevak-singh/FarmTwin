package farm.farmtwin.app.sync

import android.content.Context
import androidx.work.Constraints
import androidx.work.CoroutineWorker
import androidx.work.ExistingWorkPolicy
import androidx.work.NetworkType
import androidx.work.OneTimeWorkRequestBuilder
import androidx.work.WorkManager
import androidx.work.WorkerParameters
import farm.farmtwin.app.FarmTwinApp
import java.util.concurrent.TimeUnit

/**
 * Uploads waiting points, finishes waiting walks and sends planning edits whenever the phone has a network, also with the app closed and
 * after a restart (spec phone-point-sync). It enqueues itself again while work is left.
 */
class SyncWorker(context: Context, params: WorkerParameters) : CoroutineWorker(context, params) {
    override suspend fun doWork(): Result {
        val c = (applicationContext as FarmTwinApp).container
        val outcome = c.syncEngine.runOnce()
        val s = c.settings.current()
        val blocked = outcome is RunOutcome.Finished && outcome.result == StepResult.BLOCKED
        val workLeft = c.db.pointDao().unsentCountNow() > 0 || c.db.walkDao().waiting().isNotEmpty() ||
            c.db.outboxDao().waitingCount() > 0
        if (!blocked && workLeft) {
            val wait = (s.nextAttemptAtMs - c.clock.nowMs()).coerceAtLeast(0)
            enqueue(applicationContext, delayMs = maxOf(wait, MIN_REPEAT_MS), policy = ExistingWorkPolicy.APPEND_OR_REPLACE)
        }
        return Result.success()
    }

    companion object {
        const val UNIQUE_NAME = "point-sync"
        private const val MIN_REPEAT_MS = 5_000L

        fun enqueue(
            context: Context,
            delayMs: Long = 0,
            policy: ExistingWorkPolicy = ExistingWorkPolicy.KEEP,
        ) {
            val request = OneTimeWorkRequestBuilder<SyncWorker>()
                .setConstraints(Constraints.Builder().setRequiredNetworkType(NetworkType.CONNECTED).build())
                .setInitialDelay(delayMs, TimeUnit.MILLISECONDS)
                .build()
            WorkManager.getInstance(context).enqueueUniqueWork(UNIQUE_NAME, policy, request)
        }
    }
}
