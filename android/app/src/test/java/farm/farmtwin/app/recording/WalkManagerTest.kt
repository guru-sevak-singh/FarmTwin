package farm.farmtwin.app.recording

import farm.farmtwin.app.TestEnv
import farm.farmtwin.app.data.PointEntity
import farm.farmtwin.app.data.TokenStatus
import farm.farmtwin.app.data.WalkEntity
import farm.farmtwin.app.testPoint
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withContext
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import java.util.concurrent.TimeUnit

/** Task 1.2 (spec phone-boundary-walk, design D1): start, finish and abandon. */
@RunWith(RobolectricTestRunner::class)
class WalkManagerTest {
    private val env = TestEnv()

    private class FakeRecorder(var on: Boolean = false, var block: StartBlock? = null) : Recorder {
        var starts = 0
        var stops = 0
        override suspend fun isOn() = on
        override suspend fun start(): StartBlock? {
            block?.let { return it }
            starts++
            on = true
            return null
        }
        override suspend fun stop() {
            stops++
            on = false
        }
    }

    private val recorder = FakeRecorder()
    private var syncRequests = 0
    private val walks = WalkManager(env.db, env.settings, recorder, env.clock) { syncRequests++ }

    @After
    fun tearDown() = env.close()

    private var n = 0

    /** What the GPS thread does for each fix. */
    private suspend fun fix(): PointEntity = withContext(Dispatchers.IO) {
        var stored: PointEntity? = null
        walks.insertPoint { walkId -> testPoint(n++).copy(walkId = walkId).also { stored = it } }
        stored!!
    }

    private suspend fun withToken() = env.settings.setDeviceTokenStatus(TokenStatus.OK)

    @Test
    fun onlyPointsBetweenStartAndFinishCarryTheWalkId() = runBlocking<Unit> {
        withToken()
        val before = List(3) { fix() }
        val id = (walks.start() as StartWalk.Started).walkId
        val during = List(5) { fix() }
        walks.finish(id)
        val after = List(2) { fix() }

        before.forEach { assertNull(env.dao.get(it.id)!!.walkId) }
        during.forEach { assertEquals(id, env.dao.get(it.id)!!.walkId) }
        after.forEach { assertNull(env.dao.get(it.id)!!.walkId) }
        val walk = env.db.walkDao().get(id)!!
        assertEquals(WalkEntity.STATE_WAITING, walk.state)
        assertEquals(5, walk.pointCount)
        assertEquals(1, syncRequests)
    }

    @Test
    fun aWalkStartsRecordingAndStopsItAgain() = runBlocking<Unit> {
        withToken()
        val id = (walks.start() as StartWalk.Started).walkId
        assertEquals(1, recorder.starts)
        assertTrue(env.db.walkDao().get(id)!!.startedRecording)
        walks.finish(id)
        assertEquals(1, recorder.stops)
        assertFalse(recorder.on)
    }

    @Test
    fun recordingThatWasAlreadyOnStaysOn() = runBlocking<Unit> {
        withToken()
        recorder.on = true
        val id = (walks.start() as StartWalk.Started).walkId
        walks.finish(id)
        assertEquals(0, recorder.starts)
        assertEquals(0, recorder.stops)
        assertTrue(recorder.on)
    }

    @Test
    fun noDeviceTokenNoWalk() = runBlocking<Unit> {
        assertEquals(StartWalk.NoDeviceToken, walks.start())
        assertEquals(0, recorder.starts)
    }

    @Test
    fun secondWalkBlockedWhileOneIsActive() = runBlocking<Unit> {
        withToken()
        val id = (walks.start() as StartWalk.Started).walkId
        assertEquals(StartWalk.AlreadyActive(id), walks.start())
    }

    @Test
    fun permissionProblemStartsNoWalk() = runBlocking<Unit> {
        withToken()
        recorder.block = StartBlock.NO_PRECISE_LOCATION
        assertEquals(StartWalk.Blocked(StartBlock.NO_PRECISE_LOCATION), walks.start())
        assertNull(env.db.walkDao().active())
    }

    @Test
    fun abandonedWalkKeepsItsPointsAsTrackPoints() = runBlocking<Unit> {
        withToken()
        val id = (walks.start() as StartWalk.Started).walkId
        val during = List(4) { fix() }
        walks.abandon(id)
        val after = fix()
        assertEquals(WalkEntity.STATE_ABANDONED, env.db.walkDao().get(id)!!.state)
        during.forEach { assertEquals(PointEntity.STATE_UNSENT, env.dao.get(it.id)!!.state) }
        assertNull(env.dao.get(after.id)!!.walkId)
        assertEquals(1, recorder.stops)
        assertTrue(env.db.walkDao().waiting().isEmpty())
    }

    @Test
    fun anActiveWalkIsFoundAgainAfterARestart() = runBlocking<Unit> {
        withToken()
        val id = (walks.start() as StartWalk.Started).walkId
        // a new process: a fresh manager reads the active walk before storing the first fix
        val restarted = WalkManager(env.db, env.settings, recorder, env.clock) {}
        var tagged: String? = "unset"
        withContext(Dispatchers.IO) { restarted.insertPoint { w -> testPoint(99).copy(walkId = w).also { tagged = w } } }
        assertEquals(id, tagged)
    }

    @Test
    fun cleanUpKeepsPointsOfAWaitingWalk() = runBlocking<Unit> {
        withToken()
        val id = (walks.start() as StartWalk.Started).walkId
        val p = fix()
        walks.finish(id)
        env.dao.markSynced(listOf(p.id), env.clock.now)
        val later = p.recordedAtMs + TimeUnit.DAYS.toMillis(40)
        assertEquals(0, Retention.cleanUp(env.dao, later))
        env.db.walkDao().settle(id, WalkEntity.STATE_FINISHED, "{}", null)
        assertEquals(1, Retention.cleanUp(env.dao, later))
    }
}
