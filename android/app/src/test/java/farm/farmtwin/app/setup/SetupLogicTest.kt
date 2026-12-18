package farm.farmtwin.app.setup

import farm.farmtwin.app.TestEnv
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

/** Spec phone-setup scenarios for saving the Setup screen. */
@RunWith(RobolectricTestRunner::class)
class SetupLogicTest {
    private val env = TestEnv()
    private val logic = SetupLogic(env.settings, env.tokens, env.checker)
    private val url get() = env.server.url("/").toString().trimEnd('/').replace("localhost", "127.0.0.1")
    private val me = MockResponse().setBody("""{"device_id":"d","name":"Moto G45","server_time":"2026-12-18T10:00:00Z"}""")

    @After
    fun tearDown() = env.close()

    @Test
    fun firstOpenShowsTheDefaultAddressAndNoToken() = runBlocking<Unit> {
        val s = env.settings.current()
        assertEquals("https://farmtwin.onrender.com", s.serverUrl)
        assertEquals(TokenStatus.NONE, s.deviceTokenStatus) // start-recording is disabled
    }

    @Test
    fun insecurePublicAddressRefusedAndNothingSaved() = runBlocking<Unit> {
        val r = logic.save("http://example.com", "ftd_x", "")
        assertEquals(SetupLogic.Outcome.InvalidAddress(ServerAddress.Reason.HTTP_NOT_ALLOWED), r)
        assertNull(env.tokens.get(TokenKind.DEVICE))
        assertEquals(ServerAddress.DEFAULT, env.settings.current().serverUrl)
    }

    @Test
    fun validTokenIsShownAsWorking() = runBlocking<Unit> {
        env.server.enqueue(me)
        val r = logic.save(url, "ftd_good", "") as SetupLogic.Outcome.Saved
        assertEquals(CheckOutcome.OK, r.device)
        assertEquals(TokenStatus.OK, env.settings.current().deviceTokenStatus)
        assertEquals(url, env.settings.current().serverUrl)
        assertEquals("/api/device/me", env.server.takeRequest().path) // the address applies at once
    }

    @Test
    fun wrongTokenIsNotMarkedWorking() = runBlocking<Unit> {
        env.server.enqueue(MockResponse().setResponseCode(401).setBody("""{"error":"invalid_token"}"""))
        val r = logic.save(url, "ftd_bad", "") as SetupLogic.Outcome.Saved
        assertEquals(CheckOutcome.REJECTED, r.device)
        assertEquals(TokenStatus.REJECTED, env.settings.current().deviceTokenStatus)
    }

    @Test
    fun serverAsleepTokenSavedAsNotCheckedYet() = runBlocking<Unit> {
        env.server.enqueue(MockResponse().setSocketPolicy(SocketPolicy.DISCONNECT_AT_START))
        val r = logic.save(url, "ftd_maybe", "") as SetupLogic.Outcome.Saved
        assertEquals(CheckOutcome.UNREACHABLE, r.device)
        assertEquals(TokenStatus.UNCHECKED, env.settings.current().deviceTokenStatus) // recording may start
        assertEquals("ftd_maybe", env.tokens.get(TokenKind.DEVICE))
    }

    @Test
    fun adminTokenIsOptionalAndCheckedOnItsOwn() = runBlocking<Unit> {
        env.server.enqueue(me)
        env.server.enqueue(MockResponse().setBody("""{"units":[]}"""))
        val r = logic.save(url, "ftd_good", "fta_admin") as SetupLogic.Outcome.Saved
        assertEquals(CheckOutcome.OK, r.admin)
        assertEquals(TokenStatus.OK, env.settings.current().adminTokenStatus)
        assertEquals("Bearer ftd_good", env.server.takeRequest().getHeader("Authorization"))
        val units = env.server.takeRequest()
        assertEquals("/api/units", units.path)
        assertEquals("Bearer fta_admin", units.getHeader("Authorization"))

        logic.removeAdminToken()
        assertEquals(TokenStatus.NONE, env.settings.current().adminTokenStatus)
        assertNull(env.tokens.get(TokenKind.ADMIN))
        assertEquals(TokenStatus.OK, env.settings.current().deviceTokenStatus)
    }
}
