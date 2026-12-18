package farm.farmtwin.app.sync

import androidx.room.withTransaction
import farm.farmtwin.app.Clock
import farm.farmtwin.app.data.AppSettings
import farm.farmtwin.app.data.FarmTwinDatabase
import farm.farmtwin.app.data.PointEntity
import farm.farmtwin.app.data.PointJson
import farm.farmtwin.app.data.ServerState
import farm.farmtwin.app.data.TokenKind
import farm.farmtwin.app.data.TokenStatus
import farm.farmtwin.app.data.TokenStore
import farm.farmtwin.app.net.ApiClient
import farm.farmtwin.app.net.ApiResult
import farm.farmtwin.app.net.UploadResponse
import farm.farmtwin.app.setup.CheckOutcome
import farm.farmtwin.app.setup.TokenChecker
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.launch

/**
 * Uploads unsent points to `POST /api/device/points` (spec phone-point-sync): batches of at
 * most 500, oldest first. The ids of the batch in flight are stored, so a retry sends exactly
 * the same points with byte-identical content until the server answers for each of them.
 */
class PointSyncStep(
    private val db: FarmTwinDatabase,
    private val api: ApiClient,
    private val tokens: TokenStore,
    private val settings: AppSettings,
    private val checker: TokenChecker,
    private val clock: Clock,
) : SyncStep {
    private val dao = db.pointDao()

    override suspend fun run(): StepResult {
        while (true) {
            val s = settings.current()
            if (s.uploadPaused) return StepResult.BLOCKED
            when (s.deviceTokenStatus) {
                TokenStatus.NONE, TokenStatus.REJECTED -> return StepResult.BLOCKED
                TokenStatus.UNCHECKED -> when (checker.checkDevice()) {
                    CheckOutcome.OK -> Unit
                    CheckOutcome.UNREACHABLE -> return StepResult.RETRY
                    CheckOutcome.REJECTED, CheckOutcome.NO_TOKEN -> return StepResult.BLOCKED
                }
                TokenStatus.OK -> Unit
            }
            val token = tokens.get(TokenKind.DEVICE) ?: return StepResult.BLOCKED

            val batch = nextBatch(s.pendingBatchIds)
            if (batch.isEmpty()) return StepResult.DONE

            val result = withWakingHint(s) { api.uploadPoints(token, PointJson.batch(batch)) }
            when (result) {
                is ApiResult.Ok -> {
                    val changed = apply(batch, result.value)
                    settings.setPendingBatch(emptyList())
                    settings.recordUpload(clock.nowMs())
                    settings.setBackoff(0, 0)
                    checker.recordServerTime(result.value.serverTime)
                    // A server that answered for none of the points would loop forever: back off.
                    if (changed == 0) return StepResult.RETRY
                }
                is ApiResult.HttpError -> return when {
                    result.code == 401 -> {
                        settings.setDeviceTokenStatus(TokenStatus.REJECTED)
                        StepResult.BLOCKED
                    }
                    result.code >= 500 || result.code == 408 || result.code == 429 -> {
                        settings.setServerState(ServerState.WAKING)
                        StepResult.RETRY
                    }
                    else -> {
                        // a whole-batch 4xx: pause, keep every point unsent, show the error
                        settings.pauseUploads(result.error ?: "http_${result.code}", result.message)
                        StepResult.BLOCKED
                    }
                }
                is ApiResult.NetworkError -> {
                    settings.setServerState(ServerState.UNREACHABLE)
                    return StepResult.RETRY
                }
            }
        }
    }

    /** The stored batch if one is in flight, otherwise the oldest unsent points (and store them). */
    private suspend fun nextBatch(pending: List<String>): List<PointEntity> {
        if (pending.isNotEmpty()) {
            val again = dao.unsentByIds(pending)
            if (again.isNotEmpty()) return again
        }
        val batch = dao.oldestUnsent(MAX_BATCH)
        settings.setPendingBatch(batch.map { it.id })
        return batch
    }

    /** Per-point outcomes; a point in none of the four lists stays unsent. Returns points changed. */
    private suspend fun apply(batch: List<PointEntity>, r: UploadResponse): Int {
        val ids = batch.associateBy { it.id.lowercase() }
        fun known(echo: String?) = echo?.lowercase()?.let { ids[it]?.id }
        val now = clock.nowMs()
        return db.withTransaction {
            var changed = 0
            val synced = (r.accepted + r.duplicates).mapNotNull(::known)
            if (synced.isNotEmpty()) changed += dao.markSynced(synced, now)
            val conflicts = r.conflicts.mapNotNull(::known)
            if (conflicts.isNotEmpty()) changed += dao.markConflict(conflicts, CONFLICT_REASON)
            for (rej in r.rejected) {
                val id = known(rej.id) ?: continue
                changed += dao.markRejected(id, rej.reason)
            }
            changed
        }
    }

    /** Shows "waking" while a request to a server that may be asleep takes more than 5 s. */
    private suspend fun <T> withWakingHint(s: farm.farmtwin.app.data.Settings, block: suspend () -> T): T =
        coroutineScope {
            val hint = launch {
                delay(WAKING_AFTER_MS)
                if (s.serverState != ServerState.REACHABLE) settings.setServerState(ServerState.WAKING)
            }
            try {
                block()
            } finally {
                hint.cancel()
            }
        }

    companion object {
        const val MAX_BATCH = 500
        const val CONFLICT_REASON = "conflict"
        private const val WAKING_AFTER_MS = 5_000L
    }
}
