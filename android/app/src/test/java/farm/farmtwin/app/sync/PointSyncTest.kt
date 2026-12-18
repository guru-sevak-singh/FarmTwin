package farm.farmtwin.app.sync

import farm.farmtwin.app.TestEnv
import farm.farmtwin.app.data.PointEntity
import farm.farmtwin.app.data.ServerState
import farm.farmtwin.app.data.TokenKind
import farm.farmtwin.app.data.TokenStatus
import farm.farmtwin.app.net.ApiClient
import farm.farmtwin.app.testPoint
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.async
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withContext
import okhttp3.OkHttpClient
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.SocketPolicy
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import java.util.concurrent.TimeUnit

/** Spec phone-point-sync: batches, per-point outcomes, retries, back-off and pausing. */
@RunWith(RobolectricTestRunner::class)
class PointSyncTest {
    private var env = TestEnv()
    private val fake = FakeServer()

    @After
    fun tearDown() = env.close()

    private fun ready(points: Int): List<PointEntity> = runBlocking {
        env.server.dispatcher = fake
        env.tokens.save(TokenKind.DEVICE, "ftd_device")
        env.tokens.save(TokenKind.ADMIN, "fta_admin")
        env.settings.setDeviceTokenStatus(TokenStatus.OK)
        val list = (0 until points).map { testPoint(it) }
        withContext(Dispatchers.IO) { env.dao.insertAll(list.shuffled()) }
        list
    }

    private suspend fun state(id: String) = env.dao.get(id)!!.state

    @Test
    fun batchesOfAtMost500OldestFirstWithTheDeviceTokenOnly() = runBlocking<Unit> {
        val points = ready(1234)
        assertEquals(RunOutcome.Finished(StepResult.DONE), env.engine.runOnce())
        assertEquals(listOf(500, 500, 234), fake.batches.map { fake.recordedAtOf(it).size })
        val times = fake.batches.flatMap { fake.recordedAtOf(it) }
        assertEquals(times.sorted(), times)
        assertEquals(points.size, times.toSet().size)
        assertEquals(0, env.dao.unsentCountNow())
        repeat(3) {
            val r = env.server.takeRequest()
            assertEquals("Bearer ftd_device", r.getHeader("Authorization"))
        }
        val s = env.settings.current()
        assertEquals(ServerState.REACHABLE, s.serverState)
        assertEquals(env.clock.now, s.lastUploadAtMs)
    }

    @Test
    fun responseLostBatchResentIdenticallyAndMarkedSyncedAsDuplicates() = runBlocking<Unit> {
        val points = ready(100)
        fake.loseAnswer = { it == 1 } // stored by the server, but the answer never arrives
        assertEquals(RunOutcome.Finished(StepResult.RETRY), env.engine.runOnce())
        assertEquals(100, env.dao.unsentCountNow())
        assertEquals(100, fake.stored.size)

        assertEquals(RunOutcome.Finished(StepResult.DONE), env.engine.runOnce(force = true))
        assertEquals(fake.batches[0], fake.batches[1]) // byte-for-byte the same
        assertEquals(0, env.dao.unsentCountNow())
        points.forEach { assertEquals(PointEntity.STATE_SYNCED, state(it.id)) }
        assertTrue(fake.acceptedCount.values.all { it == 1 })
    }

    @Test
    fun oneBadPointInABatchOf500() = runBlocking<Unit> {
        val points = ready(500)
        val bad = points[123].id
        fake.reject = { p -> if (p["id"].toString().contains(bad)) "lat_out_of_range" else null }
        assertEquals(RunOutcome.Finished(StepResult.DONE), env.engine.runOnce())
        assertEquals(1, fake.batches.size) // the rejected point is not resent
        assertEquals(PointEntity.STATE_REJECTED, state(bad))
        assertEquals("lat_out_of_range", env.dao.get(bad)!!.reason)
        assertEquals(499, points.count { state(it.id) == PointEntity.STATE_SYNCED })

        env.engine.runOnce(force = true)
        assertEquals(1, fake.batches.size) // still not resent
    }

