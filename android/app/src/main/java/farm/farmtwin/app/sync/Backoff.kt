package farm.farmtwin.app.sync

/** Waits between failed attempts: 5 s doubling to at most 5 min (spec phone-point-sync). */
object Backoff {
    const val MIN_MS = 5_000L
    const val MAX_MS = 300_000L

    fun next(currentMs: Long): Long = if (currentMs <= 0) MIN_MS else minOf(currentMs * 2, MAX_MS)
}
