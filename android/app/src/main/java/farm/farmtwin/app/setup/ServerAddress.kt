package farm.farmtwin.app.setup

import okhttp3.HttpUrl.Companion.toHttpUrlOrNull

/**
 * Server address rules (spec phone-setup): https only, except plain http to a private
 * network or emulator address, for testing against the backend on the PC.
 */
object ServerAddress {
    const val DEFAULT = "https://farmtwin.onrender.com"

    sealed interface Result {
        data class Ok(val url: String) : Result
        data class Invalid(val reason: Reason) : Result
    }

    enum class Reason { NOT_A_URL, HTTP_NOT_ALLOWED }

    fun validate(input: String): Result {
        val text = input.trim().trimEnd('/')
        if (!text.startsWith("https://", ignoreCase = true) && !text.startsWith("http://", ignoreCase = true)) {
            return Result.Invalid(Reason.NOT_A_URL)
        }
        val url = text.toHttpUrlOrNull() ?: return Result.Invalid(Reason.NOT_A_URL)
        if (url.query != null || url.fragment != null || url.username.isNotEmpty()) {
            return Result.Invalid(Reason.NOT_A_URL)
        }
        if (!url.isHttps && !isPrivateHost(url.host)) return Result.Invalid(Reason.HTTP_NOT_ALLOWED)
        return Result.Ok(url.toString().trimEnd('/'))
    }

    /** Loopback, RFC 1918, link-local and the emulator's 10.0.2.2. No DNS lookup. */
    fun isPrivateHost(host: String): Boolean {
        if (host.equals("localhost", ignoreCase = true) || host == "::1") return true
        val parts = host.split('.')
        if (parts.size != 4) return false
        val b = parts.map { it.toIntOrNull() ?: return false }
        if (b.any { it !in 0..255 }) return false
        return b[0] == 10 ||
            b[0] == 127 ||
            (b[0] == 172 && b[1] in 16..31) ||
            (b[0] == 192 && b[1] == 168) ||
            (b[0] == 169 && b[1] == 254)
    }
}