    @Test
    fun conflictsAreKeptAndNotResent() = runBlocking<Unit> {
        val points = ready(3)
        // the server already holds a different point with the first id
        fake.stored[points[0].id] = kotlinx.serialization.json.buildJsonObject { }
        env.engine.runOnce()
        assertEquals(PointEntity.STATE_CONFLICT, state(points[0].id))
        assertEquals(PointEntity.STATE_SYNCED, state(points[1].id))
        env.engine.runOnce(force = true)
        assertEquals(1, fake.batches.size)
    }

    @Test
    fun aPointInNoListStaysUnsent() = runBlocking<Unit> {
        val points = ready(10)
        val missing = points[4].id
        fake.ignore = { p -> p["id"].toString().contains(missing) }
        env.engine.runOnce()
        assertEquals(PointEntity.STATE_UNSENT, state(missing))
        assertEquals(9, points.count { state(it.id) == PointEntity.STATE_SYNCED })
        // the next batch holds it again
        fake.ignore = { false }
        env.engine.runOnce(force = true)
        assertEquals(PointEntity.STATE_SYNCED, state(missing))
    }

    @Test
    fun fiveHundredRetriesTheSameBatchWithGrowingWaits() = runBlocking<Unit> {
        ready(600)
        fake.beforeStore = { n -> if (n <= 8) MockResponse().setResponseCode(503) else null }
        val waits = mutableListOf<Long>()
        repeat(8) {
            val out = env.engine.runOnce()
            assertEquals(RunOutcome.Finished(StepResult.RETRY), out)
            val s = env.settings.current()
            waits += s.backoffMs
            // before the wait is over, nothing is sent
            assertTrue(env.engine.runOnce() is RunOutcome.BackingOff)
            env.clock.now = s.nextAttemptAtMs
        }
        assertEquals(listOf(5_000L, 10_000L, 20_000L, 40_000L, 80_000L, 160_000L, 300_000L, 300_000L), waits)
        assertEquals(ServerState.WAKING, env.settings.current().serverState)
        assertTrue(fake.batches.take(8).all { it == fake.batches[0] }) // same points, same content
        assertEquals(RunOutcome.Finished(StepResult.DONE), env.engine.runOnce())
        assertEquals(fake.batches[0], fake.batches[8])
        assertEquals(0L, env.settings.current().backoffMs) // reset by success
        assertEquals(0, env.dao.unsentCountNow())
    }

    @Test
    fun timeoutRetriesTheSameBatch() = runBlocking<Unit> {
        env.close()
        val shortClient = OkHttpClient.Builder().readTimeout(1, TimeUnit.SECONDS).build()
        env = TestEnv(http = shortClient)
        ready(20)
        fake.beforeStore = { n -> if (n == 1) MockResponse().setSocketPolicy(SocketPolicy.NO_RESPONSE) else null }
        assertEquals(RunOutcome.Finished(StepResult.RETRY), env.engine.runOnce())
        assertEquals(ServerState.UNREACHABLE, env.settings.current().serverState)
        assertEquals(20, env.dao.unsentCountNow())
        // a new point arrives meanwhile: the retry still sends exactly the first batch
        withContext(Dispatchers.IO) { env.dao.insert(testPoint(-5)) }
        env.engine.runOnce(force = true)
        assertEquals(fake.batches[0], fake.batches[1])
        env.engine.runOnce(force = true)
        assertEquals(0, env.dao.unsentCountNow())
    }

    @Test
    fun serverColdStartOf50SecondsSucceedsFirstTime() = runBlocking<Unit> {
        // the real timeouts (design D5); this test waits 50 s on purpose
        assertTrue(env.http.readTimeoutMillis == ApiClient.READ_TIMEOUT_S.toInt() * 1000)
        ready(10)
        env.server.dispatcher = object : okhttp3.mockwebserver.Dispatcher() {
            override fun dispatch(request: okhttp3.mockwebserver.RecordedRequest): MockResponse =
                fake.dispatch(request).setHeadersDelay(50, TimeUnit.SECONDS)
        }
        assertEquals(RunOutcome.Finished(StepResult.DONE), env.engine.runOnce())
        assertEquals(1, fake.batches.size)
        assertEquals(0, env.dao.unsentCountNow())
    }

