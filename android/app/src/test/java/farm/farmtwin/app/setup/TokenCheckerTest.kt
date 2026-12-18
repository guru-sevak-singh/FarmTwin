package farm.farmtwin.app.setup

import farm.farmtwin.app.TestEnv
import farm.farmtwin.app.data.ServerState
import farm.farmtwin.app.data.TokenKind
import farm.farmtwin.app.data.TokenStatus
import kotlinx.coroutines.runBlocking
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.SocketPolicy
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import java.time.Instant

/** Spec phone-setup: token checks and the clock check (design D8). */
@RunWith(RobolectricTestRunner::class)
class TokenCheckerTest {
    private val env = TestEnv()
    private val serverNow = Instant.parse("2026-12-18T10:00:00Z")

    @After
    fun tearDown() = env.close()

    private fun me(serverTime: Instant = serverNow) = MockResponse().setBody(
        """{"device_id":"7f1c","name":"Moto G45","server_time":"$serverTime"}""",
    )

    private fun saveDevice() = runBlocking<Unit> {
        env.tokens.save(TokenKind.DEVICE, "ftd_token")
        env.settings.setDeviceTokenStatus(TokenStatus.UNCHECKED)
    }

    @Test
    fun noTokenNoRequest() = runBlocking<Unit> {
        assertEquals(CheckOutcome.NO_TOKEN, env.checker.checkDevice())
        assertEquals(0, env.server.requestCount)
    }

    @Test
    fun validDeviceToken() = runBlocking<Unit> {
        saveDevice()
        env.clock.now = serverNow.toEpochMilli()
        env.server.enqueue(me())
        assertEquals(CheckOutcome.OK, env.checker.checkDevice())
        val s = env.settings.current()
        assertEquals(TokenStatus.OK, s.deviceTokenStatus)
        assertEquals("Moto G45", s.deviceName)
        assertEquals(ServerState.REACHABLE, s.serverState)
        assertEquals(0L, s.clockOffsetMs)
        assertNull(TokenChecker.clockWarningOffset(s.clockOffsetMs))
    }

    @Test
    fun wrongDeviceToken() = runBlocking<Unit> {
        saveDevice()
        env.server.enqueue(MockResponse().setResponseCode(401).setBody("""{"error":"invalid_token","message":"x"}"""))
        assertEquals(CheckOutcome.REJECTED, env.checker.checkDevice())
        assertEquals(TokenStatus.REJECTED, env.settings.current().deviceTokenStatus)
        assertEquals(ServerState.TOKEN_REJECTED, env.settings.current().serverState)
    }

    @Test
    fun serverAsleepOrOfflineLeavesTheTokenUnchecked() = runBlocking<Unit> {
        saveDevice()
        env.server.enqueue(MockResponse().setSocketPolicy(SocketPolicy.DISCONNECT_AT_START))
        assertEquals(CheckOutcome.UNREACHABLE, env.checker.checkDevice())
        assertEquals(TokenStatus.UNCHECKED, env.settings.current().deviceTokenStatus)
        assertEquals(ServerState.UNREACHABLE, env.settings.current().serverState)
        assertEquals("ftd_token", env.tokens.get(TokenKind.DEVICE)) // still saved
    }

    @Test
    fun phoneClockFiveMinutesFast() = runBlocking<Unit> {
        saveDevice()
        env.clock.now = serverNow.toEpochMilli() + 5 * 60_000
        env.server.enqueue(me())
        env.checker.checkDevice()
        val offset = env.settings.current().clockOffsetMs
        assertEquals(300_000L, offset)
        assertEquals(300_000L, TokenChecker.clockWarningOffset(offset)) // positive: phone ahead
    }

    @Test
    fun clockWithin60SecondsIsFine() {
        assertNull(TokenChecker.clockWarningOffset(60_000))
        assertNull(TokenChecker.clockWarningOffset(-60_000))
        assertEquals(-61_000L, TokenChecker.clockWarningOffset(-61_000))
    }

    @Test
    fun adminTokenAcceptedAndRejected() = runBlocking<Unit> {
        env.tokens.save(TokenKind.ADMIN, "fta_admin")
        env.server.enqueue(MockResponse().setBody("""{"units":[]}"""))
        assertEquals(CheckOutcome.OK, env.checker.checkAdmin())
        assertEquals(TokenStatus.OK, env.settings.current().adminTokenStatus)
        assertEquals("/api/units", env.server.takeRequest().path)

        env.server.enqueue(MockResponse().setResponseCode(401))
        assertEquals(CheckOutcome.REJECTED, env.checker.checkAdmin())
        assertEquals(TokenStatus.REJECTED, env.settings.current().adminTokenStatus)
        // the device token is untouched: recording and sync do not depend on the admin token
        assertEquals(TokenStatus.NONE, env.settings.current().deviceTokenStatus)
    }
}
