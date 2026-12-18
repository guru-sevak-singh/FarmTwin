package farm.farmtwin.app.sync

import farm.farmtwin.app.Clock
import farm.farmtwin.app.data.AppSettings
import farm.farmtwin.app.data.FarmTwinDatabase
import farm.farmtwin.app.data.OutboxEntity
import farm.farmtwin.app.data.ServerState
import farm.farmtwin.app.data.TokenKind
import farm.farmtwin.app.data.TokenStatus
import farm.farmtwin.app.data.TokenStore
import farm.farmtwin.app.data.WalkEntity
import farm.farmtwin.app.net.ApiClient
import farm.farmtwin.app.net.ApiResult
import kotlinx.serialization.json.JsonPrimitive

/** Whether a queued edit can be sent now (design D3). */
sealed interface Readiness {
    data object Ready : Readiness

    /** Something it needs is still on its way (an earlier edit, a walk being finished). */
    data object Later : Readiness

    /** Something it needs was refused, failed or abandoned: hold it, with the reason. */
    data class Blocked(val reasonJson: String) : Readiness
}

/**
 * Sends planning edits in the order they were made (spec phone-planning, design D3). An edit
 * goes only when everything it needs exists on the server; edits that can't go yet are
 * skipped, so unrelated edits keep moving. Runs after points and walk finishes.
 */
class PlanningQueueStep(
    private val db: FarmTwinDatabase,
    private val api: ApiClient,
    private val tokens: TokenStore,
    private val settings: AppSettings,
    private val clock: Clock,
) : SyncStep {
    private val outbox = db.outboxDao()

    /** True when the last run made an edit DONE, so the cache should be read again. */
    @Volatile var changedServer = false

    override suspend fun run(): StepResult {
        changedServer = false
        if (outbox.waitingCount() == 0) return StepResult.DONE
        val status = settings.current().adminTokenStatus
        if (status == TokenStatus.NONE || status == TokenStatus.REJECTED) return StepResult.BLOCKED
        val token = tokens.get(TokenKind.ADMIN) ?: return StepResult.BLOCKED

        // Rows are read one at a time, in order, because each outcome can change the next one's.
        for (row in outbox.waiting()) {
            val current = outbox.get(row.seq) ?: continue
            if (current.state != OutboxEntity.STATE_WAITING) continue
            when (val ready = readiness(current)) {
                Readiness.Later -> continue
                is Readiness.Blocked -> outbox.settle(row.seq, OutboxEntity.STATE_BLOCKED, ready.reasonJson)
                Readiness.Ready -> when (val r = api.adminSend(token, row.method, row.path, row.bodyJson)) {
                    is ApiResult.Ok -> {
                        outbox.markDone(row.seq, clock.nowMs())
                        changedServer = true
                    }
                    is ApiResult.HttpError -> when {
                        r.code == 401 -> {
                            settings.setAdminTokenStatus(TokenStatus.REJECTED)
                            return StepResult.BLOCKED
                        }
                        r.code >= 500 || r.code == 408 || r.code == 429 -> {
                            settings.setServerState(ServerState.WAKING)
                            return StepResult.RETRY
                        }
                        // any other 4xx, id_conflict included: refused, never resent by itself
                        else -> outbox.settle(row.seq, OutboxEntity.STATE_REFUSED, errorJson(r))
                    }
                    is ApiResult.NetworkError -> {
                        settings.setServerState(ServerState.UNREACHABLE)
                        return StepResult.RETRY
                    }
                }
            }
        }
        return StepResult.DONE
    }

    /** Design D3's send rule for one edit. */
    suspend fun readiness(row: OutboxEntity): Readiness {
        var later = false
        for (id in row.needIds()) {
            // "seq:N": an edit with no ID of its own (the farm), referred to by its place in the queue
            if (id.startsWith("seq:")) {
                val other = outbox.get(id.removePrefix("seq:").toLong())
                when (other?.state) {
                    null, OutboxEntity.STATE_DONE -> Unit
                    OutboxEntity.STATE_WAITING -> later = true
                    else -> return Readiness.Blocked(blocked("${other.kind}_${other.state.lowercase()}", id, other.seq))
                }
                continue
            }
            val walk = db.walkDao().get(id)
            if (walk != null) {
                when (walk.state) {
                    WalkEntity.STATE_FINISHED -> Unit
                    WalkEntity.STATE_ACTIVE, WalkEntity.STATE_WAITING -> later = true
                    else -> return Readiness.Blocked(blocked("walk_${walk.state.lowercase()}", id, null))
                }
                continue
            }
            val makers = outbox.creating(id).filter { it.seq != row.seq }
            when {
                // made by nobody in the queue: it came from the server (the cache, a copy)
                makers.isEmpty() -> Unit
                makers.any { it.state == OutboxEntity.STATE_DONE } -> Unit
                makers.any { it.state == OutboxEntity.STATE_WAITING } -> later = true
                else -> {
                    val m = makers.first()
                    return Readiness.Blocked(blocked("${m.kind}_${m.state.lowercase()}", id, m.seq))
                }
            }
        }
        return if (later) Readiness.Later else Readiness.Ready
    }

    private fun blocked(reason: String, id: String, bySeq: Long?): String =
        """{"error":"blocked","reason":${q(reason)},"needs":${q(id)}""" +
            (bySeq?.let { ""","by_seq":$it""" } ?: "") + "}"

    private fun errorJson(r: ApiResult.HttpError): String =
        r.body ?: """{"error":"http_${r.code}","message":${q(r.message ?: "HTTP ${r.code}")}}"""

    private fun q(s: String) = JsonPrimitive(s).toString()
}
