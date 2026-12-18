package farm.farmtwin.app.ui

import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.Button
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.lifecycle.ViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewModelScope
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.lifecycle.viewmodel.initializer
import androidx.lifecycle.viewmodel.viewModelFactory
import farm.farmtwin.app.AppContainer
import farm.farmtwin.app.R
import farm.farmtwin.app.data.Settings
import farm.farmtwin.app.data.TokenKind
import farm.farmtwin.app.data.TokenStatus
import farm.farmtwin.app.setup.ServerAddress
import farm.farmtwin.app.setup.SetupLogic
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharingStarted
import kotlinx.coroutines.flow.stateIn
import kotlinx.coroutines.launch

class SetupViewModel(private val c: AppContainer) : ViewModel() {
    private val logic = SetupLogic(c.settings, c.tokens, c.tokenChecker)
    val settings = c.settings.flow.stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), null)
    val maskedDevice = c.tokens.masked(TokenKind.DEVICE).stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), null)
    val maskedAdmin = c.tokens.masked(TokenKind.ADMIN).stateIn(viewModelScope, SharingStarted.WhileSubscribed(5_000), null)
    val busy = MutableStateFlow(false)
    val addressError = MutableStateFlow<ServerAddress.Reason?>(null)

    fun save(address: String, device: String, admin: String, onSaved: () -> Unit) = viewModelScope.launch {
        busy.value = true
        addressError.value = null
        try {
            when (val r = logic.save(address, device, admin)) {
                is SetupLogic.Outcome.InvalidAddress -> addressError.value = r.reason
                is SetupLogic.Outcome.Saved -> {
                    onSaved()
                    // A new token resumes sending with everything still queued (spec phone-setup).
                    c.appScope.launch { c.syncEngine.runOnce(force = true) }
                }
            }
        } finally {
            busy.value = false
        }
    }

    fun removeAdmin() = viewModelScope.launch { logic.removeAdminToken() }

    companion object {
        fun factory(c: AppContainer) = viewModelFactory { initializer { SetupViewModel(c) } }
    }
}

@Composable
fun SetupScreen(container: AppContainer, onBack: () -> Unit) {
    val vm: SetupViewModel = viewModel(factory = SetupViewModel.factory(container))
    val settings by vm.settings.collectAsStateWithLifecycle()
    val maskedDevice by vm.maskedDevice.collectAsStateWithLifecycle()
    val maskedAdmin by vm.maskedAdmin.collectAsStateWithLifecycle()
    val busy by vm.busy.collectAsStateWithLifecycle()
    val addressError by vm.addressError.collectAsStateWithLifecycle()

    var address by rememberSaveable { mutableStateOf<String?>(null) }
    var device by remember { mutableStateOf("") }
    var admin by remember { mutableStateOf("") }
    LaunchedEffect(settings?.serverUrl) {
        if (address == null) settings?.let { address = it.serverUrl }
    }

    ScreenScaffold(title = stringResource(R.string.setup_title), onBack = onBack) {
        OutlinedTextField(
            value = address.orEmpty(),
            onValueChange = { address = it },
            label = { Text(stringResource(R.string.server_address)) },
            singleLine = true,
            isError = addressError != null,
            supportingText = addressError?.let { reason ->
                {
                    Text(
                        stringResource(
                            if (reason == ServerAddress.Reason.HTTP_NOT_ALLOWED) R.string.server_address_https_only
                            else R.string.server_address_not_url,
                        ),
                    )
                }
            },
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri),
            modifier = Modifier.fillMaxWidth(),
        )
        Spacer(Modifier.height(8.dp))
        TokenField(
            value = device,
            onChange = { device = it },
            label = stringResource(R.string.device_token),
            help = stringResource(R.string.device_token_help),
            masked = maskedDevice,
        )
        Text(deviceStatusText(settings))
        Spacer(Modifier.height(16.dp))
        TokenField(
            value = admin,
            onChange = { admin = it },
            label = stringResource(R.string.admin_token),
            help = stringResource(R.string.admin_token_help),
            masked = maskedAdmin,
        )
        Text(adminStatusText(settings?.adminTokenStatus ?: TokenStatus.NONE))
        if (maskedAdmin != null) {
            TextButton(onClick = { vm.removeAdmin() }) { Text(stringResource(R.string.remove_admin_token)) }
        }
        Spacer(Modifier.height(16.dp))
        Button(
            enabled = !busy,
            onClick = {
                vm.save(address.orEmpty(), device, admin) {
                    device = ""
                    admin = ""
                }
            },
        ) { Text(stringResource(R.string.save_and_check)) }
        if (busy) {
            Spacer(Modifier.height(8.dp))
            LinearProgressIndicator(modifier = Modifier.fillMaxWidth())
            Text(stringResource(R.string.checking), style = MaterialTheme.typography.bodySmall)
        }
    }
}

/** Never shows a saved token: at most its last 4 characters (spec phone-setup). */
@Composable
private fun TokenField(value: String, onChange: (String) -> Unit, label: String, help: String, masked: String?) {
    OutlinedTextField(
        value = value,
        onValueChange = onChange,
        label = { Text(label) },
        singleLine = true,
        visualTransformation = PasswordVisualTransformation(),
        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, autoCorrectEnabled = false),
        supportingText = { Text(masked?.let { stringResource(R.string.saved_token, it) } ?: help) },
        modifier = Modifier.fillMaxWidth(),
    )
}

@Composable
private fun deviceStatusText(s: Settings?): String = when (s?.deviceTokenStatus ?: TokenStatus.NONE) {
    TokenStatus.NONE -> stringResource(R.string.device_token_none)
    TokenStatus.UNCHECKED -> stringResource(R.string.device_token_unchecked)
    TokenStatus.OK -> s?.deviceName?.let { stringResource(R.string.device_token_ok_named, it) }
        ?: stringResource(R.string.device_token_ok)
    TokenStatus.REJECTED -> stringResource(R.string.device_token_rejected)
}

@Composable
private fun adminStatusText(status: TokenStatus): String = stringResource(
    when (status) {
        TokenStatus.NONE -> R.string.admin_token_none
        TokenStatus.UNCHECKED -> R.string.admin_token_unchecked
        TokenStatus.OK -> R.string.admin_token_ok
        TokenStatus.REJECTED -> R.string.admin_token_rejected
    },
)
