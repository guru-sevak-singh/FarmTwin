package farm.farmtwin.app.net

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.Json
import okhttp3.Interceptor
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.logging.HttpLoggingInterceptor
import java.io.IOException
import java.util.concurrent.TimeUnit

@Serializable
data class DeviceMe(
    @SerialName("device_id") val deviceId: String,
    val name: String,
    @SerialName("server_time") val serverTime: String,
)

@Serializable
data class RejectedPoint(val id: String? = null, val reason: String)

@Serializable
data class UploadResponse(
    val accepted: List<String> = emptyList(),
    val duplicates: List<String> = emptyList(),
    val conflicts: List<String> = emptyList(),
    val rejected: List<RejectedPoint> = emptyList(),
    @SerialName("server_time") val serverTime: String? = null,
)

@Serializable
private data class ErrorBody(val error: String? = null, val message: String? = null)

sealed interface ApiResult<out T> {
    data class Ok<T>(val value: T) : ApiResult<T>

    /** The server answered with an error status; `error`/`message` from its JSON, if any. */
    data class HttpError(
        val code: Int,
        val error: String?,
        val message: String?,
        /** The whole error body as sent (with details such as a crossing location), if JSON. */
        val body: String? = null,
    ) : ApiResult<Nothing>

    /** No answer: no network, DNS failure, connection refused or a timeout. */
    data class NetworkError(val cause: IOException) : ApiResult<Nothing>
}

/**
 * The few FarmTwin endpoints the phone uses (design D5). The device token only ever goes to
 * `/api/device/...` and the admin token only to other paths (spec phone-setup).
 */
class ApiClient(
    private val http: OkHttpClient,
    private val baseUrl: suspend () -> String,
) {
    suspend fun deviceMe(deviceToken: String): ApiResult<DeviceMe> =
        call(deviceRequest("/api/device/me", deviceToken).get().build()) { json.decodeFromString(it) }

    suspend fun uploadPoints(deviceToken: String, body: String): ApiResult<UploadResponse> =
        call(deviceRequest("/api/device/points", deviceToken).post(body.toRequestBody(JSON)).build()) {
            json.decodeFromString(it)
        }

    /** Finish a boundary walk (spec phone-boundary-walk); the result JSON is kept as sent. */
    suspend fun finishWalk(deviceToken: String, walkId: String, pointCount: Int): ApiResult<String> =
        call(
            deviceRequest("/api/device/walks/$walkId/finish", deviceToken)
                .post("""{"point_count":$pointCount}""".toRequestBody(JSON)).build(),
        ) { text -> text.also { json.parseToJsonElement(it) } }

    /**
     * A queued planning edit (spec phone-planning), sent exactly as stored with the admin
     * token. The answer is returned as text, checked to be JSON.
     */
    suspend fun adminSend(adminToken: String, method: String, path: String, body: String?): ApiResult<String> =
        call(
            adminRequest(path, adminToken)
                .method(method, body?.toRequestBody(JSON) ?: if (method == "GET") null else "{}".toRequestBody(JSON))
                .build(),
        ) { text -> text.also { json.parseToJsonElement(it) } }

    /** A planning read for the offline cache (design D4). */
    suspend fun adminGet(adminToken: String, path: String): ApiResult<String> = adminSend(adminToken, "GET", path, null)

    /** Read-only admin check (spec phone-setup): only the status matters. */
    suspend fun units(adminToken: String): ApiResult<Unit> =
        call(adminRequest("/api/units", adminToken).get().build()) { }

    private suspend fun deviceRequest(path: String, token: String): Request.Builder {
        require(path.startsWith(DEVICE_PREFIX)) { "device token only on device endpoints" }
        return Request.Builder().url(baseUrl() + path).header("Authorization", "Bearer $token")
    }

    private suspend fun adminRequest(path: String, token: String): Request.Builder {
        require(!path.startsWith(DEVICE_PREFIX)) { "admin token never on device endpoints" }
        return Request.Builder().url(baseUrl() + path).header("Authorization", "Bearer $token")
    }

    private suspend fun <T> call(request: Request, parse: (String) -> T): ApiResult<T> =
        withContext(Dispatchers.IO) {
            try {
                http.newCall(request).execute().use { resp ->
                    val text = resp.body?.string().orEmpty()
                    if (resp.isSuccessful) {
                        try {
                            ApiResult.Ok(parse(text))
                        } catch (e: IllegalArgumentException) {
                            // a 200 we cannot read, e.g. a proxy page while the server wakes up
                            ApiResult.HttpError(resp.code, "unreadable_response", e.message)
                        }
                    } else {
                        val err = runCatching { json.decodeFromString<ErrorBody>(text) }.getOrNull()
                        ApiResult.HttpError(resp.code, err?.error, err?.message, text.takeIf { err != null })
                    }
                }
            } catch (e: IOException) {
                ApiResult.NetworkError(e)
            }
        }

    companion object {
        const val DEVICE_PREFIX = "/api/device/"
        private val JSON = "application/json".toMediaType()
        private val json = Json { ignoreUnknownKeys = true }

        // Render's free tier takes 30-60 s to wake up (design D5).
        const val CONNECT_TIMEOUT_S = 30L
        const val READ_TIMEOUT_S = 100L
        const val CALL_TIMEOUT_S = 120L

        fun httpClient(debug: Boolean): OkHttpClient = OkHttpClient.Builder()
            .connectTimeout(CONNECT_TIMEOUT_S, TimeUnit.SECONDS)
            .readTimeout(READ_TIMEOUT_S, TimeUnit.SECONDS)
            .writeTimeout(READ_TIMEOUT_S, TimeUnit.SECONDS)
            .callTimeout(CALL_TIMEOUT_S, TimeUnit.SECONDS)
            .apply { if (debug) addInterceptor(loggingInterceptor()) }
            .build()

        /** Debug builds only: request lines and headers, with the token hidden. */
        fun loggingInterceptor(
            logger: HttpLoggingInterceptor.Logger = HttpLoggingInterceptor.Logger.DEFAULT,
        ): Interceptor = HttpLoggingInterceptor(logger).apply {
            level = HttpLoggingInterceptor.Level.HEADERS
            redactHeader("Authorization")
        }
    }
}
