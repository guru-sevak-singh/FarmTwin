package farm.farmtwin.app.sync

import farm.farmtwin.app.Clock
import farm.farmtwin.app.data.AppSettings
import kotlinx.coroutines.sync.Mutex

/** What one step of a sync run ended with. */
enum class StepResult {
    /** Nothing left to send, or everything sendable was sent. */
    DONE,

    /** The server could not be reached or failed (network, timeout, 5xx): back off and retry. */
    RETRY,

    /** Sending is stopped until the farmer acts (token rejected, uploads paused, no token). */
    BLOCKED,
}

fun interface SyncStep {
    suspend fun run(): StepResult
}

sealed interface RunOutcome {
    data object AlreadyRunning : RunOutcome
    data class BackingOff(val waitMs: Long) : RunOutcome
    data class Finished(val result: StepResult) : RunOutcome
}

/**
 * Runs its steps in order, one run at a time (design D5). Steps: point batches, walk
 * finishes, the planning queue, then the cache refresh. A step that can't reach the server
 * stops the run and grows the stored back-off; a run that reaches the end resets it.
 */
class SyncEngine(
    private val steps: List<SyncStep>,
    private val settings: AppSettings,
    private val clock: Clock,
) {
    private val mutex = Mutex()

    /**
     * [force] ("Sync now") ignores the back-off wait and lifts a paused queue
     * (spec phone-point-sync).
     */
    suspend fun runOnce(force: Boolean = false): RunOutcome {
        if (!mutex.tryLock()) return RunOutcome.AlreadyRunning
        try {
            if (force) {
                settings.resumeUploads()
            } else {
                val wait = settings.current().nextAttemptAtMs - clock.nowMs()
                if (wait > 0) return RunOutcome.BackingOff(wait)
            }
            var blocked = false
            for (step in steps) {
                when (val r = step.run()) {
                    StepResult.DONE -> continue
                    StepResult.RETRY -> {
                        val backoff = Backoff.next(settings.current().backoffMs)
                        settings.setBackoff(backoff, clock.nowMs() + backoff)
                        return RunOutcome.Finished(r)
                    }
                    // A blocked step (a token missing or rejected, uploads paused) holds only its
                    // own work: planning edits use the admin token and still go when points can't.
                    StepResult.BLOCKED -> blocked = true
                }
            }
            settings.setBackoff(0, 0)
            return RunOutcome.Finished(if (blocked) StepResult.BLOCKED else StepResult.DONE)
        } finally {
            mutex.unlock()
        }
    }
}
