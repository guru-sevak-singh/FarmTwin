package farm.farmtwin.app.sync

import farm.farmtwin.app.data.AppSettings
import farm.farmtwin.app.data.FarmTwinDatabase
import farm.farmtwin.app.data.ServerState
import farm.farmtwin.app.data.TokenKind
import farm.farmtwin.app.data.TokenStatus
import farm.farmtwin.app.data.TokenStore
import farm.farmtwin.app.data.WalkEntity
import farm.farmtwin.app.net.ApiClient
import farm.farmtwin.app.net.ApiResult

/**
 * Finishes WAITING walks on the server (design D2, spec phone-boundary-walk), after the
 * points step. A walk is finished only when none of its points are unsent, with
 * point_count = its points minus those the server rejected (it never stores them).
 */
class WalkFinishStep(
    private val db: FarmTwinDatabase,
    private val api: ApiClient,
    private val tokens: TokenStore,
    private val settings: AppSettings,
) : SyncStep {
    private val walks = db.walkDao()

    override suspend fun run(): StepResult {
        val waiting = walks.waiting()
        if (waiting.isEmpty()) return StepResult.DONE
        if (settings.current().deviceTokenStatus != TokenStatus.OK) return StepResult.BLOCKED
        val token = tokens.get(TokenKind.DEVICE) ?: return StepResult.BLOCKED

        var retry = false
        for (walk in waiting) {
            if (walks.unsentCount(walk.id) > 0) continue // the points step is still sending them
            val count = walks.countableCount(walk.id)
            if (count == 0) {
                walks.settle(walk.id, WalkEntity.STATE_FAILED, null, NO_POINTS)
                continue
            }
            when (val r = api.finishWalk(token, walk.id, count)) {
                is ApiResult.Ok -> walks.settle(walk.id, WalkEntity.STATE_FINISHED, r.value, null)
                is ApiResult.HttpError -> when {
                    r.code == 401 -> {
                        settings.setDeviceTokenStatus(TokenStatus.REJECTED)
                        return StepResult.BLOCKED
                    }
                    // the server has not stored every point yet: keep waiting, try again later
                    r.code == 409 && r.error == WALK_INCOMPLETE -> retry = true
                    r.code >= 500 || r.code == 408 || r.code == 429 -> {
                        settings.setServerState(ServerState.WAKING)
                        return StepResult.RETRY
                    }
                    r.code == 422 -> walks.settle(walk.id, WalkEntity.STATE_REFUSED, null, errorJson(r))
                    else -> walks.settle(walk.id, WalkEntity.STATE_FAILED, null, errorJson(r))
                }
                is ApiResult.NetworkError -> {
                    settings.setServerState(ServerState.UNREACHABLE)
                    return StepResult.RETRY
                }
            }
        }
        return if (retry) StepResult.RETRY else StepResult.DONE
    }

    private fun errorJson(r: ApiResult.HttpError): String =
        r.body ?: """{"error":"http_${r.code}","message":${quote(r.message ?: "HTTP ${r.code}")}}"""

    private fun quote(s: String) = kotlinx.serialization.json.JsonPrimitive(s).toString()

    companion object {
        const val WALK_INCOMPLETE = "walk_incomplete"
        const val NO_POINTS = """{"error":"no_points","message":"The walk has no points the server stored"}"""
    }
}
