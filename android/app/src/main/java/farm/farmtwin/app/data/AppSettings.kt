package farm.farmtwin.app.data

import androidx.datastore.core.DataStore
import androidx.datastore.preferences.core.MutablePreferences
import androidx.datastore.preferences.core.Preferences
import androidx.datastore.preferences.core.booleanPreferencesKey
import androidx.datastore.preferences.core.edit
import androidx.datastore.preferences.core.longPreferencesKey
import androidx.datastore.preferences.core.stringPreferencesKey
import farm.farmtwin.app.setup.ServerAddress
import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map

/** What the phone knows about a token. NONE: nothing saved. */
enum class TokenStatus { NONE, UNCHECKED, OK, REJECTED }

/** The server state shown on Home (spec phone-point-sync). */
enum class ServerState { UNKNOWN, REACHABLE, WAKING, UNREACHABLE, TOKEN_REJECTED }

data class Settings(
    val serverUrl: String = ServerAddress.DEFAULT,
    val shouldRecord: Boolean = false,
    val deviceTokenStatus: TokenStatus = TokenStatus.NONE,
    val deviceName: String? = null,
    val adminTokenStatus: TokenStatus = TokenStatus.NONE,
    /** Phone clock minus server time, from the last check; null until the first one. */
    val clockOffsetMs: Long? = null,
    val serverState: ServerState = ServerState.UNKNOWN,
    val lastUploadAtMs: Long? = null,
    val backoffMs: Long = 0,
    val nextAttemptAtMs: Long = 0,
    val uploadPaused: Boolean = false,
    val pauseErrorCode: String? = null,
    val pauseMessage: String? = null,
    /** Ids of the batch being sent, so a retry sends exactly the same points. */
    val pendingBatchIds: List<String> = emptyList(),
)

/** Non-secret app state in Preferences DataStore. Tokens live in [TokenStore]. */
class AppSettings(private val store: DataStore<Preferences>) {
    private object K {
        val serverUrl = stringPreferencesKey("server_url")
        val shouldRecord = booleanPreferencesKey("should_record")
        val deviceStatus = stringPreferencesKey("device_token_status")
        val deviceName = stringPreferencesKey("device_name")
        val adminStatus = stringPreferencesKey("admin_token_status")
        val clockOffset = longPreferencesKey("clock_offset_ms")
        val serverState = stringPreferencesKey("server_state")
        val lastUpload = longPreferencesKey("last_upload_at_ms")
        val backoff = longPreferencesKey("backoff_ms")
        val nextAttempt = longPreferencesKey("next_attempt_at_ms")
        val paused = booleanPreferencesKey("upload_paused")
        val pauseCode = stringPreferencesKey("pause_error_code")
        val pauseMessage = stringPreferencesKey("pause_message")
        val pendingBatch = stringPreferencesKey("pending_batch_ids")
    }

    val flow: Flow<Settings> = store.data.map { p ->
        Settings(
            serverUrl = p[K.serverUrl] ?: ServerAddress.DEFAULT,
            shouldRecord = p[K.shouldRecord] ?: false,
            deviceTokenStatus = enumOr(p[K.deviceStatus], TokenStatus.NONE),
            deviceName = p[K.deviceName],
            adminTokenStatus = enumOr(p[K.adminStatus], TokenStatus.NONE),
            clockOffsetMs = p[K.clockOffset],
            serverState = enumOr(p[K.serverState], ServerState.UNKNOWN),
            lastUploadAtMs = p[K.lastUpload],
            backoffMs = p[K.backoff] ?: 0,
            nextAttemptAtMs = p[K.nextAttempt] ?: 0,
            uploadPaused = p[K.paused] ?: false,
            pauseErrorCode = p[K.pauseCode],
            pauseMessage = p[K.pauseMessage],
            pendingBatchIds = p[K.pendingBatch]?.split(',')?.filter { it.isNotEmpty() } ?: emptyList(),
        )
    }

    suspend fun current(): Settings = flow.first()

    suspend fun setServerUrl(url: String) = store.edit { it[K.serverUrl] = url }

    suspend fun setShouldRecord(on: Boolean) = store.edit { it[K.shouldRecord] = on }

    suspend fun setDeviceTokenStatus(status: TokenStatus, name: String? = null) = store.edit {
        it[K.deviceStatus] = status.name
        if (name != null) it[K.deviceName] = name
        if (status == TokenStatus.REJECTED) it[K.serverState] = ServerState.TOKEN_REJECTED.name
        if (status == TokenStatus.UNCHECKED && it[K.serverState] == ServerState.TOKEN_REJECTED.name) {
            it[K.serverState] = ServerState.UNKNOWN.name
        }
    }

    suspend fun setAdminTokenStatus(status: TokenStatus) = store.edit { it[K.adminStatus] = status.name }

    suspend fun setClockOffset(offsetMs: Long) = store.edit { it[K.clockOffset] = offsetMs }

    suspend fun setServerState(state: ServerState) = store.edit { it[K.serverState] = state.name }

    suspend fun recordUpload(atMs: Long) = store.edit {
        it[K.lastUpload] = atMs
        it[K.serverState] = ServerState.REACHABLE.name
    }

    suspend fun setBackoff(backoffMs: Long, nextAttemptAtMs: Long) = store.edit {
        it[K.backoff] = backoffMs
        it[K.nextAttempt] = nextAttemptAtMs
    }

    suspend fun pauseUploads(code: String?, message: String?) = store.edit {
        it[K.paused] = true
        it.putOrRemove(K.pauseCode, code)
        it.putOrRemove(K.pauseMessage, message)
    }

    suspend fun resumeUploads() = store.edit {
        it[K.paused] = false
        it.remove(K.pauseCode)
        it.remove(K.pauseMessage)
    }

    suspend fun setPendingBatch(ids: List<String>) = store.edit {
        if (ids.isEmpty()) it.remove(K.pendingBatch) else it[K.pendingBatch] = ids.joinToString(",")
    }

    private fun MutablePreferences.putOrRemove(key: Preferences.Key<String>, value: String?) {
        if (value == null) remove(key) else this[key] = value
    }

    private inline fun <reified E : Enum<E>> enumOr(name: String?, default: E): E =
        name?.let { n -> enumValues<E>().firstOrNull { it.name == n } } ?: default
}