    @Test
    fun unexpected422PausesUploadsUntilSyncNow() = runBlocking<Unit> {
        ready(30)
        fake.beforeStore = { n ->
            if (n == 1) MockResponse().setResponseCode(422).setBody("""{"error":"invalid_body","message":"Bad batch"}""") else null
        }
        assertEquals(RunOutcome.Finished(StepResult.BLOCKED), env.engine.runOnce())
        val s = env.settings.current()
        assertTrue(s.uploadPaused)
        assertEquals("invalid_body", s.pauseErrorCode)
        assertEquals("Bad batch", s.pauseMessage)
        assertEquals(30, env.dao.unsentCountNow())
        // paused: nothing more is sent by the timers
        env.engine.runOnce()
        assertEquals(1, fake.batches.size)
        // "Sync now" resumes
        assertEquals(RunOutcome.Finished(StepResult.DONE), env.engine.runOnce(force = true))
        assertEquals(false, env.settings.current().uploadPaused)
        assertEquals(0, env.dao.unsentCountNow())
    }

    @Test
    fun rotatedDeviceTokenStopsSendingThenResumesWithEverythingQueued() = runBlocking<Unit> {
        ready(50)
        fake.beforeStore = { n -> if (n == 1) MockResponse().setResponseCode(401).setBody("""{"error":"invalid_token"}""") else null }
        assertEquals(RunOutcome.Finished(StepResult.BLOCKED), env.engine.runOnce())
        assertEquals(TokenStatus.REJECTED, env.settings.current().deviceTokenStatus)
        assertEquals(ServerState.TOKEN_REJECTED, env.settings.current().serverState)
        // recording goes on: new points are stored, none sent
        withContext(Dispatchers.IO) { (50 until 80).forEach { env.dao.insert(testPoint(it)) } }
        env.engine.runOnce(force = true)
        assertEquals(1, fake.batches.size)
        assertEquals(80, env.dao.unsentCountNow())

        // the farmer enters the new token: it is checked, then every waiting point goes up
        env.tokens.save(TokenKind.DEVICE, "ftd_new")
        env.settings.setDeviceTokenStatus(TokenStatus.UNCHECKED)
        assertEquals(RunOutcome.Finished(StepResult.DONE), env.engine.runOnce(force = true))
        assertEquals(0, env.dao.unsentCountNow())
        assertEquals(TokenStatus.OK, env.settings.current().deviceTokenStatus)
    }

    @Test
    fun noDeviceTokenNoRequest() = runBlocking<Unit> {
        env.server.dispatcher = fake
        withContext(Dispatchers.IO) { env.dao.insert(testPoint(1)) }
        assertEquals(RunOutcome.Finished(StepResult.BLOCKED), env.engine.runOnce())
        assertEquals(0, env.server.requestCount)
    }

    @Test
    fun clockIsCheckedAfterEachUpload() = runBlocking<Unit> {
        ready(1)
        env.clock.now = java.time.Instant.parse("2026-12-18T10:05:00Z").toEpochMilli()
        env.engine.runOnce()
        assertEquals(300_000L, env.settings.current().clockOffsetMs)
    }

    @Test
    fun backoffSequence() {
        var b = 0L
        val seen = (1..9).map { b = Backoff.next(b); b }
        assertEquals(listOf(5_000L, 10_000L, 20_000L, 40_000L, 80_000L, 160_000L, 300_000L, 300_000L, 300_000L), seen)
    }

    @Test
    fun oneRunAtATime() = runBlocking<Unit> {
        ready(10)
        env.server.dispatcher = object : okhttp3.mockwebserver.Dispatcher() {
            override fun dispatch(request: okhttp3.mockwebserver.RecordedRequest): MockResponse =
                fake.dispatch(request).setHeadersDelay(1, TimeUnit.SECONDS)
        }
        val first = async(Dispatchers.IO) { env.engine.runOnce() }
        kotlinx.coroutines.delay(300)
        assertEquals(RunOutcome.AlreadyRunning, env.engine.runOnce(force = true))
        assertEquals(RunOutcome.Finished(StepResult.DONE), first.await())
        assertEquals(1, fake.batches.size)
    }
}
