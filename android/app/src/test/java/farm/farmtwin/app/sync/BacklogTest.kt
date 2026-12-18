package farm.farmtwin.app.sync

import farm.farmtwin.app.TestEnv
import farm.farmtwin.app.data.TokenKind
import farm.farmtwin.app.data.TokenStatus
import farm.farmtwin.app.testPoint
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withContext
import okhttp3.mockwebserver.MockResponse
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner

/**
 * Spec phone-point-sync "Backlog after two days offline": 30,000 points, a server that loses
 * some answers and fails some requests. Every point ends synced exactly once, oldest first.
 */
@RunWith(RobolectricTestRunner::class)
class BacklogTest {
    private val env = TestEnv()
    private val fake = FakeServer()

    @After
    fun tearDown() = env.close()

    @Test
    fun thirtyThousandPointsSyncedExactlyOnceOldestFirst() = runBlocking<Unit> {
        env.server.dispatcher = fake
        env.tokens.save(TokenKind.DEVICE, "ftd_device")
        env.settings.setDeviceTokenStatus(TokenStatus.OK)
        val points = (0 until 30_000).map { testPoint(it) }
        withContext(Dispatchers.IO) { points.shuffled().chunked(1000).forEach { env.dao.insertAll(it) } }

        fake.loseAnswer = { n -> n % 7 == 3 } // stored, answer lost
        fake.beforeStore = { n -> if (n % 11 == 5) MockResponse().setResponseCode(502) else null } // failed

        var runs = 0
        while (env.dao.unsentCountNow() > 0) {
            env.engine.runOnce()
            env.clock.now = env.settings.current().nextAttemptAtMs.coerceAtLeast(env.clock.now) // let the wait pass
            assertTrue("too many runs", ++runs < 500)
        }

        assertEquals(30_000, fake.stored.size)
        assertEquals(points.map { it.id }.toSet(), fake.stored.keys)
        assertTrue("each point accepted exactly once", fake.acceptedCount.values.all { it == 1 })
        assertEquals(0, env.dao.unsentCountNow())

        // batches of at most 500; a retry repeats its batch exactly; new batches go oldest first
        val distinct = fake.batches.distinct()
        assertTrue(fake.batches.all { fake.recordedAtOf(it).size <= 500 })
        assertEquals(60, distinct.size)
        val firsts = distinct.map { fake.recordedAtOf(it) }
        for (i in 1 until firsts.size) assertTrue(firsts[i].first() > firsts[i - 1].last())
        for (i in 1 until fake.batches.size) {
            if (fake.batches[i] != fake.batches[i - 1]) {
                assertTrue(fake.recordedAtOf(fake.batches[i]).first() > fake.recordedAtOf(fake.batches[i - 1]).last())
            }
        }
        assertTrue(fake.batches.size > 60) // some were really retried
    }
}
