package farm.farmtwin.app.net

import kotlinx.coroutines.runBlocking
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.concurrent.TimeUnit

/** Design D5, D7 and spec phone-setup "Each token only where it belongs". */
class ApiClientTest {
    private val server = MockWebServer().apply { start() }
    private val api = ApiClient(ApiClient.httpClient(debug = false)) { server.url("/").toString().trimEnd('/') }
    private val device = "ftd_device_token_1234"
    private val admin = "fta_admin_token_5678"

    @After
    fun tearDown() = server.shutdown()

    private fun json(body: String, code: Int = 200) =
        MockResponse().setResponseCode(code).setHeader("Content-Type", "application/json").setBody(body)

    @Test
    fun timeoutsWaitForASleepingServer() {
        val c = ApiClient.httpClient(debug = false)
        assertEquals(30_000, c.connectTimeoutMillis)
        assertEquals(100_000, c.readTimeoutMillis)
        assertEquals(120_000, c.callTimeoutMillis)
        assertTrue("must wait at least 90 s for a response", c.readTimeoutMillis >= 90_000)
    }

    @Test
    fun eachTokenOnlyOnItsOwnEndpoints() = runBlocking<Unit> {
        server.enqueue(json("""{"device_id":"d1","name":"Moto G45","server_time":"2026-12-18T10:00:00.123456Z"}"""))
        server.enqueue(json("""{"accepted":[],"duplicates":[],"conflicts":[],"rejected":[],"server_time":"2026-12-18T10:00:00Z"}"""))
        server.enqueue(json("""{"units":[]}"""))

        val me = api.deviceMe(device) as ApiResult.Ok
        assertEquals("Moto G45", me.value.name)
        api.uploadPoints(device, """{"points":[]}""")
        api.units(admin)

        val r1 = server.takeRequest(1, TimeUnit.SECONDS)!!
        assertEquals("GET", r1.method)
        assertEquals("/api/device/me", r1.path)
        assertEquals("Bearer $device", r1.getHeader("Authorization"))

        val r2 = server.takeRequest(1, TimeUnit.SECONDS)!!
        assertEquals("POST", r2.method)
        assertEquals("/api/device/points", r2.path)
        assertEquals("Bearer $device", r2.getHeader("Authorization"))
        assertFalse(r2.headers.toString().contains(admin))

        val r3 = server.takeRequest(1, TimeUnit.SECONDS)!!
        assertEquals("/api/units", r3.path)
        assertEquals("Bearer $admin", r3.getHeader("Authorization"))
        assertFalse(r3.headers.toString().contains(device))
        // no request carries both: each has exactly one Authorization header
        for (r in listOf(r1, r2, r3)) assertEquals(1, r.headers.values("Authorization").size)
    }

    @Test
    fun errorJsonIsParsed() = runBlocking<Unit> {
        server.enqueue(json("""{"error":"invalid_body","message":"Body must be {\"points\": [...]}"}""", 422))
        val r = api.uploadPoints(device, "{}") as ApiResult.HttpError
        assertEquals(422, r.code)
        assertEquals("invalid_body", r.error)
        assertTrue(r.message!!.startsWith("Body must be"))
    }

    @Test
    fun nonJsonErrorStillGivesTheStatus() = runBlocking<Unit> {
        server.enqueue(MockResponse().setResponseCode(502).setBody("<html>Bad gateway</html>"))
        val r = api.deviceMe(device) as ApiResult.HttpError
        assertEquals(502, r.code)
        assertEquals(null, r.error)
    }

    @Test
    fun noServerIsANetworkError() = runBlocking<Unit> {
        server.shutdown()
        assertTrue(api.deviceMe(device) is ApiResult.NetworkError)
    }

    @Test
    fun logsHideTheAuthorizationHeader() {
        val lines = mutableListOf<String>()
        val client = OkHttpClient.Builder()
            .addInterceptor(ApiClient.loggingInterceptor { lines += it })
            .build()
        server.enqueue(MockResponse().setBody("{}"))
        client.newCall(
            Request.Builder().url(server.url("/api/device/me")).header("Authorization", "Bearer $device").build(),
        ).execute().close()
        val log = lines.joinToString("\n")
        assertTrue(log.contains("Authorization: ██"))
        assertFalse(log.contains(device))
    }
}
