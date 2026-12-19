package farm.farmtwin.app.recording

import farm.farmtwin.app.Clock
import farm.farmtwin.app.data.AppSettings
import farm.farmtwin.app.data.FarmTwinDatabase
import farm.farmtwin.app.data.PointEntity
import farm.farmtwin.app.data.TokenStatus
import farm.farmtwin.app.data.WalkEntity
import java.util.UUID

/** What the walk needs from recording; [RecordingController] in the app, a fake in tests. */
interface Recorder {
    /** Recording is on (the farmer started it, or it is running). */
    suspend fun isOn(): Boolean
    suspend fun start(): StartBlock?
    suspend fun stop()
}

sealed interface StartWalk {
    data class Started(val walkId: String) : StartWalk
    data object NoDeviceToken : StartWalk
    data class AlreadyActive(val walkId: String) : StartWalk
    data class Blocked(val block: StartBlock) : StartWalk
}

/**
 * Boundary walks are a tag on ordinary points (design D1, spec phone-boundary-walk).
 * "Start walk" makes a walk ID; every point stored until "Finish" or "Abandon" carries it.
 * The tag is read and the point inserted under one lock, so after [finish] returns no
 * further point can carry the walk ID and the local point count is final.
 */
class WalkManager(
    private val db: FarmTwinDatabase,
    private val settings: AppSettings,
    private val recorder: Recorder,
    private val clock: Clock,
    private val requestSync: () -> Unit,
) {
    private val lock = Any()
    private val walks = db.walkDao()

    @Volatile
    private var loaded = false
    private var activeId: String? = null

    /**
     * On the GPS thread: store one fix, tagged with the active walk if there is one. After a
     * restart the active walk is read from the database once, before the first fix is stored.
     */
    fun insertPoint(build: (walkId: String?) -> PointEntity) {
        synchronized(lock) {
            if (!loaded) {
                activeId = walks.activeIdBlocking()
                loaded = true
            }
            db.pointDao().insert(build(activeId))
        }
    }

    suspend fun start(): StartWalk {
        if (settings.current().deviceTokenStatus == TokenStatus.NONE) return StartWalk.NoDeviceToken
        walks.active()?.let { return StartWalk.AlreadyActive(it.id) }
        val wasOn = recorder.isOn()
        if (!wasOn) recorder.start()?.let { return StartWalk.Blocked(it) }
        val id = UUID.randomUUID().toString()
        walks.insert(WalkEntity(id = id, startedAtMs = clock.nowMs(), startedRecording = !wasOn))
        synchronized(lock) {
            activeId = id
            loaded = true
        }
        return StartWalk.Started(id)
    }

    /** Stops tagging, fixes the local point count and waits to be finished on the server. */
    suspend fun finish(walkId: String) {
        val walk = walks.get(walkId) ?: return
        if (walk.state != WalkEntity.STATE_ACTIVE) return
        stopTagging(walkId)
        walks.markWaiting(walkId, clock.nowMs(), walks.pointCount(walkId))
        if (walk.startedRecording) recorder.stop()
        requestSync()
    }

    /** The walk's points stay and are uploaded as track points; the walk is never finished. */
    suspend fun abandon(walkId: String) {
        val walk = walks.get(walkId) ?: return
        stopTagging(walkId)
        if (walks.abandon(walkId, clock.nowMs()) > 0 &&
            walk.state == WalkEntity.STATE_ACTIVE && walk.startedRecording
        ) {
            recorder.stop()
        }
    }

    private fun stopTagging(walkId: String) {
        synchronized(lock) {
            if (activeId == walkId || !loaded) activeId = null
            loaded = true
        }
    }
}
