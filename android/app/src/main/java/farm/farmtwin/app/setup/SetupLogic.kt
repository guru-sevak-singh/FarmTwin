package farm.farmtwin.app.setup

import farm.farmtwin.app.data.AppSettings
import farm.farmtwin.app.data.TokenKind
import farm.farmtwin.app.data.TokenStatus
import farm.farmtwin.app.data.TokenStore

/**
 * Saving the Setup screen (spec phone-setup): the address applies to the next request; a new
 * token is stored encrypted, marked "not checked yet", then checked. A token the server
 * could not check stays saved and is checked again at the next contact.
 */
class SetupLogic(
    private val settings: AppSettings,
    private val tokens: TokenStore,
    private val checker: TokenChecker,
) {
    sealed interface Outcome {
        data class InvalidAddress(val reason: ServerAddress.Reason) : Outcome
        data class Saved(val device: CheckOutcome?, val admin: CheckOutcome?) : Outcome
    }

    suspend fun save(address: String, deviceToken: String, adminToken: String): Outcome {
        val url = when (val r = ServerAddress.validate(address)) {
            is ServerAddress.Result.Invalid -> return Outcome.InvalidAddress(r.reason)
            is ServerAddress.Result.Ok -> r.url
        }
        val before = settings.current()
        val addressChanged = url != before.serverUrl
        settings.setServerUrl(url)

        var checkDevice = false
        if (deviceToken.isNotBlank()) {
            tokens.save(TokenKind.DEVICE, deviceToken)
            settings.setDeviceTokenStatus(TokenStatus.UNCHECKED)
            settings.setPendingBatch(emptyList()) // nothing was answered for the old token's batch
            checkDevice = true
        } else if (before.deviceTokenStatus != TokenStatus.NONE && (addressChanged || before.deviceTokenStatus != TokenStatus.OK)) {
            settings.setDeviceTokenStatus(TokenStatus.UNCHECKED)
            checkDevice = true
        }

        var checkAdmin = false
        if (adminToken.isNotBlank()) {
            tokens.save(TokenKind.ADMIN, adminToken)
            settings.setAdminTokenStatus(TokenStatus.UNCHECKED)
            checkAdmin = true
        } else if (before.adminTokenStatus != TokenStatus.NONE && (addressChanged || before.adminTokenStatus != TokenStatus.OK)) {
            settings.setAdminTokenStatus(TokenStatus.UNCHECKED)
            checkAdmin = true
        }

        if (checkDevice || checkAdmin) settings.setBackoff(0, 0) // try the new details at once
        val device = if (checkDevice) checker.checkDevice() else null
        val admin = if (checkAdmin) checker.checkAdmin() else null
        return Outcome.Saved(device, admin)
    }

    suspend fun removeAdminToken() {
        tokens.clear(TokenKind.ADMIN)
        settings.setAdminTokenStatus(TokenStatus.NONE)
    }
}
