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
 * Runs its steps in order, one run at a time (design D5). This change has one step, point
 * batches; the next change appends walk finishes and the planning queue after it. A failed
 * step stops the run and grows the stored back-off; a run that reaches the end resets it.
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
            for (step in steps) {
                when (val r = step.run()) {
                    StepResult.DONE -> continue
                    StepResult.RETRY -> {
                        val backoff = Backoff.next(settings.current().backoffMs)
                        settings.setBackoff(backoff, clock.nowMs() + backoff)
                        return RunOutcome.Finished(r)
                    }
                    StepResult.BLOCKED -> return RunOutcome.Finished(r)
                }
            }
            settings.setBackoff(0, 0)
            return RunOutcome.Finished(StepResult.DONE)
        } finally {
            mutex.unlock()
        }
    }
}
