package farm.farmtwin.app.setup

import farm.farmtwin.app.Clock
import farm.farmtwin.app.data.AppSettings
import farm.farmtwin.app.data.ServerState
import farm.farmtwin.app.data.TokenKind
import farm.farmtwin.app.data.TokenStatus
import farm.farmtwin.app.data.TokenStore
import farm.farmtwin.app.net.ApiClient
import farm.farmtwin.app.net.ApiResult
import java.time.Instant
import kotlin.math.abs

enum class CheckOutcome { OK, REJECTED, UNREACHABLE, NO_TOKEN }

/**
 * Checks the saved tokens against the server (spec phone-setup). Device: `GET /api/device/me`,
 * which stores nothing. Admin: the read-only `GET /api/units`. A token the server could not
 * check stays "not checked yet" and is checked again at the next contact.
 */
class TokenChecker(
    private val api: ApiClient,
    private val tokens: TokenStore,
    private val settings: AppSettings,
    private val clock: Clock,
) {
    suspend fun checkDevice(): CheckOutcome {
        val token = tokens.get(TokenKind.DEVICE) ?: return CheckOutcome.NO_TOKEN
        return when (val r = api.deviceMe(token)) {
            is ApiResult.Ok -> {
                settings.setDeviceTokenStatus(TokenStatus.OK, r.value.name)
                recordServerTime(r.value.serverTime)
                settings.setServerState(ServerState.REACHABLE)
                CheckOutcome.OK
            }
            is ApiResult.HttpError -> if (r.code == 401) {
                settings.setDeviceTokenStatus(TokenStatus.REJECTED)
                CheckOutcome.REJECTED
            } else {
                settings.setServerState(if (r.code >= 500) ServerState.WAKING else ServerState.UNREACHABLE)
                CheckOutcome.UNREACHABLE
            }
            is ApiResult.NetworkError -> {
                settings.setServerState(ServerState.UNREACHABLE)
                CheckOutcome.UNREACHABLE
            }
        }
    }

    suspend fun checkAdmin(): CheckOutcome {
        val token = tokens.get(TokenKind.ADMIN) ?: return CheckOutcome.NO_TOKEN
        return when (val r = api.units(token)) {
            is ApiResult.Ok -> {
                settings.setAdminTokenStatus(TokenStatus.OK)
                CheckOutcome.OK
            }
            is ApiResult.HttpError -> if (r.code == 401) {
                settings.setAdminTokenStatus(TokenStatus.REJECTED)
                CheckOutcome.REJECTED
            } else {
                CheckOutcome.UNREACHABLE
            }
            is ApiResult.NetworkError -> CheckOutcome.UNREACHABLE
        }
    }

    /** Phone clock minus server time (design D8). Points are unaffected: they use satellite time. */
    suspend fun recordServerTime(serverTime: String?) {
        val server = serverTime?.let { runCatching { Instant.parse(it).toEpochMilli() }.getOrNull() } ?: return
        settings.setClockOffset(clock.nowMs() - server)
    }

    companion object {
        const val CLOCK_TOLERANCE_MS = 60_000L

        /** The offset to warn about, or null when the clocks agree within 60 s. */
        fun clockWarningOffset(offsetMs: Long?): Long? =
            offsetMs?.takeIf { abs(it) > CLOCK_TOLERANCE_MS }
    }
}
